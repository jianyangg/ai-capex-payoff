"""Build one document per firm, calendar quarter and source for the LLM (Step 13).

Run with:  python -m src.llm.build_docs
(after `python -m src.spark.extract_ai_passages` and `python -m src.ingest.wrds_calls`)

The LLM labels each firm's AI stage per calendar quarter (talks about AI,
testing it, or using it). It reads one document at a time, so a document must
hold all the AI text that one firm wrote in one quarter in one source:

- "sec"   the AI passages of its 10-K and 10-Q filings, found by the Spark job;
- "call"  the AI speaker turns of its earnings calls, pulled from WRDS.

Three kinds of firm-quarter, and what each becomes:

1. It had a filing (or a call) with AI text: one row whose text is that AI
   text, joined in reading order and capped at llm.doc_char_cap characters.
   The LLM labels it.
2. It had a filing (or a call) but none of it mentioned AI: one row with no
   text and stage_prefilled = "none". Saying nothing about AI is a result,
   so it needs no LLM call.
3. It had no filing (or no call) at all: no row. Without a document we know
   nothing, which is not the same as knowing the firm said nothing.

It writes <data_root>/derived/docs.parquet.

Licence rule: call text comes from WRDS, so this script prints counts and
sizes only. No text, and no single firm's row, reaches the terminal, because
terminal output may be read by an AI assistant.
"""

import pandas as pd

from src.analysis.panel import calendar_quarter
from src.common.config import load_config
from src.common.paths import data_path, read_parquet, read_parquet_files, write_parquet
from src.ingest.sec_download import ANY
from src.ingest.wrds_calls import month_path
from src.ingest.wrds_pull import pull_path
from src.spark.extract_ai_passages import filing_counts_path, passages_path

SOURCE_SEC = "sec"
SOURCE_CALL = "call"

# The label given without the LLM to a firm-quarter with no AI text.
STAGE_NONE = "none"

# Passages are separated by a blank line, so the LLM sees where one ends and
# the next begins (they can come from different filings or speakers).
PASSAGE_SEPARATOR = "\n\n"

FIRM_QUARTER = ["gvkey", "quarter"]

# Reading order inside one firm-quarter. The date comes first so that the
# document reads forward in time. The id after it breaks the tie between two
# filings (or two calls) on the same day, and the position within the
# filing or call comes last. Every column is needed for the order to be the
# same on every run: sorting on the date alone would leave same-day
# documents in whatever order the files happened to be read.
SEC_ORDER = ["filed_date", "accession", "para_id"]
CALL_ORDER = ["call_date", "keydevid", "componentorder"]

OUTPUT_COLUMNS = [
    "doc_id",
    "gvkey",
    "quarter",
    "source",
    "text",
    "n_passages",
    "n_chars",
    "truncated",
    "stage_prefilled",
]

# The type of every column that is not an id, set once so that both sources
# and both kinds of row (AI documents and none rows) come out the same.
# "string" is pandas' own text type: unlike plain Python objects it marks a
# missing value as missing (<NA>) and is saved to Parquet as a text column.
# The counts are plain int64 and bool, because no document lacks them.
DOCUMENT_COLUMN_TYPES = {
    "text": "string",
    "n_passages": "int64",
    "n_chars": "int64",
    "n_chars_uncapped": "int64",
    "truncated": "bool",
    "stage_prefilled": "string",
}

# For the printed size summary.
MEDIAN = 0.5
PERCENTILE_95 = 0.95
NEEDS_LLM = "needs LLM"
PREFILLED_NONE = "prefilled none"


# ------------------------------------------------------------------- the firms


def sample_firm_ciks(study_firms: pd.DataFrame, sample_firms: pd.DataFrame) -> pd.DataFrame:
    """Return the gvkey and CIK of each firm this run covers.

    The SEC knows a firm by its CIK and the WRDS data by its gvkey, so this
    table is the bridge between them. Compustat stores the CIK as text with
    leading zeros ("0000789019") while the Spark job reads it from the SEC
    index as a number (789019). Both sides are made integers, or the join
    would match nothing.
    """
    firms = study_firms[["gvkey", "cik"]].merge(
        sample_firms[["gvkey"]], on="gvkey", validate="one_to_one"
    )
    return firms.astype({"cik": "int64"})


def quarter_label(dates: pd.Series) -> pd.Series:
    """Return each date's calendar quarter as text, e.g. "2023-11-02" -> "2023Q4".

    Text rather than a pandas Period because Parquet has no quarter type.
    Text in this form still sorts in time order.
    """
    return calendar_quarter(dates).astype(str)


# --------------------------------------------------------------------- sources
# Each source function returns two frames with the same columns for both
# sources, so one function (source_documents) can build the documents:
#
# - firm_quarters  gvkey, quarter: every firm-quarter with a filing (or call),
#                  whether or not it mentioned AI;
# - passages       gvkey, quarter, text: the AI passages, already sorted
#                  into reading order.


def sec_inputs(
    passages: pd.DataFrame, filing_counts: pd.DataFrame, firms: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Put the SEC filings and their AI passages on gvkey and calendar quarter.

    The quarter is that of the filing date, not of the period the filing
    reports on: a 10-K filed in February 2024 is what the firm told the
    market in 2024 Q1, and the LLM's labels are compared with other things
    that happen in calendar time.

    The inner joins keep only the firms of this run (`firms`).
    """
    on_firm = {"on": "cik", "validate": "many_to_one"}
    filings = filing_counts.astype({"cik": "int64"}).merge(firms, **on_firm)
    firm_quarters = filings.assign(quarter=quarter_label(filings["filed_date"]))

    with_firm = passages.astype({"cik": "int64"}).merge(firms, **on_firm)
    with_firm = with_firm.assign(quarter=quarter_label(with_firm["filed_date"]))
    ordered = with_firm.sort_values([*FIRM_QUARTER, *SEC_ORDER])
    return firm_quarters[FIRM_QUARTER].drop_duplicates(), ordered[[*FIRM_QUARTER, "text"]]


def call_inputs(
    call_list: pd.DataFrame, call_passages: pd.DataFrame, sample_firms: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Put the earnings calls and their AI speaker turns on gvkey and calendar quarter.

    The month files of call_passages have no gvkey: one call can belong to
    two gvkeys (a Capital IQ company linked to two Compustat firms), so
    wrds_calls.py saved each call once and left the gvkey to this join. A
    many-to-many join on transcriptid gives such a call's turns to both
    firms, which is what we want: both firms held that call.
    """
    calls = call_list[call_list["gvkey"].isin(sample_firms["gvkey"])]
    firm_quarters = calls.assign(quarter=quarter_label(calls["call_date"]))

    with_firm = call_passages.merge(
        calls[["transcriptid", "gvkey"]], on="transcriptid", validate="many_to_many"
    )
    with_firm = with_firm.assign(quarter=quarter_label(with_firm["call_date"]))
    ordered = with_firm.sort_values([*FIRM_QUARTER, *CALL_ORDER]).rename(
        columns={"componenttext": "text"}
    )
    return firm_quarters[FIRM_QUARTER].drop_duplicates(), ordered[[*FIRM_QUARTER, "text"]]


# ------------------------------------------------------------------- documents


def capped_documents(passages: pd.DataFrame, char_cap: int) -> pd.DataFrame:
    """Join each firm-quarter's passages into one text of at most `char_cap` characters.

    `passages` must already be in reading order. The cap cuts between two
    passages whenever it can: a passage is kept only if it ends within the
    cap, so the LLM never reads half a sentence. The one exception is a
    firm-quarter whose first passage is longer than the cap on its own;
    keeping nothing would leave an empty document, so that passage is cut
    at the cap instead.

    How it works without a Python loop: a running total (cumsum) of each
    passage's length plus one separator gives the character at which that
    passage would end in the full, uncapped text. Passages ending within the
    cap are kept. Because the running total only grows, every passage after
    the first one that does not fit is dropped too.

    Returns one row per firm-quarter with text, n_passages (passages in the
    text), n_chars (length of the text), truncated, and n_chars_uncapped
    (the length the text would have had without the cap).
    """
    by_firm_quarter = [passages["gvkey"], passages["quarter"]]
    separator_chars = len(PASSAGE_SEPARATOR)
    ends_at = (passages["text"].str.len() + separator_chars).groupby(
        by_firm_quarter
    ).cumsum() - separator_chars
    is_first = passages.groupby(FIRM_QUARTER).cumcount() == 0

    kept = passages[(ends_at <= char_cap) | is_first]
    # Only the oversized first passage is longer than the cap; slicing leaves
    # every other passage as it is.
    kept = kept.assign(text=kept["text"].str.slice(stop=char_cap))
    documents = kept.groupby(FIRM_QUARTER).agg(
        text=("text", PASSAGE_SEPARATOR.join), n_passages=("text", "size")
    )
    documents["n_chars"] = documents["text"].str.len()
    documents["n_chars_uncapped"] = ends_at.groupby(by_firm_quarter).max()
    documents["truncated"] = documents["n_chars_uncapped"] > char_cap
    return documents.reset_index()


def none_documents(firm_quarters: pd.DataFrame, documents: pd.DataFrame) -> pd.DataFrame:
    """Return a no-text row for each firm-quarter that has no AI document.

    An anti-join: keep the firm-quarters of `firm_quarters` that do not
    appear in `documents`. Built this way round, every document is kept
    whatever happens here; this function can only add rows.
    """
    flagged = firm_quarters.merge(
        documents[FIRM_QUARTER], on=FIRM_QUARTER, how="left", indicator=True
    )
    no_ai = flagged.loc[flagged["_merge"] == "left_only", FIRM_QUARTER]
    return no_ai.assign(
        text=None,
        n_passages=0,
        n_chars=0,
        n_chars_uncapped=0,
        truncated=False,
        stage_prefilled=STAGE_NONE,
    )


def doc_ids(documents: pd.DataFrame) -> pd.Series:
    """Return ids such as "001690_2023Q4_sec": readable, and the same on every run.

    The id is built from the three things that define a document, never from
    a row number, so a label saved by the LLM run still matches its document
    after docs.parquet is rebuilt.
    """
    return documents["gvkey"] + "_" + documents["quarter"] + "_" + documents["source"]


def source_documents(
    firm_quarters: pd.DataFrame, passages: pd.DataFrame, source: str, char_cap: int
) -> pd.DataFrame:
    """Return every document of one source: AI documents plus prefilled `none` rows."""
    with_ai = capped_documents(passages, char_cap).assign(stage_prefilled=None)
    # Each half has one column that is empty throughout (stage_prefilled in
    # with_ai, text in the none rows). Giving both halves the same types
    # first means the combined column's type is chosen by us, not guessed by
    # pandas from whichever half happens to have values.
    halves = [
        frame.astype(DOCUMENT_COLUMN_TYPES)
        for frame in [with_ai, none_documents(firm_quarters, with_ai)]
    ]
    documents = pd.concat(halves, ignore_index=True)
    documents["source"] = source
    documents["doc_id"] = doc_ids(documents)
    return documents


def build_docs(
    sec: tuple[pd.DataFrame, pd.DataFrame],
    calls: tuple[pd.DataFrame, pd.DataFrame],
    char_cap: int,
) -> pd.DataFrame:
    """Return the documents of both sources, one row per (gvkey, quarter, source).

    `sec` and `calls` are the (firm_quarters, passages) pairs from sec_inputs
    and call_inputs. This function needs no files, so the tests call it with
    made-up frames. The result keeps n_chars_uncapped for the printed
    summary; main() leaves it out of the saved file.
    """
    documents = pd.concat(
        [
            source_documents(*sec, SOURCE_SEC, char_cap),
            source_documents(*calls, SOURCE_CALL, char_cap),
        ],
        ignore_index=True,
    )
    return documents.sort_values("doc_id", ignore_index=True)


# --------------------------------------------------------------------- summary
# Counts and sizes only. No text and no single firm's row (licence rule).


def workload_by_year(documents: pd.DataFrame) -> pd.DataFrame:
    """Count documents per year and source, split into "needs LLM" and "prefilled none"."""
    kind = documents["stage_prefilled"].map({STAGE_NONE: PREFILLED_NONE}).fillna(NEEDS_LLM)
    year = documents["quarter"].str[:4].rename("year")
    return pd.crosstab(year, [documents["source"], kind.rename("kind")], margins=True)


def size_summary(documents: pd.DataFrame, char_cap: int) -> pd.DataFrame:
    """Per source, how big the documents the LLM will read are, and how many were capped."""
    needs_llm = documents[documents["stage_prefilled"].isna()]
    dropped = needs_llm["n_chars_uncapped"] - needs_llm["n_chars"]
    by_source = needs_llm.assign(chars_dropped=dropped).groupby("source")
    return pd.DataFrame(
        {
            "documents": by_source.size(),
            f"truncated_at_{char_cap}": by_source["truncated"].sum(),
            "chars_dropped": by_source["chars_dropped"].sum(),
            "median_n_chars": by_source["n_chars"].quantile(MEDIAN),
            "p95_n_chars": by_source["n_chars"].quantile(PERCENTILE_95),
        }
    )


def print_summary(documents: pd.DataFrame, char_cap: int) -> None:
    print(f"Documents: {len(documents):,}")
    print("\nDocuments by year and source:")
    print(workload_by_year(documents).to_string())
    print(f"\nSize of the documents that need the LLM (cap {char_cap:,} characters):")
    print(size_summary(documents, char_cap).to_string())


# ------------------------------------------------------------------------ main


def main() -> None:
    cfg = load_config()
    sample_firms = read_parquet(data_path(cfg, "wrds", "sample_firms.parquet"))
    study_firms = read_parquet(data_path(cfg, "wrds", "study_firms.parquet"))
    firms = sample_firm_ciks(study_firms, sample_firms)

    # Spark writes each table as a folder of part-NNNNN files.
    sec = sec_inputs(
        read_parquet_files(f"{passages_path(cfg)}/*.parquet", columns=["cik", *SEC_ORDER, "text"]),
        read_parquet_files(f"{filing_counts_path(cfg)}/*.parquet"),
        firms,
    )
    calls = call_inputs(
        read_parquet(pull_path(cfg, "call_list")),
        read_parquet_files(
            month_path(cfg, ANY), columns=["transcriptid", *CALL_ORDER, "componenttext"]
        ),
        sample_firms,
    )

    documents = build_docs(sec, calls, cfg.llm.doc_char_cap)
    print_summary(documents, cfg.llm.doc_char_cap)
    write_parquet(documents[OUTPUT_COLUMNS], data_path(cfg, "derived", "docs.parquet"))


if __name__ == "__main__":
    main()
