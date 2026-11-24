"""Checks the panel arithmetic on made-up firms. No WRDS data, no database."""

import numpy as np
import pandas as pd
import pytest

from src.analysis.panel import (
    LOWER_CLIP_QUANTILE,
    MIN_FIRMS_PER_PRINTED_AVERAGE,
    OUTCOMES,
    UPPER_CLIP_QUANTILE,
    build_panel,
    calendar_quarter,
    clip_outcomes,
    drop_non_positive_sales,
    group_year_means,
    one_row_per_firm_quarter,
    quarterly_revisions,
    revenue_per_employee,
    spread_over_fiscal_year,
    with_quarterly_capex,
)


def fiscal_quarters(gvkey: str, fyearq: int, capxy_by_fqtr: dict[int, float]) -> pd.DataFrame:
    """Return one made-up fundq row per fiscal quarter, with only the capex columns."""
    return pd.DataFrame(
        {
            "gvkey": gvkey,
            "fyearq": fyearq,
            "fqtr": list(capxy_by_fqtr),
            "capxy": list(capxy_by_fqtr.values()),
        }
    )


def test_quarterly_capex_is_the_difference_within_the_fiscal_year() -> None:
    # Year-to-date 10, 25, 45, 70 means the quarters spent 10, 15, 20 and 25.
    fundq = fiscal_quarters("A", 2023, {1: 10.0, 2: 25.0, 3: 45.0, 4: 70.0})
    assert with_quarterly_capex(fundq)["capex_q"].tolist() == [10.0, 15.0, 20.0, 25.0]


def test_first_quarter_capex_does_not_subtract_last_years_total() -> None:
    fundq = pd.concat(
        [fiscal_quarters("A", 2022, {4: 70.0}), fiscal_quarters("A", 2023, {1: 12.0})]
    )
    # Fiscal 2023 Q1 keeps its own 12. It must not become 12 - 70.
    assert with_quarterly_capex(fundq)["capex_q"].iloc[1] == 12.0


def test_capex_after_a_missing_quarter_is_empty_not_two_quarters_in_one() -> None:
    # Q2 is missing. Q3 minus Q1 would be 35, the spending of two quarters.
    fundq = fiscal_quarters("A", 2023, {1: 10.0, 3: 45.0, 4: 70.0})
    capex_q = with_quarterly_capex(fundq)["capex_q"]
    assert capex_q.iloc[0] == 10.0
    assert np.isnan(capex_q.iloc[1])
    assert capex_q.iloc[2] == 25.0


def test_capex_is_differenced_per_firm() -> None:
    fundq = pd.concat(
        [fiscal_quarters("A", 2023, {1: 10.0, 2: 25.0}), fiscal_quarters("B", 2023, {2: 99.0})]
    )
    # Firm B has no Q1 of its own, so firm A's Q1 must not be used for it.
    capex_q = with_quarterly_capex(fundq)["capex_q"]
    assert capex_q.tolist()[:2] == [10.0, 15.0]
    assert np.isnan(capex_q.iloc[2])


def test_june_fiscal_year_end_maps_to_calendar_quarters() -> None:
    # A fiscal year that ends on 30 June 2023: its four quarter-end dates.
    fiscal_quarter_ends = pd.Series(["2022-09-30", "2022-12-31", "2023-03-31", "2023-06-30"])
    quarters = calendar_quarter(fiscal_quarter_ends).astype(str).tolist()
    # Fiscal Q4 of fiscal 2023 is calendar 2023 Q2, and fiscal Q1 and Q2 fall
    # in calendar 2022.
    assert quarters == ["2022Q3", "2022Q4", "2023Q1", "2023Q2"]


def test_revisions_are_averaged_over_the_months_of_the_quarter() -> None:
    revisions = pd.DataFrame(
        {
            "ticker": ["AAA"] * 4,
            "statpers": ["2023-01-19", "2023-02-16", "2023-03-16", "2023-04-20"],
            "numest": [10.0, 10.0, 10.0, 8.0],
            "numup": [5.0, 2.0, 0.0, 0.0],
            "numdown": [0.0, 2.0, 2.0, 4.0],
        }
    )
    link = pd.DataFrame({"gvkey": ["001"], "ibtic": ["AAA"]})

    result = quarterly_revisions(revisions, link).set_index("quarter")["forecast_revision"]

    # 2023 Q1: months of +0.5, 0 and -0.2 average to 0.1. 2023 Q2 has one month.
    assert result[pd.Period("2023Q1")] == pytest.approx(0.1)
    assert result[pd.Period("2023Q2")] == pytest.approx(-0.5)


def test_revisions_of_tickers_outside_the_link_are_left_out() -> None:
    revisions = pd.DataFrame(
        {
            "ticker": ["AAA", "ZZZ"],
            "statpers": ["2023-01-19", "2023-01-19"],
            "numest": [4.0, 4.0],
            "numup": [1.0, 4.0],
            "numdown": [0.0, 0.0],
        }
    )
    link = pd.DataFrame({"gvkey": ["001"], "ibtic": ["AAA"]})
    result = quarterly_revisions(revisions, link)
    assert result["gvkey"].tolist() == ["001"]
    assert result["forecast_revision"].tolist() == [0.25]


def test_zero_and_negative_sales_are_dropped_but_missing_sales_are_kept() -> None:
    fundq = pd.DataFrame({"saleq": [100.0, 0.0, -5.0, np.nan]})
    kept = drop_non_positive_sales(fundq)["saleq"].tolist()
    assert kept[0] == 100.0
    assert np.isnan(kept[1])
    assert len(kept) == 2


def test_clipping_pulls_extremes_in_to_the_percentiles() -> None:
    # 0, 1, ..., 100: the 1st percentile is exactly 1 and the 99th exactly 99.
    values = np.arange(101, dtype=float)
    panel = pd.DataFrame({outcome: values for outcome in OUTCOMES})
    panel.loc[100, OUTCOMES[0]] = 1e9  # one absurd value

    clipped = clip_outcomes(panel)

    for outcome in OUTCOMES:
        assert clipped[outcome].min() == pytest.approx(100 * LOWER_CLIP_QUANTILE)
        assert clipped[outcome].max() == pytest.approx(100 * UPPER_CLIP_QUANTILE)
    # Values inside the range are untouched, and no row is removed.
    assert clipped[OUTCOMES[0]].iloc[50] == 50.0
    assert len(clipped) == len(panel)


def test_clipping_keeps_missing_values_missing() -> None:
    panel = pd.DataFrame({outcome: [1.0, 2.0, np.nan] for outcome in OUTCOMES})
    assert clip_outcomes(panel)[OUTCOMES[0]].isna().tolist() == [False, False, True]


def test_annual_value_is_repeated_in_every_quarter_of_its_fiscal_year() -> None:
    quarters = pd.DataFrame(
        {"gvkey": "001", "fyearq": [2022, 2023, 2023, 2023, 2023, 2024], "fqtr": [4, 1, 2, 3, 4, 1]}
    )
    # sale 500 (USD millions) / emp 2 (thousands) = 250; fiscal 2024 is not out yet.
    funda = pd.DataFrame(
        {"gvkey": ["001", "001"], "fyear": [2022, 2023], "sale": [300.0, 500.0], "emp": [2.0, 2.0]}
    )

    spread = spread_over_fiscal_year(quarters, revenue_per_employee(funda))

    assert spread["revenue_per_employee"].tolist()[:5] == [150.0, 250.0, 250.0, 250.0, 250.0]
    assert np.isnan(spread["revenue_per_employee"].iloc[5])


def test_rows_with_no_fiscal_year_are_dropped_so_the_spread_still_runs() -> None:
    # Two empty placeholder rows for one firm, as in the full run's funda.
    quarters = pd.DataFrame({"gvkey": "001", "fyearq": [2023], "fqtr": [1]})
    funda = pd.DataFrame(
        {
            "gvkey": ["001", "001", "001"],
            "fyear": [2023, np.nan, np.nan],
            "sale": [500.0, np.nan, np.nan],
            "emp": [2.0, np.nan, np.nan],
        }
    )

    annual = revenue_per_employee(funda)
    spread = spread_over_fiscal_year(quarters, annual)

    assert len(annual) == 1
    assert spread["revenue_per_employee"].tolist() == [250.0]


def test_zero_employees_gives_no_value() -> None:
    funda = pd.DataFrame({"gvkey": ["001"], "fyear": [2023], "sale": [500.0], "emp": [0.0]})
    assert revenue_per_employee(funda)["revenue_per_employee"].isna().all()


def test_two_fiscal_quarters_in_one_calendar_quarter_keep_the_later_one() -> None:
    quarters = pd.DataFrame(
        {
            "gvkey": "001",
            "datadate": pd.to_datetime(["2023-01-31", "2023-03-31"]),
            "fyearq": [2022, 2023],
            "fqtr": [4, 1],
        }
    )
    quarters["quarter"] = calendar_quarter(quarters["datadate"])
    kept = one_row_per_firm_quarter(quarters)
    assert kept["datadate"].tolist() == [pd.Timestamp("2023-03-31")]


def made_up_inputs() -> dict[str, pd.DataFrame]:
    """Two firms: 001 has a June fiscal year end and a group, 002 has neither."""
    fundq = pd.DataFrame(
        {
            "gvkey": ["001", "001", "001", "002", "002"],
            "datadate": ["2018-12-31", "2023-03-31", "2023-06-30", "2023-06-30", "2023-09-30"],
            "fyearq": [2019, 2023, 2023, 2023, 2023],
            "fqtr": [2, 3, 4, 2, 3],
            "saleq": [90.0, 100.0, 200.0, 0.0, 50.0],
            "oibdpq": [9.0, 20.0, 50.0, 1.0, 5.0],
            "capxy": [5.0, 30.0, 45.0, 4.0, 10.0],
        }
    )
    funda = pd.DataFrame({"gvkey": ["001"], "fyear": [2023], "sale": [600.0], "emp": [3.0]})
    link = pd.DataFrame({"gvkey": ["001"], "ibtic": ["AAA"]})
    revisions = pd.DataFrame(
        {
            "ticker": ["AAA"],
            "statpers": ["2023-05-18"],
            "numest": [4.0],
            "numup": [3.0],
            "numdown": [1.0],
        }
    )
    exposure = pd.DataFrame(
        {"gvkey": ["001", "002"], "naics4": ["5132", "9999"], "group": ["high_ai", None]}
    )
    return {
        "fundq": fundq,
        "funda": funda,
        "link": link,
        "revisions": revisions,
        "exposure": exposure,
    }


def test_build_panel_end_to_end() -> None:
    panel = build_panel(**made_up_inputs())
    rows = panel.assign(quarter=panel["quarter"].astype(str)).set_index(["gvkey", "quarter"])

    # 2018 Q4 is before the panel starts; firm 002's zero-sales quarter is dropped.
    assert list(rows.index) == [("001", "2023Q1"), ("001", "2023Q2"), ("002", "2023Q3")]

    june = rows.loc[("001", "2023Q2")]
    assert june["capex_q"] == 15.0
    assert june["revenue_per_employee"] == 200.0
    assert june["forecast_revision"] == 0.5
    assert june["group"] == "high_ai"

    # The dropped zero-sales quarter still serves as the previous quarter for capex.
    assert rows.loc[("002", "2023Q3"), "capex_q"] == 6.0
    # Firm 002 has no exposure group: kept, but flagged.
    assert rows["has_exposure_group"].tolist() == [True, True, False]


def test_printed_averages_never_describe_fewer_firms_than_the_minimum() -> None:
    n_big, n_small = MIN_FIRMS_PER_PRINTED_AVERAGE, MIN_FIRMS_PER_PRINTED_AVERAGE - 1
    panel = pd.DataFrame(
        {
            "gvkey": [f"F{i}" for i in range(n_big + n_small)],
            "group": ["high_ai"] * n_big + ["low_ai"] * n_small,
            "quarter": pd.Period("2023Q1"),
        }
    ).assign(**{outcome: 1.0 for outcome in OUTCOMES})

    means = group_year_means(panel)

    assert means.loc[("high_ai", 2023), OUTCOMES].tolist() == [1.0] * len(OUTCOMES)
    assert means.loc[("low_ai", 2023), OUTCOMES].isna().all()
    assert means["n_firms"].tolist() == [n_big, n_small]


def test_fiscal_year_change_keeps_the_later_quarter():
    """Two rows labelled 2023 Q2 (old and new fiscal calendar): keep the later one."""
    import datetime as dt
    from src.analysis.panel import one_row_per_fiscal_quarter
    fundq = pd.DataFrame({
        "gvkey": ["001", "001"],
        "fyearq": [2023, 2023],
        "fqtr": [2, 2],
        "datadate": [dt.date(2023, 6, 30), dt.date(2023, 9, 30)],
        "capxy": [10.0, 12.0],
    })
    kept = one_row_per_fiscal_quarter(fundq)
    assert len(kept) == 1
    assert kept["datadate"].iloc[0] == dt.date(2023, 9, 30)
