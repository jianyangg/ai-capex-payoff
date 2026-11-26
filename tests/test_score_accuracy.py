"""Checks the Step 18 scoring maths on made-up labels: no real data, no network."""

from pathlib import Path

import pandas as pd
import pytest

from src.common.config import PROJECT_ROOT
from src.llm import score_accuracy
from src.llm.label_units import NO_LABEL
from src.llm.labels import STAGES
from src.llm.score_accuracy import (
    PASS_MIN_KAPPA,
    agreement,
    answers_files,
    doubly_labelled,
    human_agreement,
    pair_with_reference,
    parse_args,
    passes,
    read_single_answers,
    read_test_answers,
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


# ------------------------------------------------- where the human labels come from

# Who was given which unit: u1 and u2 by two people each, as in ANSWERS above.
ASSIGNMENT = ANSWERS[["unit_id", "labeller"]]
ANSWER_FILE_HEADER = "unit_id,stage,use_type,evidence\n"


def write_answers_file(path: Path, *rows: str) -> Path:
    """Save a made-up answers file in the format the labelling form exports."""
    path.write_text("# labeller: someone\n" + ANSWER_FILE_HEADER + "".join(row + "\n" for row in rows))
    return path


def single_answers_file(folder: Path) -> Path:
    """One file that labels each of the four test units once."""
    return write_answers_file(
        folder / "test_250_answers_fable.csv",
        "u1,talks,na,",
        "u2,testing,product,a pilot",
        "u3,using,internal,in daily use",
        "u4,none,na,",
    )


def test_a_single_answers_file_gives_one_row_per_unit_named_after_the_file(tmp_path: Path) -> None:
    read = read_single_answers(single_answers_file(tmp_path), ASSIGNMENT)

    assert read.columns.tolist() == ["unit_id", "stage", "labeller"]
    assert read.set_index("unit_id")["stage"].to_dict() == {
        "u1": "talks", "u2": "testing", "u3": "using", "u4": "none",
    }
    assert read["labeller"].unique().tolist() == ["fable"]


def test_a_single_answers_file_that_misses_a_test_unit_is_refused(tmp_path: Path) -> None:
    incomplete = write_answers_file(tmp_path / "test_250_answers_fable.csv", "u1,talks,na,", "u2,talks,na,")

    with pytest.raises(AssertionError, match="different units"):
        read_single_answers(incomplete, ASSIGNMENT)


def test_a_single_answers_file_with_a_label_the_guide_forbids_is_refused(tmp_path: Path) -> None:
    # The guide allows a use type other than "na" only for testing and using.
    bad = write_answers_file(
        tmp_path / "test_250_answers_fable.csv",
        "u1,talks,product,", "u2,talks,na,", "u3,talks,na,", "u4,talks,na,",
    )

    with pytest.raises(AssertionError, match="use_type"):
        read_single_answers(bad, ASSIGNMENT)


def test_a_single_answers_file_whose_name_does_not_say_who_labelled_it_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="cannot tell who labelled"):
        read_single_answers(tmp_path / "my_labels.csv", ASSIGNMENT)


def test_a_single_answers_file_that_does_not_exist_is_refused(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="--answers file not found"):
        read_single_answers(tmp_path / "test_250_answers_fable.csv", ASSIGNMENT)


def test_a_single_answers_file_gives_no_human_agreement(tmp_path: Path) -> None:
    single = read_single_answers(single_answers_file(tmp_path), ASSIGNMENT)

    result = source_result(single, LLM, BASELINE)

    # Nobody labelled a unit twice, so there is no person-to-person score to report.
    assert human_agreement(single) is None
    assert result["human_vs_human"] is None
    assert result["n_labelled_by_two_people"] == 0
    assert result["n_labels_per_labeller"] == {"fable": 4}
    assert result["n_units"] == 4


def test_answers_is_refused_for_call_units_and_accepted_for_sec_alone(capsys: pytest.CaptureFixture) -> None:
    for sources in (["call"], ["sec", "call"]):
        with pytest.raises(SystemExit):  # argparse's parser.error exits with a usage message
            parse_args(["--sources", *sources, "--answers", "labeling/test_250_answers_fable.csv"])
        assert "--answers is only allowed with --sources sec" in capsys.readouterr().err

    args = parse_args(["--sources", "sec", "--answers", "labeling/test_250_answers_fable.csv"])
    assert args.answers == Path("labeling/test_250_answers_fable.csv")


def test_without_answers_the_command_line_reads_as_before() -> None:
    args = parse_args(["--sources", "sec", "call"])

    assert args.sources == ["sec", "call"] and args.answers is None


def test_default_mode_reads_each_labellers_own_file_checked_against_the_assignment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Point the module at made-up files, so no real labelling file is read.
    ASSIGNMENT.to_csv(tmp_path / "assignment.csv", index=False)
    write_answers_file(tmp_path / "jl.csv", "u1,talks,na,", "u2,using,product,x", "u3,using,internal,y")
    write_answers_file(tmp_path / "vd.csv", "u1,talks,na,", "u2,testing,product,z")
    write_answers_file(tmp_path / "wd.csv", "u4,talks,na,")
    monkeypatch.setattr(score_accuracy, "assignment_path", lambda cfg, source: str(tmp_path / "assignment.csv"))
    monkeypatch.setattr(score_accuracy, "answers_path", lambda cfg, source, name: str(tmp_path / f"{name}.csv"))

    read = read_test_answers(None, "sec")

    # Exactly the six (unit, labeller) rows of ANSWERS, so the shared units still have two labels.
    pd.testing.assert_frame_equal(read[ANSWERS.columns.tolist()], ANSWERS)
    assert human_agreement(read)["n_units"] == 2


def test_answers_files_names_the_single_file_or_every_labellers_file(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(score_accuracy, "answers_path", lambda cfg, source, name: f"gs://bucket/{name}_answers.csv")

    # A file in the repo is recorded relative to the repo, whatever folder the command ran from.
    single = PROJECT_ROOT / "labeling" / "test_250_answers_fable.csv"
    assert answers_files(None, "sec", single) == ["labeling/test_250_answers_fable.csv"]
    assert answers_files(None, "sec", None) == [
        "gs://bucket/jl_answers.csv", "gs://bucket/vd_answers.csv", "gs://bucket/wd_answers.csv",
    ]
