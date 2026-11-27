"""Build the labelling units the LLM reads, and the firm-quarters they belong to (Step 13).

Run with:  python -m src.llm.build_units
(after `python -m src.spark.extract_ai_passages` and `python -m src.ingest.wrds_calls`)

The LLM labels how far each firm has got with AI per calendar quarter: it
talks about AI, is testing it, or is using it. It does not read a whole
firm-quarter at once. It reads one short unit of AI text at a time:

- "sec"   one AI passage of a 10-K or 10-Q filing, as the Spark job wrote it
          (already at most llm.unit_char_cap characters);
- "call"  one AI speaker turn of an earnings call, pulled from WRDS. A turn
          longer than llm.unit_char_cap is split into pieces at sentence ends.

Why units and not one document per firm-quarter: a firm-quarter's AI text is
often far longer than the LLM should read in one request, so a capped
document dropped its later text, which is often the most concrete evidence
("we now run this model in production"). Labelling every unit loses nothing.

A unit must itself mention AI. Splitting a long Spark window or a long call
turn can leave a piece that holds only neighbouring sentences, with no AI
term in it (1,671 of 11,644 units in the trial). Such a piece has nothing
for the LLM to judge, so it is dropped: it would only cost an LLM request,
and in the Step 18 accuracy sample it would add easy cases that make the
LLM look better than it is. Dropping it never changes a firm-quarter's
stage, because the piece holding the AI sentence is still there.
Step 20 then gives each firm-quarter the highest stage found among its units,
which is the labelling rule "pick the highest stage with explicit evidence".

The firm-quarter table says which firm-quarters exist. Three kinds:

1. It had a filing (or a call) with AI text: n_units > 0, and the LLM labels
   its units.
2. It had a filing (or a call) but none of it mentioned AI: n_units = 0 and
   stage_prefilled = "none". Saying nothing about AI is a result, so it
   needs no LLM call.
3. It had no filing (or no call) at all: no row. Without a document we know
   nothing, which is not the same as knowing the firm said nothing.

It writes, under <data_root>/derived/:

- units.parquet          one row per unit: unit_id, gvkey, quarter, source,
                         text, n_chars, truncated, and the ids that lead back
                         to the source (accession and para_id for a filing;
                         transcriptid, componentorder and piece for a call);
- firm_quarters.parquet  one row per (gvkey, quarter, source) with a filing
                         or call: n_units and stage_prefilled.

Licence rule: call text comes from WRDS, so this script prints counts and sizes
only. No text, and no single firm's row, reaches the terminal, because the AI
coding assistant that runs our scripts sees their terminal output, and WRDS
data must never reach it.
"""

import re

import pandas as pd

from src.analysis.panel import calendar_quarter
from src.common.chunking import pack_pieces
from src.common.config import load_config
from src.common.paths import data_path, read_parquet, read_parquet_files, write_parquet
from src.ingest.sec_download import ANY
from src.ingest.wrds_calls import month_path
from src.ingest.wrds_pull import pull_path
from src.spark.extract_ai_passages import filing_counts_path, mentions_ai, passages_path

SOURCE_SEC = "sec"
SOURCE_CALL = "call"

# The label given without the LLM to a firm-quarter with no AI text.
STAGE_NONE = "none"

FIRM_QUARTER = ["gvkey", "quarter"]
UNIT_KEY = [*FIRM_QUARTER, "source"]

# Reading order inside one firm-quarter. The date comes first so that units
# are numbered forward in time. The id after it breaks the tie between two
# filings (or two calls) on the same day, and the position within the filing
# or call comes last. Every column is needed for the numbering to be the same
# on every run: sorting on the date alone would leave same-day filings in
# whatever order the files happened to be read, and unit ids would change.
SEC_ORDER = ["filed_date", "accession", "para_id"]
CALL_ORDER = ["call_date", "keydevid", "componentorder", "piece"]

# The ids that lead from a unit back to its source text.
SEC_TRACE = ["accession", "para_id"]
CALL_TURN = ["transcriptid", "componentorder"]
CALL_TRACE = [*CALL_TURN, "piece"]

# One sentence plus the whitespace after it. The lazy ".+?" stops at the
# first ".", "!" or "?" that is followed by whitespace, and "\s+" takes all
# of that whitespace, so the next sentence starts on a letter. "\Z" (end of
# the text) catches a last sentence with no full stop. DOTALL lets "." match
# a line break, since turns often contain them. Together the matches cover
# every character of the turn, so joining them with "" gives the turn back
# exactly: splitting can never lose text.
#
# The rule is simple on purpose. It also splits after abbreviations such as
# "U.S. ", which only matters if a piece happens to end there; the LLM still
# reads the whole sentence, just across two neighbouring pieces.
SENTENCE = re.compile(r".+?(?:[.!?]\s+|\Z)", re.DOTALL)
# Each sentence keeps its own trailing whitespace, so nothing goes between them.
SENTENCE_JOINER = ""

UNIT_COLUMNS = [
    "unit_id",
    *UNIT_KEY,
    "text",
    "n_chars",
    "truncated",
    *SEC_TRACE,
    *CALL_TRACE,
]
FIRM_QUARTER_COLUMNS = [*UNIT_KEY, "n_units", "stage_prefilled"]

# The type of every unit column after the two sources are stacked. A filing
# unit has no transcriptid and a call unit no accession, so pandas would
# otherwise fill those gaps with NaN and turn the id columns into floats.
# "Int64" (capital I) is pandas' whole-number type that allows a missing
# value (<NA>); "string" is its text type, saved to Parquet as text.
UNIT_COLUMN_TYPES = {
    "text": "string",
    "truncated": "bool",
    "accession": "string",
    "para_id": "Int64",
    "transcriptid": "Int64",
    "componentorder": "Int64",
    "piece": "Int64",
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
# Each source function returns two frames, so one function (source_tables)
# can number the units and count them for both sources:
#
# - firm_quarters  gvkey, quarter: every firm-quarter with a filing (or call),
#                  whether or not it mentioned AI;
# - units          gvkey, quarter, text, truncated and the source's trace
#                  ids, already sorted into reading order.


def sec_inputs(
    passages: pd.DataFrame, filing_counts: pd.DataFrame, firms: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Put the SEC filings and their AI passages on gvkey and calendar quarter.

    Each Spark passage is already a unit: Spark cut it to llm.unit_char_cap.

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
    units = ordered[[*FIRM_QUARTER, "text", "truncated", *SEC_TRACE]]
    return firm_quarters[FIRM_QUARTER].drop_duplicates(), units


def sentences(text: str) -> list[str]:
    """Split a turn into sentences that, joined with "", give back the turn exactly."""
    return SENTENCE.findall(text)


def turn_pieces(turns: pd.DataFrame, char_cap: int) -> pd.DataFrame:
    """Split each speaker turn into pieces of at most `char_cap` characters.

    A turn is packed sentence by sentence with pack_pieces, the same packer
    the Spark job uses for filing paragraphs, so a piece ends at a sentence
    end. A turn within the cap comes back as one piece. Only a single
    sentence longer than the cap is cut (truncated = True), as Spark does
    with an oversized paragraph.

    Returns one row per piece, with the turn's other columns, `piece` (0 for
    the first piece of a turn, 1 for the next, ...), text and truncated.
    """
    chunks = turns["componenttext"].map(
        lambda text: pack_pieces(sentences(text), char_cap, SENTENCE_JOINER)
    )
    # explode turns a row holding a list of N chunks into N rows, in order.
    pieces = turns.drop(columns="componenttext").assign(chunk=chunks)
    pieces = pieces.explode("chunk", ignore_index=True)
    return pieces.assign(
        piece=pieces.groupby(CALL_TURN).cumcount(),
        text=[chunk.text for chunk in pieces["chunk"]],
        truncated=[chunk.truncated for chunk in pieces["chunk"]],
    ).drop(columns="chunk")


def call_inputs(
    call_list: pd.DataFrame,
    call_passages: pd.DataFrame,
    sample_firms: pd.DataFrame,
    char_cap: int,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Put the earnings calls and the pieces of their AI turns on gvkey and calendar quarter.

    Turns are split before the gvkey join, so each turn is split once and
    a turn shared by two firms gives both the very same pieces.

    The month files of call_passages have no gvkey: one call can belong to
    two gvkeys (a Capital IQ company linked to two Compustat firms), so
    wrds_calls.py saved each call once and left the gvkey to this join. A
    many-to-many join on transcriptid gives such a call's pieces to both
    firms, which is what we want: both firms held that call.
    """
    calls = call_list[call_list["gvkey"].isin(sample_firms["gvkey"])]
    firm_quarters = calls.assign(quarter=quarter_label(calls["call_date"]))

    pieces = turn_pieces(call_passages, char_cap)
    with_firm = pieces.merge(
        calls[["transcriptid", "gvkey"]], on="transcriptid", validate="many_to_many"
    )
    with_firm = with_firm.assign(quarter=quarter_label(with_firm["call_date"]))
    ordered = with_firm.sort_values([*FIRM_QUARTER, *CALL_ORDER])
    units = ordered[[*FIRM_QUARTER, "text", "truncated", *CALL_TRACE]]
    return firm_quarters[FIRM_QUARTER].drop_duplicates(), units


# ------------------------------------------------------------------- the tables


def unit_ids(units: pd.DataFrame) -> pd.Series:
    """Return ids such as "001690_2023Q4_call_3": readable, and the same on every run.

    The last part numbers a firm-quarter's units of one source from 0, in
    reading order (`units` must already be sorted that way). The id is
    built from what defines the unit, never from a row number of the whole
    table, so a label saved by the LLM run still matches its unit after
    units.parquet is rebuilt from the same inputs.
    """
    number = units.groupby(FIRM_QUARTER).cumcount().astype(str)
    return units["gvkey"] + "_" + units["quarter"] + "_" + units["source"] + "_" + number


def firm_quarter_counts(firm_quarters: pd.DataFrame, units: pd.DataFrame) -> pd.DataFrame:
    """Return each firm-quarter with its number of units, prefilling `none` where it is 0.

    A left join from firm_quarters keeps every firm-quarter with a filing
    (or call). One without AI text has no units, so the join leaves its
    count empty; that empty count really is 0, so it is filled with 0.
    """
    n_units = units.groupby(FIRM_QUARTER).size().rename("n_units")
    counted = firm_quarters.join(n_units, on=FIRM_QUARTER)
    counted["n_units"] = counted["n_units"].fillna(0).astype("int64")
    has_no_ai = counted["n_units"] == 0
    counted["stage_prefilled"] = has_no_ai.map({True: STAGE_NONE, False: pd.NA}).astype("string")
    return counted


def with_ai_term(units: pd.DataFrame) -> pd.DataFrame:
    """Keep only the units whose own text has an AI term (see the module docstring).

    Uses the same patterns as the Spark extract and the WRDS call pull, so
    "mentions AI" means one thing everywhere in the project.
    """
    # astype(bool): on a source with no units, map() returns an empty column of
    # type object, which pandas would read as a list of column names to keep.
    return units[units["text"].map(mentions_ai).astype(bool)]


def source_tables(
    firm_quarters: pd.DataFrame, units: pd.DataFrame, source: str
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Number one source's units and count them per firm-quarter.

    Units without an AI term are dropped before numbering, so the ids of a
    firm-quarter run 0, 1, 2, ... with no gaps.
    """
    units = with_ai_term(units).assign(source=source)
    units = units.assign(unit_id=unit_ids(units))
    counted = firm_quarter_counts(firm_quarters, units).assign(source=source)
    return units, counted


def build_units(
    sec: tuple[pd.DataFrame, pd.DataFrame], calls: tuple[pd.DataFrame, pd.DataFrame]
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (units, firm_quarters) for both sources.

    `sec` and `calls` are the (firm_quarters, units) pairs from sec_inputs
    and call_inputs. This function needs no files, so the tests call it with
    made-up frames.

    Both tables are sorted by gvkey, quarter and source. The sort is
    "stable": rows that tie on those columns keep their order, so the units
    of one firm-quarter stay in reading order.
    """
    sec_units, sec_quarters = source_tables(*sec, SOURCE_SEC)
    call_units, call_quarters = source_tables(*calls, SOURCE_CALL)

    units = pd.concat([sec_units, call_units], ignore_index=True).astype(UNIT_COLUMN_TYPES)
    # Counted once the text column has its text type, so this also works on
    # a source with no units at all (as in tests with no filings or no calls).
    units["n_chars"] = units["text"].str.len().astype("int64")
    units = units[UNIT_COLUMNS]
    firm_quarters = pd.concat([sec_quarters, call_quarters], ignore_index=True)
    return (
        units.sort_values(UNIT_KEY, kind="stable", ignore_index=True),
        firm_quarters[FIRM_QUARTER_COLUMNS].sort_values(UNIT_KEY, ignore_index=True),
    )


# --------------------------------------------------------------------- summary
# Counts and sizes only. No text and no single firm's row (licence rule).


def year_of(quarters: pd.Series) -> pd.Series:
    return quarters.str[:4].rename("year")


def units_by_year(units: pd.DataFrame) -> pd.DataFrame:
    """Count units per year and source: the number of LLM requests."""
    return pd.crosstab(year_of(units["quarter"]), units["source"], margins=True)


def firm_quarters_by_year(firm_quarters: pd.DataFrame) -> pd.DataFrame:
    """Count firm-quarters per year and source, split into "needs LLM" and "prefilled none"."""
    kind = firm_quarters["stage_prefilled"].map({STAGE_NONE: PREFILLED_NONE}).fillna(NEEDS_LLM)
    return pd.crosstab(
        year_of(firm_quarters["quarter"]),
        [firm_quarters["source"], kind.rename("kind")],
        margins=True,
    )


def size_summary(units: pd.DataFrame) -> pd.DataFrame:
    """Per source and in all: how many units, how many characters, and how long they are."""
    by_source = units.groupby("source")["n_chars"]
    sizes = pd.DataFrame(
        {
            "units": by_source.size(),
            "total_chars": by_source.sum(),
            "median_n_chars": by_source.quantile(MEDIAN),
            "p95_n_chars": by_source.quantile(PERCENTILE_95),
        }
    )
    sizes.loc["all"] = [
        len(units),
        units["n_chars"].sum(),
        units["n_chars"].quantile(MEDIAN),
        units["n_chars"].quantile(PERCENTILE_95),
    ]
    return sizes


def call_split_counts(units: pd.DataFrame) -> dict[str, int]:
    """Count the call turns that were split and the sentences that were cut.

    A turn shared by two firms appears once per firm in `units`, so the
    counts are taken over distinct turns and pieces, not over units.
    """
    pieces = units[units["source"] == SOURCE_CALL].drop_duplicates(CALL_TRACE)
    pieces_per_turn = pieces.groupby(CALL_TURN).size()
    return {
        "distinct AI turns": len(pieces_per_turn),
        "turns split into 2 or more pieces": int((pieces_per_turn > 1).sum()),
        "distinct pieces": len(pieces),
        "sentences longer than the cap, cut": int(pieces["truncated"].sum()),
    }


def print_summary(
    units: pd.DataFrame, firm_quarters: pd.DataFrame, char_cap: int, n_dropped: int
) -> None:
    print(f"Units: {len(units):,} (cap {char_cap:,} characters each)")
    print(f"Pieces dropped for having no AI term of their own: {n_dropped:,}")
    print("\nUnits by year and source (one LLM request each):")
    print(units_by_year(units).to_string())
    print("\nUnit sizes in characters:")
    print(size_summary(units).to_string(float_format="{:,.0f}".format))
    print("\nCall turns:")
    for name, count in call_split_counts(units).items():
        print(f"  {name}: {count:,}")
    sec_cut = units.loc[units["source"] == SOURCE_SEC, "truncated"].sum()
    print(f"  (for comparison, SEC passages cut by Spark: {sec_cut:,})")
    print(f"\nFirm-quarters: {len(firm_quarters):,}")
    print(firm_quarters_by_year(firm_quarters).to_string())


# ------------------------------------------------------------------------ main


def main() -> None:
    cfg = load_config()
    char_cap = cfg.llm.unit_char_cap
    sample_firms = read_parquet(data_path(cfg, "wrds", "sample_firms.parquet"))
    study_firms = read_parquet(data_path(cfg, "wrds", "study_firms.parquet"))
    firms = sample_firm_ciks(study_firms, sample_firms)

    # Spark writes each table as a folder of part-NNNNN files.
    sec = sec_inputs(
        read_parquet_files(
            f"{passages_path(cfg)}/*.parquet", columns=["cik", *SEC_ORDER, "text", "truncated"]
        ),
        read_parquet_files(f"{filing_counts_path(cfg)}/*.parquet"),
        firms,
    )
    calls = call_inputs(
        read_parquet(pull_path(cfg, "call_list")),
        read_parquet_files(
            month_path(cfg, ANY),
            columns=[*CALL_TURN, "call_date", "keydevid", "componenttext"],
        ),
        sample_firms,
        char_cap,
    )

    units, firm_quarters = build_units(sec, calls)
    n_candidates = len(sec[1]) + len(calls[1])
    print_summary(units, firm_quarters, char_cap, n_candidates - len(units))
    write_parquet(units, data_path(cfg, "derived", "units.parquet"))
    write_parquet(firm_quarters, data_path(cfg, "derived", "firm_quarters.parquet"))


if __name__ == "__main__":
    main()
