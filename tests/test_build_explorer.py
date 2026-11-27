"""Checks of the explorer's data file on small made-up tables (no result files are read)."""

import json

import pandas as pd
import pytest

from src.analysis.q1_customer_payoff import Economy, payoff
from src.analysis.q2_event_study import OUTCOMES
from src.charts.build_explorer import (
    ADOPTION_GROUPS, CONTEXT_SIZE_CUTOFF_MUSD, JS_VARIABLE, PATH_YEARS, PAYOFF_ECONOMY_COLUMNS, SECTOR_NAMES, STAGES,
    as_javascript, base_rates, build_data, check_group_sizes, exposure_effects, growth_ladder, growth_ranges,
    labelling_setups, market_reactions, middle_case, public_results_folder, read_columns, sector_stages, spark_sizes,
    stage_series, talk_use_gap, usage_effects, with_interval,
)
from src.charts.make_charts import ADOPTION_LABELS, TERM_LABELS, VARIANT_LABELS
from src.common.config import PROJECT_ROOT, load_config
from src.llm.build_stage_table import MIN_FIRMS_PER_PUBLIC_CELL

CONFIG_DIR = PROJECT_ROOT / "config"


def stage_rows(label_column: str, label: object, n_firms: list[int]) -> pd.DataFrame:
    """Return one made-up stage row per firm count, for the quarters from 2022 Q3 on."""
    quarters = [str(quarter) for quarter in pd.period_range("2022Q3", periods=len(n_firms), freq="Q")]
    return pd.DataFrame({label_column: label, "quarter": quarters, "share_none": 0.4, "share_talks": 0.3,
                         "share_testing": 0.2, "share_using": 0.1, "n_firms": n_firms})


def required_table() -> pd.DataFrame:
    """Two paths for the five builders and one for the Nvidia group, which must be left out."""
    rows = pd.DataFrame({"group": ["big5", "big5", "big5_plus_nvda"], "anchor": ["low", "high", "low"],
                         "discount_rate": 0.09, "ai_margin": 0.25, "required_growth": [0.5, 0.2, 0.6],
                         "valuation_date": "2026-11-23"})
    for step, year in enumerate(PATH_YEARS):
        rows[f"required_{year}"] = [100.0 + step, 400.0 + step, 900.0 + step]
    return rows


HISTORY = pd.DataFrame({"start_year": [1947, 1948], "end_year": [1956, 1957], "real_growth": [0.02, 0.06]})
LEVELS = pd.DataFrame({"year": [1946, 1947, 1948], "profits_busd": [10.0, 9.0, 11.0]})
# Every year the two stretches in HISTORY span, 1947 to 1957.
PRICES = pd.DataFrame({"year": range(1947, 1958), "real_profits_index": 100.0, "real_stock_price_index": 100.0})
# A made-up economy for the payoff rows: profits of 1,000, sales of 5,000 and GDP of 3,000 in 2035 (US$ millions),
# a usual real profit growth of 3% a year, and the two past stretches above.
ECONOMY = Economy(profits_2035=1000.0, profit_trend_real=0.03, profit_windows=HISTORY, sales_2035=5000.0,
                  gdp_2035=3000.0, it_boom_extra=0.016, latest_productivity_quarter="2026Q3")
# The two paths of required_table end at 109 and 409 in 2035, so the smallest, middle and largest are these.
LOWEST_2035, MIDDLE_2035, HIGHEST_2035 = 109.0, 259.0, 409.0
# The central choices of US share, new-value share and cash back per $1 paid.
CENTRAL_CHOICES = (0.5, 0.75, 1.5)


def payoff_table(grid_choices: tuple[tuple[float, float, float], ...] = (CENTRAL_CHOICES,)) -> pd.DataFrame:
    """The three headline rows, then one grid row of the low-start path per set of choices in `grid_choices`.

    Every row is made by the analysis step's own `payoff`, as the real file
    is, so the rows agree with each other and with HISTORY. The low and high
    rows take the smallest and largest 2035 revenue of required_table, and
    the central row the middle one with the central choices.
    """
    headline = {"low": (LOWEST_2035, 0.4, 0.6, 1.0), "central": (MIDDLE_2035, *CENTRAL_CHOICES),
                "high": (HIGHEST_2035, 0.6, 0.9, 2.0)}
    rows = [{"case": case, "anchor": None, "discount_rate": None, "ai_margin": None, **payoff(*inputs, ECONOMY)}
            for case, inputs in headline.items()]
    rows += [{"case": "grid", "anchor": "low", "discount_rate": 0.09, "ai_margin": 0.25,
              **payoff(LOWEST_2035, *choices, ECONOMY)} for choices in grid_choices]
    return pd.DataFrame(rows)


# ---- made-up tables for the newer panels
# Two size cut-offs the five builders use (low start: 100, high start: 400) and the comparison cut-off.
LOW_CUTOFF, HIGH_CUTOFF = 100.0, 400.0


def base_rate_table() -> pd.DataFrame:
    """One revenue case per starting point for the five builders, and one Nvidia-group row that must be left out."""
    return pd.DataFrame({
        "group": ["big5", "big5", "big5_plus_nvda"], "anchor": ["low", "high", "low"], "discount_rate": 0.09,
        "ai_margin": 0.25, "required_growth_nominal": [0.55, 0.22, 0.6], "required_growth_real": [0.52, 0.2, 0.57],
        "size_cutoff_musd": [LOW_CUTOFF, HIGH_CUTOFF, LOW_CUTOFF], "n_cases": [600, 90, 600],
        "n_firms": [50, 10, 50], "n_firms_achieving": 0, "firm_share_upper_95": [0.06, 0.26, 0.06],
    })


def exceedance_table(reaching_low: tuple[int, int] = (20, 5)) -> pd.DataFrame:
    """Two growth rates per size cut-off. `reaching_low` is how many of the 50 low-start firms reached each."""
    return pd.DataFrame({
        "size_cutoff_musd": [LOW_CUTOFF] * 2 + [HIGH_CUTOFF] * 2 + [CONTEXT_SIZE_CUTOFF_MUSD] * 2,
        "real_growth_at_least": [0.05, 0.10] * 3,
        "share_of_cases": [0.2, 0.05, 0.1, 0.0, 0.3, 0.1],
        "n_firms_reaching": [*reaching_low, 6, 0, 300, 100],
        "n_cases": [600] * 2 + [90] * 2 + [9000] * 2,
        "n_firms": [50] * 2 + [10] * 2 + [1000] * 2,
    })


LEVEL = pd.DataFrame({"group": ["big5", "big5", "big5_plus_nvda"], "anchor": ["high", "low", "low"],
                      "min": [1.0, 2.0, 9.0], "median": [3.0, 4.0, 9.0], "max": [5.0, 6.0, 9.0],
                      "largest_five_firm_sales_musd": 7.0, "largest_five_firm_year": 2012})
PRODUCTIVITY = pd.DataFrame({"period": ["since ChatGPT", "1973-1995 slowdown"], "start_quarter": ["2022Q4", "1973Q4"],
                             "end_quarter": ["2026Q3", "1995Q4"], "growth": [0.027, 0.015]})


def gap_table(n_firms: list[int]) -> pd.DataFrame:
    """Sector 51, one row per firm count, from 2022 Q3: 60% at least talk about AI and 20% use it."""
    quarters = [str(quarter) for quarter in pd.period_range("2022Q3", periods=len(n_firms), freq="Q")]
    return pd.DataFrame({"sector": 51, "quarter": quarters, "n_firms": n_firms, "share_talks_or_above": 0.6,
                         "share_using": 0.2, "hype_gap": 0.4})


def coefficient_table(n_firms_low: int = 40) -> pd.DataFrame:
    """Two periods (the one before ChatGPT and the one it came out in) for each of the three outcomes."""
    return pd.concat([
        pd.DataFrame({"outcome": outcome.name, "k": [0, -1], "beta": [0.02, 0.0], "ci_low": [-0.01, -0.02],
                      "ci_high": [0.05, 0.02], "n_firms_high": 50, "n_firms_low": n_firms_low})
        for outcome in OUTCOMES
    ])


def effect_table(variant: str, effect: float) -> pd.DataFrame:
    """One average effect per outcome under one version of the test, with every column q2_main.csv has."""
    return pd.DataFrame({
        "outcome": [outcome.name for outcome in OUTCOMES], "variant": variant, "effect": effect, "se": 0.01,
        "p_wild": 0.2, "n_clusters": 101, "n_firms_high": 50, "n_firms_low": 40, "mde": 0.03,
        "p_pre_slope_wild": 0.5, "p_pre_slope_recent_wild": 0.4,
    })


def usage_table() -> pd.DataFrame:
    """Every way of counting "uses AI", for every outcome."""
    return pd.DataFrame([
        {"outcome": outcome.name, "variant": variant, "b": 0.01, "ci_low": -0.01, "ci_high": 0.03, "p_wild": 0.3,
         "n_firms_using": 70, "n_firms_not_using": 60}
        for outcome in OUTCOMES for variant in ADOPTION_LABELS
    ])


def reaction_table(p_values: tuple[float, ...] = (0.9, 0.6, 0.04, 0.3)) -> pd.DataFrame:
    """The four groups of events for the share-price reaction, with one clustered p-value each."""
    return pd.DataFrame({"reaction": "stock_pct", "variant": "main", "term": list(TERM_LABELS), "slope": 0.1,
                         "ci_low": -1.0, "ci_high": 1.2, "p_cluster": list(p_values), "n_events": 100, "n_firms": 12})


def spark_table() -> pd.DataFrame:
    """Two runs on one machine (4 CPUs) and two on 8 workers (16 CPUs), listed out of order."""
    return pd.DataFrame({
        "workers": [8, 1, 1, 8], "run": [1, 1, 2, 2], "wall_seconds": [310.0, 590.0, 610.0, 290.0],
        "input_gb": 0.9, "speedup": [1.9, 1.02, 0.98, 2.1], "task_vcpus": [16, 4, 4, 16],
        "cost_usd": [0.07, 0.04, 0.04, 0.09], "cost_per_gb": [0.08, 0.04, 0.04, 0.10],
    })


LLM_RUNS = pd.DataFrame({"config": ["hosted model", "own model"], "source": ["sec", "call"], "n_units": [500, 400],
                         "docs_per_hour": [1000.0, 300.0], "wall_hours": [0.5, 1.3], "usd_total": [2.0, 0.1],
                         "usd_per_1000_docs": [4.0, 0.25]})
ACCURACY = {"sec": {"n_units": 250, "passes": False, "llm_vs_human": {"accuracy": 0.8, "kappa": 0.6, "confusion": {}},
                    "baseline_vs_human": {"accuracy": 0.5, "kappa": 0.1}}}


def tables(**replaced: object) -> dict[str, object]:
    """Return the made-up tables build_data takes, with any of them swapped for another."""
    stages = pd.concat([stage_rows("sector", 51, [30, 31]), stage_rows("sector", 21, [8, 9])])
    adoption = pd.concat([stage_rows("group", group, [50, 60]) for group in ADOPTION_GROUPS])
    return {"required": required_table(), "payoff": payoff_table(), "history": HISTORY, "levels": LEVELS,
            "prices": PRICES, "stages": stages, "adoption": adoption, "base_rate": base_rate_table(), "exceedance": exceedance_table(),
            "level": LEVEL, "productivity": PRODUCTIVITY, "gap": gap_table([30, 31]),
            "coefficients": coefficient_table(), "main_effects": effect_table("main", 0.02),
            "robustness": effect_table("balanced panel", 0.01).drop(columns=["mde", "p_pre_slope_wild",
                                                                             "p_pre_slope_recent_wild"]),
            "usage": usage_table(), "reactions": reaction_table(), "spark": spark_table(), "llm_runs": LLM_RUNS,
            "accuracy": ACCURACY, **replaced}


# ------------------------------------------------------------- the licence rule
def test_a_row_under_the_licence_minimum_stops_the_build() -> None:
    too_small = stage_rows("sector", 51, [30, MIN_FIRMS_PER_PUBLIC_CELL - 1])
    with pytest.raises(ValueError, match="does not allow to be published"):
        check_group_sizes(too_small, "stage_by_industry_quarter.csv")
    with pytest.raises(ValueError, match="stage_by_industry_quarter.csv"):
        build_data(**tables(stages=too_small))


def test_a_small_adoption_group_stops_the_build_too() -> None:
    small_group = pd.concat([stage_rows("group", "high_ai", [50, 4]), stage_rows("group", "low_ai", [50, 60])])
    with pytest.raises(ValueError, match="q2_adoption.csv"):
        build_data(**tables(adoption=small_group))


def test_a_row_exactly_at_the_minimum_is_allowed() -> None:
    check_group_sizes(stage_rows("sector", 51, [MIN_FIRMS_PER_PUBLIC_CELL]), "stage_by_industry_quarter.csv")


def test_a_year_missing_from_profits_and_prices_stops_the_build() -> None:
    # The page shades each stretch on that chart, so every year from 1947 to 1957 must be there.
    with pytest.raises(ValueError, match="q1_profits_and_prices.csv has no row for \\[1952\\]"):
        build_data(**tables(prices=PRICES.query("year != 1952")))
    assert len(build_data(**tables())["profits_and_prices"]) == len(PRICES)


def test_the_trial_config_is_refused() -> None:
    # The trial's tables have the same names, so the public page would show trial numbers without any error.
    with pytest.raises(ValueError, match="The explorer shows the full run only"):
        public_results_folder(load_config(CONFIG_DIR / "trial.yaml"))
    assert public_results_folder(load_config(CONFIG_DIR / "cloud.yaml")) == PROJECT_ROOT / "results"


# ------------------------------------------------------------ the output shape
def test_the_data_holds_what_each_panel_needs() -> None:
    data = build_data(**tables())

    # Panel 1: only the five builders' paths, each with one revenue figure per year.
    assert [path["anchor"] for path in data["required_paths"]] == ["low", "high"]
    assert data["required_paths"][0]["revenue_musd"] == [100.0 + step for step in range(len(PATH_YEARS))]
    assert data["path_years"] == PATH_YEARS and data["valuation_date"] == "2026-11-23"

    # Panel 2: the grid row keeps its revenue case; the three headline rows come in a fixed order.
    assert len(data["payoff_grid"]) == 1 and data["payoff_grid"][0]["anchor"] == "low"
    assert [row["case"] for row in data["headline_cases"]] == ["low", "central", "high"]
    assert "anchor" not in data["headline_cases"][0]
    # The 2035 projections are only inputs of the middle case, so they stay out of the page's data.
    published = [*data["payoff_grid"], *data["headline_cases"], *data["middle_case"]["payoff_grid"]]
    assert not any(column in row for row in published for column in PAYOFF_ECONOMY_COLUMNS)
    assert data["profit_history"] == HISTORY.to_dict("records")

    # Panel 3: sectors in code order with plain names, quarters oldest first.
    assert [(sector["code"], sector["name"]) for sector in data["sectors"]] == [
        ("21", SECTOR_NAMES["21"]), ("51", "Information")]
    assert [row["quarter"] for row in data["sectors"][0]["quarters"]] == ["2022Q3", "2022Q4"]
    assert set(data["sectors"][0]["quarters"][0]) == {"quarter", "n_firms", *[f"share_{stage}" for stage in STAGES]}
    assert list(data["adoption"]) == ADOPTION_GROUPS
    assert data["min_firms"] == MIN_FIRMS_PER_PUBLIC_CELL


def test_the_file_is_one_javascript_statement_holding_json() -> None:
    text = as_javascript(build_data(**tables()))
    statement = text.split(f"{JS_VARIABLE} = ", maxsplit=1)[1]
    assert statement.endswith(";\n")
    # What follows the variable name must parse as JSON, which is how the browser reads it.
    assert json.loads(statement.removesuffix(";\n"))["stages"] == STAGES


def test_an_empty_cell_stops_the_build() -> None:
    # NaN is not valid JSON; the page would show it as a blank.
    data = build_data(**tables())
    data["payoff_grid"][0]["ai_bill_musd"] = float("nan")
    with pytest.raises(ValueError):
        as_javascript(data)


# ---------------------------------------------------------- failing loudly
def test_an_unknown_sector_code_stops_the_build() -> None:
    with pytest.raises(KeyError, match="sector code 12"):
        sector_stages(stage_rows("sector", 12, [30]))


def test_a_payoff_table_that_disagrees_with_the_history_stops_the_build() -> None:
    # HISTORY has 2 stretches, so a true share is 0, 0.5 or 1, and 0.9 cannot have come from this history file.
    stale = payoff_table().assign(share_of_windows_reaching=0.9)
    with pytest.raises(ValueError, match="disagree"):
        build_data(**tables(payoff=stale))


# ------------------------------------------------- the paper's middle case
def test_the_middle_case_is_the_central_row_and_the_middle_of_the_required_paths() -> None:
    table = payoff_table()
    middle = middle_case(required_table(), table, HISTORY, PRODUCTIVITY)
    central = table[table["case"] == "central"].iloc[0]

    # The five builders' two paths end at 109 and 409; the Nvidia group's 909 must not count.
    assert middle["n_paths"] == 2
    assert (middle["lowest_required_2035_musd"], middle["required_2035_musd"], middle["highest_required_2035_musd"]) == (
        LOWEST_2035, MIDDLE_2035, HIGHEST_2035)
    # With one set of choices in the grid there is one record, and it is the central row the paper quotes:
    # a bill of 259 x 0.5 x 0.75, i.e. $1.94 of every $100 of the 5,000 of sales.
    [record] = middle["payoff_grid"]
    assert record["ai_bill_musd"] == pytest.approx(MIDDLE_2035 * 0.5 * 0.75)
    assert record["ai_bill_per_100_sales"] == pytest.approx(1.9425)
    for column in ["ai_bill_musd", "profit_lift_before_ai_bill", "needed_real_profit_growth",
                   "share_of_windows_reaching", "extra_productivity_growth"]:
        assert record[column] == pytest.approx(central[column])
    assert "anchor" not in record and "case" not in record


def test_the_middle_case_has_one_record_per_set_of_choices_the_grid_offers() -> None:
    # Two values of the cash back per $1 paid in the grid, so the middle case offers the same two.
    table = payoff_table(grid_choices=(CENTRAL_CHOICES, (0.5, 0.75, 2.0)))
    records = middle_case(required_table(), table, HISTORY, PRODUCTIVITY)["payoff_grid"]
    assert [record["value_multiple"] for record in records] == [1.5, 2.0]
    assert all(record["required_2035_musd"] == MIDDLE_2035 for record in records)
    # $2.00 back per $1 needs a third more extra cash flow than $1.50 on the same bill.
    assert records[1]["ai_bill_musd"] == records[0]["ai_bill_musd"]
    assert records[1]["cash_flow_gain_needed_musd"] == pytest.approx(records[0]["cash_flow_gain_needed_musd"] * 2.0 / 1.5)


def test_a_central_row_that_is_not_the_middle_of_the_required_paths_stops_the_build() -> None:
    # The payoff file was made from other required paths: its central row holds 300, the paths' middle is 259.
    table = payoff_table()
    table.loc[table["case"] == "central", "required_2035_musd"] = 300.0
    with pytest.raises(ValueError, match="disagree on the middle 2035 revenue"):
        middle_case(required_table(), table, HISTORY, PRODUCTIVITY)


def test_a_central_row_the_formula_cannot_reproduce_stops_the_build() -> None:
    table = payoff_table()
    table.loc[table["case"] == "central", "ai_bill_per_100_sales"] = 9.9
    with pytest.raises(ValueError, match="differs from the central row"):
        middle_case(required_table(), table, HISTORY, PRODUCTIVITY)


def test_central_choices_missing_from_the_grid_stop_the_build() -> None:
    # The grid offers a US share of 0.6 only, so no control setting could show the central row's 0.5.
    with pytest.raises(ValueError, match="not one of the grid's choices"):
        middle_case(required_table(), payoff_table(grid_choices=((0.6, 0.75, 1.5),)), HISTORY, PRODUCTIVITY)


def test_a_missing_column_or_file_stops_the_build(tmp_path) -> None:
    (tmp_path / "table.csv").write_text("quarter,n_firms\n2022Q4,10\n")
    with pytest.raises(KeyError, match="share_using"):
        read_columns(tmp_path, "table.csv", ["quarter", "share_using"])
    with pytest.raises(FileNotFoundError):
        read_columns(tmp_path, "absent.csv", ["quarter"])


def test_quarters_after_the_last_analysed_quarter_are_left_out() -> None:
    # 2022 Q3 to 2026 Q4 is 18 quarters; the last two (2026 Q3 and Q4) are
    # still filling up with late filings, so the page stops at 2026 Q2 like Q2 does.
    rows = stage_rows("sector", "51", [10] * 18)
    kept = stage_series(rows)
    assert len(kept) == 16


# ------------------------------------------- how often companies grew that fast
def test_a_growth_ladder_gives_the_share_of_firms_at_each_rate() -> None:
    ladder = growth_ladder(exceedance_table(), LOW_CUTOFF)
    assert (ladder["n_firms"], ladder["n_cases"]) == (50, 600)
    # 20 and 5 of the 50 firms reached 5% and 10% a year: shares of 0.4 and 0.1, lowest rate first.
    assert [rung["real_growth_at_least"] for rung in ladder["rungs"]] == [0.05, 0.10]
    assert [rung["share_of_firms"] for rung in ladder["rungs"]] == pytest.approx([0.4, 0.1])


def test_one_to_four_firms_reaching_a_rate_stops_the_build() -> None:
    # 4 firms reaching a rate is a small cell under the licence. Zero firms is allowed (the high start has a zero).
    with pytest.raises(ValueError, match="does not allow to be published"):
        growth_ladder(exceedance_table(reaching_low=(20, MIN_FIRMS_PER_PUBLIC_CELL - 1)), LOW_CUTOFF)
    assert growth_ladder(exceedance_table(), HIGH_CUTOFF)["rungs"][1]["n_firms_reaching"] == 0


def test_a_size_cut_off_missing_from_the_ladder_file_stops_the_build() -> None:
    with pytest.raises(ValueError, match="no rows for a size cut-off"):
        growth_ladder(exceedance_table(), 12345.0)


def test_base_rates_keep_the_five_builders_only_and_one_ladder_per_starting_point() -> None:
    rates = base_rates(base_rate_table(), exceedance_table(), LEVEL)
    assert [case["anchor"] for case in rates["cases"]] == ["low", "high"]
    assert "group" not in rates["cases"][0]
    assert set(rates["ladders"]) == {"low", "high", "context"}
    assert rates["ladders"]["high"]["size_cutoff_musd"] == HIGH_CUTOFF
    assert rates["ladders"]["context"]["size_cutoff_musd"] == CONTEXT_SIZE_CUTOFF_MUSD
    assert rates["level"]["required_2035_real_musd"]["low"] == {"min": 2.0, "median": 4.0, "max": 6.0}
    assert rates["level"]["largest_five_firm_year"] == 2012


def low_start_cases(n_firms_achieving: list[int]) -> pd.DataFrame:
    """Three made-up low-start cases needing 40%, 50% and 60% a year after inflation, among 50 comparable firms."""
    return pd.DataFrame({
        "group": "big5", "anchor": "low", "discount_rate": [0.08, 0.09, 0.10], "ai_margin": 0.25,
        "required_growth_nominal": [0.43, 0.53, 0.63], "required_growth_real": [0.4, 0.5, 0.6],
        "size_cutoff_musd": LOW_CUTOFF, "n_cases": 600, "n_firms": 50, "n_firms_achieving": n_firms_achieving,
        "firm_share_upper_95": 0.06,
    })


def test_growth_ranges_give_the_slowest_and_fastest_growth_per_starting_point() -> None:
    ranges = growth_ranges(low_start_cases([7, 0, 0]))
    assert ranges["low"] == {
        "n_paths": 3, "required_growth_real": {"min": 0.4, "max": 0.6},
        "required_growth_nominal": {"min": 0.43, "max": 0.63}, "n_firms": 50,
        # 7 firms kept up the slowest rate, 40%. The zeros belong to the faster rates.
        "n_firms_achieving_slowest": 7,
    }
    assert set(base_rates(base_rate_table(), exceedance_table(), LEVEL)["ranges"]) == {"low", "high"}


def test_one_to_four_firms_reaching_the_slowest_growth_stop_the_build() -> None:
    with pytest.raises(ValueError, match="does not allow to be published"):
        growth_ranges(low_start_cases([MIN_FIRMS_PER_PUBLIC_CELL - 1, 0, 0]))


def test_too_few_comparable_firms_stop_the_build() -> None:
    small = base_rate_table().assign(n_firms=MIN_FIRMS_PER_PUBLIC_CELL - 1)
    with pytest.raises(ValueError, match="q1_base_rate.csv"):
        base_rates(small, exceedance_table(), LEVEL)


# ------------------------------------------- talking about AI against using it
def test_a_sector_quarter_under_the_licence_minimum_is_dropped_from_the_gap_table() -> None:
    # 2022 Q4 has 4 firms, so it must not reach the page. The quarters on either side stay.
    sectors = talk_use_gap(gap_table([30, MIN_FIRMS_PER_PUBLIC_CELL - 1, MIN_FIRMS_PER_PUBLIC_CELL]))
    assert len(sectors) == 1 and (sectors[0]["code"], sectors[0]["name"]) == ("51", "Information")
    assert [row["quarter"] for row in sectors[0]["quarters"]] == ["2022Q3", "2023Q1"]
    assert all(row["n_firms"] >= MIN_FIRMS_PER_PUBLIC_CELL for row in sectors[0]["quarters"])
    assert set(sectors[0]["quarters"][0]) == {"quarter", "n_firms", "share_talks_or_above", "share_using", "hype_gap"}
    # A sector left with no publishable quarter disappears, with no error.
    assert talk_use_gap(gap_table([1, 2])) == []


def test_the_gap_table_stops_at_the_last_analysed_quarter_and_names_its_sectors() -> None:
    assert len(talk_use_gap(gap_table([10] * 18))[0]["quarters"]) == 16  # 2022 Q3 to 2026 Q2
    with pytest.raises(KeyError, match="q2_hype_gap.csv has sector code 12"):
        talk_use_gap(gap_table([10]).assign(sector=12))


# ------------------------------------------- exposed firms, and firms that use AI
def test_the_interval_is_the_effect_plus_or_minus_t_times_the_standard_error() -> None:
    # With 101 clusters there are 100 degrees of freedom, where t for a 95% interval is 1.984.
    table = with_interval(pd.DataFrame({"effect": [0.02], "se": [0.01], "n_clusters": [101]}))
    assert table["ci_low"].iloc[0] == pytest.approx(0.02 - 1.984 * 0.01, abs=1e-5)
    assert table["ci_high"].iloc[0] == pytest.approx(0.02 + 1.984 * 0.01, abs=1e-5)


def test_exposure_effects_hold_one_record_per_outcome_with_the_main_version_first() -> None:
    made_up = tables()
    effects = exposure_effects(made_up["coefficients"], made_up["main_effects"], made_up["robustness"])
    assert [effect["outcome"] for effect in effects] == [outcome.name for outcome in OUTCOMES]
    assert [effect["annual"] for effect in effects] == [outcome.annual for outcome in OUTCOMES]
    first = effects[0]
    assert [point["k"] for point in first["points"]] == [-1, 0]  # periods in time order
    assert first["main"]["effect"] == 0.02 and first["main"]["ci_low"] < 0.02 < first["main"]["ci_high"]
    assert first["main"]["mde"] == 0.03
    assert [(version["label"], version["is_main"]) for version in first["versions"]] == [
        (VARIANT_LABELS["main"], True), (VARIANT_LABELS["balanced panel"], False)]


def test_a_period_with_too_few_firms_in_one_group_stops_the_build() -> None:
    # 50 high-AI firms are enough, but 4 low-AI firms are not: the smaller group decides.
    with pytest.raises(ValueError, match="q2_event_coefficients.csv"):
        build_data(**tables(coefficients=coefficient_table(n_firms_low=MIN_FIRMS_PER_PUBLIC_CELL - 1)))


def test_a_version_without_a_plain_name_stops_the_build() -> None:
    made_up = tables()
    unnamed = made_up["robustness"].assign(variant="a new check")
    with pytest.raises(KeyError, match="a new check"):
        exposure_effects(made_up["coefficients"], made_up["main_effects"], unnamed)


def test_usage_effects_name_each_use_measure_and_mark_the_main_one() -> None:
    effects = usage_effects(usage_table())
    assert [effect["outcome"] for effect in effects] == [outcome.name for outcome in OUTCOMES]
    assert [row["label"] for row in effects[0]["rows"]] == list(ADOPTION_LABELS.values())
    assert [row["is_main"] for row in effects[0]["rows"]] == [True, False, False]
    with pytest.raises(ValueError, match="q2_usage_association.csv"):
        usage_effects(usage_table().assign(n_firms_not_using=MIN_FIRMS_PER_PUBLIC_CELL - 1))


# ------------------------------------------------------------ market reactions
def test_market_reactions_count_the_estimates_below_the_p_value_bar() -> None:
    reactions = market_reactions(reaction_table())
    # One of the four made-up p-values (0.04) is below 0.05.
    assert (reactions["n_estimates"], reactions["n_clear"], reactions["smallest_p"]) == (4, 1, 0.04)
    assert reactions["terms"] == list(TERM_LABELS.values())
    assert [row["label"] for row in reactions["rows"]] == list(TERM_LABELS.values())
    with pytest.raises(ValueError, match="q3_reactions.csv"):
        market_reactions(reaction_table().assign(n_firms=MIN_FIRMS_PER_PUBLIC_CELL - 1))


# ------------------------------------------------------------ the system's cost
def test_spark_sizes_average_the_two_runs_of_each_cluster_and_give_the_ideal() -> None:
    spark = spark_sizes(spark_table())
    one_machine, eight_workers = spark["sizes"]
    assert (one_machine["workers"], eight_workers["workers"]) == (1, 8)
    assert one_machine["wall_seconds"] == pytest.approx(600.0) and one_machine["run_seconds"] == [590.0, 610.0]
    assert eight_workers["speedup"] == pytest.approx(2.0) and eight_workers["cost_per_gb"] == pytest.approx(0.09)
    # 16 CPUs against 4: a job that split perfectly would run 4 times as fast.
    assert (one_machine["ideal_speedup"], eight_workers["ideal_speedup"]) == (1.0, 4.0)
    assert spark["input_gb"] == 0.9


def test_spark_runs_on_different_amounts_of_data_stop_the_build() -> None:
    uneven = spark_table()
    uneven.loc[0, "input_gb"] = 5.0
    with pytest.raises(ValueError, match="different amounts of data"):
        spark_sizes(uneven)


def test_labelling_setups_keep_the_two_scores_of_the_blind_test_only() -> None:
    labelling = labelling_setups(LLM_RUNS, ACCURACY)
    assert [setup["config"] for setup in labelling["setups"]] == ["hosted model", "own model"]
    assert labelling["accuracy"] == {"n_units": 250, "passes": False, "model": {"accuracy": 0.8, "kappa": 0.6},
                                     "keyword_rule": {"accuracy": 0.5, "kappa": 0.1}}
    with pytest.raises(ValueError, match="no measured speed or cost"):
        labelling_setups(LLM_RUNS.assign(docs_per_hour=0.0), ACCURACY)
    with pytest.raises(KeyError, match="llm_accuracy.json"):
        labelling_setups(LLM_RUNS, {})


def test_the_data_holds_what_each_newer_panel_needs() -> None:
    data = build_data(**tables())
    assert set(data["base_rates"]["ladders"]) == {"low", "high", "context"}
    assert [period["period"] for period in data["productivity_history"]] == ["1973-1995 slowdown", "since ChatGPT"]
    assert data["payoff_grid"][0]["extra_productivity_growth"] == payoff(
        LOWEST_2035, *CENTRAL_CHOICES, ECONOMY)["extra_productivity_growth"]
    assert [sector["code"] for sector in data["talk_use_gap"]] == ["51"]
    assert (data["event_quarter"], data["event_fiscal_year"]) == ("2022Q4", 2023)
    assert len(data["exposure_effects"]) == len(data["usage_effects"]) == len(OUTCOMES)
    assert data["reactions"]["n_estimates"] == 4 and len(data["spark"]["sizes"]) == 2
    # Everything must survive the trip to JavaScript: no NaN, no pandas or numpy types json cannot write.
    assert as_javascript(data).endswith(";\n")
