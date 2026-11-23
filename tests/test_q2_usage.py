"""Checks of the Step 25 adoption classes and the small-cell rule."""

import pandas as pd

from src.analysis.q2_usage import ADOPTERS, TALKERS, adoption_class, hype_gap


def stage_rows(gvkey: str, stages: list[str], first: str = "2024Q1") -> pd.DataFrame:
    quarters = pd.period_range(first, periods=len(stages), freq="Q")
    return pd.DataFrame({"gvkey": gvkey, "quarter": quarters, "stage": stages})


def test_adopters_use_ai_by_the_deadline_and_talkers_never_pass_talks() -> None:
    stages = pd.concat([
        stage_rows("early", ["talks", "using"]),                  # using in 2024 Q2
        stage_rows("late", ["talks", "using"], first="2025Q1"),   # using only in 2025
        stage_rows("talker", ["none", "talks", "talks"]),
        stage_rows("tester", ["talks", "testing"]),               # passed talks, never using
    ])
    classes = adoption_class(stages)
    assert classes.to_dict() == {"early": ADOPTERS, "talker": TALKERS}


def test_hype_gap_drops_sectors_with_too_few_firms() -> None:
    stages = pd.concat([stage_rows(str(i), ["talks"]) for i in range(6)])
    sectors = pd.Series({str(i): ("51" if i < 5 else "52") for i in range(6)})
    table = hype_gap(stages, sectors)
    assert table["sector"].tolist() == ["51"] and table["hype_gap"].iloc[0] == 1.0
