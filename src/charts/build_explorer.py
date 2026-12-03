"""Bundle the public result tables into one data file for the interactive explorer (Step 29).

Run with:  CAPEX_CONFIG=config/cloud.yaml python -m src.charts.build_explorer
(after the analysis steps, so the 17 result tables and the accuracy file below exist)

The explorer is the web page docs/explorer/index.html, 10 sections shown live
in the class demo, and to be hosted on GitHub Pages once the code is public. It must open by double-clicking
the file, with no web server and no internet. A page opened that way (its
address starts with file://) is not allowed by the browser to download a CSV
with fetch(), but it may load a script file that sits next to it. So this
script copies the numbers the page needs into docs/explorer/data.js, a
script that only sets one variable, window.EXPLORER_DATA, and the page reads
that variable.

What goes in: result files of the full (cloud) run, all public.
- q1_required_path.csv: the AI revenue the five builders must earn each
  year, 2026 to 2035, for their share prices to make sense (Step 22).
- q1_customer_payoff.csv and q1_profit_growth_history.csv: the profit growth
  US companies would need to pay for that revenue, and how fast profits grew
  in every nine-year stretch since 1947 (the customer payoff step).
- stage_by_industry_quarter.csv: per sector and quarter, the share of firms
  at each AI stage (Step 20).
- q2_adoption.csv: the same shares for firms in the industries most and
  least exposed to AI (Step 25).
- q1_base_rate.csv, q1_base_rate_exceedance.csv and q1_base_rate_level.csv:
  how many companies of comparable size ever kept up a given sales growth
  for nine years (Step 23).
- q1_productivity_history.csv: how fast US output per hour grew in four
  periods (the customer payoff step).
- q2_hype_gap.csv: per sector and quarter, the share of firms that at least
  talk about AI and the share that use it (Step 25).
- q2_event_coefficients.csv, q2_main.csv and q2_robustness.csv: the gap
  between firms in the most and the least AI-exposed industries, period by
  period and on average after ChatGPT (Step 24).
- q2_usage_association.csv: firms that use AI against firms that do not
  (Step 25).
- q3_reactions.csv: how share prices, bonds and CDS spreads move when a
  builder spends more than analysts expected (Step 26).
- spark_scaling.csv, llm_runs.csv and llm_accuracy.json: the run time and
  cost of the Spark job on four cluster sizes, and the speed, cost and
  accuracy of the labelling setups.

What comes out: docs/explorer/data.js. Numbers are copied as they are, with
no rounding, so the page can never disagree with the result tables. The page
only looks rows up and formats them. Six figures are worked out here, because
the result tables hold their parts and not the figure itself. The first four
are worked out the same way the paper's own charts work them out
(src/charts/make_charts.py), and the last two with the analysis step's own
functions and numbers:
- the share of firms reaching a growth rate (firms reaching it / all firms);
- the 95% interval of a Q2 effect (effect plus or minus t x standard error);
- the average of the two Spark runs of each cluster size, and the ideal
  speed-up (CPUs running tasks / CPUs of the first cluster);
- how many Q3 estimates have a p-value under 0.05;
- the paper's central case, which the page opens on (see middle_case): what
  customers must earn when the 2035 revenue is the middle of the 18 required
  paths, for each choice of US share, new-value share and cash back;
- per starting point, the slowest and the fastest growth its required paths
  need (see growth_ranges).

Licence rule: the tables with firm counts come from WRDS data, so every row
must cover at least MIN_FIRMS_PER_PUBLIC_CELL firms. The analysis scripts already
drop smaller rows; check_group_sizes checks again here and stops the build
if one slipped through, because this file is published on the open web.
Only the full run's results are published: the script stops if CAPEX_CONFIG
names the trial config.
"""

import json
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from src.analysis.q1_base_rate import SIZE_SHARE_OF_ANCHOR, WINDOW_YEARS
from src.analysis.q1_customer_payoff import SINCE_CHATGPT, Economy
from src.analysis.q1_customer_payoff import payoff as customer_payoff
from src.analysis.q2_event_study import (
    EVENT_FISCAL_YEAR, EVENT_QUARTER, FIRM_COUNT_COLUMNS, LAST_QUARTER, OUTCOMES,
)
from src.charts.make_charts import (
    ADOPTION_LABELS, CONFIDENCE, MAIN_ADOPTION_LABEL, MAIN_VARIANT, TERM_LABELS, VARIANT_LABELS,
)
from src.common.config import CLOUD_CONFIG_PATH, CONFIG_ENV_VAR, PROJECT_ROOT, Config, load_config
from src.common.paths import results_path
from src.ingest.wrds_pull import SALES_HISTORY_FIRST_YEAR
from src.llm.build_stage_table import MIN_FIRMS_PER_PUBLIC_CELL

OUTPUT_PATH = PROJECT_ROOT / "docs" / "explorer" / "data.js"
# The name of the variable the page reads. index.html uses the same name.
JS_VARIABLE = "window.EXPLORER_DATA"

# ------------------------------------------------------------ the result files
REQUIRED_PATH_FILE = "q1_required_path.csv"
PAYOFF_FILE = "q1_customer_payoff.csv"
PROFIT_HISTORY_FILE = "q1_profit_growth_history.csv"
SECTOR_STAGES_FILE = "stage_by_industry_quarter.csv"
ADOPTION_FILE = "q2_adoption.csv"

# The column that says how many firms a row's shares rest on.
FIRM_COUNT_COLUMN = "n_firms"
# The four AI stages, lowest first. Each has a column share_<stage>.
STAGES = ["none", "talks", "testing", "using"]
SHARE_COLUMNS = [f"share_{stage}" for stage in STAGES]
STAGE_COLUMNS = ["quarter", *SHARE_COLUMNS, FIRM_COUNT_COLUMN]

# ---- Q1, the required revenue
# The five builders without Nvidia. Nvidia's AI revenue is largely the other
# five's spending, so the group with Nvidia counts some dollars twice.
MAIN_GROUP = "big5"
PATH_YEARS = list(range(2026, 2036))
# What picks one required path: the starting point ("anchor": low = reported
# AI revenue, high = all cloud revenue), the discount rate and the AI margin.
REVENUE_CASE_COLUMNS = ["anchor", "discount_rate", "ai_margin"]
REQUIRED_PATH_COLUMNS = [
    "group", *REVENUE_CASE_COLUMNS, "required_growth", "valuation_date",
    *[f"required_{year}" for year in PATH_YEARS],
]

# ---- the customer payoff
# `case` is grid for the rows the page's controls pick from, and low, central
# or high for the three headline cases quoted in the README.
GRID_CASE = "grid"
HEADLINE_CASES = ["low", "central", "high"]
# u, b and m of the customer payoff step: the US share of the builders'
# revenue, the share that must be earned back with new value, and the cash
# flow gained per $1 paid.
PAYOFF_CHOICE_COLUMNS = ["us_share", "business_share", "value_multiple"]
PAYOFF_RESULT_COLUMNS = [
    "required_2035_musd", "ai_bill_musd", "cash_flow_gain_needed_musd", "ai_bill_per_100_sales",
    "profit_lift_before_ai_bill", "profit_trend_real", "needed_real_profit_growth", "share_of_windows_reaching",
    # How much faster US output per hour must grow a year, and how much faster
    # it grew in the 1995 to 2004 computer and internet boom than before it.
    "extra_productivity_growth", "it_boom_extra_productivity_growth",
]
# The three economy-wide 2035 projections every payoff row is measured
# against (US corporate profits, US business sales and GDP, US$ millions).
# They are the same in every row. middle_case needs them to work out its
# rows, and they are not written to the page.
PAYOFF_ECONOMY_COLUMNS = ["profits_2035_musd", "sales_2035_musd", "gdp_2035_musd"]
# What the page gets of a payoff row that has no revenue case of its own.
PAYOFF_PUBLIC_COLUMNS = [*PAYOFF_CHOICE_COLUMNS, *PAYOFF_RESULT_COLUMNS]
PAYOFF_COLUMNS = ["case", *REVENUE_CASE_COLUMNS, *PAYOFF_PUBLIC_COLUMNS, *PAYOFF_ECONOMY_COLUMNS]
# How close a figure worked out here must be to the analysis step's own
# figure to count as the same. Both come from the same formula and the same
# inputs, so only the last digits of a floating-point number may differ.
SAME_FIGURE_TOLERANCE = 1e-9
PROFIT_HISTORY_COLUMNS = ["start_year", "end_year", "real_growth"]
# Yearly US corporate profits (BEA, public), so the page can say whether a
# fast stretch started from a dip and whether the latest year is a record.
PROFIT_LEVELS_FILE = "q1_profit_levels.csv"
PROFIT_LEVELS_COLUMNS = ["year", "profits_busd"]
# Real US corporate profits beside the real S&P 500 price (Shiller, public),
# both 100 in 1947, so the page can show whether share prices rose in the
# stretches when profits grew fast.
PROFITS_AND_PRICES_FILE = "q1_profits_and_prices.csv"
PROFITS_AND_PRICES_COLUMNS = ["year", "real_profits_index", "real_stock_price_index"]

# ---- Q2, the adoption of AI
# 2-digit NAICS sectors in plain words. Source: US Census Bureau, 2022 North
# American Industry Classification System, the list of sectors at
# https://www.census.gov/naics/ (pick the year 2022). The Census gives
# manufacturing three codes (31, 32, 33), retail two (44, 45) and transport
# and warehousing two (48, 49). The result table keeps each code apart, so
# each gets the sector's name plus what its own part covers.
# 99 is not a Census sector. build_stage_table.py takes the first two digits
# of each firm's industry code as its sector, so "99" holds the firms whose
# code starts with 99. The company accounts use such codes for firms they do
# not place in any industry, hence "Not classified".
SECTOR_NAMES = {
    "11": "Farming, forestry and fishing",
    "21": "Mining, oil and gas",
    "22": "Utilities",
    "23": "Construction",
    "31": "Manufacturing (food, drink and textiles)",
    "32": "Manufacturing (chemicals, paper and plastics)",
    "33": "Manufacturing (metals, machines and electronics)",
    "42": "Wholesale trade",
    "44": "Retail (cars, building supplies and food)",
    "45": "Retail (general stores and other shops)",
    "48": "Transport",
    "49": "Couriers and warehousing",
    "51": "Information",
    "52": "Finance and insurance",
    "53": "Real estate and rental",
    "54": "Professional and technical services",
    "55": "Management of companies",
    "56": "Administrative and support services",
    "61": "Education",
    "62": "Health care",
    "71": "Arts, entertainment and recreation",
    "72": "Hotels and restaurants",
    "81": "Other services",
    "92": "Public administration",
    "99": "Not classified",
}
# The two groups of q2_adoption.csv: firms in the third of industries most
# exposed to AI, and in the third least exposed (exposure.py makes the thirds).
ADOPTION_GROUPS = ["high_ai", "low_ai"]

# ---- Q1, how often companies grew that fast
BASE_RATE_FILE = "q1_base_rate.csv"
EXCEEDANCE_FILE = "q1_base_rate_exceedance.csv"
LEVEL_FILE = "q1_base_rate_level.csv"
PRODUCTIVITY_FILE = "q1_productivity_history.csv"
BASE_RATE_COLUMNS = [
    "group", *REVENUE_CASE_COLUMNS, "required_growth_nominal", "required_growth_real", "size_cutoff_musd",
    "n_cases", FIRM_COUNT_COLUMN, "n_firms_achieving", "firm_share_upper_95",
]
EXCEEDANCE_COLUMNS = ["size_cutoff_musd", "real_growth_at_least", "share_of_cases", "n_firms_reaching",
                      "n_cases", FIRM_COUNT_COLUMN]
LEVEL_COLUMNS = ["group", "anchor", "min", "median", "max", "largest_five_firm_sales_musd", "largest_five_firm_year"]
PRODUCTIVITY_COLUMNS = ["period", "start_quarter", "end_quarter", "growth"]
# The base-rate step also counts much smaller companies, to show at what size
# fast growth has happened. The page draws the smallest size it reports,
# US$1bn of yearly sales, as a grey comparison line.
CONTEXT_SIZE_CUTOFF_MUSD = 1000.0
# The key the comparison line gets next to the two starting points' keys.
CONTEXT_LADDER = "context"

# ---- Q2, talking about AI against using it
HYPE_GAP_FILE = "q2_hype_gap.csv"
HYPE_GAP_COLUMNS = ["quarter", FIRM_COUNT_COLUMN, "share_talks_or_above", "share_using", "hype_gap"]

# ---- Q2, exposed firms against the least exposed, and users against non-users
EVENT_COEFFICIENTS_FILE = "q2_event_coefficients.csv"
MAIN_EFFECT_FILE = "q2_main.csv"
ROBUSTNESS_FILE = "q2_robustness.csv"
USAGE_FILE = "q2_usage_association.csv"
EVENT_POINT_COLUMNS = ["k", "beta", "ci_low", "ci_high", *FIRM_COUNT_COLUMNS]
EFFECT_COLUMNS = ["outcome", "variant", "effect", "se", "p_wild", "n_clusters", *FIRM_COUNT_COLUMNS]
# Columns only the main result is asked for: the smallest effect the data
# could detect, and the p-values of a trend before ChatGPT (whole period,
# and its last two years).
MAIN_ONLY_COLUMNS = ["mde", "p_pre_slope_wild", "p_pre_slope_recent_wild"]
USAGE_FIRM_COLUMNS = ["n_firms_using", "n_firms_not_using"]
USAGE_COLUMNS = ["outcome", "variant", "b", "ci_low", "ci_high", "p_wild", *USAGE_FIRM_COLUMNS]

# ---- Q3, market reactions
REACTIONS_FILE = "q3_reactions.csv"
# p_wild is left out: it is empty for the heavy-borrower rows, and the paper quotes the clustered p-value for Q3.
REACTION_COLUMNS = ["reaction", "variant", "term", "slope", "ci_low", "ci_high", "p_cluster", "n_events",
                    FIRM_COUNT_COLUMN]
# An estimate counts as clearly different from zero when its p-value is below this.
CLEAR_BELOW_P = 0.05

# ---- the system's cost
SPARK_FILE = "spark_scaling.csv"
SPARK_COLUMNS = ["workers", "run", "wall_seconds", "input_gb", "speedup", "task_vcpus", "cost_usd", "cost_per_gb"]
LLM_RUNS_FILE = "llm_runs.csv"
LLM_RUN_COLUMNS = ["config", "source", "n_units", "docs_per_hour", "wall_hours", "usd_total", "usd_per_1000_docs"]
LLM_ACCURACY_FILE = "llm_accuracy.json"
# The part of the accuracy file the page shows: the blind test of the SEC labels.
ACCURACY_SOURCE = "sec"
# Who is scored against the reference labels: the language model, and the keyword rule it has to beat.
ACCURACY_SCORERS = {"model": "llm_vs_human", "keyword_rule": "baseline_vs_human"}


# ------------------------------------------------------------------- reading
def public_results_folder(cfg: Config) -> Path:
    """Return the results folder of the loaded config; stop unless it is the full (cloud) run's.

    The trial run covers about 100 firms and writes files of the same names
    to results/trial/. Building from them would put trial numbers on the
    public page without any error. The cloud folder is read from
    config/cloud.yaml itself, so it is never written down a second time here.
    """
    folder = results_path(cfg)
    cloud_folder = results_path(load_config(CLOUD_CONFIG_PATH))
    if folder != cloud_folder:
        raise ValueError(f"the loaded config reads results from {folder}, not from the full run's {cloud_folder}. "
                         f"The explorer shows the full run only: rerun with {CONFIG_ENV_VAR}=config/cloud.yaml; "
                         "nothing was written.")
    return folder


def read_columns(folder: Path, file_name: str, columns: list[str]) -> pd.DataFrame:
    """Read one result file and keep only the named columns; stop if a column is missing.

    Keeping a fixed list of columns means a column added to a result file
    later never reaches the public page until someone lists it here.
    """
    # round_trip reads each number exactly as the file wrote it, digit for digit.
    table = pd.read_csv(folder / file_name, float_precision="round_trip")
    missing = [column for column in columns if column not in table.columns]
    if missing:
        raise KeyError(f"{file_name} has no column {missing}; rerun the analysis step that writes it")
    return table[columns]


def read_json(folder: Path, file_name: str) -> dict:
    """Read one result file that is JSON, not a table (the label accuracy scores)."""
    return json.loads((folder / file_name).read_text())


def check_group_sizes(table: pd.DataFrame, file_name: str, count_columns: tuple[str, ...] = (FIRM_COUNT_COLUMN,)) -> None:
    """Stop if any row rests on fewer firms than the licence allows to be published.

    Most tables have one firm count per row, `n_firms`. A comparison of two
    groups has one count per group (e.g. `n_firms_high` and `n_firms_low`);
    `count_columns` names them, and the smaller of the two decides.
    """
    too_small = table[table[list(count_columns)].min(axis="columns") < MIN_FIRMS_PER_PUBLIC_CELL]
    if not too_small.empty:
        raise ValueError(f"{file_name}: {len(too_small)} rows cover fewer than {MIN_FIRMS_PER_PUBLIC_CELL} firms, "
                         "which the WRDS licence does not allow to be published; nothing was written")


# ------------------------------------------------------- shaping, one per panel
def required_paths(required: pd.DataFrame) -> list[dict]:
    """Return the five builders' required revenue paths, one record per revenue case.

    Each record holds the three choices, the required growth a year and the
    revenue for each year 2026 to 2035 in US$ millions, in year order.
    """
    main = required[required["group"] == MAIN_GROUP]
    if main.empty:
        raise ValueError(f"{REQUIRED_PATH_FILE} has no rows for group {MAIN_GROUP}")
    return [
        {
            **{column: row[column] for column in [*REVENUE_CASE_COLUMNS, "required_growth"]},
            "revenue_musd": [row[f"required_{year}"] for year in PATH_YEARS],
        }
        for row in main.to_dict("records")
    ]


def valuation_date(required: pd.DataFrame) -> str:
    """Return the one day whose share prices every required path uses; stop if the rows disagree."""
    dates = required["valuation_date"].unique()
    if len(dates) != 1:
        raise ValueError(f"{REQUIRED_PATH_FILE} mixes valuation dates {sorted(dates)}; rerun q1_reverse_dcf")
    return str(dates[0])


def payoff_grid(payoff: pd.DataFrame) -> list[dict]:
    """Return the grid rows: one per revenue case and choice of u, b and m."""
    grid = payoff[payoff["case"] == GRID_CASE]
    if grid.empty:
        raise ValueError(f"{PAYOFF_FILE} has no rows with case {GRID_CASE}")
    return grid[[*REVENUE_CASE_COLUMNS, *PAYOFF_PUBLIC_COLUMNS]].to_dict("records")


def headline_cases(payoff: pd.DataFrame) -> list[dict]:
    """Return the low, central and high rows the README quotes, in that order.

    These rows have no revenue case of their own (the central one averages
    the two starting points), so those empty columns are left out.
    """
    cases = payoff.set_index("case")[PAYOFF_PUBLIC_COLUMNS]
    return [{"case": case, **cases.loc[case].to_dict()} for case in HEADLINE_CASES]


def one_headline_row(payoff: pd.DataFrame, case: str) -> pd.Series:
    """Return the one row of a headline case (low, central or high); stop if there is not exactly one."""
    rows = payoff[payoff["case"] == case]
    if len(rows) != 1:
        raise ValueError(f"{PAYOFF_FILE} has {len(rows)} rows with case {case}, expected one; rerun q1_customer_payoff")
    return rows.iloc[0]


def same_figure(ours: float, theirs: float) -> bool:
    """Say whether a figure worked out here equals the analysis step's figure, up to floating-point rounding."""
    return bool(np.isclose(ours, theirs, rtol=SAME_FIGURE_TOLERANCE, atol=0.0))


def middle_case(required: pd.DataFrame, payoff: pd.DataFrame, history: pd.DataFrame,
                productivity: pd.DataFrame) -> dict:
    """Return the paper's central case, the view the page opens on.

    What the central case is. Each of the 18 required paths ends in a 2035
    revenue figure. Sorted by size, the middle of the 18 (the median, i.e. the
    average of the 9th and the 10th) is the revenue the paper's abstract
    quotes. It belongs to no single path, so the page cannot reach it by
    picking a discount rate, a margin and a starting point. It gets its own
    record here instead.

    What comes out:
    - n_paths: how many required paths the middle is taken over (18);
    - required_2035_musd: the middle 2035 revenue, with the smallest and the
      largest of the paths beside it (lowest_ and highest_required_2035_musd);
    - payoff_grid: what customers must earn at that revenue, one record per
      choice of US share, new-value share and cash back per $1 paid (27
      records). The record with all three at their middle value is the
      "central" row of q1_customer_payoff.csv, which the paper quotes.

    Why 26 of the 27 records are worked out here. The analysis step wrote the
    middle revenue with one set of the three choices only (the central row).
    If the page had that row alone, its three controls would have to be
    switched off while the central case is shown. So each record is worked out
    with the analysis step's own function (`payoff` in q1_customer_payoff.py)
    from the analysis step's own numbers: the 2035 projections of profits,
    sales and GDP that every payoff row carries, the nine-year stretches of
    q1_profit_growth_history.csv and the periods of q1_productivity_history.csv.
    No formula is written a second time.

    Three checks stop the build, so the page can never show a central case
    that differs from the paper's:
    - the middle, smallest and largest 2035 revenue of the 18 paths, recounted
      here from q1_required_path.csv, must equal the central, low and high
      rows of the payoff file (one file rebuilt without the other fails here);
    - every payoff row must carry the same three 2035 projections;
    - the record worked out for the central choices must equal the central
      row in every figure the page shows.
    """
    paths_2035 = rows_of(required, "group", MAIN_GROUP, REQUIRED_PATH_FILE)[f"required_{PATH_YEARS[-1]}"]
    low, central, high = (one_headline_row(payoff, case) for case in HEADLINE_CASES)
    recounted = {"smallest": (paths_2035.min(), low), "middle": (paths_2035.median(), central),
                 "largest": (paths_2035.max(), high)}
    for name, (ours, row) in recounted.items():
        if not same_figure(ours, row["required_2035_musd"]):
            raise ValueError(f"{PAYOFF_FILE} and {REQUIRED_PATH_FILE} disagree on the {name} 2035 revenue of the "
                             f"{len(paths_2035)} required paths ({row['required_2035_musd']:.0f} against {ours:.0f}); "
                             "rerun q1_customer_payoff")

    projections = payoff[PAYOFF_ECONOMY_COLUMNS + ["profit_trend_real", "it_boom_extra_productivity_growth"]]
    if len(projections.drop_duplicates()) != 1:
        raise ValueError(f"{PAYOFF_FILE}: its rows disagree on the 2035 projections; rerun q1_customer_payoff")
    economy = Economy(
        profits_2035=central["profits_2035_musd"], profit_trend_real=central["profit_trend_real"],
        profit_windows=history, sales_2035=central["sales_2035_musd"], gdp_2035=central["gdp_2035_musd"],
        it_boom_extra=central["it_boom_extra_productivity_growth"],
        latest_productivity_quarter=rows_of(productivity, "period", SINCE_CHATGPT, PRODUCTIVITY_FILE)["end_quarter"].iloc[0],
    )
    # The values each of the three choices can take are read from the grid
    # rows, so the central case offers exactly the choices the 18 paths offer.
    grid = rows_of(payoff, "case", GRID_CASE, PAYOFF_FILE)
    choices = [sorted(grid[column].unique()) for column in PAYOFF_CHOICE_COLUMNS]
    records = []
    for us_share, business_share, value_multiple in product(*choices):
        worked_out = customer_payoff(central["required_2035_musd"], us_share, business_share, value_multiple, economy)
        records.append({column: float(worked_out[column]) for column in PAYOFF_PUBLIC_COLUMNS})

    is_central = [all(record[column] == central[column] for column in PAYOFF_CHOICE_COLUMNS) for record in records]
    if sum(is_central) != 1:
        raise ValueError(f"{PAYOFF_FILE}: the central row's US share, new-value share and cash back are not one of "
                         "the grid's choices, so the page could not show the paper's central case; rerun q1_customer_payoff")
    ours = records[is_central.index(True)]
    differing = [column for column in PAYOFF_PUBLIC_COLUMNS if not same_figure(ours[column], central[column])]
    if differing:
        raise ValueError(f"the central case worked out here differs from the central row of {PAYOFF_FILE} in "
                         f"{differing}; rerun q1_customer_payoff")
    return {
        "n_paths": len(paths_2035),
        "required_2035_musd": float(central["required_2035_musd"]),
        "lowest_required_2035_musd": float(low["required_2035_musd"]),
        "highest_required_2035_musd": float(high["required_2035_musd"]),
        "payoff_grid": records,
    }


def check_levels_cover_history(levels: pd.DataFrame, history: pd.DataFrame) -> None:
    """Stop unless the profit levels hold the year before every stretch's start.

    The page works out each stretch's dip from those two years, so a missing
    year would silently drop a stretch from the sentence.
    """
    missing = sorted({int(year) - 1 for year in history["start_year"]} - set(levels["year"].astype(int)))
    if missing:
        raise ValueError(f"{PROFIT_LEVELS_FILE} has no profits for {missing}; rerun q1_customer_payoff")


def check_prices_cover_history(prices: pd.DataFrame, history: pd.DataFrame) -> None:
    """Stop unless the profits-and-prices table holds every year the stretches span.

    The page shades the fast stretches on that chart and reads the price
    change over each one, so a missing year would break both.
    """
    needed = set(range(int(history["start_year"].min()), int(history["end_year"].max()) + 1))
    missing = sorted(needed - set(prices["year"].astype(int)))
    if missing:
        raise ValueError(f"{PROFITS_AND_PRICES_FILE} has no row for {missing}; rerun q1_customer_payoff")


def check_history_matches_payoff(payoff: pd.DataFrame, history: pd.DataFrame) -> None:
    """Stop unless each payoff row's share of past stretches can be recounted from the history file.

    The page marks the needed growth rate on a chart of the past stretches
    and also prints "reached in N of 70 stretches". The chart uses the
    history file and N uses the payoff file. If one file were rebuilt without
    the other, the chart and the sentence would disagree in front of an
    audience, so the two are compared here.
    """
    growth = history["real_growth"].to_numpy()
    for row in payoff.to_dict("records"):
        recounted = (growth >= row["needed_real_profit_growth"]).mean()
        if abs(recounted - row["share_of_windows_reaching"]) > 1e-9:
            raise ValueError(f"{PAYOFF_FILE} and {PROFIT_HISTORY_FILE} disagree on how many stretches reach "
                             f"{row['needed_real_profit_growth']:.4f}; rerun q1_customer_payoff")


def stage_series(rows: pd.DataFrame) -> list[dict]:
    """Return one record per quarter up to LAST_QUARTER, oldest first: the share at each stage and the firm count.

    Quarters after LAST_QUARTER are left out because their filings are still
    coming in (e.g. 162 Information companies in 2026 Q4 against up to 252
    before), so their shares rest on whichever firms happened to file early.
    The Q2 analysis stops at the same quarter, so the page and the paper agree.
    """
    complete = rows[pd.PeriodIndex(rows["quarter"].astype(str), freq="Q") <= LAST_QUARTER]
    return complete.sort_values("quarter")[STAGE_COLUMNS].to_dict("records")


def sector_name(code: str, file_name: str = SECTOR_STAGES_FILE) -> str:
    """Return the plain name of a 2-digit sector code; stop on a code the list does not know."""
    if code not in SECTOR_NAMES:
        raise KeyError(f"{file_name} has sector code {code}, which SECTOR_NAMES does not name")
    return SECTOR_NAMES[code]


def sector_stages(stages: pd.DataFrame) -> list[dict]:
    """Return one record per sector, in code order: its code, plain name and quarterly stage shares."""
    # The codes are read as numbers (21) but are labels, so compare them as text ("21").
    by_code = stages.assign(sector=stages["sector"].astype(str)).groupby("sector")
    return [{"code": code, "name": sector_name(code), "quarters": stage_series(rows)} for code, rows in by_code]


def adoption_groups(adoption: pd.DataFrame) -> dict[str, list[dict]]:
    """Return the quarterly stage shares of the high-AI and the low-AI group."""
    found = set(adoption["group"])
    if found != set(ADOPTION_GROUPS):
        raise ValueError(f"{ADOPTION_FILE} should hold groups {ADOPTION_GROUPS}, found {sorted(found)}")
    return {group: stage_series(adoption[adoption["group"] == group]) for group in ADOPTION_GROUPS}


def rows_of(table: pd.DataFrame, column: str, value: object, file_name: str) -> pd.DataFrame:
    """Return the rows whose `column` equals `value`; stop if there are none.

    An empty selection would otherwise travel on and reach the page as an
    empty chart, which looks like a result ("nothing happened") when it is a
    missing table.
    """
    rows = table[table[column] == value]
    if rows.empty:
        raise ValueError(f"{file_name} has no rows with {column} = {value}")
    return rows


def growth_ladder(exceedance: pd.DataFrame, size_cutoff_musd: float) -> dict:
    """Return, for companies above one size, how many ever kept up each growth rate for nine years.

    The result holds the size, the number of companies of that size, and one
    "rung" per growth rate (5%, 10%, 15% and 20% a year after inflation) with
    the number and the share of those companies that ever reached it.

    Licence rule: a count of 1 to 4 companies is a small cell and may not be
    published, while a count of zero describes no company and may. The
    base-rate step already blanks such cells; this stops the build if one
    reaches here, so the page never has to decide.
    """
    rungs = exceedance[np.isclose(exceedance["size_cutoff_musd"], size_cutoff_musd)].sort_values("real_growth_at_least")
    if rungs.empty:
        raise ValueError(f"{EXCEEDANCE_FILE} has no rows for a size cut-off of {size_cutoff_musd}")
    check_group_sizes(rungs, EXCEEDANCE_FILE)
    small_cell = rungs["n_firms_reaching"].between(1, MIN_FIRMS_PER_PUBLIC_CELL - 1)
    if small_cell.any():
        raise ValueError(f"{EXCEEDANCE_FILE}: {int(small_cell.sum())} rows count 1 to {MIN_FIRMS_PER_PUBLIC_CELL - 1} "
                         "firms reaching a growth rate, which the WRDS licence does not allow to be published; "
                         "nothing was written")
    n_firms, n_cases = rungs[FIRM_COUNT_COLUMN].unique(), rungs["n_cases"].unique()
    if len(n_firms) != 1 or len(n_cases) != 1:
        raise ValueError(f"{EXCEEDANCE_FILE}: the rows for size cut-off {size_cutoff_musd} disagree on how many "
                         "firms they cover; rerun q1_base_rate")
    return {
        "size_cutoff_musd": float(size_cutoff_musd), "n_firms": int(n_firms[0]), "n_cases": int(n_cases[0]),
        "rungs": [
            {"real_growth_at_least": row["real_growth_at_least"], "n_firms_reaching": int(row["n_firms_reaching"]),
             "share_of_firms": row["n_firms_reaching"] / row[FIRM_COUNT_COLUMN], "share_of_cases": row["share_of_cases"]}
            for row in rungs.to_dict("records")
        ],
    }


def growth_ranges(main: pd.DataFrame) -> dict[str, dict]:
    """Return, per starting point, the slowest and the fastest growth its required paths need.

    The page opens on the central case, which belongs to no single required
    path, so the "how often companies grew that fast" panel has no one growth
    rate to mark. It marks the whole range instead. `main` holds the five
    builders' rows of q1_base_rate.csv, 9 per starting point (3 discount
    rates x 3 AI margins). For each starting point ("low" and "high") the
    record holds:
    - n_paths: how many required paths start there (9);
    - required_growth_real and required_growth_nominal: the slowest ("min")
      and the fastest ("max") growth a year those paths need, after and
      before inflation;
    - n_firms: how many companies are of comparable size;
    - n_firms_achieving_slowest: how many of them ever kept up even the
      slowest of those rates for nine years.

    Licence rule: as in growth_ladder, a count of 1 to 4 companies is a small
    cell and stops the build, while a count of zero may be published.
    """
    ranges = {}
    for anchor, rows in main.groupby("anchor"):
        n_firms = rows[FIRM_COUNT_COLUMN].unique()
        if len(n_firms) != 1:
            raise ValueError(f"{BASE_RATE_FILE}: the {anchor} starting point's rows disagree on how many firms are "
                             "comparable; rerun q1_base_rate")
        slowest = rows.loc[rows["required_growth_real"].idxmin()]
        n_achieving = int(slowest["n_firms_achieving"])
        if 1 <= n_achieving < MIN_FIRMS_PER_PUBLIC_CELL:
            raise ValueError(f"{BASE_RATE_FILE}: {n_achieving} firms reached the slowest growth the {anchor} starting "
                             "point needs, a count the WRDS licence does not allow to be published; nothing was written")
        ranges[anchor] = {
            "n_paths": len(rows),
            **{column: {"min": float(rows[column].min()), "max": float(rows[column].max())}
               for column in ["required_growth_real", "required_growth_nominal"]},
            "n_firms": int(n_firms[0]),
            "n_firms_achieving_slowest": n_achieving,
        }
    return ranges


def base_rates(base_rate: pd.DataFrame, exceedance: pd.DataFrame, level: pd.DataFrame) -> dict:
    """Return what the "how often companies grew that fast" panel needs.

    - cases: one record per revenue case of the five builders, with the growth
      a year its AI revenue needs (before and after inflation) and how many
      companies of comparable size ever kept that up for nine years.
    - ranges: per starting point, the slowest and the fastest growth its
      revenue cases need (see growth_ranges), for the opening view.
    - ladders: for each starting point ("low" and "high"), the growth ladder
      of companies at least half as large as that starting point, plus a
      "context" ladder for all companies above US$1bn of sales.
    - level: per starting point, the smallest, middle and largest required
      2035 revenue in 2025 dollars, next to the most the five largest US
      companies ever sold together in one year.
    """
    main = rows_of(base_rate, "group", MAIN_GROUP, BASE_RATE_FILE)
    check_group_sizes(main, BASE_RATE_FILE)
    ladders = {}
    for anchor, rows in main.groupby("anchor"):
        cutoffs = rows["size_cutoff_musd"].unique()
        if len(cutoffs) != 1:
            raise ValueError(f"{BASE_RATE_FILE}: the {anchor} starting point has size cut-offs {sorted(cutoffs)}, "
                             "expected one; rerun q1_base_rate")
        ladders[anchor] = growth_ladder(exceedance, cutoffs[0])
    ladders[CONTEXT_LADDER] = growth_ladder(exceedance, CONTEXT_SIZE_CUTOFF_MUSD)

    main_level = rows_of(level, "group", MAIN_GROUP, LEVEL_FILE).set_index("anchor")
    largest = main_level[["largest_five_firm_sales_musd", "largest_five_firm_year"]].drop_duplicates()
    if len(largest) != 1:
        raise ValueError(f"{LEVEL_FILE} gives more than one figure for the largest five-firm sales; rerun q1_base_rate")
    return {
        "window_years": WINDOW_YEARS,
        "first_year": SALES_HISTORY_FIRST_YEAR,
        "size_share_of_start": SIZE_SHARE_OF_ANCHOR,
        "cases": main.drop(columns=["group", "size_cutoff_musd"]).to_dict("records"),
        "ranges": growth_ranges(main),
        "ladders": ladders,
        "level": {
            "required_2035_real_musd": main_level[["min", "median", "max"]].to_dict("index"),
            "largest_five_firm_sales_musd": float(largest["largest_five_firm_sales_musd"].iloc[0]),
            "largest_five_firm_year": int(largest["largest_five_firm_year"].iloc[0]),
        },
    }


def talk_use_gap(gap: pd.DataFrame) -> list[dict]:
    """Return one record per sector, in code order: its plain name and, per quarter, who talks about AI and who uses it.

    Each quarter holds the share of the sector's firms at `talks` or a higher
    stage, the share at `using`, and the gap between the two, i.e. the firms
    that talk about AI or test it without yet using it.

    A row that covers fewer than MIN_FIRMS_PER_PUBLIC_CELL firms is dropped
    here, so the page never receives it. The page then draws that sector's
    quarter as an empty cell. Dropping happens in this script and not in the
    page's JavaScript, because anything written to data.js is public whether
    or not the page draws it. Quarters after LAST_QUARTER are left out for
    the reason given in stage_series.
    """
    publishable = gap[gap[FIRM_COUNT_COLUMN] >= MIN_FIRMS_PER_PUBLIC_CELL]
    complete = publishable[pd.PeriodIndex(publishable["quarter"].astype(str), freq="Q") <= LAST_QUARTER]
    check_group_sizes(complete, HYPE_GAP_FILE)
    by_code = complete.assign(sector=complete["sector"].astype(str)).groupby("sector")
    return [{"code": code, "name": sector_name(code, HYPE_GAP_FILE),
             "quarters": rows.sort_values("quarter")[HYPE_GAP_COLUMNS].to_dict("records")}
            for code, rows in by_code]


def with_interval(effects: pd.DataFrame) -> pd.DataFrame:
    """Add the 95% interval of each effect as the columns ci_low and ci_high.

    The interval is the effect plus or minus t x its standard error, where t
    comes from Student's t distribution with (industry clusters - 1) degrees
    of freedom. With 162 clusters t is about 1.97, a little wider than the
    1.96 of a normal distribution, which allows for the standard error itself
    being an estimate. This is the same rule the paper's charts use
    (chart_robustness in make_charts.py), so the page and the paper agree.
    """
    half_width = stats.t.ppf(1 - (1 - CONFIDENCE) / 2, effects["n_clusters"] - 1) * effects["se"]
    return effects.assign(ci_low=effects["effect"] - half_width, ci_high=effects["effect"] + half_width)


def exposure_effects(coefficients: pd.DataFrame, main: pd.DataFrame, robustness: pd.DataFrame) -> list[dict]:
    """Return, per outcome, the gap between firms in the most and the least AI-exposed industries.

    One record per outcome (operating margin, revenue per employee, analyst
    forecast revisions), in the paper's order, holding:
    - annual: True when the outcome is measured once a fiscal year, so its
      periods are years and not quarters;
    - points: the gap in each period around ChatGPT with its 95% interval
      (period k = 0 is 2022 Q4, or fiscal 2023 for an annual outcome);
    - main: the average gap after ChatGPT against before, with its interval,
      its p-value and the smallest effect the data could detect;
    - versions: the same average under the main choices (first) and under
      each version that changes one choice, named in plain words.
    """
    for table, file_name in [(coefficients, EVENT_COEFFICIENTS_FILE), (main, MAIN_EFFECT_FILE),
                             (robustness, ROBUSTNESS_FILE)]:
        check_group_sizes(table, file_name, tuple(FIRM_COUNT_COLUMNS))
    versions = with_interval(pd.concat([main[EFFECT_COLUMNS], robustness[EFFECT_COLUMNS]]))
    unnamed = set(versions["variant"]) - set(VARIANT_LABELS)
    if unnamed:
        raise KeyError(f"{ROBUSTNESS_FILE} has version(s) {sorted(unnamed)} with no plain name in VARIANT_LABELS")
    versions = versions.assign(label=versions["variant"].map(VARIANT_LABELS), is_main=versions["variant"] == MAIN_VARIANT)
    main_with_interval = with_interval(main)
    version_columns = ["label", "is_main", "effect", "ci_low", "ci_high", "p_wild", *FIRM_COUNT_COLUMNS]
    records = []
    for outcome in OUTCOMES:
        main_rows = rows_of(main_with_interval, "outcome", outcome.name, MAIN_EFFECT_FILE)
        if len(main_rows) != 1:
            raise ValueError(f"{MAIN_EFFECT_FILE} has {len(main_rows)} rows for {outcome.name}, expected one")
        records.append({
            "outcome": outcome.name,
            "annual": outcome.annual,
            "points": rows_of(coefficients, "outcome", outcome.name, EVENT_COEFFICIENTS_FILE)
            .sort_values("k")[EVENT_POINT_COLUMNS].to_dict("records"),
            "main": main_rows[["effect", "ci_low", "ci_high", "p_wild", *MAIN_ONLY_COLUMNS, *FIRM_COUNT_COLUMNS]]
            .iloc[0].to_dict(),
            "versions": rows_of(versions, "outcome", outcome.name, ROBUSTNESS_FILE)[version_columns].to_dict("records"),
        })
    return records


def usage_effects(usage: pd.DataFrame) -> list[dict]:
    """Return, per outcome, how much more it changed for firms that use AI than for firms that do not.

    Each outcome has one row per way of counting "uses AI" (using by 2024 Q4,
    using in at least two quarters, and the share of quarters using), named
    in plain words, with its 95% interval, p-value and the two firm counts.
    """
    check_group_sizes(usage, USAGE_FILE, tuple(USAGE_FIRM_COLUMNS))
    unnamed = set(usage["variant"]) - set(ADOPTION_LABELS)
    if unnamed:
        raise KeyError(f"{USAGE_FILE} has use measure(s) {sorted(unnamed)} with no plain name in ADOPTION_LABELS")
    named = usage.assign(label=usage["variant"].map(ADOPTION_LABELS))
    named = named.assign(is_main=named["label"] == MAIN_ADOPTION_LABEL)
    columns = ["label", "is_main", "b", "ci_low", "ci_high", "p_wild", *USAGE_FIRM_COLUMNS]
    return [{"outcome": outcome.name, "rows": rows_of(named, "outcome", outcome.name, USAGE_FILE)[columns].to_dict("records")}
            for outcome in OUTCOMES]


def market_reactions(reactions: pd.DataFrame) -> dict:
    """Return every Q3 estimate, and a count of how many are clearly different from zero.

    Each row is the slope of one market reaction (share price, bond price or
    CDS spread) on the size of a spending surprise, for one group of events
    ("term": all, light borrowers, heavy borrowers, or heavy minus light) and
    one way of measuring the surprise ("variant"). The count is what the
    panel's large figure shows: how many of the estimates have a clustered
    p-value below CLEAR_BELOW_P.
    """
    check_group_sizes(reactions, REACTIONS_FILE)
    unnamed = set(reactions["term"]) - set(TERM_LABELS)
    if unnamed:
        raise KeyError(f"{REACTIONS_FILE} has term(s) {sorted(unnamed)} with no plain name in TERM_LABELS")
    named = reactions.assign(label=reactions["term"].map(TERM_LABELS))
    return {
        "rows": named.to_dict("records"),
        "terms": [TERM_LABELS[term] for term in TERM_LABELS if term in set(reactions["term"])],
        "n_estimates": len(named),
        "clear_below_p": CLEAR_BELOW_P,
        "n_clear": int((named["p_cluster"] < CLEAR_BELOW_P).sum()),
        "smallest_p": float(named["p_cluster"].min()),
    }


def spark_sizes(runs: pd.DataFrame) -> dict:
    """Return the Spark speed test as one record per cluster size, smallest first.

    The test ran the same job twice on each of four cluster sizes, so the
    file has two rows per size. A record holds the average of the two runs
    (run time, speed-up, cost per GB and cost of the run) and each run's own
    time, so the page can show how close the two were.

    ideal_speedup is what a perfectly parallel job would reach: the CPUs
    that run Spark tasks divided by those of the smallest cluster. The
    one-machine cluster runs tasks on 4 CPUs and each worker has 2, so 2
    workers are the same 4 CPUs (ideal 1) and 8 workers are 16 (ideal 4).
    """
    input_gb = runs["input_gb"].unique()
    if len(input_gb) != 1:
        raise ValueError(f"{SPARK_FILE}: the runs read different amounts of data ({sorted(input_gb)} GB), so their "
                         "times cannot be compared; rerun spark_scaling")
    by_size = runs.sort_values(["workers", "run"]).groupby("workers")
    if (by_size["task_vcpus"].nunique() != 1).any():
        raise ValueError(f"{SPARK_FILE}: two runs of one cluster size used different numbers of CPUs")
    sizes = by_size.agg(task_vcpus=("task_vcpus", "first"), wall_seconds=("wall_seconds", "mean"),
                        speedup=("speedup", "mean"), cost_per_gb=("cost_per_gb", "mean"),
                        cost_usd=("cost_usd", "mean"), run_seconds=("wall_seconds", list)).reset_index()
    sizes["ideal_speedup"] = sizes["task_vcpus"] / sizes["task_vcpus"].iloc[0]
    return {"input_gb": float(input_gb[0]), "sizes": sizes.to_dict("records")}


def labelling_setups(llm_runs: pd.DataFrame, accuracy: dict) -> dict:
    """Return the speed and cost of each labelling setup, and the accuracy of the SEC labels.

    - setups: one record per way the labels were made (a hosted model live,
      the same model through the Batch API, and our own model on a GPU), with
      snippets labelled, snippets an hour, hours and US$ per 1,000 snippets.
    - accuracy: on the blind test snippets, the share the language model and
      the keyword rule each labelled like the reference, with Cohen's kappa
      (agreement beyond chance), and whether the project's bar was met.
      Only SEC labels have a blind test, so there is one score, not one per setup.
    """
    if (llm_runs[["docs_per_hour", "usd_per_1000_docs"]] <= 0).any().any():
        raise ValueError(f"{LLM_RUNS_FILE} has a setup with no measured speed or cost; rerun llm_runs")
    if ACCURACY_SOURCE not in accuracy:
        raise KeyError(f"{LLM_ACCURACY_FILE} has no scores for {ACCURACY_SOURCE}; rerun the label accuracy check")
    scores = accuracy[ACCURACY_SOURCE]
    return {
        "setups": llm_runs.to_dict("records"),
        "accuracy": {
            "n_units": scores["n_units"],
            "passes": scores["passes"],
            **{name: {"accuracy": scores[key]["accuracy"], "kappa": scores[key]["kappa"]}
               for name, key in ACCURACY_SCORERS.items()},
        },
    }


# ------------------------------------------------------------------- writing
def build_data(required: pd.DataFrame, payoff: pd.DataFrame, history: pd.DataFrame, levels: pd.DataFrame,
               prices: pd.DataFrame, stages: pd.DataFrame, adoption: pd.DataFrame, *, base_rate: pd.DataFrame,
               exceedance: pd.DataFrame, level: pd.DataFrame, productivity: pd.DataFrame, gap: pd.DataFrame,
               coefficients: pd.DataFrame, main_effects: pd.DataFrame, robustness: pd.DataFrame,
               usage: pd.DataFrame, reactions: pd.DataFrame, spark: pd.DataFrame, llm_runs: pd.DataFrame,
               accuracy: dict) -> dict:
    """Check every table and return everything the page needs as one plain dictionary."""
    check_group_sizes(stages, SECTOR_STAGES_FILE)
    check_group_sizes(adoption, ADOPTION_FILE)
    check_history_matches_payoff(payoff, history)
    check_levels_cover_history(levels, history)
    check_prices_cover_history(prices, history)
    return {
        "min_firms": MIN_FIRMS_PER_PUBLIC_CELL,
        "valuation_date": valuation_date(required),
        "path_years": PATH_YEARS,
        "stages": STAGES,
        "required_paths": required_paths(required),
        "payoff_grid": payoff_grid(payoff),
        "headline_cases": headline_cases(payoff),
        "middle_case": middle_case(required, payoff, history, productivity),
        "profit_history": history.sort_values("start_year").to_dict("records"),
        "profit_levels": levels.sort_values("year").to_dict("records"),
        "profits_and_prices": prices.sort_values("year").to_dict("records"),
        "sectors": sector_stages(stages),
        "adoption": adoption_groups(adoption),
        "base_rates": base_rates(base_rate, exceedance, level),
        "productivity_history": productivity.sort_values("start_quarter").to_dict("records"),
        "talk_use_gap": talk_use_gap(gap),
        # When ChatGPT came out, as the exposure comparison counts time:
        # period 0 is this quarter, or this fiscal year for a yearly outcome.
        "event_quarter": str(EVENT_QUARTER),
        "event_fiscal_year": EVENT_FISCAL_YEAR,
        "exposure_effects": exposure_effects(coefficients, main_effects, robustness),
        "usage_effects": usage_effects(usage),
        "reactions": market_reactions(reactions),
        "spark": spark_sizes(spark),
        "labelling": labelling_setups(llm_runs, accuracy),
    }


def as_javascript(data: dict) -> str:
    """Return the text of data.js: one statement that sets the page's variable to the data.

    JSON is also valid JavaScript, so the dictionary is written as JSON after
    "window.EXPLORER_DATA = ". allow_nan=False makes an empty cell (NaN)
    stop the build, since NaN is not valid JSON and the page would show it
    as a blank or a zero.
    """
    header = ("// Written by `python -m src.charts.build_explorer` from the public tables in results/.\n"
              "// Do not edit by hand: rerun the script instead.\n")
    return f"{header}{JS_VARIABLE} = {json.dumps(data, indent=1, allow_nan=False)};\n"


def main() -> None:
    folder = public_results_folder(load_config())
    data = build_data(
        required=read_columns(folder, REQUIRED_PATH_FILE, REQUIRED_PATH_COLUMNS),
        payoff=read_columns(folder, PAYOFF_FILE, PAYOFF_COLUMNS),
        history=read_columns(folder, PROFIT_HISTORY_FILE, PROFIT_HISTORY_COLUMNS),
        levels=read_columns(folder, PROFIT_LEVELS_FILE, PROFIT_LEVELS_COLUMNS),
        prices=read_columns(folder, PROFITS_AND_PRICES_FILE, PROFITS_AND_PRICES_COLUMNS),
        stages=read_columns(folder, SECTOR_STAGES_FILE, ["sector", *STAGE_COLUMNS]),
        adoption=read_columns(folder, ADOPTION_FILE, ["group", *STAGE_COLUMNS]),
        base_rate=read_columns(folder, BASE_RATE_FILE, BASE_RATE_COLUMNS),
        exceedance=read_columns(folder, EXCEEDANCE_FILE, EXCEEDANCE_COLUMNS),
        level=read_columns(folder, LEVEL_FILE, LEVEL_COLUMNS),
        productivity=read_columns(folder, PRODUCTIVITY_FILE, PRODUCTIVITY_COLUMNS),
        gap=read_columns(folder, HYPE_GAP_FILE, ["sector", *HYPE_GAP_COLUMNS]),
        coefficients=read_columns(folder, EVENT_COEFFICIENTS_FILE, ["outcome", *EVENT_POINT_COLUMNS]),
        main_effects=read_columns(folder, MAIN_EFFECT_FILE, [*EFFECT_COLUMNS, *MAIN_ONLY_COLUMNS]),
        robustness=read_columns(folder, ROBUSTNESS_FILE, EFFECT_COLUMNS),
        usage=read_columns(folder, USAGE_FILE, USAGE_COLUMNS),
        reactions=read_columns(folder, REACTIONS_FILE, REACTION_COLUMNS),
        spark=read_columns(folder, SPARK_FILE, SPARK_COLUMNS),
        llm_runs=read_columns(folder, LLM_RUNS_FILE, LLM_RUN_COLUMNS),
        accuracy=read_json(folder, LLM_ACCURACY_FILE),
    )
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(as_javascript(data))
    print(f"wrote {OUTPUT_PATH.relative_to(PROJECT_ROOT)}: {len(data['required_paths'])} required paths, "
          f"{len(data['payoff_grid'])} payoff rows, {len(data['profit_history'])} past stretches, "
          f"{len(data['sectors'])} sectors, {len(data['talk_use_gap'])} sectors of talking against using, "
          f"{len(data['exposure_effects'])} outcomes, {data['reactions']['n_estimates']} market reactions, "
          f"{len(data['spark']['sizes'])} Spark cluster sizes, {len(data['labelling']['setups'])} labelling setups")


if __name__ == "__main__":
    main()
