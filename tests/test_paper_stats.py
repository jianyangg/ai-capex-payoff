"""Tests for the interval and star helpers in src/analysis/paper_stats.py (made-up numbers only)."""

import math

from src.analysis.paper_stats import stars, wilson_interval


def test_stars_follow_the_stated_cut_offs():
    # The paper states * p < 0.10, ** p < 0.05, *** p < 0.01; the boundaries themselves get fewer stars.
    assert stars(0.009) == "***"
    assert stars(0.01) == "**"
    assert stars(0.049) == "**"
    assert stars(0.05) == "*"
    assert stars(0.099) == "*"
    assert stars(0.10) == ""
    assert stars(float("nan")) == ""


def test_wilson_interval_matches_a_hand_computed_case():
    # 81 right out of 100: the Wilson 95% interval is about 0.722 to 0.875 (textbook formula).
    lo, hi = wilson_interval(81, 100)
    assert math.isclose(lo, 0.7222, abs_tol=1e-3)
    assert math.isclose(hi, 0.8749, abs_tol=1e-3)


def test_wilson_interval_stays_inside_zero_and_one():
    # The reason Wilson is used: a plain normal interval would go below 0 here.
    lo, hi = wilson_interval(0, 27)
    assert lo == 0 or lo > -1e-12
    assert 0 < hi < 1
