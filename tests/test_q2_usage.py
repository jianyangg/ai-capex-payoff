"""Checks of the Step 25 adoption classes, the usage share and the small-cell rule."""

import pandas as pd
import pytest

from src.analysis.q2_usage import (
    ADOPTERS, NON_ADOPTERS, adoption_class, association, hype_gap, using_intensity,
)


def stage_rows(gvkey: str, stages: list[str], first: str = "2024Q1") -> pd.DataFrame:
    quarters = pd.period_range(first, periods=len(stages), freq="Q")
    return pd.DataFrame({"gvkey": gvkey, "quarter": quarters, "stage": stages})


def test_adopters_use_ai_by_the_deadline_and_everyone_else_labelled_by_then_is_a_non_adopter() -> None:
    stages = pd.concat([
        stage_rows("early", ["talks", "using"]),                  # using in 2024 Q2
        stage_rows("late", ["talks", "using"], first="2025Q1"),   # using only in 2025: not labelled by the deadline
        stage_rows("talker", ["none", "talks", "talks"]),
        stage_rows("tester", ["talks", "testing"]),               # passed talks, never using
    ])
    assert adoption_class(stages).to_dict() == {"early": ADOPTERS, "talker": NON_ADOPTERS, "tester": NON_ADOPTERS}


def test_the_stricter_check_leaves_out_a_firm_using_ai_in_one_quarter_only() -> None:
    stages = pd.concat([stage_rows("once", ["using", "talks"]), stage_rows("twice", ["using", "using"]),
                        stage_rows("never", ["talks", "talks"])])
    assert adoption_class(stages, min_using_quarters=2).to_dict() == {"twice": ADOPTERS, "never": NON_ADOPTERS}


def test_using_intensity_counts_quarters_from_chatgpt_to_the_deadline() -> None:
    stages = stage_rows("firm", ["using", "using", "talks", "talks", "using"], first="2022Q3")  # 2022Q3..2023Q3
    assert using_intensity(stages)["firm"] == pytest.approx(2 / 4)  # 2022Q4..2023Q3: using, talks, talks, using


def test_association_is_not_published_with_under_five_firms_on_a_side() -> None:
    firms = pd.DataFrame({"y": range(10), "adopter": [1.0] * 6 + [0.0] * 4, "group": "high_ai",
                          "naics4": [str(i) for i in range(10)]})
    assert association(firms, "y", "adopter", "main") is None


def test_hype_gap_drops_sectors_with_too_few_firms() -> None:
    stages = pd.concat([stage_rows(str(i), ["talks"]) for i in range(6)])
    sectors = pd.Series({str(i): ("51" if i < 5 else "52") for i in range(6)})
    table = hype_gap(stages, sectors)
    assert table["sector"].tolist() == ["51"] and table["hype_gap"].iloc[0] == 1.0
