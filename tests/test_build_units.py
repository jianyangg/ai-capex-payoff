"""Checks how labelling units and firm-quarters are built, on made-up firms, filings and calls."""

import pandas as pd

from src.llm.build_units import (
    FIRM_QUARTER_COLUMNS,
    SENTENCE_JOINER,
    STAGE_NONE,
    UNIT_COLUMNS,
    build_units,
    call_inputs,
    quarter_label,
    sample_firm_ciks,
    sec_inputs,
    sentences,
    turn_pieces,
)

# A cap far below the real one, so the tests can use short made-up sentences.
SMALL_CAP = 30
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

# Three sentences of 13, 13 and 14 characters (trailing whitespace included),
# with a line break inside, as real turns have. Two fit within SMALL_CAP.
LONG_TURN = "We tested AI. It went well.\nWe now use AI."


def filings(*rows: tuple[int, str, str, int]) -> pd.DataFrame:
    """filing_counts rows, each given as (cik, accession, filed_date, n_ai_passages)."""
    return pd.DataFrame(
        [(cik, accession, "10-Q", filed, n) for cik, accession, filed, n in rows],
        columns=["cik", "accession", "form", "filed_date", "n_ai_passages"],
    )


def sec_passages(*rows: tuple[int, str, str, int, str]) -> pd.DataFrame:
    """passages rows, each given as (cik, accession, filed_date, para_id, text)."""
    return pd.DataFrame(
        [
            (cik, accession, "10-Q", filed, para, text, False)
            for cik, accession, filed, para, text in rows
        ],
        columns=["cik", "accession", "form", "filed_date", "para_id", "text", "truncated"],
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


def sec_only(
    passages: pd.DataFrame, counts: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build (units, firm_quarters) from SEC data alone (no calls)."""
    no_calls = call_list()
    sec = sec_inputs(passages, counts, FIRMS)
    calls = call_inputs(no_calls, call_turns(no_calls), SAMPLE_FIRMS, LARGE_CAP)
    return build_units(sec, calls)


def calls_only(
    calls: pd.DataFrame, turns: pd.DataFrame, cap: int = LARGE_CAP
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build (units, firm_quarters) from call data alone (no filings)."""
    sec = sec_inputs(sec_passages(), filings(), FIRMS)
    return build_units(sec, call_inputs(calls, turns, SAMPLE_FIRMS, cap))


def by_key(firm_quarters: pd.DataFrame) -> dict[tuple[str, str, str], pd.Series]:
    return {
        (row["gvkey"], row["quarter"], row["source"]): row for _, row in firm_quarters.iterrows()
    }


# --------------------------------------------------------------------- quarter


def test_quarter_is_the_calendar_quarter_of_the_date() -> None:
    dates = pd.Series(["2023-10-01", "2023-12-31", "2024-01-01", "2024-06-30"])
    assert quarter_label(dates).tolist() == ["2023Q4", "2023Q4", "2024Q1", "2024Q2"]


def test_filings_are_grouped_by_the_quarter_they_were_filed_in() -> None:
    units, _ = sec_only(
        sec_passages(
            (CIK_A, "acc-1", "2023-12-31", 0, "AI late December"),
            (CIK_A, "acc-2", "2024-01-02", 0, "AI early January"),
        ),
        filings((CIK_A, "acc-1", "2023-12-31", 1), (CIK_A, "acc-2", "2024-01-02", 1)),
    )
    assert units["unit_id"].tolist() == [f"{FIRM_A}_2023Q4_sec_0", f"{FIRM_A}_2024Q1_sec_0"]


# ------------------------------------------------------------------- splitting


def test_sentences_give_back_the_turn_exactly() -> None:
    parts = sentences(LONG_TURN)

    assert parts == ["We tested AI. ", "It went well.\n", "We now use AI."]
    assert SENTENCE_JOINER.join(parts) == LONG_TURN


def test_a_long_turn_is_split_at_sentence_ends_without_losing_text() -> None:
    turns = pd.DataFrame({"transcriptid": [1], "componentorder": [4], "componenttext": [LONG_TURN]})

    pieces = turn_pieces(turns, SMALL_CAP)

    assert pieces["text"].tolist() == ["We tested AI. It went well.\n", "We now use AI."]
    assert pieces["piece"].tolist() == [0, 1]
    assert (pieces["text"].str.len() <= SMALL_CAP).all()
    assert not pieces["truncated"].any()
    # Joining the pieces back gives the whole turn: no text was dropped.
    assert SENTENCE_JOINER.join(pieces["text"]) == LONG_TURN


def test_a_turn_within_the_cap_stays_one_piece() -> None:
    turns = pd.DataFrame({"transcriptid": [1], "componentorder": [4], "componenttext": [LONG_TURN]})

    pieces = turn_pieces(turns, LARGE_CAP)

    assert pieces["text"].tolist() == [LONG_TURN]
    assert pieces["piece"].tolist() == [0]


def test_only_a_sentence_longer_than_the_cap_is_cut() -> None:
    oversized = "AI " + "y" * SMALL_CAP + ". "
    turns = pd.DataFrame(
        {"transcriptid": [1], "componentorder": [4], "componenttext": [oversized + "We use AI."]}
    )

    pieces = turn_pieces(turns, SMALL_CAP)

    assert pieces["text"].tolist() == [oversized[:SMALL_CAP], "We use AI."]
    assert pieces["truncated"].tolist() == [True, False]


# -------------------------------------------------------------------- ordering


def test_sec_units_are_numbered_by_filing_date_then_accession_then_paragraph() -> None:
    # Given shuffled: the later filing first, and paragraphs out of order.
    units, _ = sec_only(
        sec_passages(
            (CIK_A, "acc-9", "2024-03-01", 0, "AI fourth"),
            (CIK_A, "acc-2", "2024-02-01", 7, "AI third"),
            (CIK_A, "acc-2", "2024-02-01", 3, "AI second"),
            (CIK_A, "acc-1", "2024-02-01", 5, "AI first"),
        ),
        filings(
            (CIK_A, "acc-1", "2024-02-01", 1),
            (CIK_A, "acc-2", "2024-02-01", 2),
            (CIK_A, "acc-9", "2024-03-01", 1),
        ),
    )
    assert units["text"].tolist() == ["AI first", "AI second", "AI third", "AI fourth"]
    assert units["unit_id"].tolist() == [f"{FIRM_A}_2024Q1_sec_{n}" for n in range(4)]


def test_call_units_are_numbered_by_call_date_then_keydevid_then_turn_then_piece() -> None:
    calls = call_list(
        (FIRM_A, 20, 200, "2024-02-01"),
        (FIRM_A, 10, 100, "2024-02-01"),
        (FIRM_A, 5, 50, "2024-03-15"),
    )
    turns = call_turns(
        calls, (50, 1, "AI last."), (200, 1, "AI third."), (100, 9, LONG_TURN), (100, 2, "AI first.")
    )

    units, _ = calls_only(calls, turns, SMALL_CAP)

    assert units["text"].tolist() == [
        "AI first.",
        "We tested AI. It went well.\n",
        "We now use AI.",
        "AI third.",
        "AI last.",
    ]
    assert units["unit_id"].tolist() == [f"{FIRM_A}_2024Q1_call_{n}" for n in range(5)]


# ------------------------------------------------------------ stable unit ids


def test_unit_ids_are_unique_and_do_not_depend_on_row_order() -> None:
    passages = sec_passages(
        (CIK_A, "acc-1", "2024-02-01", 0, "AI one"),
        (CIK_A, "acc-1", "2024-02-01", 8, "AI two"),
        (CIK_B, "acc-2", "2024-02-01", 0, "AI three"),
        (CIK_A, "acc-3", "2024-05-01", 0, "AI four"),
    )
    counts = filings(
        (CIK_A, "acc-1", "2024-02-01", 2),
        (CIK_B, "acc-2", "2024-02-01", 1),
        (CIK_A, "acc-3", "2024-05-01", 1),
    )

    units, firm_quarters = sec_only(passages, counts)
    shuffled_units, shuffled_quarters = sec_only(passages.iloc[::-1], counts.iloc[::-1])

    assert units["unit_id"].tolist() == [
        f"{FIRM_A}_2024Q1_sec_0",
        f"{FIRM_A}_2024Q1_sec_1",
        f"{FIRM_A}_2024Q2_sec_0",
        f"{FIRM_B}_2024Q1_sec_0",
    ]
    assert units["unit_id"].is_unique
    pd.testing.assert_frame_equal(units, shuffled_units)
    pd.testing.assert_frame_equal(firm_quarters, shuffled_quarters)
    assert units.columns.tolist() == UNIT_COLUMNS
    assert firm_quarters.columns.tolist() == FIRM_QUARTER_COLUMNS


# ------------------------------------------------------------- traceability


def test_sec_units_lead_back_to_their_filing_and_paragraph() -> None:
    passages = sec_passages(
        (CIK_A, "acc-1", "2024-02-01", 3, "AI in our products"),
        (CIK_A, "acc-2", "2024-02-15", 9, "AI in our factories"),
    )
    units, _ = sec_only(
        passages, filings((CIK_A, "acc-1", "2024-02-01", 1), (CIK_A, "acc-2", "2024-02-15", 1))
    )

    traced = units.merge(passages, on=["accession", "para_id"], suffixes=("", "_source"))

    assert len(traced) == len(units) == len(passages)
    assert (traced["text"] == traced["text_source"]).all()
    assert units[["transcriptid", "componentorder", "piece"]].isna().all().all()


def test_call_units_lead_back_to_their_turn_and_piece() -> None:
    calls = call_list((FIRM_A, 10, 100, "2024-02-01"))
    turns = call_turns(calls, (100, 7, LONG_TURN), (100, 9, "Short AI turn."))

    units, _ = calls_only(calls, turns, SMALL_CAP)

    trace = units[["transcriptid", "componentorder", "piece"]].astype(int)
    assert list(trace.itertuples(index=False, name=None)) == [(100, 7, 0), (100, 7, 1), (100, 9, 0)]
    # The pieces of each turn, joined in piece order, are that turn's text.
    rejoined = units.groupby("componentorder")["text"].agg(SENTENCE_JOINER.join)
    assert rejoined.to_dict() == {7: LONG_TURN, 9: "Short AI turn."}
    assert units[["accession", "para_id"]].isna().all().all()


# ------------------------------------------------------------- firm-quarters


def test_filings_without_ai_passages_become_prefilled_none() -> None:
    _, firm_quarters = sec_only(
        sec_passages(
            (CIK_A, "acc-1", "2024-02-01", 0, "AI text"),
            (CIK_A, "acc-1", "2024-02-01", 4, "more AI text"),
        ),
        filings(
            (CIK_A, "acc-1", "2024-02-01", 2),
            # Same quarter as an AI filing: the quarter still has AI text.
            (CIK_A, "acc-2", "2024-03-01", 0),
            (CIK_A, "acc-3", "2024-05-01", 0),
            (CIK_B, "acc-4", "2024-05-01", 0),
        ),
    )
    rows = by_key(firm_quarters)

    with_ai = rows[(FIRM_A, "2024Q1", "sec")]
    assert with_ai["n_units"] == 2
    assert with_ai["stage_prefilled"] is pd.NA
    for key in [(FIRM_A, "2024Q2", "sec"), (FIRM_B, "2024Q2", "sec")]:
        assert rows[key]["n_units"] == 0
        assert rows[key]["stage_prefilled"] == STAGE_NONE


def test_calls_without_ai_turns_become_prefilled_none() -> None:
    calls = call_list((FIRM_A, 10, 100, "2024-02-01"), (FIRM_A, 11, 110, "2024-05-01"))
    turns = call_turns(calls, (100, 1, "AI text."))

    units, firm_quarters = calls_only(calls, turns)
    rows = by_key(firm_quarters)

    assert units["unit_id"].tolist() == [f"{FIRM_A}_2024Q1_call_0"]
    assert rows[(FIRM_A, "2024Q1", "call")]["stage_prefilled"] is pd.NA
    assert rows[(FIRM_A, "2024Q2", "call")]["stage_prefilled"] == STAGE_NONE


def test_a_quarter_without_any_filing_gets_no_row() -> None:
    # Firm A filed in 2024 Q1 and Q3 only; firm B never filed.
    _, firm_quarters = sec_only(
        sec_passages((CIK_A, "acc-1", "2024-02-01", 0, "AI text")),
        filings((CIK_A, "acc-1", "2024-02-01", 1), (CIK_A, "acc-3", "2024-08-01", 0)),
    )
    assert list(by_key(firm_quarters)) == [(FIRM_A, "2024Q1", "sec"), (FIRM_A, "2024Q3", "sec")]


# ---------------------------------------------------------------------- firms


def test_a_call_listed_under_two_gvkeys_gives_units_to_both_firms() -> None:
    calls = call_list((FIRM_A, 10, 100, "2024-02-01"), (FIRM_B, 10, 100, "2024-02-01"))
    turns = call_turns(calls, (100, 1, LONG_TURN))

    units, firm_quarters = calls_only(calls, turns, SMALL_CAP)

    assert units["unit_id"].tolist() == [
        f"{FIRM_A}_2024Q1_call_0",
        f"{FIRM_A}_2024Q1_call_1",
        f"{FIRM_B}_2024Q1_call_0",
        f"{FIRM_B}_2024Q1_call_1",
    ]
    by_firm = units.groupby("gvkey")["text"].agg(list)
    assert by_firm[FIRM_A] == by_firm[FIRM_B]
    assert firm_quarters["n_units"].tolist() == [2, 2]


def test_only_the_sample_firms_get_units() -> None:
    # CIK 1003 belongs to a study firm outside this run's sample.
    units, firm_quarters = sec_only(
        sec_passages((1003, "acc-1", "2024-02-01", 0, "AI text")),
        filings((1003, "acc-1", "2024-02-01", 1), (CIK_A, "acc-2", "2024-02-01", 0)),
    )
    assert units.empty
    assert firm_quarters["gvkey"].tolist() == [FIRM_A]


# ---------------------------------------------------------- units need AI


def test_a_piece_without_an_ai_term_is_dropped() -> None:
    # The second piece of this turn holds only a neighbouring sentence.
    turn = "We tested AI. It went well.\nSales grew a lot."
    calls = call_list((FIRM_A, 10, 100, "2024-02-01"))

    units, firm_quarters = calls_only(calls, call_turns(calls, (100, 1, turn)), SMALL_CAP)

    assert units["text"].tolist() == ["We tested AI. It went well.\n"]
    assert units["unit_id"].tolist() == [f"{FIRM_A}_2024Q1_call_0"]
    assert firm_quarters["n_units"].tolist() == [1]


def test_a_quarter_whose_passages_lack_ai_terms_becomes_prefilled_none() -> None:
    _, firm_quarters = sec_only(
        sec_passages((CIK_A, "acc-1", "2024-02-01", 0, "Only a neighbouring paragraph.")),
        filings((CIK_A, "acc-1", "2024-02-01", 1)),
    )
    row = by_key(firm_quarters)[(FIRM_A, "2024Q1", "sec")]
    assert row["n_units"] == 0
    assert row["stage_prefilled"] == STAGE_NONE
