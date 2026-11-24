"""Checks the AI passage extraction on made-up filings. No real SEC data is needed."""

from collections.abc import Iterator
from dataclasses import replace

import pytest
from pyspark.sql import SparkSession

from src.common.config import PROJECT_ROOT, load_config
from src.common.spark import spark_session
from src.spark.extract_ai_passages import (
    CONTEXT_PARAGRAPHS,
    FILING_COLUMNS,
    MIN_PARAGRAPH_CHARS,
    PARAGRAPH_JOINER,
    SEC_TEXT_TAG,
    Passage,
    Window,
    ai_passages,
    context_windows,
    filing_counts_table,
    filing_counts_path,
    parse_args,
    passages_path,
    html_to_paragraphs,
    mentions_ai,
    passages_table,
    split_window,
    with_ai_passages,
)

# The real cap from the trial config, so the tests check the size the run uses.
CHAR_CAP = load_config(PROJECT_ROOT / "config" / "trial.yaml").llm.unit_char_cap

# What the SEC puts in front of every report. It contains a line long enough
# to pass as a paragraph, so a header that is not stripped shows up in a test.
SEC_HEADER = (
    "<SEC-DOCUMENT>0000000001-25-000001.txt : 20250214\n"
    "<SEC-HEADER>\nCOMPANY CONFORMED NAME: MADE UP ARTIFICIAL INTELLIGENCE CORP OF DELAWARE\n"
    "</SEC-HEADER>\n<DOCUMENT>\n<TYPE>10-K\n"
)


def paragraph(label: str) -> str:
    """A made-up paragraph that is long enough to keep and mentions no AI term."""
    return f"{label}: the company sells widgets to customers in many countries."


def filing(*paragraphs: str) -> str:
    """Wrap paragraphs the way a downloaded filing looks: SEC header, then HTML."""
    body = "".join(f"<p>{text}</p>" for text in paragraphs)
    return f"{SEC_HEADER}{SEC_TEXT_TAG}\n<html><body>{body}</body></html>"


# ------------------------------------------------------------------ AI terms


@pytest.mark.parametrize(
    "text",
    [
        "We use AI in our products.",
        "Spending on A.I. is growing.",
        "GenAI features launched this year.",
        "Our LLMs are trained in-house.",
        "The assistant is built on GPT-4.",
    ],
)
def test_capitalised_terms_match(text: str) -> None:
    assert mentions_ai(text)


@pytest.mark.parametrize(
    "text",
    [
        "The chairman said we maintain a Thai subsidiary.",  # "ai" inside words
        "Shares of AIG and PAID were sold.",  # "AI" glued to other letters
        "We sell regenerative braking systems.",
        "A treatment for degenerative disease.",
    ],
)
def test_lookalike_words_do_not_match(text: str) -> None:
    assert not mentions_ai(text)


@pytest.mark.parametrize(
    "text",
    [
        "ARTIFICIAL INTELLIGENCE RISKS",
        "Machine learning models rank the results.",
        "We invest in generative models.",
        "Large Language Models may be wrong.",
        "deep learning and neural networks",
        "Customers talk to our Chatbot.",
        "Microsoft Copilot is included.",
    ],
)
def test_any_case_terms_match(text: str) -> None:
    assert mentions_ai(text)


# ---------------------------------------------------------- HTML to paragraphs


def test_sec_header_is_stripped() -> None:
    assert html_to_paragraphs(filing(paragraph("A"))) == [paragraph("A")]


def test_filing_without_text_tag_raises() -> None:
    with pytest.raises(ValueError):
        html_to_paragraphs("<html><p>no SEC text tag anywhere in this file</p></html>")


def test_script_and_style_blocks_are_dropped() -> None:
    raw = filing(
        '<script type="text/javascript">var hidden = "AI code that is long enough to keep";</script>',
        "<style>\n.note { color: red; font-family: Arial; margin: 0 auto; padding: 0; }\n</style>",
        paragraph("A"),
    )
    assert html_to_paragraphs(raw) == [paragraph("A")]


def test_short_paragraphs_are_dropped() -> None:
    just_long_enough = "x" * MIN_PARAGRAPH_CHARS
    raw = filing("Page 12", just_long_enough[:-1], just_long_enough)
    assert html_to_paragraphs(raw) == [just_long_enough]


def test_tags_and_entities_become_plain_text() -> None:
    raw = filing("Research &amp; development <b>costs</b>&nbsp;rose   by 12% this year.")
    assert html_to_paragraphs(raw) == ["Research & development costs rose by 12% this year."]


# -------------------------------------------------------------------- passages


def test_overlapping_windows_merge_without_duplicates() -> None:
    assert CONTEXT_PARAGRAPHS == 1
    # Hits 3 and 4 share paragraphs; hit 9 is far away and stays separate.
    assert context_windows([3, 4, 9], n_paragraphs=20) == [
        Window(start=2, end=5),
        Window(start=8, end=10),
    ]


def test_windows_stop_at_the_ends_of_the_filing() -> None:
    assert context_windows([0, 4], n_paragraphs=5) == [
        Window(start=0, end=1),
        Window(start=3, end=4),
    ]


def test_passage_is_the_hit_with_one_paragraph_each_side() -> None:
    labels = ["A", "B", "C", "D", "E"]
    paragraphs = [paragraph(label) for label in labels]
    paragraphs[2] = "C: we are investing heavily in AI across the company."

    assert ai_passages(filing(*paragraphs), CHAR_CAP) == [Passage(1, " ".join(paragraphs[1:4]), False)]


def test_neighbouring_hits_give_one_passage_with_each_paragraph_once() -> None:
    paragraphs = [paragraph(label) for label in "ABCDEF"]
    paragraphs[2] = "C: machine learning models rank our search results."
    paragraphs[3] = "D: these AI models are costly to train and to run."

    passages = ai_passages(filing(*paragraphs), CHAR_CAP)

    assert passages == [Passage(1, " ".join(paragraphs[1:5]), False)]
    assert passages[0][1].count("D: these AI models") == 1


def test_filing_without_ai_terms_has_no_passages() -> None:
    assert ai_passages(filing(paragraph("A"), paragraph("B")), CHAR_CAP) == []


def test_long_window_is_split_at_paragraph_breaks_without_losing_text() -> None:
    # Three paragraphs of 40% of the cap each: two fit in one passage (80% plus
    # one space), the third would pass the cap and starts a second passage.
    block_chars = CHAR_CAP * 2 // 5
    paragraphs = [label * block_chars for label in "abc"]

    passages = split_window(paragraphs, Window(start=0, end=2), CHAR_CAP)

    assert passages == [
        Passage(0, PARAGRAPH_JOINER.join(paragraphs[:2]), False),
        Passage(2, paragraphs[2], False),
    ]
    assert all(len(passage.text) <= CHAR_CAP for passage in passages)
    # Joining the pieces back gives the whole window: no text was dropped.
    assert PARAGRAPH_JOINER.join(passage.text for passage in passages) == PARAGRAPH_JOINER.join(
        paragraphs
    )


def test_split_passages_keep_the_filing_index_of_their_first_paragraph() -> None:
    long_context = "x" * CHAR_CAP
    hit = "We are investing heavily in AI across the whole company."

    passages = ai_passages(filing(paragraph("A"), long_context, hit, paragraph("D")), CHAR_CAP)

    # The window is paragraphs 1-3. The context paragraph fills a passage on
    # its own, so the AI paragraph starts the next one, at index 2.
    assert [passage.para_id for passage in passages] == [1, 2]
    assert passages[1].text == PARAGRAPH_JOINER.join([hit, paragraph("D")])


def test_only_a_paragraph_longer_than_the_cap_is_cut() -> None:
    oversized = "We use AI. " + "y" * CHAR_CAP
    short = paragraph("B")

    passages = split_window([oversized, short], Window(start=0, end=1), CHAR_CAP)

    assert passages == [
        Passage(0, oversized[:CHAR_CAP], True),
        Passage(1, short, False),
    ]


# ----------------------------------------------------------------------- Spark


@pytest.fixture(scope="module")
def spark() -> Iterator[SparkSession]:
    """One small local Spark for this file. Starting Spark takes a few seconds."""
    cfg = load_config(PROJECT_ROOT / "config" / "trial.yaml")
    small = replace(cfg.spark, master="local[2]", driver_memory="1g", shuffle_partitions=2)
    session = spark_session(replace(cfg, spark=small), "test_extract")
    yield session
    session.stop()


def test_spark_job_writes_passages_and_counts_every_filing(spark: SparkSession) -> None:
    ai_paragraph = "Demand for our AI chips grew faster than we had planned."
    with_ai = (1001, "0000000001-25-000001", "10-K", "2025-02-14")
    without_ai = (1002, "0000000002-25-000002", "10-Q", "2025-05-01")
    filings = spark.createDataFrame(
        [
            (*with_ai, "AI CHIPS INC", filing(paragraph("A"), ai_paragraph, paragraph("C"))),
            (*without_ai, "WIDGET CORP", filing(paragraph("A"), paragraph("B"))),
        ],
        schema=[*FILING_COLUMNS, "company_name", "html"],
    )

    extracted = with_ai_passages(filings, n_partitions=2, char_cap=CHAR_CAP).cache()
    passages = passages_table(extracted)
    counts = filing_counts_table(extracted)

    assert passages.columns == [*FILING_COLUMNS, "para_id", "text", "truncated"]
    assert [tuple(row) for row in passages.collect()] == [
        (*with_ai, 0, " ".join([paragraph("A"), ai_paragraph, paragraph("C")]), False)
    ]
    assert counts.columns == [*FILING_COLUMNS, "n_ai_passages"]
    # The filing with no AI passage is still there, with a count of 0.
    assert sorted(tuple(row) for row in counts.collect()) == [(*with_ai, 1), (*without_ai, 0)]


def test_pipeline_run_writes_the_tables_where_later_steps_read_them() -> None:
    cfg = load_config(PROJECT_ROOT / "config" / "trial.yaml")
    assert passages_path(cfg).endswith("derived/sec/passages")
    assert filing_counts_path(cfg, "gs://bucket/scratch").endswith("scratch/filing_counts")


def test_a_one_year_run_must_write_somewhere_else() -> None:
    # Without --output-folder, the 2024 tables would replace the full ones.
    with pytest.raises(SystemExit):
        parse_args(["--year", "2024"])
    args = parse_args(["--year", "2024", "--output-folder", "gs://bucket/scratch"])
    assert args.year == "2024"


def test_year_must_be_four_digits() -> None:
    with pytest.raises(SystemExit):
        parse_args(["--year", "24", "--output-folder", "gs://bucket/scratch"])
