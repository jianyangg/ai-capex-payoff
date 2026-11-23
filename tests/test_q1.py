"""Checks of the reverse DCF maths (Step 22), on made-up round numbers."""

import pandas as pd
import pytest

from src.analysis.q1_reverse_dcf import (
    EXPLICIT_YEARS,
    TERMINAL_GROWTH,
    ai_value,
    enterprise_values,
    firm_value,
    future_ai_value,
    required_ai_growth,
)

CURRENT_YEAR = 2026
AI_FIRST = 50_000.0  # US$ millions
TARGET = 3_000_000.0  # an AI value of US$3 trillion


def test_firm_value_matches_a_hand_calculation_with_no_growth() -> None:
    # Flat cash flows of 10 a year at 10%: ten years of an annuity plus a tail
    # that grows at TERMINAL_GROWTH, worth 10 * 1.03 / (0.10 - 0.03) in year 10.
    annuity = sum(10 / 1.1**t for t in range(1, EXPLICIT_YEARS + 1))
    tail = 10 * (1 + TERMINAL_GROWTH) / (0.10 - TERMINAL_GROWTH) / 1.1**EXPLICIT_YEARS
    assert firm_value(100, 0.0, 0.10, 0.10) == pytest.approx(annuity + tail)


def test_the_baseline_drops_the_years_already_passed() -> None:
    # Value now = (year 1 cash flow + value at year 1) / 1.1, so the value at
    # year 1 of the remaining years is 1.1 * value now - year 1 cash flow.
    now = firm_value(100, 0.05, 0.10, 0.10)
    first_cash_flow = 100 * 1.05 * 0.10
    assert firm_value(100, 0.05, 0.10, 0.10, years_passed=1) == pytest.approx(1.1 * now - first_cash_flow)


def test_the_solved_growth_reproduces_the_ai_value() -> None:
    g = required_ai_growth(TARGET, AI_FIRST, 0.25, 0.09, CURRENT_YEAR)
    assert future_ai_value(AI_FIRST, g, 0.25, 0.09, CURRENT_YEAR) == pytest.approx(TARGET, rel=0.001)


def test_a_higher_margin_needs_less_growth() -> None:
    low, high = (required_ai_growth(TARGET, AI_FIRST, m, 0.09, CURRENT_YEAR) for m in (0.15, 0.35))
    assert high < low


def test_a_higher_discount_rate_needs_more_growth() -> None:
    low, high = (required_ai_growth(TARGET, AI_FIRST, 0.25, r, CURRENT_YEAR) for r in (0.08, 0.10))
    assert high > low


def test_no_change_since_the_base_date_leaves_no_ai_value() -> None:
    # Same day, same EV, same rate: the baseline is the EV itself, so AI value is 0.
    _, baseline, value_of_ai = ai_value(1_000, 1_000, 200, 0.2, 0.09, 0.09, years_passed=0)
    assert baseline == pytest.approx(1_000) and value_of_ai == pytest.approx(0, abs=1e-6)


def test_enterprise_value_counts_unlisted_shares_through_cshoq() -> None:
    # One firm: 10 listed shares on secd, but 15 shares in total (5 unlisted class B).
    prices = pd.DataFrame({"gvkey": ["1", "1"], "iid": ["01", "02"], "datadate": ["2022-12-30"] * 2,
                           "prccd": [2.0, 2.1], "cshoc": [10.0, 1.0]})
    fundq = pd.DataFrame({"gvkey": ["1"], "datadate": ["2022-12-31"], "cshoq": [15.0],
                          "dlttq": [4.0], "dlcq": [1.0], "cheq": [3.0]})
    fundq_earlier = fundq.assign(datadate="2022-09-30")
    # The quarter after the day is ignored; the one before is used.
    both = pd.concat([fundq_earlier, fundq])
    assert enterprise_values(prices, both, ["1"], pd.Timestamp("2022-12-30").date()) == pytest.approx(2.0 * 15 + 4 + 1 - 3)
