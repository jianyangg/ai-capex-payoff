"""Checks of the Step 24 sample rules on made-up firms."""

import pandas as pd

from src.analysis.q2_event_study import (
    MIN_QUARTERS_BEFORE,
    balanced,
    measurable_firms,
    no_deep_losses_before,
    smallest_detectable_effect,
)


def firm_rows(gvkey: str, rel_qs: list[int], margin: float = 0.1) -> pd.DataFrame:
    return pd.DataFrame({"gvkey": gvkey, "rel_q": rel_qs, "quarter": rel_qs,
                         "y": 1.0, "operating_margin_unclipped": margin})


def test_a_firm_needs_quarters_on_both_sides_of_chatgpt() -> None:
    enough = firm_rows("1", list(range(-MIN_QUARTERS_BEFORE, 1)))
    too_few_before = firm_rows("2", list(range(-MIN_QUARTERS_BEFORE + 1, 1)))
    nothing_after = firm_rows("3", list(range(-8, 0)))
    kept = measurable_firms(pd.concat([enough, too_few_before, nothing_after]), "y")
    assert set(kept["gvkey"]) == {"1"}


def test_deep_losses_are_judged_on_the_period_before_chatgpt_only() -> None:
    before = firm_rows("1", [-2, -1], margin=-2.0)  # deep loss before: dropped
    after = firm_rows("2", [-2, -1]).pipe(lambda d: pd.concat([d, firm_rows("2", [0], margin=-2.0)]))
    kept = no_deep_losses_before(pd.concat([before, after]))
    assert set(kept["gvkey"]) == {"2"}  # a loss after ChatGPT does not choose the sample


def test_balanced_keeps_firms_present_in_every_quarter() -> None:
    kept = balanced(pd.concat([firm_rows("1", [-1, 0, 1]), firm_rows("2", [-1, 0])]))
    assert set(kept["gvkey"]) == {"1"}


def test_few_clusters_make_the_detectable_effect_larger() -> None:
    assert smallest_detectable_effect(1.0, 10) > smallest_detectable_effect(1.0, 1000) > 2.79
