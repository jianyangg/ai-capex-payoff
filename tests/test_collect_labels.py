"""Checks that answers join onto their sheets and that broken answers are refused."""

import pandas as pd
import pytest

from src.llm.collect_labels import collect

SHEETS = pd.DataFrame(
    {"unit_id": ["u1", "u2"], "sheet": ["dev_50", "dev_testing_10"], "text": ["a", "b"],
     "stage": ["", ""], "use_type": ["", ""], "evidence": ["", ""]}
)


def answers(*rows: tuple[str, str, str]) -> pd.DataFrame:
    return pd.DataFrame(
        [(uid, stage, use, "") for uid, stage, use in rows],
        columns=["unit_id", "stage", "use_type", "evidence"],
    )


def test_labels_join_onto_their_text_and_sheet() -> None:
    labelled = collect(answers(("u2", "testing", "product"), ("u1", "talks", "na")), SHEETS)
    assert labelled.set_index("unit_id").loc["u2", ["sheet", "stage", "text"]].tolist() == [
        "dev_testing_10", "testing", "b"
    ]


@pytest.mark.parametrize(
    "rows",
    [
        [("u1", "talks", "na")],  # u2 is missing
        [("u1", "talks", "na"), ("u2", "maybe", "na")],  # not a stage
        [("u1", "talks", "product"), ("u2", "using", "internal")],  # talks with a use
        [("u1", "talks", "na"), ("u2", "using", "na")],  # using without a use
    ],
)
def test_broken_answers_are_refused(rows) -> None:
    with pytest.raises(AssertionError):
        collect(answers(*rows), SHEETS)
