"""Checks of the customer payoff step on made-up round numbers (no network, no WRDS)."""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from src.analysis import q1_customer_payoff as payoff
from src.analysis.q1_customer_payoff import (
    BASE_YEAR, CENTRAL, GRID, HIGH, HISTORY_FIRST_YEAR, IT_BOOM, LOW, MIXED, PRE_BOOM, SHILLER_DATE, SHILLER_PRICE,
    SINCE_CHATGPT, WINDOW_YEARS, Economy, Range, builders_required, compound_growth, extra_growth_per_year,
    it_boom_extra, on_top_of, payoff_cases, productivity_history, profits_and_prices, q2_estimates, real_values,
    rolling_growth, share_reaching, us_share_range, weighted_us_share, yearly_level, yearly_stock_prices,
    years_since_path_start,
)
from src.ingest.public_download import (
    CPI_FILE, GDP_FILE, GROSS_OUTPUT_FILE, POTENTIAL_GDP_FILE, PRODUCTIVITY_FILE, PROFITS_FILE, PUBLIC_FILES,
)

# A made-up economy in US$ millions: profits of 1,000, sales of 10,000 and GDP of 5,000 in 2035.
ECONOMY = Economy(
    profits_2035=1_000.0, profit_trend_real=0.03,
    profit_windows=pd.DataFrame({"start_year": [1950, 1951, 1952, 1953], "end_year": [1959, 1960, 1961, 1962],
                                 "real_growth": [0.01, 0.03, 0.05, 0.08]}),
    sales_2035=10_000.0, gdp_2035=5_000.0, it_boom_extra=0.016, latest_productivity_quarter="2027Q2",
)
REQUIRED = pd.DataFrame({"anchor": ["low", "high"], "discount_rate": [0.08, 0.10], "ai_margin": [0.15, 0.35],
                         "required_2035_musd": [400.0, 800.0]})
US_SHARE = Range(low=0.4, central=0.5, high=0.6)


def test_growth_compounds() -> None:
    assert compound_growth(100, 121, 2) == pytest.approx(0.10)
    # A level 10% higher after 9 years needs a little less than 10% / 9 a year.
    extra = extra_growth_per_year(0.10)
    assert (1 + extra) ** WINDOW_YEARS == pytest.approx(1.10) and extra < 0.10 / WINDOW_YEARS
    assert on_top_of(0.03, 0.02) == pytest.approx(1.03 * 1.02 - 1)


def test_us_share_weights_each_firm_by_its_revenue() -> None:
    reported = pd.DataFrame({"us_revenue_musd": [90.0, 100.0], "total_revenue_musd": [100.0, 900.0]})
    # 190 of 1,000, not the plain average of 90% and 11%.
    assert weighted_us_share(reported) == pytest.approx(0.19)
    assert us_share_range(reported) == Range(low=pytest.approx(0.14), central=pytest.approx(0.19),
                                             high=pytest.approx(0.24))


def test_the_filed_us_revenue_covers_the_five_builders_with_sources() -> None:
    reported = payoff.read_us_revenue()
    assert reported["url"].str.startswith("https://").all()
    assert 0.3 < weighted_us_share(reported) < 0.8


def test_the_nvidia_group_is_left_out() -> None:
    path = pd.DataFrame({"group": ["big5", "big5_plus_nvda"], "anchor": "low", "discount_rate": 0.09,
                         "ai_margin": 0.25, "required_2035": [100.0, 999.0]})
    assert list(builders_required(path)["required_2035_musd"]) == [100.0]
    with pytest.raises(AssertionError, match="no rows for group big5"):
        builders_required(path[path["group"] != "big5"])


def test_a_year_missing_a_quarter_stops_the_run() -> None:
    quarters = pd.DataFrame({"observation_date": pd.to_datetime(["2025-01-01", "2025-04-01", "2025-07-01"]),
                             "X": [1.0, 2.0, 3.0]})
    with pytest.raises(AssertionError, match="3 value"):
        yearly_level(quarters, "X", 2025, periods_per_year=4)


def test_real_values_divide_by_the_years_average_cpi() -> None:
    cpi = pd.DataFrame({"observation_date": pd.to_datetime(["2000-01-01", "2000-07-01", "2009-06-01"]),
                        "CPIAUCSL": [90.0, 110.0, 200.0]})
    real = real_values(pd.Series({2000: 100.0, 2009: 400.0}), cpi)
    # Nominal profits rose 4 times and prices doubled, so real profits doubled.
    assert real[2009] / real[2000] == pytest.approx(2.0)
    with pytest.raises(AssertionError, match="no value for"):
        real_values(pd.Series({1990: 1.0}), cpi)


def test_rolling_growth_takes_every_nine_year_stretch() -> None:
    levels = pd.Series({year: 100 * 1.05 ** (year - 1950) for year in range(1950, 1962)})
    windows = rolling_growth(levels)
    assert list(windows["start_year"]) == [1950, 1951, 1952]  # 1953 would end in 1962, which is not there
    assert windows["real_growth"].to_numpy() == pytest.approx(0.05)
    assert share_reaching(windows, 0.05 - 1e-9) == 1.0 and share_reaching(windows, 0.06) == 0.0


def made_up_productivity(latest: str = "2026Q3") -> pd.DataFrame:
    """An index growing 1% a year, except 3% a year in the IT boom, quarter by quarter."""
    quarters = pd.period_range("1973Q4", latest, freq="Q")
    yearly = np.where((quarters > pd.Period("1995Q4")) & (quarters <= pd.Period("2004Q4")), 0.03, 0.01)
    index = 50 * np.cumprod((1 + yearly) ** 0.25)
    return pd.DataFrame({"observation_date": quarters.to_timestamp(), "OPHNFB": index})


def test_productivity_growth_is_measured_between_the_named_quarters() -> None:
    history = productivity_history(made_up_productivity()).set_index("period")
    assert history.loc[IT_BOOM, "growth"] == pytest.approx(0.03) and history.loc[IT_BOOM, "years"] == 9
    assert history.loc[PRE_BOOM, "growth"] == pytest.approx(0.01)
    assert history.loc[SINCE_CHATGPT, "end_quarter"] == "2026Q3"
    assert history.loc[SINCE_CHATGPT, "years"] == pytest.approx(3.75)
    assert it_boom_extra(history.reset_index()) == pytest.approx(0.02)


def test_growth_due_is_counted_from_the_middle_of_2026() -> None:
    assert years_since_path_start("2026Q3") == pytest.approx(0.125)
    assert years_since_path_start("2027Q2") == pytest.approx(0.875)
    assert years_since_path_start("2026Q1") == 0  # before the path starts, nothing is due


def test_the_central_case_matches_a_hand_calculation() -> None:
    cases = payoff_cases(REQUIRED, US_SHARE, ECONOMY)
    central = cases[cases["case"] == CENTRAL].iloc[0]
    # R is the median of 400 and 800. Bill = 600 x 0.5 x 0.75 = 225; gain = 225 x 1.5 = 337.5.
    assert central["required_2035_musd"] == 600
    assert central["ai_bill_musd"] == pytest.approx(225)
    assert central["cash_flow_gain_needed_musd"] == pytest.approx(337.5)
    assert central["profit_lift_before_ai_bill"] == pytest.approx(0.3375)
    assert central["profit_lift_after_ai_bill"] == pytest.approx(0.1125)  # (337.5 - 225) / 1,000
    extra = 1.3375 ** (1 / WINDOW_YEARS) - 1
    assert central["extra_profit_growth"] == pytest.approx(extra)
    assert central["needed_real_profit_growth"] == pytest.approx(1.03 * (1 + extra) - 1)  # about 6.4% a year
    assert central["share_of_windows_reaching"] == pytest.approx(0.25)  # only the 8% stretch
    assert central["best_window_real_growth"] == 0.08 and central["best_window_start"] == 1953
    assert central["ai_bill_per_100_sales"] == pytest.approx(2.25)
    assert central["return_needed_per_100_sales"] == pytest.approx(3.375)
    assert central["margin_rise_after_ai_bill"] == pytest.approx(0.01125)
    assert central["productivity_gain_2035"] == pytest.approx(0.0675)
    productivity_extra = 1.0675 ** (1 / WINDOW_YEARS) - 1
    assert central["extra_productivity_growth"] == pytest.approx(productivity_extra)
    assert central["productivity_gain_due_by_latest_quarter"] == pytest.approx((1 + productivity_extra) ** 0.875 - 1)


def test_break_even_leaves_profits_unchanged_after_the_bill() -> None:
    low = payoff_cases(REQUIRED, US_SHARE, ECONOMY).set_index("case").loc[LOW]
    assert low["value_multiple"] == 1.0 and low["required_2035_musd"] == 400
    assert low["profit_lift_after_ai_bill"] == 0 and low["margin_rise_after_ai_bill"] == 0
    assert low["profit_lift_before_ai_bill"] == pytest.approx(400 * 0.4 * 0.6 / 1_000)


def test_the_grid_holds_every_combination_and_the_named_cases_are_its_ends() -> None:
    cases = payoff_cases(REQUIRED, US_SHARE, ECONOMY)
    grid = cases[cases["case"] == GRID]
    assert len(grid) == len(REQUIRED) * 27 and len(cases) == len(grid) + 3
    assert not grid.duplicated(["anchor", "us_share", "business_share", "value_multiple"]).any()
    assert (grid["assumption_set"] == MIXED).sum() == len(REQUIRED) * 24
    named = cases.set_index("case")
    for column in ["cash_flow_gain_needed_musd", "extra_profit_growth", "extra_productivity_growth"]:
        assert named.loc[LOW, column] == pytest.approx(grid[column].min())
        assert named.loc[HIGH, column] == pytest.approx(grid[column].max())


def made_up_q2() -> pd.DataFrame:
    return pd.DataFrame({
        "outcome": ["operating_margin_bounded", "log_revenue_per_employee", "log_revenue_per_employee"],
        "variant": ["main", "main", "balanced panel"], "effect": [0.02, 0.0, 0.5],
        "ci90_low": [0.001, -0.04, 0.4], "ci90_high": [0.04, 0.04, 0.6], "mde": [0.03, 0.07, 0.9],
    })


def test_q2_estimates_come_from_the_main_rows_and_logs_become_proportions() -> None:
    estimates = q2_estimates(made_up_q2())
    assert estimates["q2_margin_effect"] == 0.02 and estimates["q2_margin_ci90_high"] == 0.04
    assert estimates["q2_revenue_per_employee_mde"] == pytest.approx(np.exp(0.07) - 1)
    with pytest.raises(AssertionError, match="no main row"):
        q2_estimates(made_up_q2().query("outcome != 'operating_margin_bounded'"))


def test_the_new_fred_series_are_downloaded_with_the_other_public_files() -> None:
    for file_name in [PROFITS_FILE, GROSS_OUTPUT_FILE, GDP_FILE, POTENTIAL_GDP_FILE, PRODUCTIVITY_FILE]:
        assert PUBLIC_FILES[file_name] == f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={file_name.removesuffix('.csv')}"


def made_up_shiller(last_year: int = BASE_YEAR + 1, last_month: int = 10) -> pd.DataFrame:
    """Shiller-style monthly prices, written year.month (1947.1 is October), growing 3% a year.

    Each price is the same all year, so a year's average is its price. The
    last year stops at `last_month`, like the real file part-way through a year.
    """
    rows = [(year + month / 100, 50 * 1.03 ** (year - HISTORY_FIRST_YEAR))
            for year in range(HISTORY_FIRST_YEAR, last_year + 1) for month in range(1, 13)
            if year < last_year or month <= last_month]
    # A blank row at the end, as the real file has below its last month.
    return pd.DataFrame(rows + [(np.nan, np.nan)], columns=[SHILLER_DATE, SHILLER_PRICE])


def test_only_complete_years_get_a_yearly_stock_price() -> None:
    prices = yearly_stock_prices(made_up_shiller())
    assert prices.index.min() == HISTORY_FIRST_YEAR and prices.index.max() == BASE_YEAR
    assert prices[HISTORY_FIRST_YEAR + 1] == pytest.approx(50 * 1.03)


def test_profits_and_prices_are_real_and_start_at_100() -> None:
    years = range(HISTORY_FIRST_YEAR, BASE_YEAR + 1)
    year_starts = pd.to_datetime([f"{year}-01-01" for year in years])
    profits = pd.DataFrame({"observation_date": year_starts,
                            PROFITS_FILE.removesuffix(".csv"): [10 * 1.06 ** (y - HISTORY_FIRST_YEAR) for y in years]})
    cpi = pd.DataFrame({"observation_date": year_starts,
                        CPI_FILE.removesuffix(".csv"): [20 * 1.02 ** (y - HISTORY_FIRST_YEAR) for y in years]})
    table = profits_and_prices(profits, cpi, made_up_shiller()).set_index("year")
    assert list(table.index) == list(years)
    assert table.loc[HISTORY_FIRST_YEAR].tolist() == [100, 100]
    # Profits grow 6% and prices 3% a year while the CPI grows 2%.
    assert table.loc[HISTORY_FIRST_YEAR + 1, "real_profits_index"] == pytest.approx(100 * 1.06 / 1.02)
    assert table.loc[HISTORY_FIRST_YEAR + 1, "real_stock_price_index"] == pytest.approx(100 * 1.03 / 1.02)
    with pytest.raises(AssertionError, match="no complete year"):
        profits_and_prices(profits, cpi, made_up_shiller(last_year=BASE_YEAR, last_month=11))


def write_made_up_inputs(folder) -> None:
    """Every file main() reads, with round numbers: results tables in `folder`, FRED files in folder/raw/public."""
    pd.DataFrame({"group": ["big5", "big5", "big5_plus_nvda"], "anchor": ["low", "high", "low"],
                  "discount_rate": 0.09, "ai_margin": 0.25,
                  "required_2035": [2_000_000.0, 3_000_000.0, 9_000_000.0]}).to_csv(
        folder / "q1_required_path.csv", index=False)
    made_up_q2().to_csv(folder / "q2_main.csv", index=False)
    public = folder / "raw" / "public"
    public.mkdir(parents=True)

    def save(file_name: str, dates, values) -> None:
        pd.DataFrame({"observation_date": dates, file_name.removesuffix(".csv"): values}).to_csv(
            public / file_name, index=False)

    years = range(HISTORY_FIRST_YEAR, BASE_YEAR + 1)
    year_starts = pd.to_datetime([f"{year}-01-01" for year in years])
    # Profits grow 6% a year and prices 2%, so real profits grow about 3.9% in every stretch.
    save(PROFITS_FILE, year_starts, [10 * 1.06 ** (year - HISTORY_FIRST_YEAR) for year in years])
    save(CPI_FILE, year_starts, [20 * 1.02 ** (year - HISTORY_FIRST_YEAR) for year in years])
    save(GDP_FILE, year_starts, [30_000.0] * len(year_starts))
    quarters = pd.period_range(f"{BASE_YEAR}Q1", "2035Q4", freq="Q")
    save(POTENTIAL_GDP_FILE, quarters.to_timestamp(), np.where(quarters.year == BASE_YEAR, 30_300.0, 45_000.0))
    base_quarters = pd.period_range(f"{BASE_YEAR}Q1", f"{BASE_YEAR}Q4", freq="Q").to_timestamp()
    save(GROSS_OUTPUT_FILE, base_quarters, [45_000.0] * 4)
    made_up_productivity().to_csv(public / PRODUCTIVITY_FILE, index=False)


def test_the_script_runs_end_to_end_on_made_up_files(tmp_path, monkeypatch, capsys) -> None:
    write_made_up_inputs(tmp_path)
    monkeypatch.setattr(payoff, "load_config", lambda: SimpleNamespace())
    monkeypatch.setattr(payoff, "results_path", lambda cfg: tmp_path)
    monkeypatch.setattr(payoff, "data_path", lambda cfg, *parts: str(tmp_path.joinpath(*parts)))
    monkeypatch.setattr(payoff, "read_shiller", lambda cfg: made_up_shiller())
    payoff.main()

    table = pd.read_csv(tmp_path / "q1_customer_payoff.csv")
    assert len(table) == 3 + 2 * 27  # the Nvidia row adds nothing
    central = table.set_index("case").loc[CENTRAL]
    assert central["required_2035_musd"] == 2_500_000
    # GDP is CBO's 2035 potential GDP, in US$ millions; sales keep their 1.5 times GDP of 2025.
    assert central["gdp_2035_musd"] == pytest.approx(45_000_000) and central["sales_2035_musd"] == pytest.approx(67_500_000)
    profits_base = 10 * 1.06 ** (BASE_YEAR - HISTORY_FIRST_YEAR)
    assert central["profits_2035_musd"] == pytest.approx(profits_base * 1.06**10 * 1_000)
    assert central["profit_trend_real"] == pytest.approx(1.06 / 1.02 - 1)
    assert central["q2_margin_effect"] == 0.02
    windows = pd.read_csv(tmp_path / "q1_profit_growth_history.csv")
    assert len(windows) == BASE_YEAR - WINDOW_YEARS - HISTORY_FIRST_YEAR + 1
    levels = pd.read_csv(tmp_path / "q1_profit_levels.csv")
    assert levels["year"].max() == BASE_YEAR
    prices = pd.read_csv(tmp_path / "q1_profits_and_prices.csv")
    assert prices["year"].tolist() == list(range(HISTORY_FIRST_YEAR, BASE_YEAR + 1))
    assert set(pd.read_csv(tmp_path / "q1_productivity_history.csv")["period"]) >= {IT_BOOM, PRE_BOOM, SINCE_CHATGPT}
    assert "POTENTIAL GDP" in capsys.readouterr().out  # the output says which GDP figure was used


def test_potential_gdp_far_from_actual_gdp_stops_the_run(tmp_path, monkeypatch) -> None:
    write_made_up_inputs(tmp_path)
    gdp = tmp_path / "raw" / "public" / GDP_FILE
    pd.read_csv(gdp).assign(GDPA=20_000.0).to_csv(gdp, index=False)
    monkeypatch.setattr(payoff, "load_config", lambda: SimpleNamespace())
    monkeypatch.setattr(payoff, "results_path", lambda cfg: tmp_path)
    monkeypatch.setattr(payoff, "data_path", lambda cfg, *parts: str(tmp_path.joinpath(*parts)))
    monkeypatch.setattr(payoff, "read_shiller", lambda cfg: made_up_shiller())
    with pytest.raises(AssertionError, match="not a fair stand-in"):
        payoff.main()
