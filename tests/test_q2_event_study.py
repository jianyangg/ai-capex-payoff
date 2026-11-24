"""Checks of the Step 24 sample rules on made-up firms."""

import numpy as np
import pandas as pd
import pytest

from src.analysis.q2_event_study import (
    MIN_QUARTERS_BEFORE,
    OUTCOMES,
    fit_event_study,
    recentre_on_pre_average,
    recentring_weights,
    balanced,
    firms_per_period,
    measurable_firms,
    no_deep_losses_before,
    publishable_periods,
    smallest_detectable_effect,
    equivalence_test,
    two_way_demean,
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


def test_event_periods_with_a_group_under_five_firms_are_not_published() -> None:
    def firms(first: int, count: int, high_ai: int, rel_qs: list[int]) -> pd.DataFrame:
        return pd.concat([pd.DataFrame({"gvkey": str(first + i), "high_ai": high_ai, "rel_q": rel_qs})
                          for i in range(count)])

    # Six low-AI firms report in both quarters; of six high-AI firms, only four report in quarter -2.
    rows = pd.concat([firms(0, 6, 0, [-2, 0]), firms(10, 4, 1, [-2, 0]), firms(20, 2, 1, [0])])
    counts = firms_per_period(rows, "rel_q").set_index("k")
    assert counts.loc[-2].tolist() == [4, 6] and counts.loc[0].tolist() == [6, 6]

    coefficients = pd.DataFrame({"k": [-2, 0], "beta": [0.1, 0.2]})
    assert publishable_periods(coefficients, counts.reset_index())["k"].tolist() == [0]


def test_recentring_weights_subtract_the_average_of_the_published_pre_periods() -> None:
    # Estimated coefficients for periods -3, -2, 0 (the reference -1 is not estimated).
    weights = recentring_weights([-3, -2, 0], periods=[-3, -2, -1, 0])
    # Three published pre periods (-3, -2 and the reference), so each pre beta is weighted 1/3.
    assert weights[3].tolist() == pytest.approx([-1 / 3, -1 / 3, 1.0])   # period 0
    assert weights[2].tolist() == pytest.approx([-1 / 3, -1 / 3, 0.0])   # the reference: 0 minus the average
    betas = np.array([0.3, 0.6, 0.5])
    recentred = weights @ betas
    assert recentred[:3].mean() == pytest.approx(0.0)                      # pre periods average zero
    assert recentred[3] - recentred[0] == pytest.approx(betas[2] - betas[0])  # differences are unchanged


def test_recentred_event_study_matches_the_fit_when_only_the_reference_is_before() -> None:
    """With the reference as the only published pre period, re-centring changes nothing."""
    rng = np.random.default_rng(0)
    firms, periods = 40, [-1, 0, 1]
    rows = pd.DataFrame({"gvkey": np.repeat(np.arange(firms), len(periods)), "rel_q": periods * firms})
    rows = rows.assign(high_ai=(rows["gvkey"] % 2).astype(int), industry=rows["gvkey"] % 10,
                       y=rng.normal(size=len(rows)) + 0.5 * (rows["gvkey"] % 2) * (rows["rel_q"] >= 0))
    rows = rows.assign(firm_id=rows["gvkey"], time_id=rows["rel_q"] + 1, cluster_id=rows["industry"])
    fit = fit_event_study(rows.rename(columns={"y": "forecast_revision"}), OUTCOMES[2])
    table = recentre_on_pre_average(fit, "rel_q", [-1, 0, 1], n_clusters=10).set_index("k")
    assert table.loc[0, "beta"] == pytest.approx(fit.coef().iloc[0])
    assert table.loc[0, "se"] == pytest.approx(fit.se().iloc[0])
    assert table.loc[-1, ["beta", "se"]].tolist() == pytest.approx([0.0, 0.0])


# ------------------------------------------------ equivalence test (TOST)


def test_a_small_precise_effect_is_equivalent() -> None:
    # 90% interval about 0.002 +- 1.7 x 0.002, well inside +-0.01.
    low, high, p, equivalent = equivalence_test(effect=0.002, se=0.002, n_clusters=40, delta=0.01)
    assert equivalent and -0.01 < low < high < 0.01 and p < 0.05


def test_a_small_but_noisy_effect_is_not_equivalent() -> None:
    # Same point estimate, but the interval reaches past +-0.01: "inconclusive", not "no gain".
    _, high, p, equivalent = equivalence_test(effect=0.002, se=0.01, n_clusters=40, delta=0.01)
    assert not equivalent and high > 0.01 and p > 0.05


def test_equivalence_p_value_is_the_larger_one_sided_p() -> None:
    # An effect right on the upper bound gives a one-sided p of exactly 0.5.
    _, _, p, _ = equivalence_test(effect=0.01, se=0.002, n_clusters=40, delta=0.01)
    assert p == pytest.approx(0.5)


def test_two_way_demeaning_removes_firm_and_period_averages() -> None:
    # An unbalanced panel: firm b misses period 2, so one pass would not be enough.
    firm = pd.Series(["a", "a", "a", "b", "b", "c", "c", "c"])
    period = pd.Series([1, 2, 3, 1, 3, 1, 2, 3])
    values = pd.Series([1.0, 4.0, 2.0, 5.0, 3.0, 0.5, 2.5, 7.0])
    left = two_way_demean(values, firm, period)
    assert left.groupby(firm).mean().abs().max() < 1e-8
    assert left.groupby(period).mean().abs().max() < 1e-8


def test_an_outcome_made_only_of_firm_and_period_effects_has_no_spread_left() -> None:
    firm = pd.Series(["a", "a", "b", "b", "c"])
    period = pd.Series([1, 2, 1, 2, 1])
    values = pd.Series([10 + 1, 10 + 3, 20 + 1, 20 + 3, 30 + 1], dtype=float)
    assert two_way_demean(values, firm, period).abs().max() < 1e-8
