"""Pull the parts of earnings calls that mention AI (Step 11 of the execution plan).

Run everything:      python -m src.ingest.wrds_calls
Run some steps:      python -m src.ingest.wrds_calls --only ciq_link call_list
Time a short range:  python -m src.ingest.wrds_calls --only call_passages --months 2024-01 2024-03

Earnings calls are where managers talk about AI more openly than in filings,
so they are a second source for the LLM that judges each firm's AI stage.
The transcripts are S&P Capital IQ's, read through WRDS. Three steps, each
saved under <data_root>/wrds/:

- ciq_link       ciq_link.parquet: which Capital IQ `companyid` belongs to
                 which gvkey (Compustat's permanent company id), and between
                 which dates;
- call_list      call_list.parquet: every earnings call of the sample firms,
                 with no text. A firm that held a call with no AI passage
                 said nothing about AI that quarter, which is a result too
                 (Step 13 labels it `none`), so we need the calls themselves
                 and not only the AI passages;
- call_passages  call_passages/month=YYYY-MM.parquet: the speaker turns that
                 mention AI, one file per calendar month.

Why this is its own file and not three more lines in wrds_pull.py: a pull
there is "one query in, one Parquet file out". call_passages is a loop over
months that writes many files, skips the ones already saved and takes a
--months range, so it does not fit that shape. And the three steps belong
together: each reads the file the step before it saved (call_list needs the
companyids from ciq_link, call_passages the transcripts from call_list), and
all three should share one sign-in. It also keeps a plain `python -m
src.ingest.wrds_pull` from starting a pull that takes hours in the cloud.

Licence rule, stricter here than anywhere else: transcript text is the most
sensitive data in the project. This script prints counts, months and sizes
only. The text goes to the Parquet files and never to the terminal, a log or an
error message, because the AI coding assistant that runs our scripts sees their
terminal output, and WRDS data must never reach it.
"""

import argparse
import time
from collections.abc import Callable
from datetime import date

import pandas as pd
from psycopg2.extensions import connection as Connection
from tqdm import tqdm

from src.common.config import Config, load_config
from src.common.paths import data_path, list_files, move_file, read_parquet, write_parquet
from src.common.wrds import query, wrds_connection
from src.ingest.sec_download import ANY, BYTES_PER_MB, UNFINISHED_SUFFIX
from src.ingest.wrds_pull import gvkey_list, pull_path

# Capital IQ files many kinds of event (shareholder meetings, conference
# talks, ...). This is the exact name of the one we want, as checked on WRDS
# on 20 Nov 2026.
EARNINGS_CALL_EVENT = "Earnings Calls"

# ------------------------------------------------------------- AI term patterns
#
# The server keeps a speaker turn if it matches either pattern below. They
# are the two patterns of src/spark/extract_ai_passages.py (AI_CASED and
# AI_ANYCASE), rewritten for PostgreSQL, so that calls and SEC filings are
# searched for exactly the same terms. tests/test_wrds_calls.py runs both
# versions over the same sentences and fails if they ever disagree.
#
# What had to change: in Python, \b means "word boundary", a place with a
# letter, digit or underscore on one side and none on the other. In
# PostgreSQL \b means the backspace character, and boundaries are written
# as two separate marks:
#   \m  the start of a word (a word character follows, none comes before);
#   \M  the end of a word (a word character comes before, none follows).
# So each \b in front of a term became \m and each \b behind one became \M.
# Everything else, (?:...) groups, [-\w] and \., means the same in both.
#
# Short names that are only AI terms in capitals ("ai" is inside "said").
# Matched with `~`, PostgreSQL's case-sensitive regex operator. "A.I." has
# no \M because it ends in a full stop, which is not a word character.
AI_CASED_PG = r"\m(?:AI|GenAI|LLMs?|GPT[-\w]*)\M|\mA\.I\."
# Longer terms in any capitalisation, matched with `~*`, the case-insensitive
# operator. The leading \m keeps "generative" from matching inside
# "regenerative" and "degenerative". Spaces inside a term are \s+ because
# the Spark job collapses whitespace before matching but the server does not,
# so "artificial\nintelligence" split across a line break must still match.
AI_ANYCASE_PG = (
    r"\m(?:artificial\s+intelligence|machine\s+learning|generative|large\s+language\s+model|"
    r"deep\s+learning|neural\s+network|chatbot|copilot)"
)

# ------------------------------------------------------------------------- SQL

# startdate and enddate say when the companyid stood for that gvkey. A link
# can change when firms merge or split, so a call is matched to a gvkey only
# if its date falls inside the range (see CALL_LIST_SQL).
CIQ_LINK_SQL = """
select companyid, gvkey, startdate, enddate
from ciq.wrds_gvkey
where gvkey = any(%(gvkeys)s)
order by gvkey, companyid, startdate
"""

# The sample firms' earnings calls in a date range, one row per call.
#
# wrds_transcript_detail has one row per transcript VERSION: Capital IQ
# first posts a quick transcript and later replaces it with corrected ones.
# `distinct on (keydevid)` keeps one row per call (keydevid identifies the
# call), namely the first in the `order by`. Sorting each call's versions
# newest first therefore keeps the latest version. transcriptid breaks a tie
# between two versions created at the same moment, so every run picks the
# same one.
#
# The date range and the firm filter are inside this query, not applied
# afterwards, so only our firms' calls leave the database. Dates are
# compared as "from <= date < before" (a half-open range), which works
# whether the column holds a date or a date with a time of day.
#
# This table has no index on companyid or on the date (an index is a sorted
# lookup structure, like the one at the back of a book; without one the
# database must read every row). So this query reads the whole table. That
# is acceptable once, for call_list, but not once per month: see
# CALL_PASSAGES_SQL.
LATEST_CALLS_SQL = """
select distinct on (keydevid)
       companyid, keydevid, transcriptid, mostimportantdateutc::date as call_date
from ciq_transcripts.wrds_transcript_detail
where keydeveventtypename = %(event_type)s
  and companyid = any(%(companyids)s)
  and mostimportantdateutc >= %(from_date)s
  and mostimportantdateutc < %(before_date)s
order by keydevid, transcriptcreationdate_utc desc, transcriptid desc
"""

# `with name as (...)` names a sub-query so the main query can read from it
# like a table. Every call gets the gvkey its companyid stood for on the day
# of the call. An empty startdate or enddate means the link has no limit on
# that side. The gvkey filter is needed again here because a companyid can
# also be linked, in other years, to a firm outside the sample.
CALL_LIST_SQL = (
    "with latest_calls as ("
    + LATEST_CALLS_SQL
    + """)
select link.gvkey, calls.companyid, calls.keydevid, calls.transcriptid, calls.call_date
from latest_calls calls
join ciq.wrds_gvkey link on link.companyid = calls.companyid
where link.gvkey = any(%(gvkeys)s)
  and (link.startdate is null or calls.call_date >= link.startdate)
  and (link.enddate is null or calls.call_date <= link.enddate)
order by link.gvkey, calls.call_date, calls.keydevid
"""
)

# The AI speaker turns of a given list of transcripts. ciqtranscriptcomponent
# has one row per speaker turn and is 65 GB; componentorder is the turn's
# position in the call.
#
# The list comes from call_list.parquet: the latest version of each of our
# firms' calls in one month. The firm filter and the latest-version rule
# were therefore applied when call_list was pulled, and still decide, on the
# server, which rows this query reads. The table has an index on
# transcriptid, so the server jumps straight to those transcripts' turns and
# runs the regex over them alone.
#
# Why not find the month's calls in this query too: measured on 22 Nov 2026,
# doing so took about 185 s per month even for 106 firms, because finding
# them means reading all of wrds_transcript_detail every month (see
# LATEST_CALLS_SQL).
CALL_PASSAGES_SQL = """
select transcriptid, componentorder, componenttext
from ciq_transcripts.ciqtranscriptcomponent
where transcriptid = any(%(transcriptids)s)
  and (componenttext ~ %(ai_cased)s or componenttext ~* %(ai_anycase)s)
order by transcriptid, componentorder
"""

# ---------------------------------------------------------------- column types

# The database driver hands back whatever Python type fits each value, and a
# month with no AI passage has no values to tell a type from at all. Setting
# the types by name gives call_list and every month file the same schema, so
# Step 13 can read them together and join them on transcriptid.
CALL_COLUMN_TYPES = {
    "companyid": "int64",
    "keydevid": "int64",
    "transcriptid": "int64",
    "call_date": "datetime64[ns]",
}
PASSAGE_COLUMN_TYPES = CALL_COLUMN_TYPES | {"componentorder": "int64", "componenttext": "string"}

MONTHLY = "M"  # pandas' name for "one period per calendar month"
MONTH_FILE_PREFIX = "month="
PARQUET_SUFFIX = ".parquet"


# ---------------------------------------------------------------------- months


def parse_month(text: str) -> pd.Period:
    """Turn "2024-03" into a pandas Period, a value that stands for that whole month."""
    return pd.Period(text, freq=MONTHLY)


def configured_months(cfg: Config) -> list[pd.Period]:
    """Return every month the study covers, first and last included."""
    return months_between(
        parse_month(cfg.wrds.calls_first_month), parse_month(cfg.wrds.calls_last_month)
    )


def months_between(first: pd.Period, last: pd.Period) -> list[pd.Period]:
    return list(pd.period_range(first, last, freq=MONTHLY))


def date_range(first: pd.Period, last: pd.Period) -> dict[str, date]:
    """Return the two date parameters of LATEST_CALLS_SQL for the months first..last.

    `before_date` is the first day of the month AFTER `last`. Asking for
    "before 1 March" instead of "up to 28 February" needs no knowledge of
    month lengths and cannot lose a call held late on the last day.
    """
    return {"from_date": first.start_time.date(), "before_date": (last + 1).start_time.date()}


# ----------------------------------------------------------------------- files


def month_path(cfg: Config, month: str) -> str:
    """Return where one month's passages are saved. `month` is e.g. "2024-03", or ANY."""
    return data_path(cfg, "wrds", "call_passages", f"{MONTH_FILE_PREFIX}{month}{PARQUET_SUFFIX}")


def saved_months(cfg: Config) -> set[str]:
    """Return the months whose passages file is already complete, e.g. {"2019-01", ...}."""
    return {
        path.rsplit(MONTH_FILE_PREFIX, maxsplit=1)[1].removesuffix(PARQUET_SUFFIX)
        for path in list_files(month_path(cfg, ANY))
    }


def save_month(passages: pd.DataFrame, path: str) -> None:
    """Write one month's file under a temporary name, then rename it.

    The restart check treats every month=YYYY-MM.parquet as finished. If the
    run were killed halfway through writing one, a broken file with that
    name would be skipped for ever. A file that is renamed only once it is
    complete can never be seen half-written (the same trick as the SEC
    download's shards).
    """
    unfinished_path = path + UNFINISHED_SUFFIX
    write_parquet(passages, unfinished_path)
    move_file(unfinished_path, path)


def read_link(cfg: Config) -> pd.DataFrame:
    """Read the link the ciq_link step saved.

    The two call steps read the file rather than take the DataFrame from the
    step before, so each can be re-run on its own with --only.
    """
    return read_parquet(pull_path(cfg, "ciq_link"))


# --------------------------------------------------------------------- queries


def fetch_ciq_link(conn: Connection, sample: pd.DataFrame) -> pd.DataFrame:
    link = query(conn, CIQ_LINK_SQL, {"gvkeys": gvkey_list(sample)})
    return link.astype({"companyid": CALL_COLUMN_TYPES["companyid"]})


def latest_calls_params(
    link: pd.DataFrame, first: pd.Period, last: pd.Period
) -> dict[str, object]:
    """Return the parameters that LATEST_CALLS_SQL expects."""
    return {
        "event_type": EARNINGS_CALL_EVENT,
        # tolist() gives plain Python ints, which the driver sends as a
        # PostgreSQL array (numpy's own integer type it would not accept).
        "companyids": sorted(link["companyid"].unique().tolist()),
    } | date_range(first, last)


def fetch_call_list(conn: Connection, cfg: Config, link: pd.DataFrame) -> pd.DataFrame:
    """Every earnings call of the linked firms over the whole study period."""
    months = configured_months(cfg)
    params = latest_calls_params(link, months[0], months[-1]) | {"gvkeys": gvkey_list(link)}
    return query(conn, CALL_LIST_SQL, params).astype(CALL_COLUMN_TYPES)


def calls_in_month(calls: pd.DataFrame, month: pd.Period) -> pd.DataFrame:
    """Return the calls of call_list held in one month, one row per transcript.

    call_list can hold a call twice when its companyid links to two of our
    gvkeys, so the gvkey is dropped and the rows de-duplicated here. Step 13
    gets the gvkey back by joining on transcriptid.
    """
    in_month = calls["call_date"].dt.to_period(MONTHLY) == month
    return calls.loc[in_month, list(CALL_COLUMN_TYPES)].drop_duplicates("transcriptid")


def fetch_month_passages(conn: Connection, calls: pd.DataFrame) -> pd.DataFrame:
    """The AI speaker turns of the given calls, with each call's ids and date.

    The query returns only what the 65 GB table knows (transcript, position,
    text). The call's ids and date are already in `calls`, so they are
    merged on here instead of being fetched again.
    """
    params = {
        # tolist() gives plain Python ints, as in latest_calls_params.
        "transcriptids": sorted(calls["transcriptid"].tolist()),
        "ai_cased": AI_CASED_PG,
        "ai_anycase": AI_ANYCASE_PG,
    }
    turns = query(conn, CALL_PASSAGES_SQL, params)
    # An inner merge keeps a call only if it has an AI turn. `validate`
    # raises if a transcript appears twice in `calls`, which would silently
    # double its passages.
    passages = calls.merge(turns, on="transcriptid", how="inner", validate="one_to_many")
    return passages[list(PASSAGE_COLUMN_TYPES)].astype(PASSAGE_COLUMN_TYPES)


# ------------------------------------------------------------------- summaries
# Every line below is built from counts and sizes. No row, name or text.


def link_summary(link: pd.DataFrame, n_sample_firms: int) -> list[str]:
    return [
        f"ciq_link: {len(link):,} rows. {link['gvkey'].nunique():,} of "
        f"{n_sample_firms:,} sample firms have a Capital IQ companyid"
    ]


def call_list_summary(calls: pd.DataFrame) -> list[str]:
    """Calls per year, and how many firms held at least one call."""
    # nunique, not a row count: a call appears twice if its companyid was
    # linked to two sample gvkeys on the day of the call.
    calls_per_year = calls.groupby(calls["call_date"].dt.year)["keydevid"].nunique()
    return [
        f"call_list: {calls['keydevid'].nunique():,} earnings calls, "
        f"{calls['gvkey'].nunique():,} firms with at least one call",
        *(f"  {year}: {n_calls:,} calls" for year, n_calls in calls_per_year.items()),
    ]


def text_bytes(passages: pd.DataFrame) -> int:
    """Return the size of the passages' text in bytes, as stored in UTF-8."""
    return int(passages["componenttext"].str.encode("utf-8").str.len().sum())


def megabytes(n_bytes: int) -> str:
    return f"{n_bytes / BYTES_PER_MB:,.2f} MB"


# ----------------------------------------------------------------------- steps
# Every step has the same three arguments, so run_steps can call any of them:
# the open connection, the settings, and the months to pull. Only
# call_passages uses the months. Each saves its result and returns the lines
# that describe it.


def run_ciq_link(conn: Connection, cfg: Config, months: list[pd.Period]) -> list[str]:
    sample = read_parquet(data_path(cfg, "wrds", "sample_firms.parquet"))
    link = fetch_ciq_link(conn, sample)
    write_parquet(link, pull_path(cfg, "ciq_link"))
    return link_summary(link, len(sample))


def run_call_list(conn: Connection, cfg: Config, months: list[pd.Period]) -> list[str]:
    calls = fetch_call_list(conn, cfg, read_link(cfg))
    write_parquet(calls, pull_path(cfg, "call_list"))
    return call_list_summary(calls)


def run_call_passages(conn: Connection, cfg: Config, months: list[pd.Period]) -> list[str]:
    """Pull the months one after another, skipping those already saved.

    The months run one at a time on the one connection on purpose. Running
    them side by side would need several connections, and every connection
    is a sign-in with a Duo push. The same holds in the cloud, so this loop
    carries over unchanged.

    A month whose query fails raises and stops the run: there is no retry,
    because reconnecting is another Duo push. Nothing is lost, since each
    month is saved as soon as it arrives and the next run skips it. That is
    what makes a run of several hours safe to restart.
    """
    calls = read_parquet(pull_path(cfg, "call_list"))
    already_saved = saved_months(cfg)
    lines = ["call_passages:"]
    total_passages = total_bytes = 0

    progress = tqdm(months, desc="Call passages", unit="month")
    for month in progress:
        if str(month) in already_saved:
            lines.append(f"  {month}: already saved, skipped")
            continue
        started = time.monotonic()
        passages = fetch_month_passages(conn, calls_in_month(calls, month))
        save_month(passages, month_path(cfg, str(month)))
        elapsed_seconds = time.monotonic() - started

        n_bytes = text_bytes(passages)
        total_passages += len(passages)
        total_bytes += n_bytes
        progress.set_postfix(passages=f"{total_passages:,}", text=megabytes(total_bytes))
        lines.append(
            f"  {month}: {len(passages):,} passages, {megabytes(n_bytes)}, {elapsed_seconds:,.0f} s"
        )

    lines.append(f"  pulled in this run: {total_passages:,} passages, {megabytes(total_bytes)}")
    return lines


Step = Callable[[Connection, Config, list[pd.Period]], list[str]]

# Steps run in the order listed here, whatever order they are named on the
# command line, because each step reads the file the one before it saved.
STEPS: dict[str, Step] = {
    "ciq_link": run_ciq_link,
    "call_list": run_call_list,
    "call_passages": run_call_passages,
}


def run_steps(cfg: Config, names: list[str], months: list[pd.Period]) -> list[str]:
    """Run the named steps on one WRDS connection and return their summary lines."""
    lines: list[str] = []
    with wrds_connection(cfg) as conn:
        for name in names:
            lines += STEPS[name](conn, cfg, months)
    return lines


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Pull earnings call passages that mention AI.")
    parser.add_argument(
        "--only",
        nargs="+",
        choices=list(STEPS),
        default=list(STEPS),
        help="the steps to run (default: all of them)",
    )
    parser.add_argument(
        "--months",
        nargs=2,
        type=parse_month,
        metavar=("FIRST", "LAST"),
        help="pull call_passages for these months only, both included, e.g. 2024-01 2024-03 "
        "(default: the whole period in the config file). call_list always covers the whole period",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    cfg = load_config()
    months = months_between(*args.months) if args.months else configured_months(cfg)
    names = [name for name in STEPS if name in args.only]

    # Printed after the progress bar has finished, so the two do not overwrite
    # each other on the terminal.
    for line in run_steps(cfg, names, months):
        print(line)


if __name__ == "__main__":
    main()
