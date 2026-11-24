"""Join a labeller's answers onto the sheets they labelled (Step 15).

Run with:  python -m src.llm.collect_labels dev_set labeling/dev_50_jl.csv \
               labeling/dev_50.csv labeling/dev_testing_10.csv

The form's "Copy my answers" output (saved as e.g. labeling/dev_50_jl.csv)
holds the labels but not the text, and the sheets hold the text but not the
labels. Later steps need both in one file: Step 16 tunes the prompt on the
development set and picks its worked examples from it. This writes
labeling/<name>.csv with unit_id, sheet (which sheet the unit was drawn on,
so keyword-picked units can be told apart from random ones), stage,
use_type, evidence and text.

The Step 18 test set is scored by score_accuracy.py, which reuses
read_answers and check_answers below.
"""

import argparse
from pathlib import Path

import pandas as pd

from src.common.paths import read_csv
from src.llm.labels import STAGES, STAGES_WITHOUT_USE, USE_TYPE_NA, USE_TYPES

LABELING_DIR = Path("labeling")
ANSWER_COLUMNS = ["unit_id", "stage", "use_type", "evidence"]


def read_answers(path: str) -> pd.DataFrame:
    """Read the CSV a labelling form exports (local or gs://), every cell as text.

    The file starts with "# question: answer" lines, which comment="#" skips.
    keep_default_na=False keeps the use type "na" as the text "na"; pandas
    would otherwise read it as a missing value.
    """
    return read_csv(path, comment="#", dtype=str, keep_default_na=False)


def check_answers(answers: pd.DataFrame, sheets: pd.DataFrame) -> None:
    """Stop if an answer is missing, unknown or breaks the guide's use_type rule."""
    assert set(answers.unit_id) == set(sheets.unit_id), "answers and sheets cover different units"
    assert answers.unit_id.is_unique
    assert answers.stage.isin(STAGES).all() and answers.use_type.isin(USE_TYPES).all()
    no_use = answers.stage.isin(STAGES_WITHOUT_USE)
    assert ((answers.use_type == USE_TYPE_NA) == no_use).all(), "use_type must be na exactly for none and talks"


def collect(answers: pd.DataFrame, sheets: pd.DataFrame) -> pd.DataFrame:
    check_answers(answers, sheets)
    # The sheets' own stage, use_type and evidence columns are the blanks the
    # labeller filled in, so only the unit's id, sheet and text are kept from them.
    text = sheets[["unit_id", "sheet", "text"]]
    labelled = text.merge(answers[ANSWER_COLUMNS], on="unit_id", validate="one_to_one")
    return labelled[["unit_id", "sheet", "stage", "use_type", "evidence", "text"]]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("name", help="output name, e.g. dev_set")
    parser.add_argument("answers", type=Path, help="the form's copied answers, saved as CSV")
    parser.add_argument("sheets", type=Path, nargs="+", help="the sheets that were labelled")
    args = parser.parse_args()

    answers = read_answers(args.answers)
    sheets = pd.concat(
        [pd.read_csv(p, dtype=str).assign(sheet=p.stem) for p in args.sheets], ignore_index=True
    )
    labelled = collect(answers, sheets)
    output = LABELING_DIR / f"{args.name}.csv"
    labelled.to_csv(output, index=False)

    print(f"Wrote {len(labelled)} labelled units to {output}:")
    print(pd.crosstab(labelled.sheet, labelled.stage, margins=True).to_string())


if __name__ == "__main__":
    main()
