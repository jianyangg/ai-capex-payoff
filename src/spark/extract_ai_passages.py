"""Pull the passages that mention AI out of every SEC filing (Step 8 of the execution plan).

Run with:  python -m src.spark.extract_ai_passages

It reads the shards <data_root>/raw/sec/year=YYYY/part-NNNNN.parquet (written
by sec_download.py) and writes two tables under <data_root>/derived/sec/:

- passages       one row per AI passage: cik, accession, form, filed_date,
                 para_id, text, truncated;
- filing_counts  one row per filing: cik, accession, form, filed_date,
                 n_ai_passages. Filings with no AI passage are kept with 0,
                 because "this firm said nothing about AI this quarter" is a
                 result too (Step 13 labels those firm-quarters `none`).

Two options exist for test and timing runs, not for the pipeline:
  --year 2024                   read only the filings filed in 2024;
  --output-folder gs://.../x    write the two tables there instead.
The Spark speed test (Step 21) times the job on the 2024 filings alone, and a
first run on a new cluster checks the setup on a small slice. A run on one
year must not replace the full tables that later steps read, so --year is
only accepted together with --output-folder.

How one filing is handled (plain Python, the first half of this file):

1. cut off the SEC's header block, then turn the HTML into paragraphs;
2. mark the paragraphs that contain an AI term ("hits");
3. around each hit take one paragraph of context on each side, and merge
   windows that share a paragraph, so no text is repeated;
4. join each merged window into passages of at most llm.unit_char_cap
   characters each, splitting a long window at paragraph breaks so that no
   text is lost (src/common/chunking.py does the packing).

How Spark fits in (the second half): every filing is independent of every
other, so Spark only has to hand filings out to the CPU cores and collect
the results. The per-filing function is wrapped as a "UDF" (user-defined
function), which Spark runs in Python worker processes, one per core. The
same code runs on a laptop and on Dataproc; see src/common/spark.py.
"""

import argparse
import html
import re
import time
from functools import partial
from typing import NamedTuple

from pyspark.sql import DataFrame
from pyspark.sql import functions as F
from pyspark.sql import types as T

from src.common.chunking import pack_pieces
from src.common.config import Config, load_config
from src.common.paths import data_path
from src.common.spark import spark_session
from src.ingest.sec_download import ANY, shard_path

APP_NAME = "extract_ai_passages"

# ------------------------------------------------------------- AI term patterns

# Short names that are only AI terms when written in capitals. Matching them
# in any case would be wrong: "ai" is inside "said", "maintain" and "Thai".
# \b is a word boundary: it requires that the term is not glued to a letter
# or digit on that side, so "AI" matches but "AIG" and "PAID" do not.
# "A.I." has no closing \b because it ends in a full stop: a boundary needs a
# letter or digit on one side, and "A.I. is" has neither after the stop.
AI_CASED = re.compile(r"\b(?:AI|GenAI|LLMs?|GPT[-\w]*)\b|\bA\.I\.")

# Longer terms that mean AI however they are capitalised (for example at the
# start of a sentence or in a heading). The leading \b matters for
# "generative": without it the pattern also matches "regenerative" braking
# and "degenerative" diseases, which car makers and drug firms write about.
AI_ANYCASE = re.compile(
    r"\b(?:artificial intelligence|machine learning|generative|large language model|"
    r"deep learning|neural network|chatbot|copilot)",
    re.IGNORECASE,
)

# ------------------------------------------------------------ HTML to paragraphs

# The downloaded text starts with the SEC's own header (company address, form
# type, file numbers). The report itself begins after this tag.
SEC_TEXT_TAG = "<TEXT>"

# Blocks whose content is never shown to a reader: JavaScript, CSS, and the
# inline-XBRL header, which lists machine-readable codes for every number in
# the report. Left in, each would become one enormous junk paragraph.
DROP_BLOCKS = re.compile(r"<(script|style|ix:header)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
# Tags that start a new line on screen. Each becomes a paragraph break. The \b
# stops "<p" from also matching other tags that start with p, such as <param>.
BLOCK_TAGS = re.compile(r"</?(?:p|div|tr|br|li|h[1-6]|table)\b[^>]*>", re.IGNORECASE)
ANY_TAG = re.compile(r"<[^>]+>")
WHITESPACE = re.compile(r"\s+")
PARAGRAPH_BREAK = "\n"

# Paragraphs shorter than this are page numbers, table cells and headings,
# not prose. An ordinary sentence is well over 40 characters.
MIN_PARAGRAPH_CHARS = 40

# -------------------------------------------------------------------- passages

# Paragraphs kept on each side of a hit. One is enough to show what the AI
# sentence is about (a risk, a product, a cost) without burying it in
# unrelated text that the LLM would then have to read.
CONTEXT_PARAGRAPHS = 1

# The longest passage is llm.unit_char_cap characters (about 1,000 tokens),
# passed in from the config. It lives under `llm` because each passage is one
# unit the LLM labels (Step 13, src/llm/build_units.py), and call turns are cut
# to the same cap there. A merged window that is longer is split at paragraph
# breaks into several passages, so nothing is lost. Only a single paragraph
# longer than the cap on its own is cut: some "paragraphs" are whole tables or
# pages that the HTML never breaks up.

# Paragraphs inside one passage are joined with a space: they were neighbours
# in the filing, so they read as one stretch of text.
PARAGRAPH_JOINER = " "

# Filings sent to a Python worker in one message. Spark's Java side and the
# Python workers are separate processes that talk over a local socket. By
# default Spark sends 100 rows per message, which at about 2.3 MB of HTML per
# filing is one 230 MB message. On macOS that fails with "No buffer space
# available", and on any system both sides must hold the whole message in
# memory. 8 filings is about 20 MB: small enough to be safe, large enough
# that the per-message overhead does not matter.
UDF_BATCH_ROWS = 8
# The setting that carries it. It applies to UDFs that exchange data in the
# Apache Arrow format, which is why the UDF below asks for Arrow.
UDF_BATCH_ROWS_SETTING = "spark.sql.execution.arrow.maxRecordsPerBatch"

# The columns that identify a filing. Both output tables carry them.
FILING_COLUMNS = ["cik", "accession", "form", "filed_date"]

# What the UDF returns for one filing: a list of (para_id, text, truncated)
# triples, the fields of Passage below. Spark must be told the type up front,
# because it plans the whole job before it runs any Python.
PASSAGES_TYPE = T.ArrayType(
    T.StructType(
        [
            T.StructField("para_id", T.IntegerType(), nullable=False),
            T.StructField("text", T.StringType(), nullable=False),
            T.StructField("truncated", T.BooleanType(), nullable=False),
        ]
    ),
    containsNull=False,
)


class Window(NamedTuple):
    """A run of neighbouring paragraphs around one or more AI hits."""

    start: int  # index of the first paragraph in the run
    end: int  # index of the last paragraph in the run (included)


class Passage(NamedTuple):
    """One row of the passages table, as the UDF returns it."""

    para_id: int  # index of the passage's first paragraph in the filing
    text: str
    truncated: bool  # True if one paragraph alone was longer than the cap and was cut


def strip_sec_header(raw: str) -> str:
    """Return the filing without the SEC header that precedes the <TEXT> tag.

    str.index raises ValueError if the tag is missing. Every EDGAR filing has
    one, so a filing without it means the download is broken and should stop
    the run rather than be skipped quietly.
    """
    return raw[raw.index(SEC_TEXT_TAG) + len(SEC_TEXT_TAG) :]


def html_to_paragraphs(raw: str) -> list[str]:
    """Strip the SEC header and the HTML, and return the filing's paragraphs.

    Regular expressions are used instead of a real HTML parser because they
    are many times faster, and the full study has 187,000 filings of about
    2 MB each. The cost is that odd HTML can come out imperfectly, which is
    acceptable here: we only need readable text around AI terms.
    """
    doc = DROP_BLOCKS.sub(" ", strip_sec_header(raw))
    doc = BLOCK_TAGS.sub(PARAGRAPH_BREAK, doc)
    # Every other tag (<span>, <b>, <td>, ...) is formatting inside a line.
    # Then unescape turns codes such as &amp; and &#8217; back into characters.
    doc = html.unescape(ANY_TAG.sub(" ", doc))
    paragraphs = (WHITESPACE.sub(" ", line).strip() for line in doc.split(PARAGRAPH_BREAK))
    return [paragraph for paragraph in paragraphs if len(paragraph) >= MIN_PARAGRAPH_CHARS]


def mentions_ai(paragraph: str) -> bool:
    return bool(AI_CASED.search(paragraph) or AI_ANYCASE.search(paragraph))


def context_windows(hits: list[int], n_paragraphs: int) -> list[Window]:
    """Give each hit its context paragraphs and merge windows that overlap.

    `hits` are paragraph indexes in rising order. Because of that order, a
    new window can only overlap the most recent one, so comparing with the
    last window in the list is enough (the classic "merge intervals" pass).

    Example with one paragraph of context: hits 3 and 4 give windows 2-4 and
    3-5, which share paragraphs 3 and 4. They merge into one window 2-5, so
    each paragraph appears once. Hits 3 and 9 stay two separate windows.
    """
    windows: list[Window] = []
    for hit in hits:
        start = max(hit - CONTEXT_PARAGRAPHS, 0)
        end = min(hit + CONTEXT_PARAGRAPHS, n_paragraphs - 1)
        if windows and start <= windows[-1].end:
            windows[-1] = windows[-1]._replace(end=end)
        else:
            windows.append(Window(start=start, end=end))
    return windows


def split_window(paragraphs: list[str], window: Window, char_cap: int) -> list[Passage]:
    """Pack one window's paragraphs, in order, into passages of at most `char_cap` characters.

    The packing itself is pack_pieces (src/common/chunking.py), shared with
    the call turns. It numbers chunks from the start of the list it is given,
    so window.start is added back to turn that number into the paragraph's
    index in the whole filing.
    """
    window_paragraphs = paragraphs[window.start : window.end + 1]
    return [
        Passage(window.start + chunk.first_piece, chunk.text, chunk.truncated)
        for chunk in pack_pieces(window_paragraphs, char_cap, PARAGRAPH_JOINER)
    ]


def ai_passages(raw: str, char_cap: int) -> list[Passage]:
    """Return one filing's AI passages.

    para_id is the index of the passage's first paragraph among the filing's
    paragraphs. Windows never share a paragraph and the passages of one
    window start at different paragraphs, so para_id is unique within a
    filing and rises down the page: Step 13 sorts on it to put a firm's
    passages back in reading order.
    """
    paragraphs = html_to_paragraphs(raw)
    hits = [index for index, paragraph in enumerate(paragraphs) if mentions_ai(paragraph)]
    return [
        passage
        for window in context_windows(hits, len(paragraphs))
        for passage in split_window(paragraphs, window, char_cap)
    ]


# ----------------------------------------------------------------------- Spark


def output_folder(cfg: Config) -> str:
    """The folder of the job's two tables in a normal pipeline run."""
    return data_path(cfg, "derived", "sec")


def passages_path(cfg: Config, folder: str | None = None) -> str:
    return f"{folder or output_folder(cfg)}/passages"


def filing_counts_path(cfg: Config, folder: str | None = None) -> str:
    return f"{folder or output_folder(cfg)}/filing_counts"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    # On Dataproc, scripts/run_spark_on_dataproc.sh ships cloud.yaml next to
    # the job with --files and names it here. A command-line argument is the
    # documented way to hand a value to the job's driver; an environment
    # variable such as CAPEX_CONFIG is not. Left out, the job uses the file
    # CAPEX_CONFIG names, as every other script does.
    parser.add_argument("--config", help="settings file; default: the one CAPEX_CONFIG names")
    parser.add_argument("--year", help="read only the filings filed in this year, e.g. 2024")
    parser.add_argument("--output-folder", help="write the two tables here; default: <data_root>/derived/sec")
    args = parser.parse_args(argv)
    if args.year is not None and not (args.year.isdigit() and len(args.year) == 4):
        parser.error(f"--year must be a year such as 2024, not {args.year!r}")
    # One year's tables in the pipeline's folder would quietly replace the
    # full tables that build_units.py and check_passages.py read.
    if args.year is not None and args.output_folder is None:
        parser.error("--year needs --output-folder, so a one-year run never replaces the full tables")
    return args


def with_ai_passages(filings: DataFrame, n_partitions: int, char_cap: int) -> DataFrame:
    """Return one row per filing: its identifying columns and its list of passages.

    repartition() deals the filings out evenly into `n_partitions` pieces.
    Without it the pieces follow the input files: one piece per shard, and a
    shard of long annual reports takes far longer than a shard of short
    ones, so some cores would finish early and sit idle.

    The HTML column is left out of the result, so only the short passages
    are kept from here on, not megabytes of HTML per filing.

    A UDF receives only the column it is applied to (the HTML), so the cap is
    fixed in advance with functools.partial: partial(ai_passages, char_cap=c)
    is a one-argument function that calls ai_passages(raw, char_cap=c).
    """
    filings.sparkSession.conf.set(UDF_BATCH_ROWS_SETTING, UDF_BATCH_ROWS)
    extract = F.udf(partial(ai_passages, char_cap=char_cap), PASSAGES_TYPE, useArrow=True)
    return filings.repartition(n_partitions).select(
        *FILING_COLUMNS, extract("html").alias("passages")
    )


def passages_table(extracted: DataFrame) -> DataFrame:
    """One row per passage. explode() turns a list of N passages into N rows.

    A filing with an empty list gets no row here; it is still counted in
    filing_counts_table.
    """
    return extracted.select(*FILING_COLUMNS, F.explode("passages").alias("passage")).select(
        *FILING_COLUMNS, "passage.para_id", "passage.text", "passage.truncated"
    )


def filing_counts_table(extracted: DataFrame) -> DataFrame:
    """One row per filing with its number of AI passages, zero included."""
    return extracted.select(*FILING_COLUMNS, F.size("passages").alias("n_ai_passages"))


def main() -> None:
    args = parse_args()
    cfg = load_config(args.config)
    year = args.year or ANY
    folder = args.output_folder
    spark = spark_session(cfg, APP_NAME)
    started = time.monotonic()

    # The glob lists finished shards only. An unfinished shard ends in
    # ".parquet.tmp", which the pattern does not match.
    filings = spark.read.parquet(shard_path(cfg, year, ANY))

    # Spark is lazy: nothing above has run yet, and each write below would
    # run the whole chain, UDF included, from the start. cache() keeps the
    # extracted rows after the first write so the second write reuses them.
    extracted = with_ai_passages(
        filings, cfg.spark.shuffle_partitions, cfg.llm.unit_char_cap
    ).cache()
    passages_table(extracted).write.mode("overwrite").parquet(passages_path(cfg, folder))
    filing_counts_table(extracted).write.mode("overwrite").parquet(filing_counts_path(cfg, folder))
    elapsed_seconds = time.monotonic() - started

    # Counted from the files just written, so the numbers describe what is
    # really on disk. Parquet keeps row counts in its footer, so this is fast.
    n_filings = spark.read.parquet(filing_counts_path(cfg, folder)).count()
    passages = spark.read.parquet(passages_path(cfg, folder))
    n_passages = passages.count()
    n_truncated = passages.filter("truncated").count()
    # defaultParallelism is the number of tasks Spark runs at once: the cores
    # of local[N] on a laptop, the executors' total cores on a cluster.
    print(f"Spark cores used: {spark.sparkContext.defaultParallelism}")
    print(f"Filings (rows in filing_counts): {n_filings:,}")
    print(f"AI passages (rows in passages): {n_passages:,}")
    print(
        f"Passages cut at {cfg.llm.unit_char_cap:,} characters (one paragraph longer than that): "
        f"{n_truncated:,}"
    )
    print(f"Run time: {elapsed_seconds:,.1f} s")
    spark.stop()


if __name__ == "__main__":
    main()
