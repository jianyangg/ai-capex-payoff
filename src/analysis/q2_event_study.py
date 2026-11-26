"""Q2: do firms in AI-exposed industries pull ahead after ChatGPT? (Step 24)

Run with:  python -m src.analysis.q2_event_study
(after `python -m src.analysis.panel`)

An EVENT STUDY compares two groups quarter by quarter around one event, here
ChatGPT's release (30 Nov 2022, so 2022 Q4 is quarter 0). The two groups are
the firms in the most AI-exposed third of industries (high_ai) and in the
least exposed third (low_ai); the middle third is left out so the contrast
is sharp. The model is

  y(firm i, quarter t) = firm effect + quarter effect
                         + sum over k of beta_k x [i is high_ai] x [t is k quarters from 2022 Q4] + error

- The firm effect absorbs each firm's own normal level (a software firm's
  margin is always higher than a grocer's).
- The quarter effect absorbs whatever hit every firm that quarter (COVID,
  interest rates).
- beta_k is how much more high_ai firms changed than low_ai firms, k
  quarters from ChatGPT. Every firm gets the same event date, so this
  standard "two-way fixed effects" model is the right one.

What beta_k is measured against: the model must leave one period out as its
zero point (quarter -1, 2022 Q3). On its own, that makes every beta_k "the gap
in quarter k minus the gap in 2022 Q3", so one unusual quarter shifts every
dot. That happened for forecast revisions: 2022 Q3 was the lowest of the 15
pre-ChatGPT quarters, and every dot sat about 20 points above zero. So the
published betas are RE-CENTRED on the average of all published pre-ChatGPT
periods (`recentre_on_pre_average`): the pre-period dots then average zero
by construction, and a post-period dot reads "gap now minus the usual gap
before ChatGPT", the same baseline as the one-number summary. Re-centring
moves every dot by the same amount, so differences between dots, the
summary number and the pre-trend slope are unchanged (methods review, 23 Nov
2026, applied to all three outcomes so one rule covers every chart).

Sample rules (decided by an independent methods review, 23 Nov 2026):
- A firm counts for the quarters it reports. Keeping only firms that report
  in every quarter would keep only survivors, and failing firms have falling
  margins. A firm needs MIN_QUARTERS_BEFORE quarters before 2022 Q4 and
  MIN_QUARTERS_AFTER from it on, or its change cannot be measured.
- The sample ends in 2026 Q2: later quarters are only partly reported, by
  early reporters, which are not typical firms.
- Operating margin is bounded to [-1, 1] (losses at most as large as
  sales). One fixed pair of limits for every quarter cannot create a
  before/after difference, and no firm is dropped. The panel's 1st/99th
  percentile clip is not enough here: about a fifth of firms go below
  -100%, so the 1st percentile itself lies far below it.
- Revenue per employee is used as its logarithm, because the raw ratio is
  very skewed. It is an annual figure, so it is analysed by fiscal year.

Inference: errors are clustered by industry (4-digit NAICS), because exposure
is assigned by industry. With only a few dozen industries, ordinary
clustered errors are too small, so the summary number also gets a wild
cluster bootstrap p-value. The pre-trend check is a single linear pre-period
slope, not a joint test of 14 coefficients, which rejects too often with
this few clusters. It is run twice: over every pre-ChatGPT period, and over
the last two years before ChatGPT only, because a slope over all periods can
be driven by the earliest ones. Where a pre-trend shows, the robustness
variant "group-specific linear trend" removes a straight-line drift of the
high-AI group before measuring the after-ChatGPT gap; it assumes the drift
would have continued in a straight line, so it is a check, not the result.

It writes results/q2_main.csv, results/q2_robustness.csv and
results/q2_event_coefficients.csv; src/charts/make_charts.py draws them. It
prints coefficients and counts only, never a firm. Licence rule: an event
period in which either group has fewer than MIN_FIRMS_PER_PUBLIC_CELL firms
is left out of the coefficient table.
"""

from dataclasses import dataclass, field
from collections.abc import Callable

import numpy as np
import pandas as pd
import pyfixest as pf
from scipy import stats

from src.analysis.exposure import NAICS4_LENGTH
from src.common.config import load_config
from src.common.paths import data_path, read_parquet, results_path
from src.ingest.wrds_pull import pull_path
from src.llm.build_stage_table import MIN_FIRMS_PER_PUBLIC_CELL

EVENT_QUARTER = pd.Period("2022Q4", freq="Q")
LAST_QUARTER = pd.Period("2026Q2", freq="Q")
REFERENCE_PERIOD = -1  # 2022 Q3 (or fiscal 2022 for annual outcomes)
EVENT_FISCAL_YEAR = 2023  # the first fiscal year that is mostly after ChatGPT
MIN_QUARTERS_BEFORE = 4
MIN_QUARTERS_AFTER = 1
QUARTERS_PER_YEAR = 4
# The "recent" pre-trend uses the last two years before ChatGPT.
RECENT_PRE_YEARS = 2
MARGIN_BOUNDS = (-1.0, 1.0)
HIGH, LOW = "high_ai", "low_ai"
TECH_SECTOR = "45"  # GICS sector code of information technology
ROBUSTNESS_START = pd.Period("2021Q3", freq="Q")  # drops the COVID quarters

BOOTSTRAP_REPS = 9_999
BOOTSTRAP_SEED = 6893
# Smallest detectable effect at 5% significance and 80% power, using t
# critical values with (clusters - 1) degrees of freedom, the usual
# small-cluster correction (2.8 is the large-sample version).
SIGNIFICANCE, POWER = 0.05, 0.80
CONFIDENCE_Z = 1.96
FIRM_COUNT_COLUMNS = ["n_firms_high", "n_firms_low"]


# ===================================================== equivalence margins
#
# "No gain" needs more than a non-significant result: an EQUIVALENCE TEST
# (two one-sided tests, TOST) checks that the 90% interval of the "after"
# number lies inside [-delta, +delta], where delta is the largest effect we
# would still call "too small to matter". delta must be fixed before the
# full results exist, or it could be picked to suit them. These values were
# fixed on 24 Nov 2026, before the full run, from a methods review; the
# git date of this commit records that order. The 106-firm laptop trial had
# already been seen, and the report says so.
#
# - Operating margin: 1 percentage point of sales (0.01, since the margin is
#   a fraction). A rough estimate of the most AI could have moved it in
#   three years: labour cost share of sales x the gap in AI-exposed work
#   between the top and bottom thirds x about 15% time saved on that work
#   (Brynjolfsson, Li and Raymond 2023 measured 14% in customer support)
#   x the share of firms that adopted. Plausible inputs give 0.5 to 1.5
#   points (assumed, not measured).
# - Log revenue per employee: 0.02, i.e. about 2%. Acemoglu (2024)
#   projects under 1% economy-wide productivity gain from AI over ten years,
#   so 2% within three years is a generous bar.
# - Forecast revisions: no published benchmark, so a standardised size:
#   0.2 x the pre-ChatGPT standard deviation (Cohen's "small" effect; Lakens
#   2017 on its use in equivalence tests). The standard deviation is taken
#   after removing each firm's average and each quarter's average, from
#   rows before 2022 Q4 only, so it does not look at the outcome after
#   ChatGPT. The raw spread across firms would be inflated by loss-making
#   firms and make the bar too easy to clear.
# Every outcome also reports the 0.2 standard deviation version as a check.
EQUIVALENCE_SIZE_IN_SD = 0.2
EQUIVALENCE_CONFIDENCE = 0.90  # a 90% interval inside the bounds = both 5% one-sided tests pass
# Two-way demeaning stops when no value moves by more than this.
DEMEAN_TOLERANCE = 1e-10
DEMEAN_MAX_ROUNDS = 1_000


@dataclass(frozen=True)
class Outcome:
    """One outcome, the time unit it is analysed in, and its equivalence margin.

    `margin` is delta in the outcome's own units. None means delta is
    EQUIVALENCE_SIZE_IN_SD x the outcome's pre-ChatGPT standard deviation.
    """

    name: str
    label: str
    annual: bool = False
    margin: float | None = None


OUTCOMES = [
    Outcome("operating_margin_bounded", "Operating margin (bounded to ±100%)", margin=0.01),
    Outcome("log_revenue_per_employee", "Log revenue per employee", annual=True, margin=0.02),
    Outcome("forecast_revision", "Analyst forecast revisions (share up − share down)"),
]


# ================================================================ sample


def prepare(panel: pd.DataFrame, firms: pd.DataFrame, sp500: set[str]) -> pd.DataFrame:
    """Add the outcome versions, event time and the firm facts the robustness runs need."""
    # The panel stores quarters as text ("2023Q1"); Periods allow arithmetic.
    quarter = pd.PeriodIndex(panel["quarter"].astype(str), freq="Q")
    data = panel.assign(
        quarter=quarter,
        # pyfixest needs explicit string dtypes for fixed-effect and cluster columns.
        gvkey=panel["gvkey"].astype("string"),

        operating_margin_bounded=panel["operating_margin_unclipped"].clip(*MARGIN_BOUNDS),
        log_revenue_per_employee=np.log(panel["revenue_per_employee"]),
        rel_q=[(q - EVENT_QUARTER).n for q in quarter],
        rel_year=panel["fyearq"] - EVENT_FISCAL_YEAR,
        in_sp500=panel["gvkey"].isin(sp500),
    )
    # The cluster is the industry whose exposure score the firm got: the
    # first 4 digits of its NAICS code, or the whole code when Compustat
    # only has 3 digits (exposure.py scores those by the 3-digit industry).
    facts = firms[["gvkey", "gsector", "naics"]].astype({"gvkey": "string"})
    facts = facts.assign(industry=facts["naics"].str[:NAICS4_LENGTH].astype("string"))
    data = data.merge(facts[["gvkey", "gsector", "industry"]], on="gvkey", how="left", validate="many_to_one")
    return data[data["quarter"] <= LAST_QUARTER]


def two_groups(data: pd.DataFrame, group_column: str = "group") -> pd.DataFrame:
    """Keep the high and low groups only, with high_ai as 0/1."""
    kept = data[data[group_column].isin([HIGH, LOW])]
    return kept.assign(high_ai=(kept[group_column] == HIGH).astype(int))


def measurable_firms(data: pd.DataFrame, outcome: str) -> pd.DataFrame:
    """Rows with the outcome, of firms with enough quarters before and after ChatGPT."""
    rows = data.dropna(subset=[outcome])
    before = rows[rows["rel_q"] < 0].groupby("gvkey").size()
    after = rows[rows["rel_q"] >= 0].groupby("gvkey").size()
    keep = before[before >= MIN_QUARTERS_BEFORE].index.intersection(after[after >= MIN_QUARTERS_AFTER].index)
    return rows[rows["gvkey"].isin(keep)]


def annual_rows(data: pd.DataFrame, outcome: str) -> pd.DataFrame:
    """One row per firm and fiscal year: the panel repeats annual values in every quarter."""
    columns = ["gvkey", "fyearq", "rel_year", "high_ai", "industry", outcome]
    # Extra columns some robustness runs use (a continuous score), when present.
    columns += [c for c in ["score_std"] if c in data]
    return data.drop_duplicates(["gvkey", "fyearq"])[columns]


# ================================================================ models


def event_time_column(outcome: Outcome) -> tuple[str, str]:
    """(event-time column, time fixed-effect column) for the outcome's time unit."""
    return ("rel_year", "fyearq") if outcome.annual else ("rel_q", "quarter")


def model_rows(data: pd.DataFrame, outcome: Outcome) -> pd.DataFrame:
    """The regression rows, with firm, period and industry as integer codes.

    pyfixest's wild bootstrap fails on text-typed fixed-effect and cluster
    columns, so each is replaced by a number (firm_id, time_id, cluster_id);
    the codes carry no meaning beyond "same value, same group".
    """
    rows = measurable_firms(data, outcome.name)
    rows = annual_rows(rows, outcome.name) if outcome.annual else rows
    _, time = event_time_column(outcome)
    return rows.assign(
        firm_id=pd.factorize(rows["gvkey"])[0],
        time_id=pd.factorize(rows[time].astype(str))[0],
        cluster_id=pd.factorize(rows["industry"])[0],
    )


def fit_event_study(rows: pd.DataFrame, outcome: Outcome):
    """The event-study regression, with period REFERENCE_PERIOD left out as the model's zero point."""
    event, _ = event_time_column(outcome)
    return pf.feols(
        f"{outcome.name} ~ i({event}, high_ai, ref={REFERENCE_PERIOD}) | firm_id + time_id",
        data=rows, vcov={"CRV1": "cluster_id"},
    )


def coefficient_periods(fit, event: str) -> list[int]:
    """The event period k of each coefficient, in the fit's order (pyfixest names them like "rel_q::-3:high_ai")."""
    return pd.Series(fit._coefnames).str.extract(rf"{event}::(-?\d+)")[0].astype(int).tolist()


def recentring_weights(estimated: list[int], periods: list[int]) -> np.ndarray:
    """Weights that turn the estimated coefficients into betas re-centred on the pre-period average.

    One row per period in `periods` (the published ones), one column per
    coefficient in `estimated`. Row k computes
        beta_k - (1 / P) x (sum of beta_j over the P published periods j < 0),
    where beta of the reference period is 0 (it is not estimated, so it has
    no column, but it still counts in P). Written as weights, the variance
    of each re-centred beta is w' V w, with V the clustered covariance matrix
    of the coefficients (the "delta method" for a linear combination).
    """
    pre = [k for k in periods if k < 0]
    weights = np.zeros((len(periods), len(estimated)))
    for row, k in enumerate(periods):
        if k != REFERENCE_PERIOD:
            weights[row, estimated.index(k)] += 1
        for j in pre:
            if j != REFERENCE_PERIOD:
                weights[row, estimated.index(j)] -= 1 / len(pre)
    return weights


def recentre_on_pre_average(fit, event: str, periods: list[int], n_clusters: int) -> pd.DataFrame:
    """Re-centred beta_k with 95% intervals, one row per period in `periods` (the reference period included)."""
    estimated = coefficient_periods(fit, event)
    weights = recentring_weights(estimated, periods)
    beta = weights @ fit.coef().loc[fit._coefnames].to_numpy()
    # w' V w for every row at once; fit._vcov is the clustered covariance matrix.
    se = np.sqrt(np.einsum("ij,jk,ik->i", weights, fit._vcov, weights))
    # t with (clusters - 1) degrees of freedom, as pyfixest uses for its own intervals.
    critical = stats.t.ppf(1 - SIGNIFICANCE / 2, n_clusters - 1)
    return pd.DataFrame({"k": periods, "beta": beta, "se": se, "ci_low": beta - critical * se,
                         "ci_high": beta + critical * se})


def firms_per_period(rows: pd.DataFrame, event: str) -> pd.DataFrame:
    """Per event period k: how many high-AI and how many low-AI firms have the outcome.

    The panel is not balanced (a firm counts for the quarters it reports),
    so a period far from ChatGPT can rest on few firms. That shows up as a
    wide interval, and under MIN_FIRMS_PER_PUBLIC_CELL it may not be published.
    """
    counts = rows.groupby([event, "high_ai"])["gvkey"].nunique().unstack("high_ai", fill_value=0)
    # Columns arrive as high_ai = 1 and 0; name them, and keep a group that never appears as 0.
    counts = counts.reindex(columns=[1, 0], fill_value=0).set_axis(FIRM_COUNT_COLUMNS, axis="columns")
    return counts.rename_axis("k").reset_index()


def publishable_periods(coefficients: pd.DataFrame, counts: pd.DataFrame) -> pd.DataFrame:
    """The coefficients with their firm counts, without periods where a group is under the licence minimum."""
    table = coefficients.merge(counts, on="k", how="left", validate="one_to_one")
    return table[table[FIRM_COUNT_COLUMNS].min(axis="columns") >= MIN_FIRMS_PER_PUBLIC_CELL]


def event_study(rows: pd.DataFrame, outcome: Outcome) -> tuple[pd.DataFrame, int]:
    """Published, re-centred beta_k with firm counts; and how many periods were left out.

    The licence rule picks the published periods first, so the pre-period
    average that the betas are re-centred on uses published periods only.
    """
    event, _ = event_time_column(outcome)
    fit = fit_event_study(rows, outcome)
    counts = firms_per_period(rows, event)
    every_period = pd.DataFrame({"k": sorted([*coefficient_periods(fit, event), REFERENCE_PERIOD])})
    published = publishable_periods(every_period, counts)["k"].tolist()
    table = recentre_on_pre_average(fit, event, published, rows["industry"].nunique())
    return table.merge(counts, on="k", how="left", validate="one_to_one"), len(every_period) - len(published)


@dataclass
class Summary:
    """The single "after ChatGPT" number for one outcome and sample."""

    outcome: str
    variant: str
    effect: float
    se: float
    p_cluster: float
    p_wild: float
    mde: float
    pre_slope: float
    p_pre_slope_wild: float
    # The same slope over the last RECENT_PRE_YEARS before ChatGPT only.
    pre_slope_recent: float
    p_pre_slope_recent_wild: float
    n_firms_high: int
    n_firms_low: int
    n_clusters: int
    n_rows: int
    # The high group's average outcome before ChatGPT: the level that the
    # event-study chart's zero line stands for.
    pre_mean_high: float
    # The equivalence test (see "equivalence margins" above), with the
    # outcome's own delta and with 0.2 pre-period standard deviations. NaN
    # for a continuous treatment, whose effect is per standard deviation of
    # the score and so is not on the scale delta is written in.
    delta: float = np.nan
    ci90_low: float = np.nan
    ci90_high: float = np.nan
    p_equivalence: float = np.nan
    equivalent: bool | None = None
    delta_sd: float = np.nan
    equivalent_sd: bool | None = None


@dataclass(frozen=True)
class Margins:
    """The two deltas of one outcome: its own, and 0.2 pre-period standard deviations."""

    delta: float
    delta_sd: float


def two_way_demean(values: pd.Series, firm: pd.Series, period: pd.Series) -> pd.Series:
    """Remove each firm's average and each period's average from `values`.

    With an unbalanced panel one pass is not enough: removing the period
    averages shifts the firm averages again. So the two steps alternate
    until nothing moves by more than DEMEAN_TOLERANCE (the method of
    alternating projections; the result equals the residual of a regression
    on firm and period fixed effects).
    """
    left = values.astype(float)
    for _ in range(DEMEAN_MAX_ROUNDS):
        before = left
        left = left - left.groupby(firm).transform("mean")
        left = left - left.groupby(period).transform("mean")
        if (left - before).abs().max() < DEMEAN_TOLERANCE:
            return left
    raise RuntimeError(f"two-way demeaning did not settle in {DEMEAN_MAX_ROUNDS} rounds")


def pre_period_sd(rows: pd.DataFrame, outcome: Outcome) -> float:
    """The outcome's spread before ChatGPT, after removing firm and period averages."""
    event, _ = event_time_column(outcome)
    pre = rows[rows[event] < 0]
    return float(two_way_demean(pre[outcome.name], pre["firm_id"], pre["time_id"]).std())


def equivalence_margins(rows: pd.DataFrame, outcome: Outcome) -> Margins:
    """delta for the outcome, from its fixed margin or from the pre-period spread of `rows`."""
    delta_sd = EQUIVALENCE_SIZE_IN_SD * pre_period_sd(rows, outcome)
    return Margins(delta=outcome.margin if outcome.margin is not None else delta_sd, delta_sd=delta_sd)


def equivalence_test(effect: float, se: float, n_clusters: int, delta: float) -> tuple[float, float, float, bool]:
    """Two one-sided tests that the effect lies inside [-delta, +delta].

    Returns (90% interval low, high, p-value, equivalent). The p-value is the
    larger of the two one-sided p-values: the effect is "too small to
    matter" only if it is shown to be above -delta AND below +delta. Uses
    the t distribution with (clusters - 1) degrees of freedom, the same
    small-cluster rule as the event-study intervals.
    """
    degrees = n_clusters - 1
    critical = stats.t.ppf(1 - (1 - EQUIVALENCE_CONFIDENCE) / 2, degrees)
    p_above_lower = stats.t.sf((effect + delta) / se, degrees)   # H0: effect <= -delta
    p_below_upper = stats.t.cdf((effect - delta) / se, degrees)  # H0: effect >= +delta
    low, high = effect - critical * se, effect + critical * se
    return low, high, float(max(p_above_lower, p_below_upper)), bool(-delta < low and high < delta)


def wild_p(fit, param: str) -> float:
    """Wild cluster bootstrap p-value (null imposed, Rademacher weights) for one coefficient."""
    return float(fit.wildboottest(param=param, reps=BOOTSTRAP_REPS, seed=BOOTSTRAP_SEED)["Pr(>|t|)"])


def smallest_detectable_effect(se: float, n_clusters: int) -> float:
    """The effect size the data would detect 80% of the time at the 5% level."""
    degrees = n_clusters - 1
    return (stats.t.ppf(1 - SIGNIFICANCE / 2, degrees) + stats.t.ppf(POWER, degrees)) * se


def pre_trend(rows: pd.DataFrame, outcome: Outcome, treatment: str, first_period: int | None = None):
    """Before ChatGPT, did the treated firms already drift away? A fitted pre-period slope.

    A slope in event time, interacted with treatment, on pre-period rows only
    (from `first_period` on, when given). Returns (slope, wild bootstrap p).
    """
    event, _ = event_time_column(outcome)
    pre = rows[(rows[event] < 0) & (rows[event] >= (first_period if first_period is not None else rows[event].min()))]
    pre = pre.assign(pre_slope=pre[event] * pre[treatment])
    fit = pf.feols(f"{outcome.name} ~ pre_slope | firm_id + time_id", data=pre, vcov={"CRV1": "cluster_id"})
    return float(fit.coef()["pre_slope"]), wild_p(fit, "pre_slope")


def summarise(rows: pd.DataFrame, outcome: Outcome, variant: str, margins: Margins,
              treatment: str = "high_ai", group_trend: bool = False) -> Summary:
    """One "after" term, the linear pre-trend on the pre-period rows only, and the equivalence test.

    `treatment` is high_ai (0/1) in the main run, or a continuous score in
    the robustness run that uses the score itself. With `group_trend`, the
    model also fits a straight-line drift of the treated group over the
    whole sample, and the "after" term is measured against that line.
    `margins` come from the main sample (see main), so every variant is
    judged against the same bounds.
    """
    event, time = event_time_column(outcome)
    rows = rows.assign(after=(rows[event] >= 0).astype(int))
    rows = rows.assign(after_x_treatment=rows["after"] * rows[treatment], trend_x_treatment=rows[event] * rows[treatment])
    terms = "after_x_treatment + trend_x_treatment" if group_trend else "after_x_treatment"
    fit = pf.feols(f"{outcome.name} ~ {terms} | firm_id + time_id", data=rows, vcov={"CRV1": "cluster_id"})
    effect, se = fit.coef()["after_x_treatment"], fit.se()["after_x_treatment"]

    pre_slope, p_pre_slope = pre_trend(rows, outcome, treatment)
    recent_periods = RECENT_PRE_YEARS if outcome.annual else RECENT_PRE_YEARS * QUARTERS_PER_YEAR
    pre_slope_recent, p_pre_slope_recent = pre_trend(rows, outcome, treatment, first_period=-recent_periods)

    n_clusters = rows["industry"].nunique()
    # With the 0/1 group, "high" is the high_ai group; with a continuous score
    # (every scored firm, the middle third included), it is above the median.
    is_high = rows["high_ai"] == 1 if treatment == "high_ai" else rows[treatment] > rows[treatment].median()
    equivalence = {}
    if treatment == "high_ai":
        low, high, p_equivalence, equivalent = equivalence_test(effect, se, n_clusters, margins.delta)
        equivalence = dict(delta=margins.delta, ci90_low=low, ci90_high=high, p_equivalence=p_equivalence,
                           equivalent=equivalent, delta_sd=margins.delta_sd,
                           equivalent_sd=equivalence_test(effect, se, n_clusters, margins.delta_sd)[3])
    return Summary(
        outcome=outcome.name, variant=variant, effect=float(effect), se=float(se),
        p_cluster=float(fit.pvalue()["after_x_treatment"]), p_wild=wild_p(fit, "after_x_treatment"),
        mde=float(smallest_detectable_effect(se, n_clusters)),
        pre_slope=pre_slope, p_pre_slope_wild=p_pre_slope,
        pre_slope_recent=pre_slope_recent, p_pre_slope_recent_wild=p_pre_slope_recent,
        n_firms_high=int(rows.loc[is_high, "gvkey"].nunique()), n_firms_low=int(rows.loc[~is_high, "gvkey"].nunique()),
        n_clusters=int(n_clusters), n_rows=len(rows),
        pre_mean_high=float(rows.loc[is_high & (rows[event] < 0), outcome.name].mean()),
        **equivalence,
    )


# ============================================================ robustness


def regroup_by(score: str) -> Callable[[pd.DataFrame], pd.DataFrame]:
    """A variant that forms high and low thirds from another exposure score."""

    def apply(data: pd.DataFrame) -> pd.DataFrame:
        firms = data.drop_duplicates("gvkey").dropna(subset=[score])
        thirds = pd.qcut(firms[score], q=3, labels=[LOW, "mid", HIGH]).astype(object)
        return two_groups(data.merge(firms[["gvkey"]].assign(alt_group=thirds.values), on="gvkey"), "alt_group")

    return apply


def balanced(data: pd.DataFrame) -> pd.DataFrame:
    """Only firms present in every quarter of the sample."""
    n_quarters = data["quarter"].nunique()
    full = data.groupby("gvkey")["quarter"].nunique()
    return data[data["gvkey"].isin(full[full == n_quarters].index)]


def no_deep_losses_before(data: pd.DataFrame) -> pd.DataFrame:
    """Drop firms whose margin was below -100% in any quarter BEFORE ChatGPT.

    Only pre-period values choose the firms, so the choice cannot depend on
    what happened after ChatGPT.
    """
    before = data[data["rel_q"] < 0]
    deep = before.loc[before["operating_margin_unclipped"] < MARGIN_BOUNDS[0], "gvkey"].unique()
    return data[~data["gvkey"].isin(deep)]


@dataclass
class Variant:
    name: str
    select: Callable[[pd.DataFrame], pd.DataFrame] = field(default=lambda data: two_groups(data))
    treatment: str = "high_ai"
    margin_column: str | None = None  # replaces the main margin definition
    group_trend: bool = False  # fit a straight-line drift of the treated group (see the module notes)


VARIANTS = [
    Variant("continuous score (standardised)", lambda d: d.dropna(subset=["score"]).assign(
        high_ai=(d["group"] == HIGH).astype(int),
        score_std=(d["score"] - d["score"].mean()) / d["score"].std()), treatment="score_std"),
    Variant("groups by score_dv", regroup_by("score_dv")),
    Variant("groups by score_felten", regroup_by("score_felten")),
    Variant("S&P 500 firms only", lambda d: two_groups(d[d["in_sp500"]])),
    Variant("excluding technology sector", lambda d: two_groups(d[d["gsector"] != TECH_SECTOR])),
    Variant("starting 2021 Q3", lambda d: two_groups(d[d["quarter"] >= ROBUSTNESS_START])),
    Variant("balanced panel", lambda d: balanced(two_groups(d))),
    Variant("margin clipped at 1st/99th percentile", margin_column="operating_margin"),
    Variant("no deep losses before ChatGPT", lambda d: no_deep_losses_before(two_groups(d))),
    Variant("group-specific linear trend", group_trend=True),
]


def run_variant(data: pd.DataFrame, variant: Variant, outcome: Outcome, margins: Margins) -> Summary | None:
    """The summary number for one variant, or None if a group has too few firms to report."""
    selected = variant.select(data)
    if variant.margin_column and outcome.name == "operating_margin_bounded":
        selected = selected.assign(operating_margin_bounded=selected[variant.margin_column])
    elif variant.margin_column:
        return None  # the margin variant only concerns the margin
    rows = model_rows(selected, outcome)
    summary = summarise(rows, outcome, variant.name, margins, variant.treatment, variant.group_trend)
    if min(summary.n_firms_high, summary.n_firms_low) < MIN_FIRMS_PER_PUBLIC_CELL:
        return None
    return summary


# ================================================================ output


def main() -> None:
    cfg = load_config()
    panel = read_parquet(data_path(cfg, "derived", "panel.parquet"))
    firms = read_parquet(pull_path(cfg, "study_firms"))
    sp500 = set(read_parquet(pull_path(cfg, "sp500_2022"))["gvkey"])
    data = prepare(panel, firms, sp500)
    main_sample = two_groups(data)

    main_rows, coefficient_tables, robustness = [], [], []
    for outcome in OUTCOMES:
        rows = model_rows(main_sample, outcome)
        public, left_out = event_study(rows, outcome)
        print(f"{outcome.name}: {left_out} of {len(public) + left_out} event periods left out "
              f"(a group under {MIN_FIRMS_PER_PUBLIC_CELL} firms)")
        coefficient_tables.append(public.assign(outcome=outcome.name))
        margins = equivalence_margins(rows, outcome)
        main_rows.append(summarise(rows, outcome, "main", margins))
        for variant in VARIANTS:
            summary = run_variant(data, variant, outcome, margins)
            if summary is not None:
                robustness.append(summary)

    main_table = pd.DataFrame([vars(s) for s in main_rows])
    robustness_table = pd.DataFrame([vars(s) for s in robustness])
    # The results folder comes from the config, so the trial run writes to
    # results/trial/ and can never overwrite the cloud run's results/.
    results = results_path(cfg)
    results.mkdir(parents=True, exist_ok=True)
    main_table.to_csv(results / "q2_main.csv", index=False)
    robustness_table.to_csv(results / "q2_robustness.csv", index=False)
    pd.concat(coefficient_tables).to_csv(results / "q2_event_coefficients.csv", index=False)

    columns = ["outcome", "variant", "effect", "se", "p_cluster", "p_wild", "mde", "pre_slope",
               "p_pre_slope_wild", "pre_slope_recent", "p_pre_slope_recent_wild", "n_firms_high", "n_firms_low",
               "n_clusters", "pre_mean_high", "delta", "ci90_low", "ci90_high", "p_equivalence", "equivalent",
               "delta_sd", "equivalent_sd"]
    print(main_table[columns].round(4).to_string(index=False))
    print(robustness_table[columns].round(4).to_string(index=False))


if __name__ == "__main__":
    main()
