"""Checks the earnings call pulls without WRDS, on made-up calls and made-up text."""

import re
from dataclasses import replace
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from src.common.config import PROJECT_ROOT, Config, load_config
from src.common.paths import list_files, read_parquet, write_parquet
from src.ingest import wrds_calls
from src.ingest.wrds_calls import (
    AI_ANYCASE_PG,
    AI_CASED_PG,
    CALL_LIST_SQL,
    CALL_PASSAGES_SQL,
    CIQ_LINK_SQL,
    LATEST_CALLS_SQL,
    PASSAGE_COLUMN_TYPES,
    call_list_summary,
    configured_months,
    date_range,
    fetch_call_list,
    fetch_ciq_link,
    fetch_month_passages,
    month_path,
    months_between,
    parse_month,
    run_call_passages,
    save_month,
    saved_months,
    text_bytes,
)
from src.ingest.wrds_pull import pull_path
from src.spark.extract_ai_passages import mentions_ai

# A named parameter in the SQL, e.g. %(gvkeys)s.
SQL_PARAMETER = re.compile(r"%\((\w+)\)s")

SAMPLE = pd.DataFrame({"gvkey": ["001", "002"], "is_big_tech": [True, False]})
# Firm 001 changed its Capital IQ id once, so it has two companyids.
LINK = pd.DataFrame(
    {
        "companyid": [30, 10, 20],
        "gvkey": ["002", "001", "001"],
        "startdate": [None, None, date(2021, 1, 1)],
        "enddate": [None, date(2020, 12, 31), None],
    }
)
MADE_UP_TEXT = "We put AI into every made-up widget this quarter."

# What the stand-in database returns for each query.
CALL_ROWS = pd.DataFrame(
    {"gvkey": ["001"], "companyid": [10], "keydevid": [7], "transcriptid": [70]}
).assign(call_date=date(2019, 2, 5))
PASSAGE_ROWS = CALL_ROWS.drop(columns="gvkey").assign(
    componentorder=3, componenttext=MADE_UP_TEXT
)
QUERY_RESULTS = {
    CIQ_LINK_SQL: LINK,
    CALL_LIST_SQL: CALL_ROWS,
    CALL_PASSAGES_SQL: PASSAGE_ROWS,
}


@pytest.fixture
def cfg(tmp_path: Path) -> Config:
    """The trial settings, pointed at a temp folder that holds the made-up link file."""
    cfg = replace(load_config(PROJECT_ROOT / "config" / "trial.yaml"), data_root=str(tmp_path))
    write_parquet(LINK, pull_path(cfg, "ciq_link"))
    return cfg


@pytest.fixture
def recorded(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict]]:
    """Replace wrds_calls.query with a recorder, so no test can reach WRDS."""
    calls: list[tuple[str, dict]] = []

    def record(conn: object, sql: str, params: dict) -> pd.DataFrame:
        calls.append((sql, params))
        return QUERY_RESULTS[sql]

    monkeypatch.setattr(wrds_calls, "query", record)
    return calls


# ------------------------------------------------------------- AI term patterns


def as_python_regex(postgres_pattern: str) -> str:
    r"""Rewrite PostgreSQL's two word-boundary marks in Python's regex syntax.

    \m (start of a word) is "no word character before, one after", and \M
    (end of a word) the reverse. Python can say both with lookarounds, which
    test the neighbouring character without making it part of the match.
    """
    return postgres_pattern.replace(r"\m", r"(?<!\w)(?=\w)").replace(r"\M", r"(?<=\w)(?!\w)")


AI_CASED_AS_PYTHON = re.compile(as_python_regex(AI_CASED_PG))
AI_ANYCASE_AS_PYTHON = re.compile(as_python_regex(AI_ANYCASE_PG), re.IGNORECASE)


def server_keeps(text: str) -> bool:
    """What the WHERE clause of CALL_PASSAGES_SQL decides for one speaker turn."""
    return bool(AI_CASED_AS_PYTHON.search(text) or AI_ANYCASE_AS_PYTHON.search(text))


# Made-up sentences with the answer a reader would give. The table is written
# out, rather than taken from either pattern, so the test also catches a
# mistake that both patterns share.
SENTENCES = {
    "We use AI in our products.": True,
    "AI.": True,
    "Is it AI?": True,
    "Spending on A.I. is growing.": True,
    "(A.I.)": True,
    "GenAI features launched this year.": True,
    "One LLM and many LLMs.": True,
    "The assistant is built on GPT-4.": True,
    "We compared GPT-4o-mini with GPTs.": True,
    "GPT- is a typo.": True,
    "ARTIFICIAL INTELLIGENCE RISKS": True,
    "Machine learning models rank the results.": True,
    "We invest in generative models.": True,
    "Generative tools are new.": True,
    "Large Language Models may be wrong.": True,
    "deep learning and neural networks": True,
    "Customers talk to our Chatbots.": True,
    "Microsoft Copilot is included.": True,
    "The chairman said we maintain a Thai subsidiary.": False,
    "Shares of AIG and PAID were sold.": False,
    "We sell regenerative braking systems.": False,
    "A treatment for degenerative disease.": False,
    "ai and genai in lower case, llm too.": False,
    "The a.i. label was in lower case.": False,
    "Our SAI.I. unit and CHATGPT were mentioned.": False,
    "We opened a new warehouse in Ohio.": False,
    "": False,
}


@pytest.mark.parametrize(("text", "expected"), SENTENCES.items())
def test_server_filter_agrees_with_the_spark_filter(text: str, expected: bool) -> None:
    assert server_keeps(text) == mentions_ai(text) == expected


def test_passages_query_uses_both_patterns_with_the_right_operators() -> None:
    # `~` is case-sensitive and `~*` is not. Swapped, "said" would match "AI".
    assert "componenttext ~ %(ai_cased)s" in CALL_PASSAGES_SQL
    assert "componenttext ~* %(ai_anycase)s" in CALL_PASSAGES_SQL


# ---------------------------------------------------------------------- months


def test_date_range_ends_on_the_first_day_of_the_next_month() -> None:
    assert date_range(parse_month("2024-02"), parse_month("2024-02")) == {
        "from_date": date(2024, 2, 1),
        "before_date": date(2024, 3, 1),
    }
    # December rolls over into the next year.
    assert date_range(parse_month("2023-11"), parse_month("2023-12"))["before_date"] == date(
        2024, 1, 1
    )


def test_months_between_includes_both_ends() -> None:
    months = months_between(parse_month("2023-11"), parse_month("2024-02"))
    assert [str(month) for month in months] == ["2023-11", "2023-12", "2024-01", "2024-02"]


def test_configured_months_cover_the_whole_study_period(cfg: Config) -> None:
    months = configured_months(cfg)
    assert str(months[0]) == cfg.wrds.calls_first_month
    assert str(months[-1]) == cfg.wrds.calls_last_month


# --------------------------------------------------------------------- queries


def test_every_sql_parameter_is_supplied(cfg: Config, recorded: list[tuple[str, dict]]) -> None:
    # A parameter named in the SQL but missing from the dict only fails when
    # the query runs, and a failed run costs a Duo approval. Catch it here.
    fetch_ciq_link(None, SAMPLE)
    fetch_call_list(None, cfg, LINK)
    fetch_month_passages(None, LINK, parse_month("2019-02"))
    assert [sql for sql, _ in recorded] == [CIQ_LINK_SQL, CALL_LIST_SQL, CALL_PASSAGES_SQL]
    for sql, params in recorded:
        assert set(SQL_PARAMETER.findall(sql)) == set(params)


def test_link_is_pulled_for_every_sample_firm(recorded: list[tuple[str, dict]]) -> None:
    fetch_ciq_link(None, SAMPLE)
    assert recorded[0][1]["gvkeys"] == ["001", "002"]


def test_both_call_queries_are_restricted_to_the_sample_on_the_server(
    cfg: Config, recorded: list[tuple[str, dict]]
) -> None:
    fetch_call_list(None, cfg, LINK)
    fetch_month_passages(None, LINK, parse_month("2019-02"))
    for sql, params in recorded:
        # The shared sub-query carries the firm filter and the latest-version rule.
        assert LATEST_CALLS_SQL in sql
        assert params["companyids"] == [10, 20, 30]
        assert all(type(companyid) is int for companyid in params["companyids"])


def test_call_list_covers_the_whole_period_and_passages_one_month(
    cfg: Config, recorded: list[tuple[str, dict]]
) -> None:
    fetch_call_list(None, cfg, LINK)
    fetch_month_passages(None, LINK, parse_month("2019-02"))
    (_, list_params), (_, month_params) = recorded
    assert (list_params["from_date"], list_params["before_date"]) == (
        date(2019, 1, 1),
        date(2026, 11, 1),
    )
    assert (month_params["from_date"], month_params["before_date"]) == (
        date(2019, 2, 1),
        date(2019, 3, 1),
    )


# ----------------------------------------------------------------- the month loop


def test_saved_months_are_skipped_and_the_rest_are_pulled(
    cfg: Config, recorded: list[tuple[str, dict]]
) -> None:
    save_month(PASSAGE_ROWS.astype(PASSAGE_COLUMN_TYPES), month_path(cfg, "2019-01"))
    months = months_between(parse_month("2019-01"), parse_month("2019-03"))

    run_call_passages(None, cfg, months)

    # One query per month that was missing, and none for the saved month.
    assert [params["from_date"] for _, params in recorded] == [date(2019, 2, 1), date(2019, 3, 1)]
    assert saved_months(cfg) == {"2019-01", "2019-02", "2019-03"}
    # Every file was renamed to its final name: no ".tmp" file is left behind.
    assert len(list_files(str(Path(cfg.data_root) / "wrds" / "call_passages" / "*"))) == len(months)


def test_a_second_run_pulls_nothing(cfg: Config, recorded: list[tuple[str, dict]]) -> None:
    months = months_between(parse_month("2019-01"), parse_month("2019-02"))
    run_call_passages(None, cfg, months)
    recorded.clear()

    run_call_passages(None, cfg, months)

    assert recorded == []


def test_printed_lines_never_contain_transcript_text(
    cfg: Config, recorded: list[tuple[str, dict]]
) -> None:
    lines = run_call_passages(None, cfg, [parse_month("2019-02")])
    printed = "\n".join(lines)
    assert MADE_UP_TEXT not in printed
    assert f"2019-02: 1 passages, {len(MADE_UP_TEXT) / 1e6:,.2f} MB" in printed


def test_a_month_without_passages_has_the_same_schema_as_a_full_one(
    cfg: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Step 13 reads all the month files together, which needs one schema.
    results = iter([PASSAGE_ROWS, PASSAGE_ROWS.iloc[:0]])
    monkeypatch.setattr(wrds_calls, "query", lambda conn, sql, params: next(results))

    run_call_passages(None, cfg, months_between(parse_month("2019-02"), parse_month("2019-03")))

    full, empty = (read_parquet(month_path(cfg, month)) for month in ["2019-02", "2019-03"])
    assert len(full) == 1
    assert len(empty) == 0
    assert list(full.dtypes) == list(empty.dtypes)
    assert list(full.columns) == list(PASSAGE_COLUMN_TYPES)


# ------------------------------------------------------------------- summaries


def test_text_bytes_counts_utf8_bytes_not_characters() -> None:
    passages = pd.DataFrame({"componenttext": ["AI", "café"]}).astype({"componenttext": "string"})
    # "é" is one character but two bytes in UTF-8.
    assert text_bytes(passages) == 2 + 5


def test_call_list_summary_counts_calls_per_year_and_firms() -> None:
    calls = pd.DataFrame(
        {
            "gvkey": ["001", "001", "002", "003"],
            # Call 2 appears twice: its companyid was linked to two gvkeys.
            "keydevid": [1, 2, 2, 3],
            "call_date": pd.to_datetime(["2019-02-05", "2020-02-04", "2020-02-04", "2020-05-01"]),
        }
    )
    assert call_list_summary(calls) == [
        "call_list: 3 earnings calls, 3 firms with at least one call",
        "  2019: 1 calls",
        "  2020: 2 calls",
    ]
