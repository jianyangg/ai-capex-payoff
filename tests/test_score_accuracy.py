"""Checks the Step 18 scoring maths on made-up labels: no real data, no network."""

import pandas as pd
import pytest

from src.llm.label_units import NO_LABEL
from src.llm.labels import STAGES
from src.llm.score_accuracy import (
    PASS_MIN_KAPPA,
    agreement,
    doubly_labelled,
    human_agreement,
    pair_with_reference,
    passes,
    reference_stages,
    sec_test_table,
    source_result,
)


def answers(*rows: tuple[str, str, str]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["unit_id", "labeller", "stage"])


def pairs(human: list[str], model: list[str]) -> pd.DataFrame:
    return pd.DataFrame({"stage_human": human, "stage_model": model})


# Four units; u1 and u2 are labelled by two people, who disagree on u2.
ANSWERS = answers(
    ("u1", "jl", "talks"),
    ("u2", "jl", "using"),
    ("u3", "jl", "using"),
    ("u1", "vd", "talks"),
    ("u2", "vd", "testing"),
    ("u4", "wd", "talks"),
)
LLM = pd.DataFrame(
    {"unit_id": ["u1", "u2", "u3", "u4", "u9"], "stage": ["talks", "testing", "talks", "talks", "using"],
     "use_type": ["na", "product", "na", "na", "internal"]}
)
BASELINE = pd.DataFrame(
    {"unit_id": ["u1", "u2", "u3", "u4"], "baseline_stage": ["using", "talks", "talks", "talks"]}
)


def test_a_unit_two_people_labelled_gets_the_lower_of_their_two_stages() -> None:
    reference = reference_stages(ANSWERS).set_index("unit_id")["stage_human"]

    assert reference.to_dict() == {"u1": "talks", "u2": "testing", "u3": "using", "u4": "talks"}


def test_lower_follows_the_guide_order_not_the_alphabet() -> None:
    # Alphabetically "none" comes after "testing"; in the guide's order it is the lowest stage.
    reference = reference_stages(answers(("u1", "jl", "testing"), ("u1", "vd", "none")))

    assert reference["stage_human"].tolist() == ["none"]


def test_doubly_labelled_finds_only_the_units_with_two_labels() -> None:
    both = doubly_labelled(ANSWERS)

    assert both.to_dict(orient="records") == [
        {"unit_id": "u1", "stage_human": "talks", "stage_model": "talks"},
        {"unit_id": "u2", "stage_human": "using", "stage_model": "testing"},
    ]


def test_three_labels_on_one_unit_are_refused() -> None:
    with pytest.raises(AssertionError):
        doubly_labelled(answers(("u1", "jl", "talks"), ("u1", "vd", "talks"), ("u1", "wd", "talks")))


def test_accuracy_and_kappa_match_a_hand_calculation() -> None:
    # 3 of 4 agree, so accuracy is 0.75. The human says talks half the time
    # and the model three quarters, so they would agree by chance on
    # 0.5 * 0.75 + 0.5 * 0.25 = 0.5 of units. Kappa = (0.75 - 0.5) / (1 - 0.5) = 0.5.
    scores = agreement(pairs(["talks", "talks", "using", "using"], ["talks", "talks", "using", "talks"]))

    assert scores["n_units"] == 4
    assert scores["accuracy"] == 0.75
    assert scores["kappa"] == pytest.approx(0.5)


def test_the_confusion_table_has_human_rows_and_every_stage_in_guide_order() -> None:
    table = agreement(pairs(["talks", "talks", "using", "using"], ["talks", "talks", "using", "talks"]))[
        "confusion_human_rows"
    ]

    assert list(table) == STAGES
    assert list(table["using"]) == [*STAGES, NO_LABEL]
    assert table["using"] == {"none": 0, "talks": 1, "testing": 0, "using": 1, NO_LABEL: 0}
    assert sum(sum(row.values()) for row in table.values()) == 4


def test_full_agreement_is_kappa_one_and_one_label_for_everything_is_kappa_zero() -> None:
    human = ["talks", "talks", "using", "testing"]

    assert agreement(pairs(human, human))["kappa"] == 1
    assert agreement(pairs(human, ["talks"] * 4))["kappa"] == 0


def test_an_undefined_kappa_stops_the_run() -> None:
    with pytest.raises(AssertionError, match="undefined"):
        agreement(pairs(["talks", "talks"], ["talks", "talks"]))


def test_a_unit_the_llm_failed_on_counts_as_wrong() -> None:
    reference = reference_stages(ANSWERS)
    failed = LLM.assign(stage=LLM["stage"].astype("string").mask(LLM["unit_id"] == "u1"))

    scored = pair_with_reference(reference, failed, "stage")

    assert scored.set_index("unit_id").loc["u1", "stage_model"] == NO_LABEL
    assert agreement(scored)["confusion_human_rows"]["talks"][NO_LABEL] == 1


def test_a_test_unit_with_no_prediction_stops_the_run() -> None:
    with pytest.raises(AssertionError, match="no predicted stage"):
        pair_with_reference(reference_stages(ANSWERS), LLM[LLM["unit_id"] != "u3"], "stage")


def test_human_agreement_uses_the_shared_units_and_counts_disagreements() -> None:
    scores = human_agreement(ANSWERS)

    assert scores["n_units"] == 2 and scores["n_disagreements"] == 1 and scores["accuracy"] == 0.5


def test_human_agreement_is_none_when_no_unit_was_labelled_twice() -> None:
    assert human_agreement(answers(("u1", "jl", "talks"), ("u2", "vd", "using"))) is None


@pytest.mark.parametrize(
    ("llm_kappa", "baseline_kappa", "expected"),
    [
        (PASS_MIN_KAPPA, 0.4, True),  # exactly at the bar passes
        (0.69, 0.4, False),  # below the bar
        (0.8, 0.8, False),  # no better than the baseline
        (0.8, 0.9, False),  # worse than the baseline
    ],
)
def test_the_pass_rule(llm_kappa: float, baseline_kappa: float, expected: bool) -> None:
    assert passes(llm_kappa, baseline_kappa) is expected


def test_source_result_holds_counts_and_statistics_for_llm_baseline_and_people() -> None:
    result = source_result(ANSWERS, LLM, BASELINE)

    assert result["n_units"] == 4
    assert result["n_labelled_by_two_people"] == 2
    assert result["n_labels_per_labeller"] == {"jl": 3, "vd": 2, "wd": 1}
    # Reference: talks, testing, using, talks. The LLM misses u3; the baseline misses u1, u2 and u3.
    assert result["llm_vs_human"]["accuracy"] == 0.75
    assert result["baseline_vs_human"]["accuracy"] == 0.25
    assert result["human_vs_human"]["n_units"] == 2
    assert result["passes"] is False  # LLM kappa is 0.6, below the bar


def test_source_result_passes_when_the_llm_matches_people_and_the_baseline_does_not() -> None:
    perfect = reference_stages(ANSWERS).rename(columns={"stage_human": "stage"})

    assert source_result(ANSWERS, perfect, BASELINE)["passes"] is True


def test_the_sec_test_table_puts_text_and_all_three_stages_on_one_row_per_unit() -> None:
    # u1 and u2 are on two labellers' sheets, as shared units are.
    sheets = pd.DataFrame({"unit_id": ["u1", "u2", "u3", "u1", "u2", "u4"], "text": list("abcabd")})

    table = sec_test_table(sheets, ANSWERS, LLM, BASELINE)

    assert table["unit_id"].tolist() == ["u1", "u2", "u3", "u4"]
    assert table.set_index("unit_id").loc["u2"].to_dict() == {
        "stage_human": "testing", "labellers": "jl+vd", "stage_llm": "testing",
        "use_type_llm": "product", "stage_baseline": "talks", "text": "b",
    }
