"""Checks of the Step 23 base rate on made-up firms."""

import pandas as pd
import pytest

from src.analysis.q1_base_rate import WINDOW_YEARS, growth_cases, real_sales, share_achieved, shown_percentiles


def test_sales_are_put_in_2025_dollars() -> None:
    cpi = pd.DataFrame({"observation_date": pd.to_datetime(["2015-06-01", "2025-06-01"]), "CPIAUCSL": [100.0, 150.0]})
    sales = pd.DataFrame({"gvkey": ["1"], "fyear": [2015], "sale": [10.0]})
    assert real_sales(sales, cpi)["sale_real"].iloc[0] == pytest.approx(15.0)


def test_growth_is_yearly_over_the_window_and_a_gone_firm_has_none() -> None:
    sales = pd.DataFrame({
        "gvkey": ["1", "1", "2"],
        "fyear": [2010, 2010 + WINDOW_YEARS, 2010],
        "sale_real": [100.0, 100.0 * 2**WINDOW_YEARS, 100.0],
    })
    cases = growth_cases(sales, min_sales=50).set_index("gvkey")
    assert cases.loc["1", "growth"] == pytest.approx(1.0)  # doubled every year
    assert pd.isna(cases.loc["2", "growth"])  # firm 2 was gone


def test_a_gone_firm_counts_as_not_achieving_the_growth() -> None:
    cases = pd.DataFrame({"growth": [0.5, 0.1, float("nan"), float("nan")]})
    assert share_achieved(cases, 0.2) == pytest.approx(0.25)


def test_small_firms_and_late_start_years_are_not_cases() -> None:
    sales = pd.DataFrame({"gvkey": ["1", "2"], "fyear": [2010, 2020], "sale_real": [10.0, 100.0]})
    assert growth_cases(sales, min_sales=50).empty


def test_extreme_percentiles_are_hidden_when_few_cases_lie_beyond_them() -> None:
    growth = pd.Series([i / 100 for i in range(100)])
    shown = shown_percentiles(growth)
    assert 0.9 in shown and 0.99 not in shown  # only 1 case above the 99th percentile
