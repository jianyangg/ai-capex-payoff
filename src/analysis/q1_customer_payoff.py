"""Q1 to Q2 bridge: what must the builders' customers earn from AI? (customer payoff step)

Run with:  python -m src.analysis.q1_customer_payoff
(after `python -m src.analysis.q1_reverse_dcf`, `python -m src.analysis.q2_event_study`
and `python -m src.ingest.public_download`, and with
data_public/builders_us_revenue_share.csv filled in by hand)

Step 22 found R, the AI revenue the five builders (Microsoft, Alphabet,
Amazon, Meta, Oracle) must earn in 2035 for today's share prices to make
sense. That revenue is somebody else's cost. This step turns it round and
asks what the paying customers, US businesses, must get back, in the terms
an investor uses for any company: cash flow, profit and margin.

The chain, with the central assumptions as the example:

1. The AI bill. bill = R x u x b is what US businesses pay the five builders
   for AI in 2035.
   - u is the share of the builders' revenue paid by US customers (56%,
     computed from their 10-K filings);
   - b is the share of AI revenue that businesses must earn back with new
     value (75%). The rest is assumed to need no new value: consumer
     subscriptions, and advertising money that only moves from one advert
     seller to another.
2. The per-dollar rule. For each $1 a customer pays for AI it must gain m
   dollars of operating cash flow, counted BEFORE paying the AI bill.
   m = 1 is break-even (the customer gets its dollar back and no more);
   the central case is m = 1.5. Needed gain = bill x m.
3. The headline, the profit lift. Needed gain / US corporate profits
   projected for 2035 says how much higher profits must be in 2035 than
   they would be without AI, before the AI bill is paid. Spread over the 9
   years 2026 to 2035 that is (1 + lift)^(1/9) - 1 of extra profit growth a
   year, on top of the normal rate. After the bill is paid, profits are
   higher by (m - 1) x bill only, which is zero at break-even; that smaller
   figure is saved too.
4. The history check. Has US corporate profit ever grown that fast? Profits
   are put in constant dollars with the consumer price index (CPI), and the
   real growth a year is measured over every 9-year stretch since 1947. The
   needed rate is the normal real rate (1995 to 2025) with the extra growth
   on top. Reported: the best stretch ever and the share of stretches at or
   above the needed rate.
5. The margin view. bill / US business sales projected for 2035, read as
   "of every $100 of sales, $a goes to AI and must bring back $a x m".
6. Productivity, as a supporting figure. Needed gain / GDP in 2035 is the
   extra output per hour the whole economy needs, set against the extra
   growth of the 1995 to 2004 IT boom.
7. Step 24 (Q2) next to it. Q2's operating margin is measured AFTER the AI
   bill, so in Q2's terms the bar is that AI-exposed firms' margins do not
   fall behind other firms' (and rise if m is above 1). Q2's estimates and
   their 90% intervals are copied in beside the needed figures.

What goes in (all public):
- results/q1_required_path.csv, column required_2035 of group big5 (US$
  millions in 2035 dollars), 18 rows: 3 discount rates x 3 AI margins x 2
  starting points. The Nvidia group is left out because it counts some
  dollars twice;
- data_public/builders_us_revenue_share.csv, for u;
- results/q2_main.csv, for Q2's estimates;
- FRED series under <data_root>/raw/public/ (see public_download.py):
  corporate profits, gross output of private industries, GDP, CBO's
  potential GDP, the CPI, and output per hour.

How 2035 is projected (nothing here is a forecast of ours):
- profits: the 2025 figure grown for 10 years at the series' own 1995 to
  2025 yearly growth;
- GDP: CBO's nominal potential GDP for 2035, the average of its four
  quarters. "Potential" is CBO's estimate of output with the economy at
  normal use; CBO's projection of GDP itself is not on FRED, and its own
  site refuses downloads by script. The two differ by about 1% (printed for
  2025 as a check);
- business sales: 2025 sales as a multiple of 2025 GDP, times 2035 GDP.
  The sales series starts in 2005, too short for a 30-year growth rate.

It writes three tables to the run's results folder.

q1_customer_payoff.csv: one row per case. `case` is low, central or high
(every assumption at that level, with the smallest, middle or largest R), or
grid (each of the 18 R rows with each of the 27 u, b, m combinations).
  required_2035_musd            R, US$ millions
  us_share, business_share, value_multiple   u, b and m
  assumption_set                low, central or high when u, b and m are all
                                at that level, otherwise mixed
  ai_bill_musd                  R x u x b
  cash_flow_gain_needed_musd    bill x m
  profits_2035_musd             projected US corporate profits
  profit_lift_before_ai_bill    needed gain / profits (the headline)
  profit_lift_after_ai_bill     (needed gain - bill) / profits
  extra_profit_growth           (1 + headline lift)^(1/9) - 1, a year
  profit_trend_real             normal real profit growth a year, 1995-2025
  needed_real_profit_growth     the normal rate with the extra on top
  share_of_windows_reaching     share of 9-year stretches since 1947 whose
                                real profit growth was at least that
  best_window_real_growth, best_window_start   the best stretch and its
                                first year
  sales_2035_musd, ai_bill_per_100_sales, return_needed_per_100_sales
  margin_rise_after_ai_bill     (m - 1) x bill / sales, as a share of sales
  gdp_2035_musd, productivity_gain_2035, extra_productivity_growth
  it_boom_extra_productivity_growth   1995-2004 growth minus 1973-1995
  productivity_gain_due_by_latest_quarter   the part of the gain due by
                                the latest productivity quarter, compounding
                                from mid-2026
  q2_margin_effect, q2_margin_ci90_low, q2_margin_ci90_high   Step 24's
                                change in operating margin, share of sales
  q2_revenue_per_employee_ci90_low/high, q2_revenue_per_employee_mde
                                Step 24's interval and smallest detectable
                                effect, as proportional changes
q1_profit_growth_history.csv: one row per 9-year stretch (start_year,
  end_year, real_growth).
q1_profit_levels.csv: one row per year (year, profits_busd), nominal US
  corporate profits in US$ billions from the year before the first stretch.
  The pages use it to say whether a fast stretch started from a dip (part of
  its growth is then a rebound) and whether the base year is a record.
q1_profits_and_prices.csv: one row per year from 1947 to 2025 (year,
  real_profits_index, real_stock_price_index), US corporate profits and the
  S&P 500 price after inflation, both 100 in 1947. The explorer draws them
  together to show whether share prices rose in the fast-profit stretches.
q1_productivity_history.csv: one row per period (period, start_quarter,
  end_quarter, years, growth).

Cautions for the paper. u is measured on all revenue, most of it Amazon's
shop; without Amazon the share is 48%, below the low case. Corporate
profits leave out businesses that are not corporations, and include what US
companies earn abroad. The 9-year stretches overlap, so about 70 stretches
hold only about 8 independent ones. Q2 compares AI-exposed firms with
other firms up to today, while the needed figures are for the whole economy
in 2035.

Licence rule: nothing here comes from WRDS. Every input is a public filing,
a public statistic (including Shiller's free stock market file), or a
results table that is already public.
"""

from dataclasses import dataclass
from itertools import product

import numpy as np
import pandas as pd

from src.analysis.q1_reverse_dcf import AI_FIRST_YEAR, AI_LAST_EXPLICIT_YEAR, MAIN_GROUP
from src.common.config import PROJECT_ROOT, load_config
from src.common.paths import data_path, results_path
from src.ingest.public_download import (
    CPI_FILE, GDP_FILE, GDP_SERIES, GROSS_OUTPUT_FILE, GROSS_OUTPUT_SERIES, POTENTIAL_GDP_FILE,
    POTENTIAL_GDP_SERIES, PRODUCTIVITY_FILE, PRODUCTIVITY_SERIES, PROFITS_FILE, PROFITS_SERIES, SHILLER_FILE,
)

# ------------------------------------------------------------------ the inputs
# Step 22's name for the five builders without Nvidia. Nvidia's AI revenue is
# largely the other five's spending, so the group with Nvidia counts some of
# the same dollars twice and must not be used for a customers' bill.
BUILDERS_GROUP = "big5"
REQUIRED_COLUMN = f"required_{AI_LAST_EXPLICIT_YEAR}"
US_REVENUE_PATH = PROJECT_ROOT / "data_public" / "builders_us_revenue_share.csv"
CPI_SERIES = "CPIAUCSL"

# Step 24's two outcomes used here, and its main comparison, as named in q2_main.csv.
# Shiller's stock market file: the sheet, the row that holds the column
# names (counting from 0; the rows above are titles), and the two columns
# used. "Date" is written as year.month, e.g. 1871.01 for January and
# 1871.1 for October, and "P" is the S&P 500 price averaged over that month,
# not adjusted for inflation.
SHILLER_SHEET, SHILLER_HEADER_ROW = "Data", 7
SHILLER_DATE, SHILLER_PRICE = "Date", "P"
MONTHS_PER_YEAR = 12
# Both lines in the explorer's profits-and-prices chart start at this value
# in HISTORY_FIRST_YEAR, so they show growth since then on one scale.
INDEX_START = 100

Q2_MARGIN, Q2_REVENUE_PER_EMPLOYEE, Q2_MAIN_VARIANT = "operating_margin_bounded", "log_revenue_per_employee", "main"

# ------------------------------------------------------------------ the time spans
# The required path runs from 2026 to 2035, which is 9 years of growth.
WINDOW_YEARS = AI_LAST_EXPLICIT_YEAR - AI_FIRST_YEAR
# The last complete year of data, from which 2035 is projected.
BASE_YEAR = AI_FIRST_YEAR - 1
# "Normal" profit growth is measured over the 30 years before, 1995 to 2025.
# That span holds three recessions and three expansions, so one boom or one
# slump does not set the rate.
TREND_YEARS = 30
# The history check starts in 1947, the first year of the CPI and the start
# of the post-war economy. The 1930s are left out on purpose: profits fell
# below zero in 1932, and growth from a negative number has no meaning.
HISTORY_FIRST_YEAR = 1947
QUARTERS_PER_YEAR = 4
MILLIONS_PER_BILLION = 1_000  # FRED's dollar series are in billions, Step 22's in millions
# Potential GDP and actual GDP must agree this closely in BASE_YEAR, or the
# potential series is not a fair stand-in for the size of the economy.
MAX_GDP_GAP = 0.05

# Productivity periods, each from one quarter's level to another's. The ends
# are business-cycle peaks, the usual choice, so no period starts in a slump
# and ends in a boom. The last one runs from ChatGPT's release to the latest
# quarter (None).
PRE_BOOM, IT_BOOM, SINCE_CHATGPT = "1973-1995 slowdown", "1995-2004 IT boom", "since ChatGPT"
PRODUCTIVITY_PERIODS = {
    PRE_BOOM: ("1973Q4", "1995Q4"),
    IT_BOOM: ("1995Q4", "2004Q4"),
    "2007-2019": ("2007Q4", "2019Q4"),
    SINCE_CHATGPT: ("2022Q4", None),
}


# --------------------------------------------------------------- the assumptions
@dataclass(frozen=True)
class Range:
    """One assumption as a low, a central and a high value."""

    low: float
    central: float
    high: float

    def levels(self) -> dict[str, float]:
        return {LOW: self.low, CENTRAL: self.central, HIGH: self.high}


LOW, CENTRAL, HIGH, GRID, MIXED = "low", "central", "high", "grid", "mixed"

# u, the US share of the builders' revenue, is computed from their filings
# (weighted_us_share) and run 5 points either side. The firms range from 37%
# (Meta) to 68% (Amazon), and nobody publishes the US share of AI revenue
# alone, so the range allows the AI mix to differ from the overall mix.
US_SHARE_HALF_WIDTH = 0.05

# b, the share of the builders' AI revenue that businesses must earn back
# with new value. An assumption, not a measurement: no firm splits its AI
# revenue this way. The reasoning is that a person's own chatbot subscription
# needs no business case, and an advertiser who moves a budget to an AI advert
# tool spends the same money as before. Cloud and software sold to companies,
# the larger part, does need a return. Hence most but not all: 60, 75, 90%.
BUSINESS_SHARE = Range(low=0.60, central=0.75, high=0.90)

# m, the operating cash flow a customer must gain per $1 it pays for AI.
# 1.0 is break-even. A company does not buy something only to break even: it
# also has to cover its own cost of putting AI to work (staff time, changed
# processes) and earn a return, so the central case is 1.5 and the high 2.0.
# Also an assumption; the three values show how much the answer leans on it.
VALUE_MULTIPLE = Range(low=1.0, central=1.5, high=2.0)


# ============================================================ the pure maths
# Everything below up to "the data" works on plain numbers and small tables,
# so the tests can check it on made-up inputs.


def compound_growth(start: float, end: float, years: float) -> float:
    """The steady yearly growth that turns `start` into `end` in `years` years.

    From 100 to 121 in 2 years is 10% a year, since 100 x 1.1 x 1.1 = 121.
    """
    assert start > 0 and end > 0 and years > 0, "growth needs positive levels and a positive span"
    return (end / start) ** (1 / years) - 1


def extra_growth_per_year(lift: float, years: int = WINDOW_YEARS) -> float:
    """The extra yearly growth that adds up to a `lift` in the level after `years` years.

    A level that must end 10% higher after 9 years needs 1.1^(1/9) - 1 = 1.06%
    more growth each year. Dividing 10% by 9 would overstate it a little,
    because each year's extra growth builds on the last.
    """
    return (1 + lift) ** (1 / years) - 1


def on_top_of(base_growth: float, extra: float) -> float:
    """Yearly growth of `base_growth` with `extra` on top: the two multiply, they do not add."""
    return (1 + base_growth) * (1 + extra) - 1


def weighted_us_share(reported: pd.DataFrame) -> float:
    """The US share of the builders' combined revenue: all US revenue / all revenue.

    Adding the dollars first weights each firm by its size. A plain average
    of the five shares would let Oracle (US$67bn of revenue) count as much as
    Amazon (US$717bn).
    """
    return float(reported["us_revenue_musd"].sum() / reported["total_revenue_musd"].sum())


def us_share_range(reported: pd.DataFrame) -> Range:
    central = weighted_us_share(reported)
    return Range(low=central - US_SHARE_HALF_WIDTH, central=central, high=central + US_SHARE_HALF_WIDTH)


def builders_required(required_path: pd.DataFrame) -> pd.DataFrame:
    """Step 22's rows for the five builders only, with R renamed to required_2035_musd."""
    rows = required_path[required_path["group"] == BUILDERS_GROUP]
    assert not rows.empty, f"q1_required_path.csv has no rows for group {BUILDERS_GROUP}"
    columns = ["anchor", "discount_rate", "ai_margin", REQUIRED_COLUMN]
    return rows[columns].rename(columns={REQUIRED_COLUMN: "required_2035_musd"}).reset_index(drop=True)


def yearly_level(series: pd.DataFrame, column: str, year: int, periods_per_year: int = 1) -> float:
    """The series' value for `year`: the year's one value, or the average of its quarters.

    Stops if the year is incomplete (say three of four quarters), since an
    average of fewer periods would not be the year's level.
    """
    values = series.loc[series["observation_date"].dt.year == year, column].dropna()
    assert len(values) == periods_per_year, f"{column} has {len(values)} value(s) for {year}, not {periods_per_year}"
    return float(values.mean())


def yearly_values(series: pd.DataFrame, column: str) -> pd.Series:
    """A yearly series as values indexed by calendar year."""
    known = series.dropna(subset=[column])
    return known.set_index(known["observation_date"].dt.year)[column]


def real_values(nominal: pd.Series, cpi: pd.DataFrame) -> pd.Series:
    """Yearly dollar amounts in constant dollars: each year's amount / that year's average CPI.

    Only growth rates are taken from the result, so the price year does not
    matter and none is chosen.
    """
    yearly_cpi = cpi.groupby(cpi["observation_date"].dt.year)[CPI_SERIES].mean()
    missing = set(nominal.index) - set(yearly_cpi.dropna().index)
    assert not missing, f"the CPI has no value for {sorted(missing)}"
    return nominal / yearly_cpi[nominal.index]


def rolling_growth(levels: pd.Series, window: int = WINDOW_YEARS) -> pd.DataFrame:
    """Yearly growth over every `window`-year stretch of a yearly series.

    One row per start year that has a value `window` years later, e.g. 1947
    to 1956, 1948 to 1957 and so on. Neighbouring stretches share 8 of their
    9 years, so they are not independent observations.
    """
    rows = [
        {"start_year": year, "end_year": year + window,
         "real_growth": compound_growth(levels[year], levels[year + window], window)}
        for year in levels.index if year + window in levels.index
    ]
    return pd.DataFrame(rows)


def profit_levels(profits: pd.DataFrame) -> pd.DataFrame:
    """Nominal US corporate profits each year, in US$ billions, as a small public table.

    It starts one year before HISTORY_FIRST_YEAR, so even the first stretch
    has the year before its start: a stretch that starts right after profits
    fell partly measures a rebound, which the growth rate alone hides.
    """
    nominal = yearly_values(profits, PROFITS_SERIES)
    nominal = nominal[nominal.index >= HISTORY_FIRST_YEAR - 1]
    return pd.DataFrame({"year": nominal.index, "profits_busd": nominal.to_numpy()})


def yearly_stock_prices(monthly: pd.DataFrame) -> pd.Series:
    """The S&P 500's average price in each calendar year that has all 12 months.

    The current year is dropped until December is in, since an average of
    January to November is not comparable with a full year's average.
    """
    dates = monthly.dropna(subset=[SHILLER_DATE, SHILLER_PRICE])
    year = np.floor(dates[SHILLER_DATE]).astype(int)
    # 1871.1 is October: the two digits after the point are the month.
    month = ((dates[SHILLER_DATE] - year) * 100).round().astype(int)
    assert month.between(1, MONTHS_PER_YEAR).all(), "Shiller's Date column must be written as year.month"
    by_year = dates.groupby(year)
    complete = by_year[SHILLER_PRICE].count() == MONTHS_PER_YEAR
    return by_year[SHILLER_PRICE].mean()[complete]


def profits_and_prices(profits: pd.DataFrame, cpi: pd.DataFrame, monthly_stock: pd.DataFrame) -> pd.DataFrame:
    """Real US corporate profits and real S&P 500 prices each year, both set to 100 in HISTORY_FIRST_YEAR.

    Both are divided by the same yearly CPI, so the two lines differ only
    in what happened to profits and to prices, not in how inflation was
    taken out. Setting both to 100 in the first year puts growth since then
    on one scale, since profits are in billions and the index in points.
    """
    years = range(HISTORY_FIRST_YEAR, BASE_YEAR + 1)
    stock = yearly_stock_prices(monthly_stock)
    missing = sorted(set(years) - set(stock.index))
    assert not missing, f"Shiller's file has no complete year for {missing}"
    real_profits = real_values(yearly_values(profits, PROFITS_SERIES)[list(years)], cpi)
    real_stock = real_values(stock[list(years)], cpi)
    return pd.DataFrame({
        "year": list(years),
        "real_profits_index": (INDEX_START * real_profits / real_profits[HISTORY_FIRST_YEAR]).to_numpy(),
        "real_stock_price_index": (INDEX_START * real_stock / real_stock[HISTORY_FIRST_YEAR]).to_numpy(),
    })


def share_reaching(windows: pd.DataFrame, needed: float) -> float:
    """The share of stretches whose growth was at least `needed`."""
    return float((windows["real_growth"] >= needed).mean())


def quarter_level(index: pd.Series, quarter: str) -> float:
    assert quarter in index.index, f"the productivity series has no value for {quarter}"
    return float(index[quarter])


def productivity_history(productivity: pd.DataFrame) -> pd.DataFrame:
    """Yearly growth of output per hour over each period in PRODUCTIVITY_PERIODS.

    Growth is taken from the first quarter's level to the last quarter's, so
    1995 Q4 to 2004 Q4 is exactly 9 years. A period ending in None runs to
    the latest quarter published.
    """
    known = productivity.dropna(subset=[PRODUCTIVITY_SERIES])
    index = known.set_index(known["observation_date"].dt.to_period("Q").astype(str))[PRODUCTIVITY_SERIES]
    rows = []
    for period, (start, end) in PRODUCTIVITY_PERIODS.items():
        end = end or index.index[-1]
        years = (pd.Period(end) - pd.Period(start)).n / QUARTERS_PER_YEAR
        growth = compound_growth(quarter_level(index, start), quarter_level(index, end), years)
        rows.append({"period": period, "start_quarter": start, "end_quarter": end, "years": years, "growth": growth})
    return pd.DataFrame(rows)


def it_boom_extra(history: pd.DataFrame) -> float:
    """How much faster productivity grew in the IT boom than in the 22 years before it."""
    growth = history.set_index("period")["growth"]
    return float(growth[IT_BOOM] - growth[PRE_BOOM])


def years_since_path_start(quarter: str) -> float:
    """Years from the start of the required path to the middle of `quarter`, never below zero.

    Step 22's 2026 figure is a whole year's revenue, so it stands for the
    middle of 2026, and the path's growth is counted from there. The middle
    of 2026 Q3 is half a quarter later, 0.125 years. A quarter before
    mid-2026 gives 0: none of the growth is due yet.
    """
    period = pd.Period(quarter)
    middle_of_quarter = period.year + (period.quarter - 0.5) / QUARTERS_PER_YEAR
    return max(0.0, middle_of_quarter - (AI_FIRST_YEAR + 0.5))


@dataclass(frozen=True)
class Economy:
    """The economy-wide figures every case is measured against. Dollar amounts are US$ millions."""

    profits_2035: float
    profit_trend_real: float  # normal real profit growth a year
    profit_windows: pd.DataFrame  # rolling_growth of real profits
    sales_2035: float
    gdp_2035: float
    it_boom_extra: float
    latest_productivity_quarter: str


def payoff(required: float, us_share: float, business_share: float, value_multiple: float, economy: Economy) -> dict:
    """Every needed figure for one R and one set of u, b and m."""
    bill = required * us_share * business_share
    gain = bill * value_multiple
    lift = gain / economy.profits_2035
    extra_profit = extra_growth_per_year(lift)
    needed_real = on_top_of(economy.profit_trend_real, extra_profit)
    best = economy.profit_windows.loc[economy.profit_windows["real_growth"].idxmax()]
    bill_share_of_sales = bill / economy.sales_2035
    productivity_gain = gain / economy.gdp_2035
    extra_productivity = extra_growth_per_year(productivity_gain)
    elapsed = years_since_path_start(economy.latest_productivity_quarter)
    return {
        "required_2035_musd": required, "us_share": us_share, "business_share": business_share,
        "value_multiple": value_multiple, "ai_bill_musd": bill, "cash_flow_gain_needed_musd": gain,
        "profits_2035_musd": economy.profits_2035, "profit_lift_before_ai_bill": lift,
        "profit_lift_after_ai_bill": (gain - bill) / economy.profits_2035,
        "extra_profit_growth": extra_profit, "profit_trend_real": economy.profit_trend_real,
        "needed_real_profit_growth": needed_real,
        "share_of_windows_reaching": share_reaching(economy.profit_windows, needed_real),
        "best_window_real_growth": float(best["real_growth"]), "best_window_start": int(best["start_year"]),
        "sales_2035_musd": economy.sales_2035, "ai_bill_per_100_sales": 100 * bill_share_of_sales,
        "return_needed_per_100_sales": 100 * bill_share_of_sales * value_multiple,
        "margin_rise_after_ai_bill": bill_share_of_sales * (value_multiple - 1),
        "gdp_2035_musd": economy.gdp_2035, "productivity_gain_2035": productivity_gain,
        "extra_productivity_growth": extra_productivity,
        "it_boom_extra_productivity_growth": economy.it_boom_extra,
        "productivity_gain_due_by_latest_quarter": (1 + extra_productivity) ** elapsed - 1,
    }


def assumption_set(levels: tuple[str, str, str]) -> str:
    """low, central or high when u, b and m are all at that level, otherwise mixed."""
    return levels[0] if len(set(levels)) == 1 else MIXED


def payoff_cases(required: pd.DataFrame, us_share: Range, economy: Economy) -> pd.DataFrame:
    """The low, central and high cases, then the grid of every R row with every u, b, m combination."""
    assumptions = [us_share.levels(), BUSINESS_SHARE.levels(), VALUE_MULTIPLE.levels()]
    amounts = required["required_2035_musd"]
    rows = []
    # The three named cases push everything the same way, so low and high
    # are the ends of the whole spread. Their R is the smallest, the middle
    # (median) and the largest of Step 22's rows, so it belongs to no single
    # discount rate or margin and those columns stay empty.
    for case, amount in {LOW: amounts.min(), CENTRAL: amounts.median(), HIGH: amounts.max()}.items():
        u, b, m = (levels[case] for levels in assumptions)
        rows.append({"case": case, "assumption_set": case, **payoff(amount, u, b, m, economy)})
    for (_, row), levels in product(required.iterrows(), product([LOW, CENTRAL, HIGH], repeat=3)):
        u, b, m = (by_level[level] for by_level, level in zip(assumptions, levels))
        rows.append({
            "case": GRID, "assumption_set": assumption_set(levels), "anchor": row["anchor"],
            "discount_rate": row["discount_rate"], "ai_margin": row["ai_margin"],
            **payoff(row["required_2035_musd"], u, b, m, economy),
        })
    first = ["case", "assumption_set", "anchor", "discount_rate", "ai_margin"]
    table = pd.DataFrame(rows)
    return table[first + [column for column in table.columns if column not in first]]


def q2_estimates(q2_main: pd.DataFrame) -> dict[str, float]:
    """Step 24's main estimates that sit next to the needed figures.

    The margin is a share of sales, so its numbers are used as they are.
    Revenue per employee is estimated in logs, and exp(x) - 1 turns a log
    difference into a proportional change (0.02 becomes 2.02%).
    """
    main = q2_main[q2_main["variant"] == Q2_MAIN_VARIANT].set_index("outcome")
    missing = {Q2_MARGIN, Q2_REVENUE_PER_EMPLOYEE} - set(main.index)
    assert not missing, f"q2_main.csv has no main row for {sorted(missing)}"
    margin, per_employee = main.loc[Q2_MARGIN], main.loc[Q2_REVENUE_PER_EMPLOYEE]
    estimates = {
        "q2_margin_effect": margin["effect"], "q2_margin_ci90_low": margin["ci90_low"],
        "q2_margin_ci90_high": margin["ci90_high"],
        "q2_revenue_per_employee_ci90_low": np.expm1(per_employee["ci90_low"]),
        "q2_revenue_per_employee_ci90_high": np.expm1(per_employee["ci90_high"]),
        "q2_revenue_per_employee_mde": np.expm1(per_employee["mde"]),
    }
    assert not pd.isna(list(estimates.values())).any(), "q2_main.csv lacks an estimate the comparison needs"
    return {name: float(value) for name, value in estimates.items()}


def economy_from(profits: pd.DataFrame, cpi: pd.DataFrame, gross_output: pd.DataFrame, gdp: pd.DataFrame,
                 potential_gdp: pd.DataFrame, productivity: pd.DataFrame) -> tuple[Economy, pd.DataFrame, dict]:
    """Build the 2035 figures and the histories from the FRED series.

    Returns the Economy, the productivity history table, and a few figures
    that main() prints so the reader can check each projection.
    """
    # Profits: the base year's level grown at the series' own 30-year rate.
    nominal = yearly_values(profits, PROFITS_SERIES)
    nominal = nominal[nominal.index >= HISTORY_FIRST_YEAR]
    assert BASE_YEAR in nominal.index, f"corporate profits have no {BASE_YEAR} value yet"
    trend_start = BASE_YEAR - TREND_YEARS
    trend_nominal = compound_growth(nominal[trend_start], nominal[BASE_YEAR], TREND_YEARS)
    profits_2035 = nominal[BASE_YEAR] * (1 + trend_nominal) ** (AI_LAST_EXPLICIT_YEAR - BASE_YEAR)
    real = real_values(nominal, cpi)
    trend_real = compound_growth(real[trend_start], real[BASE_YEAR], TREND_YEARS)

    # GDP: CBO's potential GDP for 2035. It is checked against actual GDP in
    # the base year, the one year both series have.
    gdp_base = yearly_level(gdp, GDP_SERIES, BASE_YEAR)
    potential_base = yearly_level(potential_gdp, POTENTIAL_GDP_SERIES, BASE_YEAR, QUARTERS_PER_YEAR)
    gap = potential_base / gdp_base - 1
    assert abs(gap) < MAX_GDP_GAP, f"potential GDP is {gap:+.1%} from actual GDP in {BASE_YEAR}; not a fair stand-in"
    gdp_2035 = yearly_level(potential_gdp, POTENTIAL_GDP_SERIES, AI_LAST_EXPLICIT_YEAR, QUARTERS_PER_YEAR)

    # Sales: assumed to stay the same multiple of GDP as in the base year.
    sales_per_gdp = yearly_level(gross_output, GROSS_OUTPUT_SERIES, BASE_YEAR, QUARTERS_PER_YEAR) / gdp_base

    history = productivity_history(productivity)
    economy = Economy(
        profits_2035=float(profits_2035) * MILLIONS_PER_BILLION, profit_trend_real=trend_real,
        profit_windows=rolling_growth(real), sales_2035=sales_per_gdp * gdp_2035 * MILLIONS_PER_BILLION,
        gdp_2035=gdp_2035 * MILLIONS_PER_BILLION, it_boom_extra=it_boom_extra(history),
        latest_productivity_quarter=history.set_index("period").loc[SINCE_CHATGPT, "end_quarter"],
    )
    checks = {"profits_base": float(nominal[BASE_YEAR]), "trend_nominal": trend_nominal, "gdp_gap": gap,
              "gdp_growth": compound_growth(gdp_base, gdp_2035, AI_LAST_EXPLICIT_YEAR - BASE_YEAR),
              "sales_per_gdp": sales_per_gdp}
    return economy, history, checks


# ============================================================ the data


def read_us_revenue() -> pd.DataFrame:
    """Read the hand-built file of US revenue; it must cover exactly the five builders, each with a quote and a URL."""
    reported = pd.read_csv(US_REVENUE_PATH, comment="#", parse_dates=["fiscal_year_end"])
    assert sorted(reported["ticker"]) == sorted(MAIN_GROUP), f"the file must hold one row for each of {MAIN_GROUP}"
    assert reported.notna().all(axis=None), "every row needs both revenue figures, a definition, a quote and a URL"
    assert (reported["us_revenue_musd"] < reported["total_revenue_musd"]).all(), "US revenue must be below total revenue"
    return reported


def read_fred(cfg, file_name: str) -> pd.DataFrame:
    """Read one FRED file saved by public_download.py; this script downloads nothing itself."""
    return pd.read_csv(data_path(cfg, "raw", "public", file_name), parse_dates=["observation_date"])


def read_shiller(cfg) -> pd.DataFrame:
    """Read the date and price columns of Shiller's file, saved by public_download.py."""
    return pd.read_excel(data_path(cfg, "raw", "public", SHILLER_FILE), sheet_name=SHILLER_SHEET,
                         header=SHILLER_HEADER_ROW, usecols=[SHILLER_DATE, SHILLER_PRICE])


def main() -> None:
    cfg = load_config()
    results = results_path(cfg)
    required = builders_required(pd.read_csv(results / "q1_required_path.csv"))
    q2 = q2_estimates(pd.read_csv(results / "q2_main.csv"))
    reported = read_us_revenue()
    profits = read_fred(cfg, PROFITS_FILE)
    economy, productivity, checks = economy_from(
        profits, read_fred(cfg, CPI_FILE), read_fred(cfg, GROSS_OUTPUT_FILE),
        read_fred(cfg, GDP_FILE), read_fred(cfg, POTENTIAL_GDP_FILE), read_fred(cfg, PRODUCTIVITY_FILE),
    )
    us_share = us_share_range(reported)
    # Q2's estimates are the same on every row; they are repeated so each
    # row can be read on its own in the results explorer.
    table = payoff_cases(required, us_share, economy).assign(**q2)

    table.to_csv(results / "q1_customer_payoff.csv", index=False)
    economy.profit_windows.to_csv(results / "q1_profit_growth_history.csv", index=False)
    profit_levels(profits).to_csv(results / "q1_profit_levels.csv", index=False)
    profits_and_prices(profits, read_fred(cfg, CPI_FILE), read_shiller(cfg)).to_csv(
        results / "q1_profits_and_prices.csv", index=False)
    productivity.to_csv(results / "q1_productivity_history.csv", index=False)

    shares = (reported.set_index("ticker")["us_revenue_musd"] / reported.set_index("ticker")["total_revenue_musd"])
    print("US share of revenue: " + ", ".join(f"{ticker} {share:.1%}" for ticker, share in shares.items())
          + f"; weighted by revenue {us_share.central:.1%} (run from {us_share.low:.1%} to {us_share.high:.1%})")
    print(f"US corporate profits: US${checks['profits_base']:,.0f}bn in {BASE_YEAR}, grown at their own "
          f"{BASE_YEAR - TREND_YEARS}-{BASE_YEAR} rate of {checks['trend_nominal']:.2%} a year to "
          f"US${economy.profits_2035 / 1e6:.2f}tn in {AI_LAST_EXPLICIT_YEAR}. After inflation the normal rate is "
          f"{economy.profit_trend_real:.2%} a year.")
    print(f"GDP in {AI_LAST_EXPLICIT_YEAR}: US${economy.gdp_2035 / 1e6:.2f}tn. This is CBO's nominal POTENTIAL GDP "
          f"from FRED, not CBO's projection of GDP itself; in {BASE_YEAR} potential was {checks['gdp_gap']:+.1%} "
          f"from actual GDP. It implies {checks['gdp_growth']:.2%} growth a year from {BASE_YEAR}.")
    print(f"US business sales in {AI_LAST_EXPLICIT_YEAR}: US${economy.sales_2035 / 1e6:.1f}tn, from gross output of "
          f"private industries at {checks['sales_per_gdp']:.2f} times GDP as in {BASE_YEAR}.")
    print(f"Real profit growth over {len(economy.profit_windows)} overlapping {WINDOW_YEARS}-year stretches since "
          f"{HISTORY_FIRST_YEAR}: median {economy.profit_windows['real_growth'].median():.1%} a year.")
    print("Output per hour, growth a year:")
    print(productivity.round(4).to_string(index=False))

    shown = table[table["case"] != GRID].assign(
        required_tn=lambda t: t["required_2035_musd"] / 1e6, ai_bill_tn=lambda t: t["ai_bill_musd"] / 1e6,
        gain_needed_tn=lambda t: t["cash_flow_gain_needed_musd"] / 1e6,
    )
    columns = ["case", "required_tn", "us_share", "business_share", "value_multiple", "ai_bill_tn", "gain_needed_tn",
               "profit_lift_before_ai_bill", "profit_lift_after_ai_bill", "extra_profit_growth",
               "needed_real_profit_growth", "share_of_windows_reaching", "best_window_real_growth",
               "ai_bill_per_100_sales", "return_needed_per_100_sales", "margin_rise_after_ai_bill",
               "productivity_gain_2035", "extra_productivity_growth", "it_boom_extra_productivity_growth",
               "productivity_gain_due_by_latest_quarter"]
    # Turned on its side: three cases as columns read more easily than twenty figures in a row.
    print(shown[columns].set_index("case").T.round(4).to_string())
    print(f"Step 24 for comparison. Operating margin of AI-exposed firms against the rest, after the AI bill: "
          f"{q2['q2_margin_effect']:+.2%} of sales (90% interval {q2['q2_margin_ci90_low']:+.2%} to "
          f"{q2['q2_margin_ci90_high']:+.2%}). Revenue per employee: 90% interval "
          f"{q2['q2_revenue_per_employee_ci90_low']:+.1%} to {q2['q2_revenue_per_employee_ci90_high']:+.1%}, "
          f"smallest detectable effect {q2['q2_revenue_per_employee_mde']:.1%}; the productivity gain due by "
          f"{economy.latest_productivity_quarter} is in the table above.")


if __name__ == "__main__":
    main()
