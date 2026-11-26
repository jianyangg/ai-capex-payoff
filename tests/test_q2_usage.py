"""Checks of the Step 25 adoption classes, the usage share and the small-cell rule."""

import numpy as np
import pandas as pd
import pytest

from src.analysis.q2_event_study import OUTCOMES
from src.analysis.q2_usage import (
    ADOPTERS, CHECK_ALL_FIRMS, CHECK_TRIMMED, CHECK_WITHOUT_CHIP_MAKERS, NON_ADOPTERS, adoption_class, association,
    hype_gap, outlier_checks, trim_extreme_changes, using_intensity,
)

OUTCOME_NAMES = [outcome.name for outcome in OUTCOMES]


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


def firm_rows(n_users: int, n_non_users: int, naics4: str | None = None) -> pd.DataFrame:
    """Made-up firms: users have half their quarters at `using`, non-users none; outcomes are random noise.

    Every firm is in industry `naics4`. Without one, the firms are spread
    over ten service industries (5410 to 5419), so there are ten clusters.
    """
    n = n_users + n_non_users
    random = np.random.default_rng(seed=0)
    industries = naics4 if naics4 is not None else [f"541{i % 10}" for i in range(n)]
    table = pd.DataFrame({"using_share": [0.5] * n_users + [0.0] * n_non_users, "naics4": industries,
                          "group": ["high_ai", "low_ai"] * (n // 2)})
    return table.assign(**{name: random.normal(size=n) for name in OUTCOME_NAMES})


def test_the_chip_maker_check_drops_firms_whose_industry_code_starts_with_334() -> None:
    chip_makers = pd.concat([firm_rows(4, 2, "3341"), firm_rows(2, 2, "3344")])
    others = firm_rows(20, 20)
    table = outlier_checks(pd.concat([chip_makers, others], ignore_index=True))
    firms_counted = (table["n_firms_using"] + table["n_firms_not_using"]).groupby(table["check"]).unique()
    assert firms_counted[CHECK_ALL_FIRMS].tolist() == [50]
    assert firms_counted[CHECK_WITHOUT_CHIP_MAKERS].tolist() == [40]  # the 10 chip makers are gone, for every outcome


def test_the_trim_drops_only_the_extreme_one_percent_of_each_outcome_and_leaves_other_outcomes_alone() -> None:
    first, second, third = OUTCOME_NAMES
    # 200 firms: the bottom 1% of `first` is firms 0 and 1 and the top 1% is firms 198 and 199.
    # `second` runs the other way round but over the same firms; `third` is extreme for firms 50, 51, 52 and 53.
    firms = pd.DataFrame({first: np.arange(200.0), second: np.arange(200.0)[::-1],
                          third: np.roll(np.arange(200.0), 52)})
    trimmed = trim_extreme_changes(firms)
    assert trimmed.index[trimmed[first].isna()].tolist() == [0, 1, 198, 199]
    assert trimmed.index[trimmed[second].isna()].tolist() == [0, 1, 198, 199]
    assert trimmed.index[trimmed[third].isna()].tolist() == [50, 51, 52, 53]
    kept = trimmed[first].notna()
    assert trimmed.loc[kept, first].equals(firms.loc[kept, first])   # values inside the 1% cut-offs are untouched
    assert trimmed.loc[[0, 1, 198, 199], third].notna().all()        # extreme in `first`, still counted for `third`
    assert firms[first].notna().all()                                # the table passed in is not changed


def test_a_check_with_under_five_firms_on_a_side_is_left_out() -> None:
    # 10 non-users in all, but 6 of them are chip makers, so the check without chip makers has only 4.
    firms = pd.concat([firm_rows(4, 6, "3344"), firm_rows(26, 4)], ignore_index=True)
    table = outlier_checks(firms)
    assert CHECK_WITHOUT_CHIP_MAKERS not in set(table["check"])
    assert set(table["check"]) == {CHECK_ALL_FIRMS, CHECK_TRIMMED}
    assert table.columns.tolist()[:3] == ["outcome", "check", "variant"]
