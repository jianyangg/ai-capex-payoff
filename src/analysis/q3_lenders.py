"""Q3 (stretch): do lenders see more risk when AI builders spend more? (Step 26)

Run with:  python -m src.analysis.q3_lenders
(after the Step 12 pulls in src/ingest/wrds_lenders.py)

An EVENT here is one "builder" (a firm spending heavily on AI data centres)
reporting a quarter's capital spending (capex). The SURPRISE is how far the
reported capex was from the analysts' consensus, as a share of it: +0.10
means 10% more spending than expected (wrds_lenders.capex_surprise).

For each event, on announcement day d:
1. Stock reaction: the firm's share-price return from the close of d-1 to
   the close of d+1, minus the S&P 500's over the same days. Results often
   come out after the close, which is why d+1 is included.
2. CDS reaction: the change in the firm's 5-year CDS spread (the yearly
   price of insurance against its default, in basis points) over the same
   days, minus the average change of the other builders that had no
   announcement of their own in those days.
3. Bond reaction: the change in the average price of the firm's bonds from
   the last trade before d to the first trade after d+1.

Each reaction is regressed on the surprise, and then on the surprise
interacted with "heavy borrower" (debt / assets above the median), so heavy
and light borrowers get their own slopes from one regression. The pattern
of interest: after a positive surprise, the stock
does not fall but the CDS spread rises, more so for heavy borrowers. With a
few hundred events from about twenty firms, the estimates are imprecise;
the event counts and intervals are reported, not just the slopes.

Method choices (independent methods review, 23 Nov 2026):
- One event per firm and fiscal quarter (two IBES tickers can report the
  same quarter; the one with more analysts is kept), and at least
  MIN_ANALYSTS analysts in the consensus.
- The surprise is clipped at its 5th/95th percentile: a tiny consensus can
  turn a normal quarter into a +1,500% surprise, and a 1st/99th clip still
  leaves values above +1,000%. Robustness: the 1st/99th clip, and the
  surprise's rank (0 to 1) instead of its value.
- CDS and bond controls need at least MIN_CONTROLS other builders, because
  builders report in the same weeks. CDS robustness: log spread change,
  which stops high-spread firms dominating.
- Bonds use trades within BOND_GAP_DAYS trading days of the window, minus
  the other builders' bonds over the same days, so interest-rate moves
  cancel out. Bonds are the secondary measure: trades are sparse.
- Leverage comes from the quarter BEFORE the one being announced, whose
  balance sheet is not yet public on day d.

It writes results/q3_reactions.csv and results/figures/q3_reactions.png/.pdf.
It prints and saves regression results over at least
MIN_FIRMS_PER_PUBLIC_CELL firms only, never one firm's reaction.
"""

from dataclasses import dataclass

import matplotlib

matplotlib.use("Agg")  # draw to files only; no window
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pyfixest as pf
from scipy import stats

from src.analysis.q1_reverse_dcf import RESULTS_DIR
from src.analysis.q2_event_study import BOOTSTRAP_REPS, BOOTSTRAP_SEED
from src.common.config import load_config
from src.ingest.wrds_pull import pull_path
from src.common.paths import read_parquet
from src.llm.build_stage_table import MIN_FIRMS_PER_PUBLIC_CELL

BASIS_POINTS = 10_000  # CDS spreads are stored as decimals: 0.005 = 50 bp
# Surprises from a tiny consensus reach +1,500%; clipped at these percentiles.
SURPRISE_CLIP = (0.05, 0.95)
ROBUST_SURPRISE_CLIP = (0.01, 0.99)
MIN_ANALYSTS = 3
MIN_CONTROLS = 5
# A bond trade further than this many trading days from the window is not "around" the event.
BOND_GAP_DAYS = 3
WINDOW_BEFORE, WINDOW_AFTER = 1, 1  # trading days: d-1 to d+1
HEAVY, LIGHT, ALL = "heavy borrowers", "light borrowers", "all events"
FIGURES_DIR = RESULTS_DIR / "figures"


# ============================================================ calendar


def trading_days(index_levels: pd.DataFrame) -> pd.DatetimeIndex:
    """The trading days: every day the S&P 500 has a closing level."""
    return pd.DatetimeIndex(sorted(pd.to_datetime(index_levels["datadate"]).unique()))


def event_positions(events: pd.DataFrame, calendar: pd.DatetimeIndex) -> pd.Series:
    """Position of each event's day d in the calendar; a non-trading day moves to the next trading day."""
    return pd.Series(calendar.searchsorted(pd.to_datetime(events["event_date"])), index=events.index)


# ============================================================ reactions


def window_change(series: pd.DataFrame, value: str, calendar: pd.DatetimeIndex, position: int) -> pd.Series:
    """Per firm, value on day d+1 relative to day d-1: both days must exist.

    `series` has columns gvkey, day and `value`. Returns the ratio for prices
    and is turned into a return or a difference by the caller.
    """
    start, end = calendar[position - WINDOW_BEFORE], calendar[position + WINDOW_AFTER]
    window = series[series["day"].isin([start, end])].pivot_table(index="gvkey", columns="day", values=value)
    return window.reindex(columns=[start, end]).dropna()


def stock_reactions(events: pd.DataFrame, prices: pd.DataFrame, index_levels: pd.DataFrame,
                    calendar: pd.DatetimeIndex) -> pd.Series:
    """Price return d-1 to d+1 minus the S&P 500's, in percent.

    Returns are price-only (split-adjusted with ajexdi, dividends left out),
    to match the S&P 500 price index they are compared with; a dividend paid
    inside a two-day window is a tiny share of the price.
    """
    # One share class per firm: the one with the most shares outstanding.
    main_class = prices.sort_values("cshoc").groupby(["gvkey", "datadate"]).tail(1)
    adjusted = main_class.assign(day=pd.to_datetime(main_class["datadate"]),
                                 level=main_class["prccd"] / main_class["ajexdi"])
    market = index_levels.assign(day=pd.to_datetime(index_levels["datadate"]), gvkey="market",
                                 level=index_levels["prccd"])
    levels = pd.concat([adjusted[["gvkey", "day", "level"]], market[["gvkey", "day", "level"]]])
    reactions = {}
    for event_id, event in events.iterrows():
        window = window_change(levels[levels["gvkey"].isin([event["gvkey"], "market"])], "level",
                               calendar, event["position"])
        if {event["gvkey"], "market"} <= set(window.index):
            ratio = window.iloc[:, 1] / window.iloc[:, 0]
            reactions[event_id] = 100 * (ratio[event["gvkey"]] - ratio["market"])
    return pd.Series(reactions, name="stock_pct")


def busy_firms(events: pd.DataFrame, position: int, reach: int) -> set[str]:
    """Builders with an announcement of their own within `reach` trading days: not clean controls."""
    return set(events.loc[(events["position"] - position).abs() <= reach, "gvkey"])


def cds_reactions(events: pd.DataFrame, cds: pd.DataFrame, calendar: pd.DatetimeIndex, log: bool = False) -> pd.Series:
    """CDS spread change d-1 to d+1, minus the average change of builders with no news then.

    In basis points, or with log=True as the change in log spread (roughly
    the percentage change), so that a firm with a high spread does not
    dominate. An event with fewer than MIN_CONTROLS controls is dropped.
    """
    spreads = cds.assign(day=pd.to_datetime(cds["date"]),
                         value=np.log(cds["parspread"]) if log else cds["parspread"] * BASIS_POINTS)
    reactions = {}
    for event_id, event in events.iterrows():
        window = window_change(spreads, "value", calendar, event["position"])
        changes = window.iloc[:, 1] - window.iloc[:, 0]
        busy = busy_firms(events, event["position"], WINDOW_BEFORE + WINDOW_AFTER)
        controls = changes.drop(index=busy & set(changes.index))
        if event["gvkey"] in changes.index and len(controls) >= MIN_CONTROLS:
            reactions[event_id] = changes[event["gvkey"]] - controls.mean()
    return pd.Series(reactions, name="cds_log" if log else "cds_bp")


def bond_returns(trades: pd.DataFrame, d: int) -> pd.Series:
    """Per firm: average bond price change (percent), last trade before d to first trade after d+1.

    Only trades within BOND_GAP_DAYS trading days of the window count, so a
    stale price from weeks earlier is never compared with today's.
    """
    before = trades[(trades["position"] < d) & (trades["position"] >= d - BOND_GAP_DAYS)]
    after = trades[(trades["position"] > d + WINDOW_AFTER) & (trades["position"] <= d + WINDOW_AFTER + BOND_GAP_DAYS)]
    last_before = before.sort_values("position").groupby(["gvkey", "cusip_id"])["vwap"].last()
    first_after = after.sort_values("position").groupby(["gvkey", "cusip_id"])["vwap"].first()
    both = pd.concat([last_before, first_after], axis="columns", keys=["before", "after"]).dropna()
    return (100 * (both["after"] / both["before"] - 1)).groupby("gvkey").mean()


def bond_reactions(events: pd.DataFrame, bonds: pd.DataFrame, calendar: pd.DatetimeIndex) -> pd.Series:
    """The firm's bond return around d minus the other (quiet) builders' over the same days."""
    trades = bonds.assign(position=calendar.searchsorted(bonds["trade_date"]))
    reactions = {}
    for event_id, event in events.iterrows():
        returns = bond_returns(trades, event["position"])
        busy = busy_firms(events, event["position"], WINDOW_BEFORE + WINDOW_AFTER + BOND_GAP_DAYS)
        controls = returns.drop(index=busy & set(returns.index))
        if event["gvkey"] in returns.index and len(controls) >= MIN_CONTROLS:
            reactions[event_id] = returns[event["gvkey"]] - controls.mean()
    return pd.Series(reactions, name="bond_pct")


# ============================================================ borrowers


def leverage_at_events(events: pd.DataFrame, fundq: pd.DataFrame) -> pd.Series:
    """Debt / assets known on each event day: from the quarter before the one being announced.

    The latest quarter ending before d is usually the quarter the event
    announces, whose balance sheet is not public yet. So each quarter's
    leverage is attached to the NEXT quarter's end date, and the latest of
    those before d is used.
    """
    quarters = fundq.sort_values(["gvkey", "datadate"]).assign(
        leverage=lambda q: (q["dlttq"] + q["dlcq"]) / q["atq"],
        quarter_end=lambda q: pd.to_datetime(q["datadate"]),
    )
    quarters = quarters.assign(leverage=quarters.groupby("gvkey")["leverage"].shift(1)).dropna(subset=["leverage"])
    matched = pd.merge_asof(
        events.assign(event_day=pd.to_datetime(events["event_date"])).reset_index().sort_values("event_day"),
        quarters.sort_values("quarter_end")[["gvkey", "quarter_end", "leverage"]],
        left_on="event_day", right_on="quarter_end", by="gvkey", allow_exact_matches=False,
    )
    return matched.set_index("index")["leverage"]


# ============================================================ regression


@dataclass
class Slope:
    reaction: str
    variant: str
    term: str
    slope: float
    ci_low: float
    ci_high: float
    p_cluster: float
    p_wild: float
    n_events: int
    n_firms: int


TERMS = {ALL: "all events", LIGHT: "light borrowers", HEAVY: "heavy borrowers", "difference": "heavy minus light"}


def wild_p(fit, param: str) -> float:
    return float(fit.wildboottest(param=param, reps=BOOTSTRAP_REPS, seed=BOOTSTRAP_SEED)["Pr(>|t|)"])


def regress(data: pd.DataFrame, reaction: str, variant: str, surprise: str = "surprise") -> list[Slope]:
    """The slope on the surprise for all events, and for light and heavy borrowers from one interaction model.

    Model 2 is reaction ~ surprise + heavy + surprise x heavy: the surprise
    coefficient is the light borrowers' slope, the interaction is how much
    steeper the heavy borrowers' is. Errors are clustered by firm. Returns
    nothing if fewer than MIN_FIRMS_PER_PUBLIC_CELL firms have the reaction.
    """
    rows = data.dropna(subset=[reaction, surprise, "heavy"])
    n_firms = rows["gvkey"].nunique()
    if n_firms < MIN_FIRMS_PER_PUBLIC_CELL:
        return []
    # pyfixest's wild bootstrap needs a numeric cluster column.
    rows = rows.assign(firm_id=pd.factorize(rows["gvkey"])[0], x=rows[surprise])
    rows = rows.assign(x_heavy=rows["x"] * rows["heavy"])
    counts = {"n_events": len(rows), "n_firms": n_firms}

    # 95% intervals from the t distribution with (clusters - 1) degrees of
    # freedom, matching the p-values; with ~20 firms it is wider than 1.96.
    critical = stats.t.ppf(0.975, n_firms - 1)

    def slope(name: str, estimate: float, se: float, p_cluster: float, p_wild: float) -> Slope:
        return Slope(reaction, variant, name, float(estimate), float(estimate - critical * se),
                     float(estimate + critical * se), float(p_cluster), p_wild, **counts)

    simple = pf.feols(f"{reaction} ~ x", data=rows, vcov={"CRV1": "firm_id"})
    both = pf.feols(f"{reaction} ~ x + heavy + x_heavy", data=rows, vcov={"CRV1": "firm_id"})
    coef, se, p = both.coef(), both.se(), both.pvalue()
    # The heavy borrowers' slope is x + x_heavy; its variance adds the two
    # variances and twice their covariance, read from the model's covariance matrix.
    vcov = pd.DataFrame(both._vcov, index=both._coefnames, columns=both._coefnames)
    heavy_se = np.sqrt(vcov.loc["x", "x"] + vcov.loc["x_heavy", "x_heavy"] + 2 * vcov.loc["x", "x_heavy"])
    heavy_slope = coef["x"] + coef["x_heavy"]
    # Same small-sample t distribution (clusters - 1 degrees of freedom) as the other p-values.
    heavy_p = 2 * stats.t.sf(abs(heavy_slope / heavy_se), n_firms - 1)
    return [
        slope(TERMS[ALL], simple.coef()["x"], simple.se()["x"], simple.pvalue()["x"], wild_p(simple, "x")),
        slope(TERMS[LIGHT], coef["x"], se["x"], p["x"], wild_p(both, "x")),
        slope(TERMS[HEAVY], heavy_slope, heavy_se, heavy_p, float("nan")),
        slope(TERMS["difference"], coef["x_heavy"], se["x_heavy"], p["x_heavy"], wild_p(both, "x_heavy")),
    ]


def plot_slopes(table: pd.DataFrame) -> None:
    """Main-run slopes for light and heavy borrowers, one panel per reaction."""
    labels = {"stock_pct": "Stock (% excess return)", "cds_bp": "CDS spread (bp)", "bond_pct": "Bond price (%)"}
    colours = {TERMS[LIGHT]: "#0072B2", TERMS[HEAVY]: "#D55E00"}
    main = table[(table["variant"] == "main") & table["term"].isin(colours)]
    reactions = [r for r in labels if r in set(main["reaction"])]
    fig, axes = plt.subplots(1, len(reactions), figsize=(3.2 * len(reactions), 3.8))
    for ax, reaction in zip(np.atleast_1d(axes), reactions):
        rows = main[main["reaction"] == reaction].set_index("term").reindex(list(colours))
        for x, (term, row) in enumerate(rows.iterrows()):
            ax.errorbar(x, row["slope"], yerr=[[row["slope"] - row["ci_low"]], [row["ci_high"] - row["slope"]]],
                        fmt="o", color=colours[term], ecolor=colours[term], elinewidth=1, capsize=3, markersize=7)
        ax.axhline(0, color="#999999", linewidth=0.8)
        ax.set_xticks(range(len(rows)), ["Light", "Heavy"])
        ax.set_xlim(-0.6, len(rows) - 0.4)
        ax.set_title(labels[reaction], fontsize=10)
        ax.spines[["top", "right"]].set_visible(False)
    np.atleast_1d(axes)[0].set_ylabel("Reaction per +100% capex surprise")
    fig.suptitle("Market reactions to builders spending more than expected, by borrowing", x=0.01, ha="left")
    fig.text(0.01, 0.01, "Dots: slope of the reaction on the capex surprise. Bars: 95% intervals, errors "
             "clustered by firm. Heavy = debt/assets above the median.", fontsize=7.5, color="#555555")
    fig.tight_layout(rect=(0, 0.04, 1, 0.95))
    for suffix in ("png", "pdf"):
        fig.savefig(FIGURES_DIR / f"q3_reactions.{suffix}", dpi=200)
    plt.close(fig)


def clean_events(events: pd.DataFrame, calendar: pd.DatetimeIndex) -> pd.DataFrame:
    """One event per firm and fiscal quarter, enough analysts, and room in the calendar for every window."""
    events = events[events["numest"] >= MIN_ANALYSTS]
    # Two IBES tickers can report one firm's quarter; keep the one more analysts follow.
    events = events.sort_values("numest").drop_duplicates(["gvkey", "fpedats"], keep="last")
    events = events.assign(position=event_positions(events, calendar))
    reach = WINDOW_AFTER + BOND_GAP_DAYS
    return events[(events["position"] >= reach) & (events["position"] < len(calendar) - reach)]


def surprise_versions(events: pd.DataFrame) -> pd.DataFrame:
    """The main clipped surprise and the two robustness versions."""
    raw = events["surprise"]
    return events.assign(
        surprise=raw.clip(*raw.quantile(SURPRISE_CLIP)),
        surprise_clip_1_99=raw.clip(*raw.quantile(ROBUST_SURPRISE_CLIP)),
        surprise_rank=raw.rank(pct=True),
    )


def main() -> None:
    cfg = load_config()
    index_levels = read_parquet(pull_path(cfg, "sp500_index"))
    calendar = trading_days(index_levels)
    raw_events = read_parquet(pull_path(cfg, "capex_surprises"))
    events = surprise_versions(clean_events(raw_events, calendar))

    cds = read_parquet(pull_path(cfg, "cds_daily"))
    reactions = pd.concat([
        stock_reactions(events, read_parquet(pull_path(cfg, "prices_builders")), index_levels, calendar),
        cds_reactions(events, cds, calendar),
        cds_reactions(events, cds, calendar, log=True),
        bond_reactions(events, read_parquet(pull_path(cfg, "bond_daily")), calendar),
    ], axis="columns")
    data = events.join(reactions).assign(
        leverage=leverage_at_events(events, read_parquet(pull_path(cfg, "fundq_builders"))))
    data = data.assign(heavy=(data["leverage"] > data["leverage"].median()).astype(float).where(data["leverage"].notna()))

    slopes = []
    for reaction in ["stock_pct", "cds_bp", "bond_pct"]:
        slopes += regress(data, reaction, "main")
        slopes += regress(data, reaction, "surprise clipped 1st/99th", "surprise_clip_1_99")
        slopes += regress(data, reaction, "surprise rank (0 to 1)", "surprise_rank")
    slopes += regress(data, "cds_log", "log CDS change")
    table = pd.DataFrame([vars(s) for s in slopes])
    table.to_csv(RESULTS_DIR / "q3_reactions.csv", index=False)
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    plot_slopes(table)
    print(f"Events: {len(raw_events):,} pulled, {len(events):,} kept from {events['gvkey'].nunique()} firms; "
          f"with a reaction: stock {reactions['stock_pct'].notna().sum()}, CDS {reactions['cds_bp'].notna().sum()}, "
          f"bond {reactions['bond_pct'].notna().sum()}")
    print(table.round(4).to_string(index=False))


if __name__ == "__main__":
    main()
