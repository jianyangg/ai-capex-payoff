"""Bundle the public result tables into one data file for the interactive explorer (Step 29).

Run with:  CAPEX_CONFIG=config/cloud.yaml python -m src.charts.build_explorer
(after the analysis steps, so the five result files below exist)

The explorer is the web page docs/explorer/index.html, shown live in the
class demo and later hosted on GitHub Pages. It must open by double-clicking
the file, with no web server and no internet. A page opened that way (its
address starts with file://) is not allowed by the browser to download a CSV
with fetch(), but it may load a script file that sits next to it. So this
script copies the numbers the page needs into docs/explorer/data.js, a
script that only sets one variable, window.EXPLORER_DATA, and the page reads
that variable.

What goes in: five result files of the full (cloud) run, all public.
- q1_required_path.csv: the AI revenue the five builders must earn each
  year, 2026 to 2035, for their share prices to make sense (Step 22).
- q1_customer_payoff.csv and q1_profit_growth_history.csv: the profit growth
  US companies would need to pay for that revenue, and how fast profits grew
  in every nine-year stretch since 1947 (the customer payoff step).
- stage_by_industry_quarter.csv: per sector and quarter, the share of firms
  at each AI stage (Step 20).
- q2_adoption.csv: the same shares for firms in the industries most and
  least exposed to AI (Step 25).

What comes out: docs/explorer/data.js. Numbers are copied as they are, with
no rounding and no new calculation, so the page can never disagree with the
result tables. The page only looks rows up and formats them.

Licence rule: the two stage tables come from WRDS data, so every row must
cover at least MIN_FIRMS_PER_PUBLIC_CELL firms. The analysis scripts already
drop smaller rows; check_group_sizes checks again here and stops the build
if one slipped through, because this file is published on the open web.
Only the full run's results are published: the script stops if CAPEX_CONFIG
names the trial config.
"""

import json
from pathlib import Path

import pandas as pd

from src.analysis.q2_event_study import LAST_QUARTER
from src.common.config import CLOUD_CONFIG_PATH, CONFIG_ENV_VAR, PROJECT_ROOT, Config, load_config
from src.common.paths import results_path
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
]
PAYOFF_COLUMNS = ["case", *REVENUE_CASE_COLUMNS, *PAYOFF_CHOICE_COLUMNS, *PAYOFF_RESULT_COLUMNS]
PROFIT_HISTORY_COLUMNS = ["start_year", "end_year", "real_growth"]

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


def check_group_sizes(table: pd.DataFrame, file_name: str) -> None:
    """Stop if any row rests on fewer firms than the licence allows to be published."""
    too_small = table[table[FIRM_COUNT_COLUMN] < MIN_FIRMS_PER_PUBLIC_CELL]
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
    grid = payoff[payoff["case"] == GRID_CASE].drop(columns="case")
    if grid.empty:
        raise ValueError(f"{PAYOFF_FILE} has no rows with case {GRID_CASE}")
    return grid.to_dict("records")


def headline_cases(payoff: pd.DataFrame) -> list[dict]:
    """Return the low, central and high rows the README quotes, in that order.

    These rows have no revenue case of their own (the central one averages
    the two starting points), so those empty columns are left out.
    """
    cases = payoff.set_index("case").drop(columns=REVENUE_CASE_COLUMNS)
    return [{"case": case, **cases.loc[case].to_dict()} for case in HEADLINE_CASES]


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


def sector_name(code: str) -> str:
    """Return the plain name of a 2-digit sector code; stop on a code the list does not know."""
    if code not in SECTOR_NAMES:
        raise KeyError(f"{SECTOR_STAGES_FILE} has sector code {code}, which SECTOR_NAMES does not name")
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


# ------------------------------------------------------------------- writing
def build_data(required: pd.DataFrame, payoff: pd.DataFrame, history: pd.DataFrame,
               stages: pd.DataFrame, adoption: pd.DataFrame) -> dict:
    """Check the five tables and return everything the page needs as one plain dictionary."""
    check_group_sizes(stages, SECTOR_STAGES_FILE)
    check_group_sizes(adoption, ADOPTION_FILE)
    check_history_matches_payoff(payoff, history)
    return {
        "min_firms": MIN_FIRMS_PER_PUBLIC_CELL,
        "valuation_date": valuation_date(required),
        "path_years": PATH_YEARS,
        "stages": STAGES,
        "required_paths": required_paths(required),
        "payoff_grid": payoff_grid(payoff),
        "headline_cases": headline_cases(payoff),
        "profit_history": history.sort_values("start_year").to_dict("records"),
        "sectors": sector_stages(stages),
        "adoption": adoption_groups(adoption),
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
        stages=read_columns(folder, SECTOR_STAGES_FILE, ["sector", *STAGE_COLUMNS]),
        adoption=read_columns(folder, ADOPTION_FILE, ["group", *STAGE_COLUMNS]),
    )
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(as_javascript(data))
    print(f"wrote {OUTPUT_PATH.relative_to(PROJECT_ROOT)}: {len(data['required_paths'])} required paths, "
          f"{len(data['payoff_grid'])} payoff rows, {len(data['profit_history'])} past stretches, "
          f"{len(data['sectors'])} sectors")


if __name__ == "__main__":
    main()
