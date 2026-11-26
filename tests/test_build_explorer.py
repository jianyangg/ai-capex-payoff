"""Checks of the explorer's data file on small made-up tables (no result files are read)."""

import json

import pandas as pd
import pytest

from src.charts.build_explorer import (
    ADOPTION_GROUPS, JS_VARIABLE, PATH_YEARS, SECTOR_NAMES, STAGES, as_javascript, build_data,
    check_group_sizes, public_results_folder, read_columns, sector_stages, stage_series,
)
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


def payoff_table() -> pd.DataFrame:
    """One grid row and the three headline rows. Needed growth of 4% is reached by 1 of the 2 stretches below."""
    return pd.DataFrame({
        "case": ["grid", "low", "central", "high"], "anchor": ["low", None, None, None],
        "discount_rate": [0.09, None, None, None], "ai_margin": [0.25, None, None, None],
        "us_share": 0.5, "business_share": 0.75, "value_multiple": 1.5, "required_2035_musd": 109.0,
        "ai_bill_musd": 40.0, "cash_flow_gain_needed_musd": 60.0, "ai_bill_per_100_sales": 2.0,
        "profit_lift_before_ai_bill": 0.3, "profit_trend_real": 0.03, "needed_real_profit_growth": 0.04,
        "share_of_windows_reaching": 0.5,
    })


HISTORY = pd.DataFrame({"start_year": [1947, 1948], "end_year": [1956, 1957], "real_growth": [0.02, 0.06]})


def tables(**replaced: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Return the five made-up tables build_data takes, with any of them swapped for another."""
    stages = pd.concat([stage_rows("sector", 51, [30, 31]), stage_rows("sector", 21, [8, 9])])
    adoption = pd.concat([stage_rows("group", group, [50, 60]) for group in ADOPTION_GROUPS])
    return {"required": required_table(), "payoff": payoff_table(), "history": HISTORY,
            "stages": stages, "adoption": adoption, **replaced}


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
    # 1 of the 2 stretches reaches 4%, so a share of 0.9 cannot have come from this history file.
    stale = payoff_table().assign(share_of_windows_reaching=0.9)
    with pytest.raises(ValueError, match="disagree"):
        build_data(**tables(payoff=stale))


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
