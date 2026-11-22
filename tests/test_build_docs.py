"""Checks how firm-quarter documents are built, on made-up firms, filings and calls."""

import pandas as pd

from src.llm.build_docs import (
    OUTPUT_COLUMNS,
    PASSAGE_SEPARATOR,
    STAGE_NONE,
    build_docs,
    call_inputs,
    capped_documents,
    quarter_label,
    sample_firm_ciks,
    sec_inputs,
)

# A cap far below the real one, so the tests can use short made-up text.
SMALL_CAP = 25
LARGE_CAP = 10_000

FIRM_A = "000001"
FIRM_B = "000002"
CIK_A = 1001
CIK_B = 1002

# Compustat writes the CIK as text with leading zeros; the SEC side has numbers.
STUDY_FIRMS = pd.DataFrame(
    {"gvkey": [FIRM_A, FIRM_B, "000003"], "cik": ["0000001001", "0000001002", "0000001003"]}
)
SAMPLE_FIRMS = pd.DataFrame({"gvkey": [FIRM_A, FIRM_B]})
FIRMS = sample_firm_ciks(STUDY_FIRMS, SAMPLE_FIRMS)


def filings(*rows: tuple[int, str, str, int]) -> pd.DataFrame:
    """filing_counts rows, each given as (cik, accession, filed_date, n_ai_passages)."""
    return pd.DataFrame(
        [(cik, accession, "10-Q", filed, n) for cik, accession, filed, n in rows],
        columns=["cik", "accession", "form", "filed_date", "n_ai_passages"],
    )


def sec_passages(*rows: tuple[int, str, str, int, str]) -> pd.DataFrame:
    """passages rows, each given as (cik, accession, filed_date, para_id, text)."""
    return pd.DataFrame(
        [(cik, accession, "10-Q", filed, para, text) for cik, accession, filed, para, text in rows],
        columns=["cik", "accession", "form", "filed_date", "para_id", "text"],
    )


def call_list(*rows: tuple[str, int, int, str]) -> pd.DataFrame:
    """call_list rows, each given as (gvkey, keydevid, transcriptid, call_date)."""
    calls = pd.DataFrame(rows, columns=["gvkey", "keydevid", "transcriptid", "call_date"])
    return calls.assign(companyid=1, call_date=pd.to_datetime(calls["call_date"]))


def call_turns(calls: pd.DataFrame, *rows: tuple[int, int, str]) -> pd.DataFrame:
    """call_passages rows, each given as (transcriptid, componentorder, text).

    The call's other ids and date are copied from `calls`, as wrds_calls.py does.
    """
    turns = pd.DataFrame(rows, columns=["transcriptid", "componentorder", "componenttext"])
    one_row_per_call = calls.drop(columns="gvkey").drop_duplicates("transcriptid")
    return turns.merge(one_row_per_call, on="transcriptid")


def sec_only(passages: pd.DataFrame, counts: pd.DataFrame, cap: int = LARGE_CAP) -> pd.DataFrame:
    """Build documents from SEC data alone (no calls)."""
    no_calls = call_list()
    sec = sec_inputs(passages, counts, FIRMS)
    calls = call_inputs(no_calls, call_turns(no_calls), SAMPLE_FIRMS)
    return build_docs(sec, calls, cap)


def calls_only(calls: pd.DataFrame, turns: pd.DataFrame) -> pd.DataFrame:
    """Build documents from call data alone (no filings)."""
    sec = sec_inputs(sec_passages(), filings(), FIRMS)
    return build_docs(sec, call_inputs(calls, turns, SAMPLE_FIRMS), LARGE_CAP)


def by_id(documents: pd.DataFrame) -> dict[str, pd.Series]:
    return {row["doc_id"]: row for _, row in documents.iterrows()}


# --------------------------------------------------------------------- quarter


def test_quarter_is_the_calendar_quarter_of_the_date() -> None:
    dates = pd.Series(["2023-10-01", "2023-12-31", "2024-01-01", "2024-06-30"])
    assert quarter_label(dates).tolist() == ["2023Q4", "2023Q4", "2024Q1", "2024Q2"]


def test_filings_are_grouped_by_the_quarter_they_were_filed_in() -> None:
    documents = sec_only(
        sec_passages(
            (CIK_A, "acc-1", "2023-12-31", 0, "late December"),
            (CIK_A, "acc-2", "2024-01-02", 0, "early January"),
        ),
        filings((CIK_A, "acc-1", "2023-12-31", 1), (CIK_A, "acc-2", "2024-01-02", 1)),
    )
    assert documents["doc_id"].tolist() == [f"{FIRM_A}_2023Q4_sec", f"{FIRM_A}_2024Q1_sec"]


# -------------------------------------------------------------------- ordering


def test_sec_passages_follow_filing_date_then_accession_then_paragraph() -> None:
    # Given shuffled: the later filing first, and paragraphs out of order.
    documents = sec_only(
        sec_passages(
            (CIK_A, "acc-9", "2024-03-01", 0, "fourth"),
            (CIK_A, "acc-2", "2024-02-01", 7, "third"),
            (CIK_A, "acc-2", "2024-02-01", 3, "second"),
            (CIK_A, "acc-1", "2024-02-01", 5, "first"),
        ),
        filings(
            (CIK_A, "acc-1", "2024-02-01", 1),
            (CIK_A, "acc-2", "2024-02-01", 2),
            (CIK_A, "acc-9", "2024-03-01", 1),
        ),
    )
    [text] = documents["text"]
    assert text == PASSAGE_SEPARATOR.join(["first", "second", "third", "fourth"])


def test_call_turns_follow_call_date_then_keydevid_then_turn() -> None:
    calls = call_list(
        (FIRM_A, 20, 200, "2024-02-01"),
        (FIRM_A, 10, 100, "2024-02-01"),
        (FIRM_A, 5, 50, "2024-03-15"),
    )
    turns = call_turns(
        calls, (50, 1, "fourth"), (200, 1, "third"), (100, 9, "second"), (100, 2, "first")
    )

    [text] = calls_only(calls, turns)["text"]

    assert text == PASSAGE_SEPARATOR.join(["first", "second", "third", "fourth"])


# ------------------------------------------------------------------------- cap


def firm_quarter_passages(*texts: str) -> pd.DataFrame:
    return pd.DataFrame({"gvkey": FIRM_A, "quarter": "2024Q1", "text": list(texts)})


def test_cap_cuts_between_passages() -> None:
    # Ten characters each, so with the two-character separator they end at
    # characters 10, 22 and 34. Only the first two end within the cap of 25.
    passages = firm_quarter_passages("a" * 10, "b" * 10, "c" * 10)

    [document] = capped_documents(passages, SMALL_CAP).to_dict("records")

    assert document["text"] == PASSAGE_SEPARATOR.join(["a" * 10, "b" * 10])
    assert document["n_passages"] == 2
    assert document["n_chars"] == 22
    assert document["n_chars_uncapped"] == 34
    assert document["truncated"]


def test_passages_within_the_cap_are_all_kept() -> None:
    passages = firm_quarter_passages("a" * 10, "b" * 10)

    [document] = capped_documents(passages, SMALL_CAP).to_dict("records")

    assert document["n_passages"] == 2
    assert not document["truncated"]


def test_a_first_passage_longer_than_the_cap_is_cut_rather_than_dropped() -> None:
    passages = firm_quarter_passages("a" * (SMALL_CAP + 5), "b" * 10)

    [document] = capped_documents(passages, SMALL_CAP).to_dict("records")

    assert document["text"] == "a" * SMALL_CAP
    assert document["n_passages"] == 1
    assert document["truncated"]


# ------------------------------------------------------------------ none rows


def test_filings_without_ai_passages_become_prefilled_none() -> None:
    documents = by_id(
        sec_only(
            sec_passages((CIK_A, "acc-1", "2024-02-01", 0, "AI text")),
            filings(
                (CIK_A, "acc-1", "2024-02-01", 1),
                # Same quarter as an AI filing: the quarter still has AI text.
                (CIK_A, "acc-2", "2024-03-01", 0),
                (CIK_A, "acc-3", "2024-05-01", 0),
                (CIK_B, "acc-4", "2024-05-01", 0),
            ),
        )
    )

    assert documents[f"{FIRM_A}_2024Q1_sec"]["stage_prefilled"] is pd.NA
    for doc_id in [f"{FIRM_A}_2024Q2_sec", f"{FIRM_B}_2024Q2_sec"]:
        none_row = documents[doc_id]
        assert none_row["stage_prefilled"] == STAGE_NONE
        assert none_row["text"] is pd.NA
        assert none_row["n_passages"] == none_row["n_chars"] == 0
        assert not none_row["truncated"]


def test_calls_without_ai_turns_become_prefilled_none() -> None:
    calls = call_list((FIRM_A, 10, 100, "2024-02-01"), (FIRM_A, 11, 110, "2024-05-01"))
    turns = call_turns(calls, (100, 1, "AI text"))

    documents = by_id(calls_only(calls, turns))

    assert documents[f"{FIRM_A}_2024Q1_call"]["stage_prefilled"] is pd.NA
    assert documents[f"{FIRM_A}_2024Q2_call"]["stage_prefilled"] == STAGE_NONE


def test_a_quarter_without_any_filing_gets_no_row() -> None:
    # Firm A filed in 2024 Q1 and Q3 only; firm B never filed.
    documents = sec_only(
        sec_passages((CIK_A, "acc-1", "2024-02-01", 0, "AI text")),
        filings((CIK_A, "acc-1", "2024-02-01", 1), (CIK_A, "acc-3", "2024-08-01", 0)),
    )
    assert documents["doc_id"].tolist() == [f"{FIRM_A}_2024Q1_sec", f"{FIRM_A}_2024Q3_sec"]


# ---------------------------------------------------------------------- firms


def test_a_call_listed_under_two_gvkeys_is_in_both_firms_documents() -> None:
    calls = call_list((FIRM_A, 10, 100, "2024-02-01"), (FIRM_B, 10, 100, "2024-02-01"))
    turns = call_turns(calls, (100, 1, "shared AI text"))

    documents = by_id(calls_only(calls, turns))

    assert list(documents) == [f"{FIRM_A}_2024Q1_call", f"{FIRM_B}_2024Q1_call"]
    assert all(row["text"] == "shared AI text" for row in documents.values())


def test_only_the_sample_firms_get_documents() -> None:
    # CIK 1003 belongs to a study firm outside this run's sample.
    documents = sec_only(
        sec_passages((1003, "acc-1", "2024-02-01", 0, "AI text")),
        filings((1003, "acc-1", "2024-02-01", 1), (CIK_A, "acc-2", "2024-02-01", 0)),
    )
    assert documents["gvkey"].tolist() == [FIRM_A]


# --------------------------------------------------------------------- doc ids


def test_doc_ids_are_readable_unique_and_do_not_depend_on_row_order() -> None:
    passages = sec_passages(
        (CIK_A, "acc-1", "2024-02-01", 0, "one"),
        (CIK_B, "acc-2", "2024-02-01", 0, "two"),
        (CIK_A, "acc-3", "2024-05-01", 0, "three"),
    )
    counts = filings(
        (CIK_A, "acc-1", "2024-02-01", 1),
        (CIK_B, "acc-2", "2024-02-01", 1),
        (CIK_A, "acc-3", "2024-05-01", 1),
    )
    shuffled = sec_only(passages.iloc[::-1], counts.iloc[::-1])

    documents = sec_only(passages, counts)

    assert documents["doc_id"].tolist() == [
        f"{FIRM_A}_2024Q1_sec",
        f"{FIRM_A}_2024Q2_sec",
        f"{FIRM_B}_2024Q1_sec",
    ]
    pd.testing.assert_frame_equal(documents, shuffled)
    assert set(OUTPUT_COLUMNS) <= set(documents.columns)
