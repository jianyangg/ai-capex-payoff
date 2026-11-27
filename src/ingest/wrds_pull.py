"""Pull the WRDS tables the analysis needs (Phase 3 of the execution plan).

Run every pull:     python -m src.ingest.wrds_pull
Run some of them:   python -m src.ingest.wrds_pull --only fundq funda

Each pull is one query. Its result is saved as <data_root>/wrds/<name>.parquet:

- fundq           quarterly company results (sales, operating income, ...);
- funda           annual sales and employee counts;
- sales_history   yearly sales of EVERY Compustat firm since 1980 (Step 23);
- ibes_link       which IBES ticker belongs to which gvkey (gvkey is
                  Compustat's permanent company id; IBES, the analyst-forecast
                  database, has its own tickers);
- ibes_revisions  monthly analyst forecast summaries for the linked tickers;
- prices_q1       daily share prices of the Big Tech firms, for question 1;
- sp500_index     the daily level of the S&P 500 index.

How the file is organised: every pull is a small function that runs one
query, and the PULLS table at the bottom lists them by name. A later step
adds a pull by writing one more function and one more line in that table.

All chosen pulls share one WRDS connection and run one after another, because
each sign-in needs a Duo approval on a phone (see src/common/wrds.py).

Every query is limited to the firms in sample_firms.parquet (Step 6), so the
trial run downloads about a hundred firms and the cloud run all of them with
no change to this file.

Licence rule: this script prints counts and date ranges only. WRDS rows,
tickers and values go to the Parquet files and never to the terminal, because
the AI coding assistant that runs our scripts sees their terminal output, and
WRDS data must never reach it.
"""

import argparse
from collections.abc import Callable
from dataclasses import dataclass

import pandas as pd
from psycopg2.extensions import connection as Connection
from tqdm import tqdm

from src.common.config import Config, load_config
from src.common.paths import data_path, read_parquet, write_parquet
from src.common.wrds import query, wrds_connection
from src.ingest.wrds_sample import PRICE_CURRENCY, SP500_INDEX_GVKEYX

# Compustat stores some company-periods more than once, in different
# presentations. These four values pick the one standard row per firm and
# period. Without them a firm could appear twice and be double-counted.
INDUSTRY_FORMAT = "INDL"  # the ordinary industrial layout, not the bank-style layout "FS"
DATA_FORMAT = "STD"  # figures standardised by Compustat, not the restated summary rows
POPULATION_SOURCE = "D"  # the domestic (North America) file, not the international one "I"
CONSOLIDATION = "C"  # parent and subsidiaries added together, as in the published accounts
COMPUSTAT_FILTERS = {
    "indfmt": INDUSTRY_FORMAT,
    "datafmt": DATA_FORMAT,
    "popsrc": POPULATION_SOURCE,
    "consol": CONSOLIDATION,
}

# IBES holds forecasts of many measures for many horizons. The study follows
# one series per firm: earnings per share, for a full fiscal year, for the
# fiscal year currently under way.
IBES_MEASURE = "EPS"
IBES_PERIOD_TYPE = "ANN"
IBES_CURRENT_FISCAL_YEAR = "1"

# The row filter shared by the two Compustat fundamentals tables. It is a
# fixed piece of SQL text, joined onto the queries below so the four filters
# are written once. The VALUES still travel separately as %(name)s
# parameters; only values must never be pasted into SQL.
# `current_date` is the upper bound because the tables contain a few stray
# rows dated in the future.
FUNDAMENTALS_ROWS_SQL = """
where indfmt = %(indfmt)s and datafmt = %(datafmt)s
  and popsrc = %(popsrc)s and consol = %(consol)s
  and datadate between %(start_date)s and current_date
  and gvkey = any(%(gvkeys)s)
"""

# Compustat's `numeric` columns arrive in Python as Decimal objects, which
# pandas cannot do arithmetic on quickly. Casting to float8 in the query
# makes them ordinary floats.
# datadate is the last day of the fiscal quarter and rdq the day the results
# were announced. capxy is capital spending added up since the start of the
# fiscal year; src/analysis/panel.py turns it into a per-quarter figure.
# cshoq is the firm's total common shares in millions, every share class
# included, listed or not; Step 22 needs it for market value.
FUNDQ_SQL = (
    """
select gvkey, datadate, fyearq, fqtr, rdq,
       saleq::float8 as saleq, oibdpq::float8 as oibdpq, niq::float8 as niq,
       atq::float8 as atq, cogsq::float8 as cogsq, xsgaq::float8 as xsgaq,
       cheq::float8 as cheq, dlttq::float8 as dlttq, dlcq::float8 as dlcq,
       capxy::float8 as capxy, cshoq::float8 as cshoq
from comp.fundq
"""
    + FUNDAMENTALS_ROWS_SQL
    + "order by gvkey, datadate"
)

# Employee counts (emp, in thousands) are only reported once a year, so they
# come from the annual table together with that year's sales.
# oancf (operating cash flow) and capx (capital spending) give Step 22 its
# free-cash-flow margin, (oancf - capx) / sale.
FUNDA_SQL = (
    """
select gvkey, datadate, fyear, emp::float8 as emp, sale::float8 as sale,
       oancf::float8 as oancf, capx::float8 as capx
from comp.funda
"""
    + FUNDAMENTALS_ROWS_SQL
    + "order by gvkey, datadate"
)

# Step 23 asks how often ANY large company has grown as fast as Q1 requires,
# so this pull is not limited to the sample firms: it covers every firm in
# Compustat's North American annual file, 1980 to 2025. It reads three
# columns only, about a few hundred thousand rows. curcd = 'USD' keeps
# Canadian firms that report in Canadian dollars out of a US-dollar series.
SALES_HISTORY_FIRST_YEAR = 1980
SALES_HISTORY_LAST_YEAR = 2025
REPORTING_CURRENCY = "USD"
SALES_HISTORY_SQL = """
select gvkey, fyear, sale::float8 as sale
from comp.funda
where indfmt = %(indfmt)s and datafmt = %(datafmt)s
  and popsrc = %(popsrc)s and consol = %(consol)s
  and curcd = %(curcd)s
  and fyear between %(first_year)s and %(last_year)s
  and sale is not null
order by gvkey, fyear
"""

# comp.security has one row per share class, and ibtic is that share class's
# ticker in IBES. `distinct` because two share classes of one firm often
# carry the same IBES ticker.
IBES_LINK_SQL = """
select distinct gvkey, ibtic
from comp.security
where gvkey = any(%(gvkeys)s)
  and ibtic is not null
order by gvkey, ibtic
"""

# One row per ticker per month (statpers is the day the month's summary was
# taken). numest is how many analysts have a forecast, and numup / numdown
# how many raised or lowered theirs since the previous month.
IBES_REVISIONS_SQL = """
select ticker, statpers, measure, fiscalp, fpi, numest, numup, numdown, meanest
from ibes.statsum_epsus
where measure = %(measure)s and fiscalp = %(fiscalp)s and fpi = %(fpi)s
  and statpers between %(start_date)s and current_date
  and ticker = any(%(tickers)s)
order by ticker, statpers
"""

# One row per share class (iid) per trading day, deliberately NOT added up
# per firm. Alphabet has two listed share classes, GOOGL and GOOG, and Step 22
# needs two things that combine differently:
# - market value = prccd * cshoc (price * shares outstanding) of each share
#   class, ADDED UP over the classes;
# - daily return = the change in the adjusted price prccd / ajexdi * trfd.
#   ajexdi undoes share splits and trfd adds dividends back, and both belong
#   to one share class, so a return only makes sense within a class.
# Adding up in SQL would serve the first and destroy the second, so the
# analysis gets the rows and does the adding up itself.
# Only US-dollar rows are kept, as in wrds_sample.py, so a foreign listing
# priced in another currency cannot be mixed into a dollar market value.
PRICES_SQL = """
select gvkey, iid, datadate,
       prccd::float8 as prccd, cshoc::float8 as cshoc, ajexdi::float8 as ajexdi, trfd
from comp.secd
where gvkey = any(%(gvkeys)s)
  and curcdd = %(price_currency)s
  and datadate between %(start_date)s and current_date
order by gvkey, iid, datadate
"""

# The index level each day; the analysis compares share returns with it.
SP500_INDEX_SQL = """
select gvkeyx, datadate, prccd::float8 as prccd
from comp.idx_daily
where gvkeyx = %(sp500_gvkeyx)s
  and datadate between %(start_date)s and current_date
order by datadate
"""


def pull_path(cfg: Config, name: str) -> str:
    """Return where the pull called `name` is saved."""
    return data_path(cfg, "wrds", f"{name}.parquet")


def gvkey_list(firms: pd.DataFrame) -> list[str]:
    """Return the firms' gvkeys as a list.

    psycopg2 sends a Python list as a PostgreSQL array, so `= any(...)` in
    the SQL matches every firm in a single query.
    """
    return firms["gvkey"].tolist()


def fundamentals_params(cfg: Config, sample: pd.DataFrame) -> dict[str, object]:
    """Return the parameters that FUNDAMENTALS_ROWS_SQL expects."""
    return COMPUSTAT_FILTERS | {
        "start_date": cfg.wrds.start_date,
        "gvkeys": gvkey_list(sample),
    }


# --- The pulls ---------------------------------------------------------------
# Every pull has the same three arguments: the open connection, the settings,
# and the sample firms (columns gvkey and is_big_tech).


def pull_fundq(conn: Connection, cfg: Config, sample: pd.DataFrame) -> pd.DataFrame:
    """Quarterly results of every sample firm."""
    return query(conn, FUNDQ_SQL, fundamentals_params(cfg, sample))


def pull_funda(conn: Connection, cfg: Config, sample: pd.DataFrame) -> pd.DataFrame:
    """Annual sales and employee counts of every sample firm."""
    return query(conn, FUNDA_SQL, fundamentals_params(cfg, sample))


def pull_sales_history(conn: Connection, cfg: Config, sample: pd.DataFrame) -> pd.DataFrame:
    """Yearly sales of every Compustat firm, 1980-2025 (Step 23). Ignores the sample on purpose."""
    return query(
        conn,
        SALES_HISTORY_SQL,
        COMPUSTAT_FILTERS
        | {"curcd": REPORTING_CURRENCY, "first_year": SALES_HISTORY_FIRST_YEAR, "last_year": SALES_HISTORY_LAST_YEAR},
    )


def pull_ibes_link(conn: Connection, cfg: Config, sample: pd.DataFrame) -> pd.DataFrame:
    """The IBES ticker(s) of every sample firm."""
    return query(conn, IBES_LINK_SQL, {"gvkeys": gvkey_list(sample)})


def pull_ibes_revisions(conn: Connection, cfg: Config, sample: pd.DataFrame) -> pd.DataFrame:
    """Monthly forecast summaries for the IBES tickers of the sample firms.

    IBES knows nothing about gvkeys, so this pull needs the tickers that
    pull_ibes_link found. It reads them from the file that pull saved, which
    is why ibes_link comes first in PULLS. Reading the file (rather than
    passing the DataFrame along) also lets this pull be re-run on its own
    later with `--only ibes_revisions`.
    """
    link = read_parquet(pull_path(cfg, "ibes_link"))
    return query(
        conn,
        IBES_REVISIONS_SQL,
        {
            "measure": IBES_MEASURE,
            "fiscalp": IBES_PERIOD_TYPE,
            "fpi": IBES_CURRENT_FISCAL_YEAR,
            "start_date": cfg.wrds.start_date,
            "tickers": sorted(link["ibtic"].unique()),
        },
    )


def pull_prices_q1(conn: Connection, cfg: Config, sample: pd.DataFrame) -> pd.DataFrame:
    """Daily prices of the Big Tech firms, one row per share class per day."""
    return query(
        conn,
        PRICES_SQL,
        {
            "gvkeys": gvkey_list(sample[sample["is_big_tech"]]),
            "price_currency": PRICE_CURRENCY,
            "start_date": cfg.wrds.start_date,
        },
    )


def pull_sp500_index(conn: Connection, cfg: Config, sample: pd.DataFrame) -> pd.DataFrame:
    """The daily level of the S&P 500 index. The same for any sample."""
    return query(
        conn,
        SP500_INDEX_SQL,
        {"sp500_gvkeyx": SP500_INDEX_GVKEYX, "start_date": cfg.wrds.start_date},
    )


@dataclass(frozen=True)
class Pull:
    """One named pull: how to fetch it and which columns its summary counts."""

    fetch: Callable[[Connection, Config, pd.DataFrame], pd.DataFrame]
    # The column that identifies a firm (or ticker, or index) in the result.
    firm_column: str
    # The column whose earliest and latest value is printed. None for a
    # table with no dates.
    date_column: str | None


# The registry. Pulls run in the order listed here, whatever order they are
# named on the command line, so ibes_link always runs before ibes_revisions.
PULLS: dict[str, Pull] = {
    "fundq": Pull(pull_fundq, firm_column="gvkey", date_column="datadate"),
    "funda": Pull(pull_funda, firm_column="gvkey", date_column="datadate"),
    "sales_history": Pull(pull_sales_history, firm_column="gvkey", date_column="fyear"),
    "ibes_link": Pull(pull_ibes_link, firm_column="gvkey", date_column=None),
    "ibes_revisions": Pull(pull_ibes_revisions, firm_column="ticker", date_column="statpers"),
    "prices_q1": Pull(pull_prices_q1, firm_column="gvkey", date_column="datadate"),
    "sp500_index": Pull(pull_sp500_index, firm_column="gvkeyx", date_column="datadate"),
}


def summary_line(name: str, pull: Pull, frame: pd.DataFrame) -> str:
    """Describe a result by its size only. No row or value may reach the terminal."""
    line = f"{name}: {len(frame)} rows, {frame[pull.firm_column].nunique()} {pull.firm_column}s"
    if pull.date_column is not None:
        dates = frame[pull.date_column]
        line += f", {pull.date_column} from {dates.min()} to {dates.max()}"
    return line


def run_pulls(cfg: Config, names: list[str]) -> list[str]:
    """Run the named pulls on one connection, save each, and return their summaries.

    Each result is saved as soon as its query returns. If a later query
    fails, the earlier files are already on disk, and only the rest needs
    another run (and another Duo approval).
    """
    sample = read_parquet(data_path(cfg, "wrds", "sample_firms.parquet"))
    summaries = []
    with wrds_connection(cfg) as conn:
        for name in tqdm(names, desc="WRDS pulls"):
            frame = PULLS[name].fetch(conn, cfg, sample)
            write_parquet(frame, pull_path(cfg, name))
            summaries.append(summary_line(name, PULLS[name], frame))
    return summaries


def in_registry_order(chosen: list[str]) -> list[str]:
    """Return the chosen pull names in the order PULLS lists them."""
    return [name for name in PULLS if name in chosen]


def main() -> None:
    parser = argparse.ArgumentParser(description="Pull WRDS tables into <data_root>/wrds/.")
    parser.add_argument(
        "--only",
        nargs="+",
        choices=list(PULLS),
        default=list(PULLS),
        help="the pulls to run (default: all of them)",
    )
    args = parser.parse_args()

    # Printed after the progress bar has finished, so the two do not overwrite
    # each other on the terminal.
    for line in run_pulls(load_config(), in_registry_order(args.only)):
        print(line)


if __name__ == "__main__":
    main()
