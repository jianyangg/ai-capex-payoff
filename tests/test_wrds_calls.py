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
    calls_in_month,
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

# A made-up call list, as the call_list step saves it. Call 7 appears twice
# because its companyid is linked to two gvkeys. Calls 8 and 9 sit on the
# last day of February and the first day of March, to test the month boundary.
CALLS = pd.DataFrame(
    {
        "gvkey": ["001", "002", "001", "002"],
        "companyid": [10, 10, 10, 30],
        "keydevid": [7, 7, 8, 9],
        "transcriptid": [70, 70, 80, 90],
        "call_date": pd.to_datetime(["2019-02-05", "2019-02-05", "2019-02-28", "2019-03-01"]),
    }
)
FEBRUARY, MARCH = pd.Period("2019-02", freq="M"), pd.Period("2019-03", freq="M")
# The only AI turn in the made-up database: turn 3 of transcript 70.
TURNS = pd.DataFrame({"transcriptid": [70], "componentorder": [3], "componenttext": [MADE_UP_TEXT]})


def turns_of(transcriptids: list[int]) -> pd.DataFrame:
    """The AI turns the stand-in database holds for the transcripts asked for."""
    return TURNS[TURNS["transcriptid"].isin(transcriptids)]


def query_result(sql: str, params: dict) -> pd.DataFrame:
    """What the stand-in database returns for each query."""
    if sql == CALL_PASSAGES_SQL:
        return turns_of(params["transcriptids"])
    return {CIQ_LINK_SQL: LINK, CALL_LIST_SQL: CALLS}[sql]


@pytest.fixture
def cfg(tmp_path: Path) -> Config:
    """The trial settings, pointed at a temp folder that holds the made-up link and call list."""
    cfg = replace(load_config(PROJECT_ROOT / "config" / "trial.yaml"), data_root=str(tmp_path))
    write_parquet(LINK, pull_path(cfg, "ciq_link"))
    write_parquet(CALLS, pull_path(cfg, "call_list"))
    return cfg


@pytest.fixture
def recorded(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict]]:
    """Replace wrds_calls.query with a recorder, so no test can reach WRDS."""
    calls: list[tuple[str, dict]] = []

    def record(conn: object, sql: str, params: dict) -> pd.DataFrame:
        calls.append((sql, params))
        return query_result(sql, params)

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
    fetch_month_passages(None, calls_in_month(CALLS, FEBRUARY))
    assert [sql for sql, _ in recorded] == [CIQ_LINK_SQL, CALL_LIST_SQL, CALL_PASSAGES_SQL]
    for sql, params in recorded:
        assert set(SQL_PARAMETER.findall(sql)) == set(params)


def test_link_is_pulled_for_every_sample_firm(recorded: list[tuple[str, dict]]) -> None:
    fetch_ciq_link(None, SAMPLE)
    assert recorded[0][1]["gvkeys"] == ["001", "002"]


def test_call_list_is_restricted_to_the_sample_over_the_whole_period(
    cfg: Config, recorded: list[tuple[str, dict]]
) -> None:
    fetch_call_list(None, cfg, LINK)
    [(sql, params)] = recorded
    # The sub-query carries the firm filter and the latest-version rule.
    assert LATEST_CALLS_SQL in sql
    assert params["companyids"] == [10, 20, 30]
    assert all(type(companyid) is int for companyid in params["companyids"])
    assert (params["from_date"], params["before_date"]) == (date(2019, 1, 1), date(2026, 11, 1))


def test_passages_are_restricted_on_the_server_to_the_months_transcripts(
    recorded: list[tuple[str, dict]],
) -> None:
    fetch_month_passages(None, calls_in_month(CALLS, FEBRUARY))
    [(sql, params)] = recorded
    # The filter is in the SQL, on the indexed column, so the server reads
    # these transcripts only. March's transcript 90 is not asked for.
    assert "where transcriptid = any(%(transcriptids)s)" in sql
    assert params["transcriptids"] == [70, 80]
    assert all(type(transcriptid) is int for transcriptid in params["transcriptids"])


def test_passages_carry_their_calls_ids_and_date(recorded: list[tuple[str, dict]]) -> None:
    passages = fetch_month_passages(None, calls_in_month(CALLS, FEBRUARY))
    # Transcript 80 has no AI turn, so only transcript 70's turn comes back.
    assert passages.to_dict("records") == [
        {
            "companyid": 10,
            "keydevid": 7,
            "transcriptid": 70,
            "call_date": pd.Timestamp("2019-02-05"),
            "componentorder": 3,
            "componenttext": MADE_UP_TEXT,
        }
    ]
    assert dict(passages.dtypes.astype(str)) == PASSAGE_COLUMN_TYPES


# ---------------------------------------------------------------- calls_in_month


def test_calls_in_month_keeps_one_row_per_transcript() -> None:
    february = calls_in_month(CALLS, FEBRUARY)
    # Call 7 is in the call list under two gvkeys but is one transcript.
    assert february["transcriptid"].tolist() == [70, 80]
    assert "gvkey" not in february.columns


def test_calls_in_month_respects_the_month_boundary() -> None:
    # 28 February belongs to February and 1 March to March, and no call is in both.
    assert calls_in_month(CALLS, FEBRUARY)["keydevid"].tolist() == [7, 8]
    assert calls_in_month(CALLS, MARCH)["keydevid"].tolist() == [9]
    assert calls_in_month(CALLS, pd.Period("2019-04", freq="M")).empty


# ----------------------------------------------------------------- the month loop


def test_saved_months_are_skipped_and_the_rest_are_pulled(
    cfg: Config, recorded: list[tuple[str, dict]]
) -> None:
    january_passages = fetch_month_passages(None, calls_in_month(CALLS, FEBRUARY))
    save_month(january_passages, month_path(cfg, "2019-01"))
    recorded.clear()
    months = months_between(parse_month("2019-01"), parse_month("2019-03"))

    run_call_passages(None, cfg, months)

    # One query per month that was missing (February, then March), and none
    # for the saved month.
    assert [params["transcriptids"] for _, params in recorded] == [[70, 80], [90]]
    assert saved_months(cfg) == {"2019-01", "2019-02", "2019-03"}
    # Every file was renamed to its final name: no ".tmp" file is left behind.
    assert len(list_files(str(Path(cfg.data_root) / "wrds" / "call_passages" / "*"))) == len(months)


def test_a_second_run_pulls_nothing(cfg: Config, recorded: list[tuple[str, dict]]) -> None:
    months = [FEBRUARY, MARCH]
    run_call_passages(None, cfg, months)
    recorded.clear()

    run_call_passages(None, cfg, months)

    assert recorded == []


def test_printed_lines_never_contain_transcript_text(
    cfg: Config, recorded: list[tuple[str, dict]]
) -> None:
    lines = run_call_passages(None, cfg, [FEBRUARY])
    printed = "\n".join(lines)
    assert MADE_UP_TEXT not in printed
    assert f"2019-02: 1 passages, {len(MADE_UP_TEXT) / 1e6:,.2f} MB" in printed


def test_a_month_without_passages_has_the_same_schema_as_a_full_one(
    cfg: Config, recorded: list[tuple[str, dict]]
) -> None:
    # Step 13 reads all the month files together, which needs one schema.
    # February has an AI turn. March has a call but no AI turn, and April has
    # no call at all.
    april = pd.Period("2019-04", freq="M")
    run_call_passages(None, cfg, [FEBRUARY, MARCH, april])

    full, no_ai_turn, no_call = (
        read_parquet(month_path(cfg, str(month))) for month in [FEBRUARY, MARCH, april]
    )
    assert (len(full), len(no_ai_turn), len(no_call)) == (1, 0, 0)
    assert list(full.dtypes) == list(no_ai_turn.dtypes) == list(no_call.dtypes)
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
