"""Checks of the Step 23 base rate on made-up firms."""

import pandas as pd
import pytest

from src.analysis.q1_base_rate import (
    GAP,
    GONE,
    GREW,
    WINDOW_YEARS,
    exceedance,
    firm_share_upper_bound,
    growth_cases,
    is_small_cell,
    largest_five_firm_sales,
    public_share,
    real_growth,
    real_sales,
    share_achieved,
    shown_percentiles,
)


def test_sales_are_put_in_2025_dollars() -> None:
    cpi = pd.DataFrame({"observation_date": pd.to_datetime(["2015-06-01", "2025-06-01"]), "CPIAUCSL": [100.0, 150.0]})
    sales = pd.DataFrame({"gvkey": ["1"], "fyear": [2015], "sale": [10.0]})
    assert real_sales(sales, cpi)["sale_real"].iloc[0] == pytest.approx(15.0)


def test_nominal_growth_is_divided_not_subtracted() -> None:
    assert real_growth(0.46, 0.02) == pytest.approx(1.46 / 1.02 - 1)


def test_outcomes_grew_gone_and_gap() -> None:
    start = 2010
    sales = pd.DataFrame({
        "gvkey": ["1", "1", "2", "3", "3"],
        "fyear": [start, start + WINDOW_YEARS, start, start, start + WINDOW_YEARS + 1],
        "sale_real": [100.0, 100.0 * 2**WINDOW_YEARS, 100.0, 100.0, 100.0],
    })
    cases = growth_cases(sales, min_sales=50).set_index("gvkey")
    assert cases.loc["1", "outcome"] == GREW and cases.loc["1", "growth"] == pytest.approx(1.0)
    assert cases.loc["2", "outcome"] == GONE and pd.isna(cases.loc["2", "growth"])
    # Firm 3 reports a year later, so it existed; the end year is just missing.
    assert cases.loc["3", "outcome"] == GAP and pd.isna(cases.loc["3", "growth"])


def test_gone_counts_as_not_achieving_and_gap_is_left_out() -> None:
    cases = pd.DataFrame({
        "growth": [0.5, 0.1, float("nan"), float("nan")],
        "outcome": [GREW, GREW, GONE, GAP],
    })
    assert share_achieved(cases, 0.2) == pytest.approx(1 / 3)


def test_small_firms_and_late_start_years_are_not_cases() -> None:
    sales = pd.DataFrame({"gvkey": ["1", "2"], "fyear": [2010, 2020], "sale_real": [10.0, 100.0]})
    assert growth_cases(sales, min_sales=50).empty


def test_one_to_four_firms_is_a_small_cell_but_zero_is_not() -> None:
    assert not is_small_cell(0) and is_small_cell(1) and is_small_cell(4) and not is_small_cell(5)


def test_a_share_resting_on_one_firm_is_hidden() -> None:
    cases = pd.DataFrame({"gvkey": ["1", "1", "2"], "growth": [0.5, 0.6, 0.0], "outcome": [GREW] * 3})
    assert pd.isna(public_share(cases, 0.4))
    assert public_share(cases, 0.9) == 0.0


def test_upper_bound_for_zero_of_n_firms() -> None:
    assert firm_share_upper_bound(0, 27) == pytest.approx(1 - 0.05 ** (1 / 27))


def test_percentiles_count_firms_not_cases() -> None:
    # 100 cases from 100 firms, except the top 10 cases all belong to firm "top".
    gvkeys = [str(i) for i in range(90)] + ["top"] * 10
    cases = pd.DataFrame({"gvkey": gvkeys, "growth": [i / 100 for i in range(100)], "outcome": [GREW] * 100})
    shown = shown_percentiles(cases)
    assert 0.5 in shown and 0.99 not in shown
    # Above the 90th percentile lie only firm 89 and firm "top": two firms.
    assert 0.9 not in shown


def test_exceedance_drops_small_cells() -> None:
    cases = pd.DataFrame({"gvkey": [str(i) for i in range(10)], "growth": [0.06] * 6 + [0.12] * 2 + [0.0] * 2,
                          "outcome": [GREW] * 10})
    rows = {row["real_growth_at_least"]: row for row in exceedance(cases, 1000)}
    assert rows[0.05]["n_firms_reaching"] == 8
    assert 0.10 not in rows  # 2 firms: a small cell
    assert rows[0.15]["n_firms_reaching"] == 0


def test_level_check_sums_the_five_biggest_firms_of_the_best_year() -> None:
    sales = pd.DataFrame({"fyear": [2000] * 6 + [2001] * 5, "sale_real": [1.0] * 6 + [2.0] * 5})
    assert largest_five_firm_sales(sales) == (2001, 10.0)
