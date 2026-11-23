"""Checks that unit labels become one stage per firm-quarter by the guide's rules."""

import pandas as pd
import pytest

from src.llm.build_stage_table import (
    MIN_FIRMS_PER_PUBLIC_CELL,
    all_source_stages,
    check_labels,
    combine_sources,
    industry_quarter_shares,
    source_stages,
)


def units_table(*rows: tuple[str, str, str, str]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["unit_id", "gvkey", "quarter", "source"])


def labels_table(*rows: tuple[str, str | None]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "unit_id": [unit_id for unit_id, _ in rows],
            "stage": [stage for _, stage in rows],
            "error": [None if stage else "ValueError: bad" for _, stage in rows],
            "prompt_version": "v1",
        }
    )


def test_a_firm_quarter_takes_the_highest_stage_among_its_units() -> None:
    units = units_table(("a", "1", "2024Q1", "sec"), ("b", "1", "2024Q1", "sec"), ("c", "1", "2024Q1", "sec"))
    labels = labels_table(("a", "talks"), ("b", "using"), ("c", "testing"))
    assert source_stages(units, labels)["stage"].tolist() == ["using"]


def test_a_failed_unit_makes_the_stage_unknown_not_lower() -> None:
    # The failed unit might have been the firm's `using` evidence.
    units = units_table(("a", "1", "2024Q1", "sec"), ("b", "1", "2024Q1", "sec"))
    stages = source_stages(units, labels_table(("a", "talks"), ("b", None)))
    assert stages["stage"].isna().all()


def test_the_combined_stage_is_the_higher_source_and_no_call_is_not_none() -> None:
    firm_quarters = pd.DataFrame(
        {
            "gvkey": ["1", "1", "2"],
            "quarter": ["2024Q1", "2024Q1", "2024Q1"],
            "source": ["sec", "call", "sec"],
            "n_units": [1, 1, 0],
            "stage_prefilled": [None, None, "none"],
        }
    )
    from_units = pd.DataFrame(
        {"gvkey": ["1", "1"], "quarter": ["2024Q1", "2024Q1"], "source": ["sec", "call"], "stage": ["talks", "using"]}
    )
    table = combine_sources(all_source_stages(firm_quarters, from_units)).set_index("gvkey")
    assert table.loc["1", "stage"] == "using"  # the call is higher than the filing
    # Firm 2 had a filing with no AI text and no call: its stage is the filing's `none`.
    assert table.loc["2", "stage"] == "none" and pd.isna(table.loc["2", "stage_call"])


def test_an_unknown_source_makes_the_combined_stage_unknown() -> None:
    stages = pd.DataFrame(
        {"gvkey": ["1", "1"], "quarter": ["2024Q1", "2024Q1"], "source": ["sec", "call"], "stage": ["talks", None]}
    )
    assert combine_sources(stages)["stage"].isna().all()


def test_first_using_quarter_is_the_earliest_using_quarter() -> None:
    stages = pd.DataFrame(
        {
            "gvkey": ["1", "1", "1"],
            "quarter": ["2023Q4", "2024Q2", "2024Q3"],
            "source": ["sec", "sec", "sec"],
            "stage": ["talks", "using", "using"],
        }
    )
    assert set(combine_sources(stages)["first_using_quarter"]) == {"2024Q2"}


def test_check_labels_stops_on_a_missing_label_or_mixed_prompts() -> None:
    units = units_table(("a", "1", "2024Q1", "sec"), ("b", "1", "2024Q1", "sec"))
    with pytest.raises(AssertionError, match="no label yet"):
        check_labels(units, labels_table(("a", "talks")))
    mixed = labels_table(("a", "talks"), ("b", "talks")).assign(prompt_version=["v1", "v2"])
    with pytest.raises(AssertionError, match="several prompt versions"):
        check_labels(units, mixed)


def test_public_rows_below_the_firm_minimum_are_left_out() -> None:
    n_big = MIN_FIRMS_PER_PUBLIC_CELL
    gvkeys = [str(i) for i in range(n_big + 1)]
    stages = pd.DataFrame(
        {
            "gvkey": gvkeys,
            "quarter": "2024Q1",
            "stage": ["using"] + ["talks"] * (n_big - 1) + ["using"],
        }
    )
    # Firms 0..4 are in sector 51 (5 firms), firm 5 alone in sector 52.
    exposure = pd.DataFrame({"gvkey": gvkeys, "naics4": ["5112"] * n_big + ["5221"]})
    shares = industry_quarter_shares(stages, exposure).set_index("sector")
    assert shares.loc["51", "share_using"] == pytest.approx(1 / n_big)
    assert "52" not in shares.index  # one firm: the whole row, count included, is left out
