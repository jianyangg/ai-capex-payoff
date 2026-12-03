"""Q1: how much AI revenue do Big Tech's stock prices require? (Step 22)

Run with:  python -m src.analysis.q1_reverse_dcf
(after `python -m src.ingest.wrds_pull --only funda`,
`python -m src.ingest.wrds_lenders --only fundq_builders`,
`python -m src.ingest.public_download`, and with
data_public/ai_revenue_reported.csv filled in by hand)

A DCF (discounted cash flow) model values a firm as the sum of its future
cash flows, each shrunk ("discounted") by how far away it is. A REVERSE DCF
runs the model backwards: it takes today's value as given and solves for the
growth that would justify it. This script does that in three moves for a
group of firms (the five big AI spenders, plus a second run with Nvidia):

A. Value. Enterprise value (EV) = market value + debt - cash, the price of
   the whole business to someone who buys all its shares and takes on its
   net debt. Measured on 30 Dec 2022 (just after ChatGPT's release) and on
   the latest trading day, and added up across the group.

B. Remove what is not about AI. The end-2022 value already priced in cloud,
   ads and retail. Solve for the revenue growth g0 that explains the 2022 EV,
   keep that 2022 revenue path, and value its remaining cash flows today.
   That "baseline value" is what the group would be worth now if nothing had
   changed since 2022. AI value = today's EV - baseline value.

C. Solve for the AI revenue that pays for the AI value: AI revenue starts at
   its 2026 level and grows at g until 2035, then 3% a year for ever. brentq
   finds the g whose future AI cash flows are worth exactly the AI value.

   No firm reported AI revenue for 2023, and only Microsoft and Amazon give
   a dollar figure at all, so the 2026 level is not known exactly. It is run
   twice, from two starting points ("anchors") that bracket it, each built
   only from figures the firms published:
   - low:  Microsoft's AI business run-rate + AWS's AI run-rate. Too low,
           since Alphabet, Oracle and Meta give no AI figure;
   - high: the whole cloud business of Microsoft, Amazon, Alphabet and
           Oracle (latest quarter x 4). Too high, since most cloud revenue
           is not AI. For the Nvidia group, Nvidia's Data Center revenue is
           added too.
   The headline is the required AI revenue in 2035, which barely depends on
   the anchor: most of the AI value lies in 2035 and later, so the solver
   lands near the same end level from either start. The growth rate does
   depend on it, so it is reported as a range across the two anchors.

Three choices from the execution plan are swept rather than fixed, because
the answer depends on them: the discount rate (8, 9, 10%) and the AI
free-cash-flow margin (15, 25, 35%), nine combinations in all.

It writes results/q1_required_path.csv: one row per group, anchor, discount
rate and margin, with the required g and the required revenue for each year
2026 to 2035. It holds group totals only. The firms are named in the
paper, but their market values and reported AI revenue are public figures,
which the execution plan allows (Step 28, privacy check).

Licence rule: it prints group totals only, never one firm's WRDS value.
"""

from dataclasses import dataclass
from datetime import date
from itertools import product

import numpy as np
import pandas as pd
from scipy.optimize import brentq

from src.common.config import PROJECT_ROOT, load_config
from src.common.paths import data_path, read_parquet, results_path
from src.ingest.wrds_pull import pull_path

# ------------------------------------------------------------------ the groups
# The five firms spending the most on AI data centres. Nvidia is reported as a
# second group: much of its AI revenue IS the other five's spending, so adding
# it counts some of the same dollars twice.
MAIN_GROUP = ["MSFT", "GOOGL", "AMZN", "META", "ORCL"]
WITH_NVIDIA = [*MAIN_GROUP, "NVDA"]
GROUPS = {"big5": MAIN_GROUP, "big5_plus_nvda": WITH_NVIDIA}

# ------------------------------------------------------------- the model's shape
# The trading day just after ChatGPT's release (30 Nov 2022) that ends the year.
BASE_DATE = date(2022, 12, 30)
# Years of explicit forecast, after which growth settles at TERMINAL_GROWTH for
# ever (roughly long-run nominal GDP growth).
EXPLICIT_YEARS = 10
TERMINAL_GROWTH = 0.03
# The fiscal years averaged for the group's free-cash-flow margin, and the last
# one gives the starting sales. Fiscal 2022 was not yet public on BASE_DATE for
# most of the group (Alphabet, Amazon and Meta reported it in Feb 2023), so the
# 2022 model uses a little hindsight. These years do not depend on BASE_DATE.
MARGIN_YEARS = [2020, 2021, 2022]

# The AI revenue path of part C starts at the anchor in AI_FIRST_YEAR and is
# solved out to AI_LAST_EXPLICIT_YEAR, after which it grows at TERMINAL_GROWTH.
# AI_FIRST_YEAR must be the current year: its revenue is (mostly) earned, and
# the path's future cash flows start the year after.
AI_FIRST_YEAR = 2026
AI_LAST_EXPLICIT_YEAR = 2035
# The years whose required revenue is printed: the headline year and a
# secondary one. 2030 depends more on the anchor than 2035 does.
REPORT_YEARS = [2030, 2035]

# ------------------------------------------------------------------ the anchors
# Each row of ai_revenue_reported.csv says which anchor it belongs to. A group's
# anchor is the sum of the annualised rows in the listed anchor tags.
LOW, HIGH, NVDA_HIGH, NOT_COMPARABLE = "low", "high", "nvda_high", "not_comparable"
GROUP_ANCHORS = {
    "big5": {LOW: [LOW], HIGH: [HIGH]},
    "big5_plus_nvda": {LOW: [LOW], HIGH: [HIGH, NVDA_HIGH]},
}
# How to turn each kind of figure into a yearly amount. A run-rate is already
# one period's revenue scaled to a year; a quarter's revenue is scaled the
# same way here, so every anchor component is on one basis. Both overstate
# calendar-year revenue for a fast-growing business, which the paper says.
ANNUALISE = {"annual_run_rate": 1, "quarter": 4}

# --------------------------------------------------------- the swept assumptions
DISCOUNT_RATES = [0.08, 0.09, 0.10]
AI_MARGINS = [0.15, 0.25, 0.35]

# brentq needs a growth range whose two ends give values on either side of the
# target. -50% to +200% a year comfortably brackets every plausible answer;
# if it does not, brentq raises instead of returning a wrong number.
GROWTH_SEARCH_RANGE = (-0.5, 2.0)

AI_REVENUE_PATH = PROJECT_ROOT / "data_public" / "ai_revenue_reported.csv"


# ============================================================ the pure maths
# Everything below up to "the data" works on plain numbers, so the tests can
# check it without any WRDS file.


def discount_factors(rate: float, years: np.ndarray) -> np.ndarray:
    """1 / (1 + rate)^years: what a dollar `years` from now is worth today."""
    return (1 + rate) ** -years.astype(float)


def terminal_value(last_cash_flow: float, rate: float) -> float:
    """Value, at the last explicit year, of every cash flow after it.

    Cash flows that grow at TERMINAL_GROWTH for ever form a growing
    perpetuity, whose value is next year's cash flow / (rate - growth)
    (the Gordon growth formula). It needs rate > growth to be finite.
    """
    assert rate > TERMINAL_GROWTH, "the discount rate must exceed terminal growth"
    return last_cash_flow * (1 + TERMINAL_GROWTH) / (rate - TERMINAL_GROWTH)


def firm_value(revenue_0: float, growth: float, margin: float, rate: float, years_passed: int = 0) -> float:
    """Value of the revenue path revenue_0 * (1 + growth)^t, t = 1..EXPLICIT_YEARS, then 3%.

    Free cash flow each year is revenue * margin. With years_passed = 0 this is
    the value at the start (part B, step 2). With years_passed = k, the first k
    years are already in the past, so only years k+1 onward count, and each is
    discounted by its distance from year k (part B, step 3).
    """
    years = np.arange(years_passed + 1, EXPLICIT_YEARS + 1)
    cash_flows = revenue_0 * (1 + growth) ** years * margin
    discount = discount_factors(rate, years - years_passed)
    last_cash_flow = revenue_0 * (1 + growth) ** EXPLICIT_YEARS * margin
    tail = terminal_value(last_cash_flow, rate) * discount_factors(rate, np.array([EXPLICIT_YEARS - years_passed]))[0]
    return float(cash_flows @ discount + tail)


def solve_growth(target_value: float, value_at_growth) -> float:
    """Return the growth rate g where value_at_growth(g) equals target_value."""
    return brentq(lambda g: value_at_growth(g) - target_value, *GROWTH_SEARCH_RANGE)


def ai_value(
    ev_base: float,
    ev_today: float,
    revenue_base: float,
    margin: float,
    rate_today: float,
    rate_base: float,
    years_passed: int,
) -> tuple[float, float, float]:
    """Return (g0, baseline value, AI value): part B of the method.

    g0 is the growth the market expected on BASE_DATE. The baseline is that
    same path valued today, at today's discount rate. What today's EV holds
    beyond the baseline is the value of AI.
    """
    g0 = solve_growth(ev_base, lambda g: firm_value(revenue_base, g, margin, rate_base))
    baseline = firm_value(revenue_base, g0, margin, rate_today, years_passed)
    return g0, baseline, ev_today - baseline


def ai_revenue_path(ai_revenue_first: float, growth: float) -> pd.Series:
    """AI revenue for AI_FIRST_YEAR .. AI_LAST_EXPLICIT_YEAR, growing at `growth` from the first year."""
    years = np.arange(AI_FIRST_YEAR, AI_LAST_EXPLICIT_YEAR + 1)
    return pd.Series(ai_revenue_first * (1 + growth) ** (years - AI_FIRST_YEAR), index=years)


def future_ai_value(ai_revenue_first: float, growth: float, ai_margin: float, rate: float, current_year: int) -> float:
    """Value today of the AI cash flows from current_year + 1 onward, terminal value included.

    Only future cash flows are in today's price: the AI revenue of
    current_year and before has already been earned and paid out or banked.
    """
    path = ai_revenue_path(ai_revenue_first, growth)
    future = path[path.index > current_year]
    discount = discount_factors(rate, future.index.to_numpy() - current_year)
    tail = terminal_value(path.iloc[-1] * ai_margin, rate) * discount[-1]
    return float(future.to_numpy() * ai_margin @ discount + tail)


def required_ai_growth(target: float, ai_revenue_first: float, ai_margin: float, rate: float, current_year: int) -> float:
    """Part C: the AI revenue growth whose future cash flows are worth `target`."""
    return solve_growth(target, lambda g: future_ai_value(ai_revenue_first, g, ai_margin, rate, current_year))


def base_discount_rate(rate_today: float, yield_base: float, yield_today: float) -> float:
    """The discount rate on BASE_DATE: today's rate moved by the change in the 10-year yield.

    If Treasury yields fell since 2022, money got cheaper and every firm's
    value rose for that reason alone. Using the 2022 yield level in the 2022
    rate keeps that rise out of the "AI value".
    """
    return rate_today + (yield_base - yield_today)


# ================================================================== the data


@dataclass(frozen=True)
class GroupInputs:
    """Group totals, all in US$ millions except the margin."""

    ev_base: float
    ev_today: float
    revenue_base: float  # fiscal 2022 sales
    fcf_margin: float  # (operating cash flow - capex) / sales over MARGIN_YEARS


# The balance-sheet figures enterprise value needs. cshoq is total shares.
BALANCE_COLUMNS = ["cshoq", "dlttq", "dlcq", "cheq"]


def latest_complete_quarter(fundq: pd.DataFrame, day: date) -> pd.DataFrame:
    """Each firm's latest quarter ending on or before `day` that has every BALANCE_COLUMNS figure.

    Right after an earnings release, Compustat fills a quarter from the press
    release, which can leave out lines such as short-term debt until the
    quarterly report (10-Q) is filed. Treating that gap as zero debt would be
    made-up data, so the quarter before it, which is complete, is used.
    """
    earlier = fundq[pd.to_datetime(fundq["datadate"]) <= pd.Timestamp(day)]
    complete = earlier.dropna(subset=BALANCE_COLUMNS)
    return complete.sort_values("datadate").groupby("gvkey").tail(1).set_index("gvkey")


def firms_with_incomplete_latest_quarter(fundq: pd.DataFrame, gvkeys: list[str], day: date) -> int:
    """How many firms' very latest quarter lacked a figure, so an older one was used."""
    earlier = fundq[fundq["gvkey"].isin(gvkeys) & (pd.to_datetime(fundq["datadate"]) <= pd.Timestamp(day))]
    latest = earlier.sort_values("datadate").groupby("gvkey").tail(1)
    return int(latest[BALANCE_COLUMNS].isna().any(axis="columns").sum())


def enterprise_values(prices: pd.DataFrame, fundq: pd.DataFrame, gvkeys: list[str], day: date) -> float:
    """Group EV on `day` = sum of (market value + debt - cash), in US$ millions.

    Market value = share price x cshoq, the firm's total common shares (in
    millions) from the latest quarter. Not the plan's prccd x cshoc summed
    over listed share classes: comp.secd only has LISTED classes, and
    Alphabet's and Meta's class B shares are not listed, so that sum would
    leave them out. Class B converts one for one into class A, so it is worth
    the class A price. The price is that of the firm's class with the most
    shares on `day`. cshoq is a quarter-end figure, so buybacks since then
    (typically under 1% a quarter) are not reflected.
    """
    day_prices = prices[(pd.to_datetime(prices["datadate"]) == pd.Timestamp(day)) & prices["gvkey"].isin(gvkeys)]
    assert day_prices["gvkey"].nunique() == len(gvkeys), f"not every firm has a price on {day}"
    main_class = day_prices.sort_values("cshoc").groupby("gvkey").tail(1).set_index("gvkey")["prccd"]
    balance = latest_complete_quarter(fundq[fundq["gvkey"].isin(gvkeys)], day)
    assert len(balance) == len(gvkeys), f"not every firm has a complete quarter ending by {day}"
    market_value = main_class * balance["cshoq"]
    return float((market_value + balance["dlttq"] + balance["dlcq"] - balance["cheq"]).sum())


def group_inputs(prices: pd.DataFrame, fundq: pd.DataFrame, funda: pd.DataFrame, gvkeys: list[str], today: date) -> GroupInputs:
    """Add up EVs, fiscal 2022 sales and the free-cash-flow margin across the group."""
    years = funda[funda["gvkey"].isin(gvkeys) & funda["fyear"].isin(MARGIN_YEARS)]
    assert len(years) == len(gvkeys) * len(MARGIN_YEARS), "each firm needs one row per margin year"
    assert years[["sale", "oancf", "capx"]].notna().all().all(), "a margin year lacks sale, oancf or capx"
    # The GROUP's margin: total free cash flow over total sales, so a large firm
    # weighs more than a small one, as it does in the group's value.
    fcf_margin = (years["oancf"] - years["capx"]).sum() / years["sale"].sum()
    revenue_base = years.loc[years["fyear"] == MARGIN_YEARS[-1], "sale"].sum()
    return GroupInputs(
        ev_base=enterprise_values(prices, fundq, gvkeys, BASE_DATE),
        ev_today=enterprise_values(prices, fundq, gvkeys, today),
        revenue_base=float(revenue_base),
        fcf_margin=float(fcf_margin),
    )


def fred_rate_on(series: pd.DataFrame, column: str, day: date) -> tuple[date, float]:
    """The last value of a daily FRED rate published on or before `day`, and its date.

    FRED leaves bond-market holidays empty and publishes each day's value a
    day late, so the latest share price can be newer than the latest rate.
    The rate is returned as a fraction (FRED gives percent).
    """
    known = series.dropna(subset=[column])
    known = known[known["observation_date"] <= pd.Timestamp(day)]
    last = known.loc[known["observation_date"].idxmax()]
    return last["observation_date"].date(), float(last[column]) / 100


def treasury_yield(dgs10: pd.DataFrame, day: date) -> tuple[date, float]:
    """The last 10-year Treasury yield published on or before `day`, and its date."""
    return fred_rate_on(dgs10, "DGS10", day)


def read_ai_revenue() -> pd.DataFrame:
    """Read the hand-built file of published revenue figures; every number needs a quote and a URL."""
    reported = pd.read_csv(AI_REVENUE_PATH, comment="#", parse_dates=["as_of_date"])
    sourced = reported[["amount_musd", "basis", "anchor", "definition", "quote", "url"]].notna().all(axis="columns")
    assert sourced.all(), "every figure needs a basis, an anchor tag, a definition, a quote and a URL"
    assert reported["anchor"].isin([LOW, HIGH, NVDA_HIGH, NOT_COMPARABLE]).all(), "unknown anchor tag"
    return reported


def anchor_amounts(reported: pd.DataFrame, group: str) -> dict[str, float]:
    """Return the group's low and high anchors: annualised US$ millions in AI_FIRST_YEAR."""
    used = reported[reported["anchor"] != NOT_COMPARABLE]
    assert used["basis"].isin(ANNUALISE).all(), f"anchor rows must have a basis in {list(ANNUALISE)}"
    assert (used["as_of_date"].dt.year == AI_FIRST_YEAR).all(), f"anchor figures must date from {AI_FIRST_YEAR}"
    yearly = used["amount_musd"] * used["basis"].map(ANNUALISE)
    return {name: float(yearly[used["anchor"].isin(tags)].sum()) for name, tags in GROUP_ANCHORS[group].items()}


def required_paths(
    name: str, inputs: GroupInputs, anchors: dict[str, float], yields: tuple[float, float], current_year: int
) -> pd.DataFrame:
    """One row per (anchor, discount rate, AI margin): g0, AI value, required g and the revenue path."""
    yield_base, yield_today = yields
    years_passed = current_year - BASE_DATE.year
    rows = []
    for rate in DISCOUNT_RATES:
        rate_base = base_discount_rate(rate, yield_base, yield_today)
        g0, baseline, value_of_ai = ai_value(
            inputs.ev_base, inputs.ev_today, inputs.revenue_base, inputs.fcf_margin, rate, rate_base, years_passed
        )
        for (anchor, ai_first), ai_margin in product(anchors.items(), AI_MARGINS):
            g = required_ai_growth(value_of_ai, ai_first, ai_margin, rate, current_year)
            path = ai_revenue_path(ai_first, g).rename(lambda year: f"required_{year}")
            rows.append(
                {"group": name, "anchor": anchor, "anchor_musd": ai_first, "discount_rate": rate,
                 "ai_margin": ai_margin, "g0": g0, "baseline_value": baseline, "ai_value": value_of_ai,
                 "required_growth": g, **path}
            )
    return pd.DataFrame(rows)


def anchor_spread(table: pd.DataFrame, year: int) -> pd.Series:
    """Per group, the largest gap between the two anchors' required revenue in `year`, as a share of the low one."""
    wide = table.pivot_table(
        index=["group", "discount_rate", "ai_margin"], columns="anchor", values=f"required_{year}"
    )
    return ((wide[HIGH] - wide[LOW]).abs() / wide[LOW]).groupby("group").max()


def main() -> None:
    cfg = load_config()
    prices = read_parquet(pull_path(cfg, "prices_q1"))
    fundq = read_parquet(pull_path(cfg, "fundq_builders"))
    funda = read_parquet(pull_path(cfg, "funda"))
    # builders.parquet holds the ticker of each firm next to its gvkey; all
    # six Q1 firms are builders.
    gvkey_of = read_parquet(pull_path(cfg, "builders")).set_index("ticker")["gvkey"]
    dgs10 = pd.read_csv(data_path(cfg, "raw", "public", "DGS10.csv"), parse_dates=["observation_date"])
    reported = read_ai_revenue()

    today = pd.to_datetime(prices["datadate"]).max().date()
    # The model works in whole years: the current calendar year counts as
    # past, so the first future cash flow is next year's.
    current_year = today.year
    assert current_year == AI_FIRST_YEAR, f"the anchors are {AI_FIRST_YEAR} figures; update them for {current_year}"
    (base_yield_day, yield_base), (today_yield_day, yield_today) = (
        treasury_yield(dgs10, BASE_DATE), treasury_yield(dgs10, today)
    )
    yields = (yield_base, yield_today)

    paths = []
    for name, tickers in GROUPS.items():
        inputs = group_inputs(prices, fundq, funda, list(gvkey_of[tickers]), today)
        anchors = anchor_amounts(reported, name)
        older = firms_with_incomplete_latest_quarter(fundq, list(gvkey_of[tickers]), today)
        print(f"{name}: {older} firm(s) use the quarter before their latest, which lacks a balance-sheet figure")
        paths.append(required_paths(name, inputs, anchors, yields, current_year))
        print(
            f"{name}: EV {inputs.ev_base / 1e6:.2f} -> {inputs.ev_today / 1e6:.2f} trillion US$, "
            f"FCF margin {inputs.fcf_margin:.1%}, {AI_FIRST_YEAR} anchors "
            + ", ".join(f"{anchor} {amount / 1e3:,.0f}bn" for anchor, amount in anchors.items())
        )

    # The results folder comes from the config, so the trial run writes to
    # results/trial/ and can never overwrite the cloud run's results/.
    results = results_path(cfg)
    results.mkdir(parents=True, exist_ok=True)
    # The valuation date travels with the results, so Step 23 can look up
    # expected inflation on the same day.
    table = pd.concat(paths, ignore_index=True).assign(valuation_date=today)
    table.to_csv(results / "q1_required_path.csv", index=False)
    print(f"Share prices on {BASE_DATE} and {today}; 10-year yield {yield_base:.2%} on "
          f"{base_yield_day} and {yield_today:.2%} on {today_yield_day}")
    shown = table.assign(
        ai_value_tn=table["ai_value"] / 1e6,
        **{f"bn_{year}": table[f"required_{year}"] / 1e3 for year in REPORT_YEARS},
    )
    columns = ["group", "anchor", "discount_rate", "ai_margin", "g0", "ai_value_tn", "required_growth",
               *[f"bn_{year}" for year in REPORT_YEARS]]
    print(shown[columns].round(3).to_string(index=False))
    for year in REPORT_YEARS:
        spread = anchor_spread(table, year)
        print(f"Largest gap between the anchors' required {year} revenue: "
              + ", ".join(f"{group} {gap:.1%}" for group, gap in spread.items()))


if __name__ == "__main__":
    main()
