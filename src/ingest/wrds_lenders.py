"""Pull the lender data for question 3 (Step 12 of the execution plan).

Run everything:   python -m src.ingest.wrds_lenders
Run some steps:   python -m src.ingest.wrds_lenders --only builders markit_candidates

Question 3 asks whether lenders see more risk than shareholders when a big AI
spender (a "builder", listed in labeling/builders.csv) reports more or less
capital spending than analysts expected. Two prices show what lenders think:
the cost of insuring the firm's debt against default (a CDS spread) and the
prices its bonds trade at. Seven steps, each saved under <data_root>/wrds/:

- builders           builders.parquet: the builder list with each firm's gvkey
                     (Compustat's permanent company id);
- markit_candidates  markit_candidates.csv: possible Markit tickers for the
                     builders that have none yet, for a person to confirm;
- prices_builders    prices_builders.parquet: daily share prices, for the
                     stock's reaction to each event;
- fundq_builders     fundq_builders.parquet: quarterly balance sheets, to tell
                     heavy borrowers from light ones;
- capex_surprises    capex_surprises.parquet: the events. One row per firm and
                     fiscal quarter: reported capex against the analysts' forecast;
- cds_daily          cds_daily.parquet: one 5-year CDS spread per firm per day;
- bond_daily         bond_daily.parquet: one volume-weighted price per bond per day.

Why this is its own file and not seven more lines in wrds_pull.py: a pull there
is "one query for the sample firms in, one Parquet file out". These steps
start from a different firm list (the builders, not sample_firms.parquet),
most of them run several queries (one per year for CDS, one per firm for bond
trades) and then compute something locally (the surprise, the daily average,
the cleaned bond price), and each prints its own kind of coverage summary.
They also belong together: every later step reads builders.parquet, and all
of them should share one sign-in.

The steps run one after another on one connection, never side by side:
every connection is a sign-in with a Duo push (see src/common/wrds.py). The
same holds in the cloud, so the loops carry over unchanged.

Licence rule: this script prints counts and coverage only. The builders' names
and tickers are public (they are in git), and so is Markit's list of entity
names, so those may be printed. Spreads, prices, forecasts and gvkeys go to the
Parquet files and never to the terminal, because the AI coding assistant that
runs our scripts sees their terminal output, and WRDS data must never reach it.
"""

import argparse
from collections.abc import Callable
from datetime import date

import pandas as pd
from psycopg2.extensions import connection as Connection
from tqdm import tqdm

from src.common.config import PROJECT_ROOT, Config, load_config
from src.common.paths import data_path, open_file, read_parquet, write_parquet
from src.common.wrds import query, wrds_connection
from src.ingest.wrds_pull import (
    FUNDQ_SQL,
    IBES_LINK_SQL,
    PRICES_SQL,
    fundamentals_params,
    gvkey_list,
    pull_path,
)
from src.ingest.wrds_sample import PRICE_CURRENCY

BUILDER_LIST_PATH = PROJECT_ROOT / "labeling" / "builders.csv"
# Lines in builders.csv that start with this character are notes for people.
CSV_COMMENT = "#"

YEARLY = "Y"  # pandas' name for "one period per calendar year"

# ----------------------------------------------------------------- IBES capex
# IBES holds forecasts of many measures. This is capital spending ("CPX") for
# one fiscal quarter ("QTR"), from the file of non-EPS measures for US firms.
CAPEX_MEASURE = "CPX"
QUARTERLY = "QTR"

# ----------------------------------------------------------------- Markit CDS
# A firm has many CDS contracts. These four values pick the standard one that
# studies of US firms use, so that every spread in the file means the same thing:
CDS_TENOR = "5Y"  # insurance for 5 years, the most traded length
CDS_TIER = "SNRFOR"  # on senior unsecured debt, the firm's ordinary bonds
CDS_CURRENCY = "USD"
# The contract's rule on debt restructuring. XR14 = a restructuring does not
# count as a default, under the 2014 contract terms; the North American standard.
CDS_DOC_CLAUSE = "XR14"

# ---------------------------------------------------------------------- bonds
# A CUSIP is a 9-character security id. Its first 6 characters name the
# issuer, the next 2 the security, and the last is a check digit. A firm's
# shares and its bonds therefore usually start with the same 6 characters,
# which is how the builders' bonds are found.
ISSUER_CUSIP_LENGTH = 6

# FISD's codes for the plain bonds we keep. A plain bond's price moves with
# the firm's credit risk; the excluded kinds also move for other reasons.
# The codes were checked on 22 Nov 2026: coupon_type holds F, V, Z or nothing,
# and convertible and foreign_currency each hold N, Y or nothing.
FIXED_COUPON = "F"  # pays the same interest rate for life (not floating, not zero-coupon)
NOT_CONVERTIBLE = "N"  # cannot be swapped for shares, so it is not priced like a share
NOT_FOREIGN_CURRENCY = "N"  # issued in US dollars

# A bond close to its repayment day trades near its face value whatever the
# news, so it says little about risk. The plan keeps bonds with more than
# this many years left on the day of the trade.
MIN_YEARS_TO_MATURITY = 1

# TRACE is FINRA's record of every corporate bond trade. Dealers type the
# reports in, make mistakes, and fix them by sending a second report that
# points back at the first. The "Dick-Nielsen filter" (Dick-Nielsen 2009,
# "Liquidity biases in TRACE"; Dick-Nielsen 2014, "How to Clean Enhanced
# TRACE Data"; the WRDS TRACE manual and its "WRDS Bond Returns" cleaning
# code apply the same rules) removes both halves of every such pair, so that
# a trade that never happened, or happened at another price, is not counted.
#
# The status column trc_st says what each report is. In trace_standard.trace
# it holds three codes: M, N and O. Their meaning below is INFERRED FROM THE
# DATA, not taken from documentation (the WRDS data dictionary for this table
# could not be opened). The evidence, from counts taken on 22 Nov 2026:
# - On four sample days (15 Jun 2023, 14 Jun 2024, 16 Jun 2025, 15 Jun 2026)
#   M made up about 99% of the rows: 113,590 / 93,858 / 118,448 / 113,866,
#   against 443 / 376 / 524 / 340 N rows and 378 / 268 / 869 / 332 O rows.
# - On 15 Jun 2026 each N and O row was joined to the row it points at (same
#   bond, same execution day, msg_seq_nb equal to its orig_msg_seq_nb).
#   All 340 N rows found that row, and all 340 repeated its price and size,
#   with their own orig_* value columns empty: a cancellation that repeats
#   the cancelled trade. 331 of the 332 O rows found their row; all 332 had
#   orig_rptd_pr filled in and only 126 repeated the earlier price and size:
#   a correction, with the old values in the orig_* columns and the
#   corrected ones in the main columns.
# So:
#   M  an ordinary trade report                -> kept
#   O  the corrected version of an earlier one -> kept; the report it points at is dropped
#   N  cancels an earlier report               -> dropped, with the report it points at
TRADE_REPORT = "M"
CANCELLATION = "N"
CORRECTION = "O"
TRADE_STATUSES = (TRADE_REPORT, CORRECTION)
POINTING_STATUSES = (CANCELLATION, CORRECTION)
# A report is identified by its bond, the day the trade was executed and its
# message number (msg_seq_nb). A cancellation or correction carries the
# number of the report it replaces in orig_msg_seq_nb. The report pointed at
# is dropped whatever its own status: of the 340 N rows above, 299 pointed
# at an M row and the rest at an O row, that is, they cancelled a correction.
#
# Kept simple on purpose, with one known gap: message numbers restart every
# reporting day, so a trade reported days late could share a number with
# another trade of the same bond executed on the same day, and one of the
# two would then be dropped by mistake. That is rare, and the step prints
# how many reports were removed so the share can be checked (about 1% on the
# sample days above).
TRADE_REPORT_KEY = ["cusip_id", "trd_exctn_dt", "msg_seq_nb"]
BOND_DAY = ["cusip_id", "trd_exctn_dt"]

# The public TRACE feed hides the true size of very large trades, so that a
# dealer's big position cannot be read off the tape. Trade size is text: the
# dollar face value traded, e.g. "25000", or one of two caps:
#   "5MM+"  more than $5 million of an investment-grade bond;
#   "1MM+"  more than $1 million of a high-yield bond.
VOLUME_CAP_SUFFIX = "MM+"
USD_PER_MILLION = 1_000_000

# ------------------------------------------------------------------------ SQL

# comp.security has one row per share class, and tic is its stock ticker.
BUILDERS_SQL = """
select distinct tic as ticker, gvkey
from comp.security
where tic = any(%(tickers)s)
order by tic, gvkey
"""

# One row per IBES ticker, forecast period and month: statpers is the day the
# month's summary of analyst forecasts was taken, fpedats the last day of the
# fiscal quarter being forecast, meanest the average forecast (the
# "consensus") and numest how many analysts gave one. Once the firm has
# reported, actual holds the reported figure and anndats_act the day it was
# announced, repeated on every row of that quarter.
# The server returns every monthly summary of the quarters announced in our
# years; picking the last one before the announcement happens locally (see
# last_consensus_before_announcement), where it can be tested.
CAPEX_ESTIMATES_SQL = """
select ticker, fpedats, statpers, numest,
       meanest::float8 as meanest, actual::float8 as actual, anndats_act
from ibes.statsum_xepsus
where measure = %(measure)s and fiscalp = %(fiscalp)s
  and ticker = any(%(tickers)s)
  and actual is not null
  and anndats_act between %(start_date)s and %(end_date)s
order by ticker, fpedats, statpers
"""

# Markit's list of the entities CDS are written on. One query per builder
# that has no Markit ticker yet: `ilike` is a case-insensitive match and the
# pattern is the builder's name with % (any text) on both sides. A name
# search is a guess (it also finds subsidiaries and firms with similar
# names), which is why a person confirms the result.
MARKIT_ENTITIES_SQL = """
select distinct ticker as markit_ticker, shortname, referenceentity
from markit.redent
where shortname ilike %(pattern)s or referenceentity ilike %(pattern)s
order by ticker, shortname
"""

# Markit keeps one table per calendar year (markit.cds2023, markit.cds2024,
# ...). A table name cannot be sent as a %(name)s parameter (those are for
# values only), so the year is written into the name with str.format. The
# `:d` makes format() raise unless the year is a whole number, and the year
# comes from the config file, never from typed-in text.
# The yearly tables have no index, so each query reads its whole table; that
# is why only the configured years are asked for.
# parspread is the yearly cost of the insurance as a share of the amount
# insured. The table can hold two rows per firm and day; they are averaged
# locally (see average_duplicate_quotes).
CDS_SQL_TEMPLATE = """
select date, ticker as markit_ticker, parspread::float8 as parspread
from markit.cds{year:d}
where ticker = any(%(markit_tickers)s)
  and tenor = %(tenor)s and tier = %(tier)s
  and currency = %(currency)s and docclause = %(docclause)s
order by ticker, date
"""

# The issuer part of every CUSIP Compustat has for the builders' share classes.
ISSUER_CUSIPS_SQL = """
select distinct gvkey, substr(cusip, 1, %(issuer_cusip_length)s) as issuer_cusip
from comp.security
where gvkey = any(%(gvkeys)s)
  and cusip is not null
order by gvkey, issuer_cusip
"""

# FISD lists every bond with its terms. complete_cusip is the bond's
# 9-character id, the one TRACE uses. A bond that matures before
# earliest_maturity can never have "more than a year left" on any day we pull,
# so it is left out here; the exact per-day rule is applied locally.
BONDS_SQL = """
select issuer_cusip, complete_cusip as cusip_id, maturity
from fisd.fisd_mergedissue
where issuer_cusip = any(%(issuer_cusips)s)
  and coupon_type = %(coupon_type)s
  and convertible = %(convertible)s
  and foreign_currency = %(foreign_currency)s
  and maturity > %(earliest_maturity)s
order by issuer_cusip, complete_cusip
"""

# Every trade report of the given bonds. trd_exctn_dt is the day the trade
# was executed and rptd_pr its price per $100 of face value.
# The table has an index on (cusip_id, trd_exctn_dt), so filtering on exactly
# those two columns lets the server jump to our bonds' rows. A filter on any
# other column alone would make it read the whole table.
TRADES_SQL = """
select cusip_id, trd_exctn_dt, rptd_pr::float8 as rptd_pr, ascii_rptd_vol_tx,
       trc_st, asof_cd, msg_seq_nb, orig_msg_seq_nb
from trace_standard.trace
where cusip_id = any(%(cusips)s)
  and trd_exctn_dt between %(start_date)s and %(end_date)s
"""


# --------------------------------------------------------------- shared helpers


def date_range(cfg: Config) -> dict[str, date]:
    """Return the first and last day of the configured lender years."""
    return {
        "start_date": pd.Period(cfg.wrds.lenders_first_year, freq=YEARLY).start_time.date(),
        "end_date": pd.Period(cfg.wrds.lenders_last_year, freq=YEARLY).end_time.date(),
    }


def read_builder_list() -> pd.DataFrame:
    """Read labeling/builders.csv: ticker, name and markit_ticker, all as text.

    An empty markit_ticker is read as a missing value (NaN).
    """
    return pd.read_csv(BUILDER_LIST_PATH, comment=CSV_COMMENT, dtype="string")


def read_builders(cfg: Config) -> pd.DataFrame:
    """Read the builders with their gvkeys, as the `builders` step saved them.

    Every later step reads this file rather than take the DataFrame from the
    step before, so each can be re-run on its own with --only.
    """
    return read_parquet(pull_path(cfg, "builders"))


def coverage_lines(builders: pd.DataFrame, frame: pd.DataFrame, unit: str) -> list[str]:
    """One line per builder: does `frame` have rows for it, and how many.

    Names, tickers and counts only. Builders with no rows are listed too
    (with "no"), because which firms are missing is the point of the summary.
    """
    rows_per_firm = frame.groupby("gvkey").size().reindex(builders["gvkey"], fill_value=0)
    return [
        f"  {ticker} ({name}): {'yes' if n_rows else 'no'}, {n_rows:,} {unit}"
        for ticker, name, n_rows in zip(builders["ticker"], builders["name"], rows_per_firm)
    ]


# --------------------------------------------------------------------- builders


def with_gvkeys(builders: pd.DataFrame, matches: pd.DataFrame) -> pd.DataFrame:
    """Add each builder's gvkey, or stop if a ticker has none or several.

    `matches` is what Compustat returned: the columns ticker and gvkey. Every
    later pull is keyed on gvkey, so a ticker that finds no firm would drop
    out without a trace, and one that finds two (tickers get reused) would
    mix another firm's data in. Better to stop here and fix the list.
    """
    gvkeys_per_ticker = (
        matches.groupby("ticker")["gvkey"].nunique().reindex(builders["ticker"], fill_value=0)
    )
    wrong = gvkeys_per_ticker[gvkeys_per_ticker != 1]
    if not wrong.empty:
        found = ", ".join(f"{ticker} has {n}" for ticker, n in wrong.items())
        raise ValueError(
            f"Every ticker in {BUILDER_LIST_PATH.name} must match exactly one gvkey in "
            f"comp.security, but: {found}"
        )
    return builders[["ticker", "name"]].merge(matches, on="ticker", validate="one_to_one")


def run_builders(conn: Connection, cfg: Config) -> list[str]:
    builder_list = read_builder_list()
    matches = query(conn, BUILDERS_SQL, {"tickers": builder_list["ticker"].tolist()})
    builders = with_gvkeys(builder_list, matches)
    write_parquet(builders, pull_path(cfg, "builders"))
    return [f"builders: {len(builders)} of {len(builder_list)} tickers matched to one gvkey each"]


# ------------------------------------------------------------ markit candidates


def candidates_path(cfg: Config) -> str:
    return data_path(cfg, "wrds", "markit_candidates.csv")


def run_markit_candidates(conn: Connection, cfg: Config) -> list[str]:
    """Search Markit's entity list for each builder that has no Markit ticker.

    Nothing found here is used automatically. The candidates are saved and
    printed; a person picks the right one and types it into builders.csv,
    and only tickers in that file reach the CDS pull.
    """
    builder_list = read_builder_list()
    missing = builder_list[builder_list["markit_ticker"].isna()]
    if missing.empty:
        return ["markit_candidates: every builder already has a Markit ticker"]

    candidates = pd.concat(
        [
            query(conn, MARKIT_ENTITIES_SQL, {"pattern": f"%{name}%"}).assign(
                ticker=ticker, name=name
            )
            for ticker, name in zip(missing["ticker"], missing["name"])
        ],
        ignore_index=True,
    )[["ticker", "name", "markit_ticker", "shortname", "referenceentity"]]
    with open_file(candidates_path(cfg), "w") as f:
        candidates.to_csv(f, index=False)

    n_found = candidates["ticker"].nunique()
    return [
        f"markit_candidates: {len(candidates)} candidates for {n_found} of {len(missing)} "
        f"builders without a Markit ticker, saved to {candidates_path(cfg)}",
        *(
            f"  {row.ticker} ({row.name}): {row.markit_ticker} = "
            f"{row.shortname} / {row.referenceentity}"
            for row in candidates.itertuples(index=False)
        ),
        "  Not accepted automatically: copy each confirmed ticker into labeling/builders.csv.",
    ]


# -------------------------------------------------------------- builder prices


def run_prices_builders(conn: Connection, cfg: Config) -> list[str]:
    """Daily prices of the builders: the query and columns of prices_q1.

    These start at wrds.start_date like prices_q1 and the S&P 500 index, not
    at the first lender year. The query is quick (it uses an index), and the
    stock's reaction to an event needs the close of the trading day before it.
    """
    builders = read_builders(cfg)
    prices = query(
        conn,
        PRICES_SQL,
        {
            "gvkeys": gvkey_list(builders),
            "price_currency": PRICE_CURRENCY,
            "start_date": cfg.wrds.start_date,
        },
    )
    write_parquet(prices, pull_path(cfg, "prices_builders"))
    return [
        f"prices_builders: {len(prices):,} rows, {prices['gvkey'].nunique()} of "
        f"{len(builders)} builders, datadate from {prices['datadate'].min()} "
        f"to {prices['datadate'].max()}"
    ]


# -------------------------------------------------------- builder fundamentals


def run_fundq_builders(conn: Connection, cfg: Config) -> list[str]:
    """Quarterly results of the builders: the query, columns and filters of wrds_pull's fundq.

    Step 26 splits the events into heavy and light borrowers by debt over
    assets, (dlttq + dlcq) / atq. fundq.parquet cannot supply that: it covers
    the sample firms only, and some builders are not among them (the trial
    sample is a random draw, and study firms exclude financial industry
    codes, which is where the data-centre landlords are filed).
    """
    builders = read_builders(cfg)
    fundq = query(conn, FUNDQ_SQL, fundamentals_params(cfg, builders))
    write_parquet(fundq, pull_path(cfg, "fundq_builders"))
    return [
        f"fundq_builders: {len(fundq):,} rows, {fundq['gvkey'].nunique()} of "
        f"{len(builders)} builders, datadate from {fundq['datadate'].min()} "
        f"to {fundq['datadate'].max()}"
    ]


# -------------------------------------------------------------- capex surprises

FISCAL_QUARTER = ["ticker", "fpedats"]


def last_consensus_before_announcement(estimates: pd.DataFrame) -> pd.DataFrame:
    """Keep, for each ticker and fiscal quarter, the last forecast summary before the news.

    Analysts keep revising until the firm reports, so the summary taken just
    before the announcement is what the market expected on the day. A summary
    taken on the announcement day itself is left out (strictly before):
    it may already include forecasts changed after the news.
    """
    before = estimates[estimates["statpers"] < estimates["anndats_act"]]
    # tail(1) takes the last ROW of each group. groupby().last() would instead
    # take the last non-missing value of each column, mixing two rows.
    return before.sort_values("statpers").groupby(FISCAL_QUARTER).tail(1)


def drop_zero_consensus(consensus: pd.DataFrame) -> pd.DataFrame:
    """Drop the quarters whose consensus is zero.

    The surprise divides by the consensus, and dividing by zero has no
    answer. The step prints how many quarters this removes.
    """
    return consensus[consensus["meanest"] != 0]


def capex_surprise(consensus: pd.DataFrame) -> pd.Series:
    """Return how far reported capex was from the consensus, as a share of the consensus.

    +0.10 means the firm spent 10% more than expected. Dividing by the
    absolute value keeps the sign meaning "more than expected" even if a
    consensus were negative.
    """
    return (consensus["actual"] - consensus["meanest"]) / consensus["meanest"].abs()


def capex_events(consensus: pd.DataFrame, link: pd.DataFrame) -> pd.DataFrame:
    """Turn the kept consensus rows into events, one per firm and fiscal quarter.

    `link` says which gvkey each IBES ticker belongs to (columns gvkey, ibtic).
    """
    events = consensus.assign(surprise=capex_surprise(consensus)).rename(
        columns={
            "ticker": "ibes_ticker",
            "anndats_act": "event_date",
            "statpers": "consensus_date",
        }
    )
    # `validate` raises if one IBES ticker were linked to two builders, which
    # would silently turn each of its events into two.
    events = events.merge(
        link.rename(columns={"ibtic": "ibes_ticker"}), on="ibes_ticker", validate="many_to_one"
    )
    return events[
        [
            "gvkey",
            "ibes_ticker",
            "fpedats",
            "event_date",
            "consensus_date",
            "numest",
            "meanest",
            "actual",
            "surprise",
        ]
    ].sort_values(["gvkey", "event_date"])


def run_capex_surprises(conn: Connection, cfg: Config) -> list[str]:
    builders = read_builders(cfg)
    # IBES knows nothing about gvkeys, so first ask Compustat for the
    # builders' IBES tickers (the same query as wrds_pull's ibes_link).
    link = query(conn, IBES_LINK_SQL, {"gvkeys": gvkey_list(builders)})
    estimates = query(
        conn,
        CAPEX_ESTIMATES_SQL,
        {
            "measure": CAPEX_MEASURE,
            "fiscalp": QUARTERLY,
            "tickers": sorted(link["ibtic"].unique()),
        }
        | date_range(cfg),
    )
    consensus = last_consensus_before_announcement(estimates)
    usable = drop_zero_consensus(consensus)
    events = capex_events(usable, link)
    write_parquet(events, pull_path(cfg, "capex_surprises"))

    events_per_year = events.groupby(pd.to_datetime(events["event_date"]).dt.year).size()
    return [
        f"capex_surprises: {len(events):,} events for {events['gvkey'].nunique()} of "
        f"{len(builders)} builders",
        f"  dropped because the consensus was zero (surprise undefined): "
        f"{len(consensus) - len(usable):,}",
        *(f"  {year}: {n_events:,} events" for year, n_events in events_per_year.items()),
    ]


# -------------------------------------------------------------------------- CDS


def average_duplicate_quotes(quotes: pd.DataFrame) -> pd.DataFrame:
    """Return one spread per Markit ticker and day: the mean of that day's rows."""
    return quotes.groupby(["markit_ticker", "date"], as_index=False)["parspread"].mean()


def run_cds_daily(conn: Connection, cfg: Config) -> list[str]:
    """Pull one year's table after another and keep one spread per firm per day.

    Only Markit tickers typed into builders.csv are used. They are read from
    the CSV here, not from builders.parquet, so that confirming a new ticker
    needs a re-run of this step alone.
    """
    confirmed = read_builder_list().dropna(subset=["markit_ticker"])
    builders = read_builders(cfg).merge(
        confirmed[["ticker", "markit_ticker"]], on="ticker", validate="one_to_one"
    )
    params = {
        "markit_tickers": builders["markit_ticker"].tolist(),
        "tenor": CDS_TENOR,
        "tier": CDS_TIER,
        "currency": CDS_CURRENCY,
        "docclause": CDS_DOC_CLAUSE,
    }
    years = range(cfg.wrds.lenders_first_year, cfg.wrds.lenders_last_year + 1)
    quotes = pd.concat(
        [
            query(conn, CDS_SQL_TEMPLATE.format(year=year), params)
            for year in tqdm(years, desc="CDS years", unit="year", leave=False)
        ],
        ignore_index=True,
    )
    cds = average_duplicate_quotes(quotes).merge(
        builders[["gvkey", "markit_ticker"]], on="markit_ticker", validate="many_to_one"
    )[["gvkey", "markit_ticker", "date", "parspread"]]
    write_parquet(cds, pull_path(cfg, "cds_daily"))

    return [
        f"cds_daily: {len(cds):,} firm-days for {cds['gvkey'].nunique()} of "
        f"{len(builders)} builders with a confirmed Markit ticker",
        *coverage_lines(builders, cds, "days"),
    ]


# ------------------------------------------------------------------------ bonds


def parse_volume(volume_text: pd.Series) -> pd.Series:
    """Turn TRACE's trade-size text into dollars of face value.

    "25000" becomes 25,000. A capped size such as "5MM+" becomes the cap
    itself, 5,000,000: the true size is hidden, and the cap is the one
    amount we know was traded. A capped trade therefore weighs less in the
    day's average price than it really did, the same for every bond.
    Any other text makes pd.to_numeric raise, which is what we want.
    """
    is_capped = volume_text.str.endswith(VOLUME_CAP_SUFFIX)
    number = pd.to_numeric(volume_text.str.removesuffix(VOLUME_CAP_SUFFIX))
    return number.where(~is_capped, number * USD_PER_MILLION)


def drop_undone_trades(trades: pd.DataFrame) -> pd.DataFrame:
    """Apply the trade filter: drop cancellations and every report a later one replaces.

    See the comment above TRADE_REPORT for the codes and the evidence.
    """
    pointing = trades[trades["trc_st"].isin(POINTING_STATUSES)]
    # Re-label each cancellation or correction with the number of the report
    # it points at, so that a merge on the report key finds its target.
    undone_keys = (
        pointing[[*BOND_DAY, "orig_msg_seq_nb"]]
        .rename(columns={"orig_msg_seq_nb": "msg_seq_nb"})
        # A pointing report with no number points at nothing. Left in, its
        # empty key would match every trade whose own number is empty.
        .dropna()
        .drop_duplicates()
    )
    # A left merge keeps every trade, and `indicator` adds a column saying
    # whether the trade's key was found among the undone ones ("both").
    marked = trades.merge(undone_keys, on=TRADE_REPORT_KEY, how="left", indicator="undone")
    is_trade = marked["trc_st"].isin(TRADE_STATUSES)
    return marked[is_trade & (marked["undone"] != "both")].drop(columns="undone")


def volume_weighted_prices(trades: pd.DataFrame) -> pd.DataFrame:
    """Return one price per bond per day: the average price, weighted by trade size.

    A plain average would let a tiny retail trade, often at a poor price,
    count as much as a $5 million one. Weighting by size gives the price at
    which most of the money changed hands: sum(price * size) / sum(size).
    """
    sized = trades.assign(volume=parse_volume(trades["ascii_rptd_vol_tx"]))
    sized["price_x_volume"] = sized["rptd_pr"] * sized["volume"]
    daily = sized.groupby(BOND_DAY, as_index=False).agg(
        volume=("volume", "sum"),
        price_x_volume=("price_x_volume", "sum"),
        n_trades=("rptd_pr", "size"),
    )
    daily["vwap"] = daily["price_x_volume"] / daily["volume"]
    return daily[[*BOND_DAY, "vwap", "volume", "n_trades"]]


def keep_long_dated(bond_days: pd.DataFrame) -> pd.DataFrame:
    """Keep the bond-days on which the bond had more than a year left to maturity."""
    cutoff = bond_days["trade_date"] + pd.DateOffset(years=MIN_YEARS_TO_MATURITY)
    return bond_days[bond_days["maturity"] > cutoff]


def fetch_bonds(conn: Connection, cfg: Config, builders: pd.DataFrame) -> pd.DataFrame:
    """The builders' plain bonds: gvkey, cusip_id and maturity."""
    issuers = query(
        conn,
        ISSUER_CUSIPS_SQL,
        {"gvkeys": gvkey_list(builders), "issuer_cusip_length": ISSUER_CUSIP_LENGTH},
    )
    first_day = pd.Timestamp(date_range(cfg)["start_date"])
    bonds = query(
        conn,
        BONDS_SQL,
        {
            "issuer_cusips": sorted(issuers["issuer_cusip"].unique()),
            "coupon_type": FIXED_COUPON,
            "convertible": NOT_CONVERTIBLE,
            "foreign_currency": NOT_FOREIGN_CURRENCY,
            "earliest_maturity": (first_day + pd.DateOffset(years=MIN_YEARS_TO_MATURITY)).date(),
        },
    )
    # `validate` raises if two builders shared an issuer code, which would
    # count each of that issuer's bonds for both.
    bonds = bonds.merge(issuers, on="issuer_cusip", validate="many_to_one")
    return bonds[["gvkey", "cusip_id", "maturity"]]


def run_bond_daily(conn: Connection, cfg: Config) -> list[str]:
    """Pull and clean the trades one builder at a time, then keep long-dated bond-days.

    One builder per query keeps each result small enough for memory (a large
    issuer has millions of trade reports) and loses nothing, because a report
    and the report that undoes it are always for the same bond.
    """
    builders = read_builders(cfg)
    bonds = fetch_bonds(conn, cfg, builders)
    n_reports = n_trades = 0
    daily_prices = []
    firms = tqdm(bonds.groupby("gvkey"), desc="Bond trades", unit="firm", leave=False)
    for _, firm_bonds in firms:
        reports = query(
            conn, TRADES_SQL, {"cusips": firm_bonds["cusip_id"].tolist()} | date_range(cfg)
        )
        trades = drop_undone_trades(reports)
        n_reports += len(reports)
        n_trades += len(trades)
        daily_prices.append(volume_weighted_prices(trades))

    bond_days = pd.concat(daily_prices, ignore_index=True).merge(
        bonds, on="cusip_id", validate="many_to_one"
    )
    # The driver returns dates as plain Python objects; pandas needs its own
    # date type to add a year to one.
    bond_days = bond_days.rename(columns={"trd_exctn_dt": "trade_date"}).astype(
        {"trade_date": "datetime64[ns]", "maturity": "datetime64[ns]"}
    )
    bond_daily = keep_long_dated(bond_days)[
        ["gvkey", "cusip_id", "trade_date", "maturity", "vwap", "volume", "n_trades"]
    ]
    write_parquet(bond_daily, pull_path(cfg, "bond_daily"))

    return [
        f"bond_daily: {bond_daily['cusip_id'].nunique():,} bonds with trades (of "
        f"{len(bonds):,} found in FISD), {len(bond_daily):,} bond-days, "
        f"{bond_daily['gvkey'].nunique()} of {len(builders)} builders",
        f"  trade reports pulled: {n_reports:,}; left after removing cancelled "
        f"and corrected ones: {n_trades:,}",
        *coverage_lines(builders, bond_daily, "bond-days"),
    ]


# ------------------------------------------------------------------------ steps

Step = Callable[[Connection, Config], list[str]]

# Steps run in the order listed here, whatever order they are named on the
# command line. The two lookups come first: every other step reads
# builders.parquet, and cds_daily uses the tickers a person confirmed from
# markit_candidates. bond_daily is last because it is the slowest and the
# first thing the plan would cut.
STEPS: dict[str, Step] = {
    "builders": run_builders,
    "markit_candidates": run_markit_candidates,
    "prices_builders": run_prices_builders,
    "fundq_builders": run_fundq_builders,
    "capex_surprises": run_capex_surprises,
    "cds_daily": run_cds_daily,
    "bond_daily": run_bond_daily,
}


def in_step_order(chosen: list[str]) -> list[str]:
    """Return the chosen step names in the order STEPS lists them."""
    return [name for name in STEPS if name in chosen]


def run_steps(cfg: Config, names: list[str]) -> list[str]:
    """Run the named steps on one WRDS connection and return their summary lines.

    Each step saves its file before the next begins. If a later step fails,
    the earlier files are already on disk and only the rest needs another
    run (and another Duo approval).
    """
    lines: list[str] = []
    with wrds_connection(cfg) as conn:
        for name in tqdm(names, desc="Lender pulls", unit="step"):
            lines += STEPS[name](conn, cfg)
    return lines


def main() -> None:
    parser = argparse.ArgumentParser(description="Pull the lender data for question 3.")
    parser.add_argument(
        "--only",
        nargs="+",
        choices=list(STEPS),
        default=list(STEPS),
        help="the steps to run (default: all of them)",
    )
    args = parser.parse_args()

    # Printed after the progress bars have finished, so the two do not
    # overwrite each other on the terminal.
    for line in run_steps(load_config(), in_step_order(args.only)):
        print(line)


if __name__ == "__main__":
    main()
