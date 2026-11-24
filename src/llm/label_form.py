"""Turn a labelling sheet into a one-page form for hand labelling (Steps 14, 15, 18).

Run with:  python -m src.llm.label_form labeling/dev_50.csv labeling/dev_testing_10.csv
           [--drafts labeling/dev_50_drafts.csv labeling/dev_testing_10_drafts.csv]

A sheet is a CSV with unit_id and text, and for SEC units company_name, form
and filed_date, such as the ones draw_sheet.py and draw_test_set.py write.
Filling in a 4,000-character text cell in a spreadsheet is slow and easy to
get wrong, so this writes a static HTML page next to the sheet
(<sheet>_form.html) instead:

- one card per unit, with the AI terms highlighted, so the labeller finds
  the sentences that matter fast. Every AI term gets the same colour: the
  highlight says "AI is mentioned here" and nothing about a stage;
- the guide's stage definitions beside the units, read from
  labeling_guide.md when the form is built, so the form can never show an
  older wording than the guide;
- buttons for stage and use type, limited to the values in labels.py, each
  with a key (0 to 3 for the stage, the first letter for the use type);
  Enter or the right arrow moves to the next unit;
- a box for the evidence sentence and an optional note;
- a count of labelled units, and buttons that download the answers as a CSV
  file or copy them to the clipboard. collect_labels.py and
  score_accuracy.py read that CSV.

The page saves answers in the browser as you go (localStorage), so closing
the tab loses nothing. It says so plainly if the browser refuses to save.

--drafts takes a CSV of draft labels (unit_id, stage, use_type, evidence,
why) and prefills the form with them, showing the reason for each. Drafts
pull a labeller towards them, so use them only to test the guide and the
form, never for labels that measure agreement or accuracy.

Licence rule: call text is WRDS data. A form with call units may only be
written under data_root (the private bucket in the cloud run), and
write_form refuses any other place. The labeller copies that one file to
their own laptop, outside any git repository, and deletes it when done.

Blind rule: a form for a test sheet (name starting "test_") is never given
drafts. No form ever shows the LLM's or the keyword baseline's label.
"""

import argparse
import json
from pathlib import Path, PurePosixPath

import pandas as pd

from src.common.config import load_config
from src.common.paths import is_under_folder, read_csv, write_text
from src.llm.label_units import WRDS_SOURCES, source_of_unit_id
from src.llm.labels import STAGES, STAGES_WITHOUT_USE, USE_TYPE_NA, USE_TYPES
from src.llm.prompt import GUIDE_PATH, guide_section
from src.spark.extract_ai_passages import AI_ANYCASE, AI_CASED

# Every sheet has these two columns.
REQUIRED_COLUMNS = ["unit_id", "text"]
# Shown on the card when the sheet has them. SEC sheets do; call sheets
# don't (draw_test_set.call_sheet says why).
FILING_COLUMNS = ["company_name", "form", "filed_date"]
SHEET_COLUMNS = [*REQUIRED_COLUMNS, *FILING_COLUMNS]
DRAFT_COLUMNS = ["unit_id", "stage", "use_type", "evidence", "why"]

# Sheets of the Step 18 blind test sets start with this (draw_test_set.BLIND_SETS).
TEST_SHEET_PREFIX = "test_"

# The guide section whose table defines the stages, and that table's columns.
STAGES_HEADING = "Stages"
GUIDE_STAGE_COLUMNS = ["Stage", "Definition", "Example wording"]
# In a Markdown table "|" separates the cells, and the row under the header
# is made of dashes ("|---|---|").
TABLE_CELL_SEPARATOR = "|"
TABLE_RULE_CHARACTERS = "-: "
# The guide writes label values as inline code, e.g. `talks`.
INLINE_CODE_MARK = "`"

# The key that picks each stage: its position in STAGES, so 0 is `none` and
# 1, 2, 3 are `talks`, `testing`, `using`, the three stages of real AI text.
STAGE_KEYS = {str(position): stage for position, stage in enumerate(STAGES)}
# The key that picks each use type: its first letter (i, p, b, n).
USE_TYPE_KEYS = {use_type[0]: use_type for use_type in USE_TYPES}
assert len(USE_TYPE_KEYS) == len(USE_TYPES), "two use types start with the same letter"

# Questions about the guide itself, asked once at the top of the form. Each
# open decision in labeling_guide.md gets an entry, e.g.
#   {"id": "bare_use", "question": "Does a bare 'we use AI' count as using?",
#    "options": ["No", "Yes"]}
# and is deleted once settled.
GUIDE_QUESTIONS: list[dict] = []  # none open: hard case 10 was settled on 22 Nov 2026

TEMPLATE_PATH = Path(__file__).with_name("label_form_template.html")
FORM_DATA_MARKER = "__FORM_DATA__"

# Characters that could end the <script> block or open an HTML comment if they
# appeared raw inside it, written as JSON \u escapes instead. JSON.parse and
# the JavaScript parser read the escape back as the same character, so the
# filing text is unchanged. U+2028 and U+2029 are line breaks to older
# JavaScript engines, which would end the line mid-string.
SCRIPT_UNSAFE = {"<": "\\u003c", ">": "\\u003e", "&": "\\u0026", "\u2028": "\\u2028", "\u2029": "\\u2029"}


def script_safe_json(data: dict) -> str:
    """Return `data` as JSON that is safe to place inside an HTML <script> element."""
    text = json.dumps(data, ensure_ascii=False)
    return text.translate(str.maketrans(SCRIPT_UNSAFE))


def table_cells(line: str) -> list[str]:
    """Split one Markdown table row, "| a | b |", into its cells, ["a", "b"]."""
    return [cell.strip() for cell in line.strip().strip(TABLE_CELL_SEPARATOR).split(TABLE_CELL_SEPARATOR)]


def guide_table(section: str) -> list[dict[str, str]]:
    """Read the Markdown table of one guide section into one dict per row, keyed by the header.

    A Markdown table is the lines that start with "|": the header, a rule of
    dashes, then the rows. A row with a different number of cells than the
    header stops the build: it would mean a cell contains a "|", and the
    form would show a definition cut in half.
    """
    lines = [line for line in section.splitlines() if line.startswith(TABLE_CELL_SEPARATOR)]
    header, rule, *rows = (table_cells(line) for line in lines)
    assert all(set(cell) <= set(TABLE_RULE_CHARACTERS) for cell in rule), "no rule under the table header"
    assert all(len(row) == len(header) for row in rows), "a table row does not match its header"
    return [dict(zip(header, row)) for row in rows]


def guide_stages(guide: str) -> list[dict[str, str]]:
    """Return the guide's stage, definition and example for each stage, in the guide's words.

    The guide is the single standard for people and for the LLM, so the form
    copies its table instead of carrying wording of its own. The stages must
    be exactly those of labels.py, in the same order, because the form's
    buttons and number keys come from that list.
    """
    rows = guide_table(guide_section(guide, STAGES_HEADING))
    assert all(list(row) == GUIDE_STAGE_COLUMNS for row in rows), "the Stages table changed its columns"
    stages = [
        {
            "stage": row["Stage"].strip(INLINE_CODE_MARK),
            "definition": row["Definition"],
            "example": row["Example wording"],
        }
        for row in rows
    ]
    assert [s["stage"] for s in stages] == STAGES, "the guide's stages differ from labels.py"
    return stages


def read_sheets(paths: list[str]) -> pd.DataFrame:
    """Read the sheets (one form can cover several) into one table with every column of SHEET_COLUMNS.

    A sheet without the filing columns (a call sheet) gets them empty; the
    card then shows the unit id alone. unit_id and text are never optional.
    """
    sheets = [read_csv(path, dtype=str) for path in paths]
    for path, sheet in zip(paths, sheets):
        missing = set(REQUIRED_COLUMNS) - set(sheet.columns)
        assert not missing, f"{path} has no column {sorted(missing)}"
    return pd.concat(sheets, ignore_index=True).reindex(columns=SHEET_COLUMNS)


def load_units(sheets: list[str], drafts: list[str]) -> list[dict]:
    """Read the sheets, attach any drafts by unit_id, and return one dict per unit."""
    units = read_sheets(sheets)
    assert units["unit_id"].is_unique, "a unit is on the form twice"
    if drafts:
        draft_rows = pd.concat([read_csv(path, usecols=DRAFT_COLUMNS, dtype=str) for path in drafts])
        # A draft for a unit missing from the sheet means the two files are out of step.
        unknown = set(draft_rows["unit_id"]) - set(units["unit_id"])
        assert not unknown, f"drafts for units not in the sheet: {sorted(unknown)}"
        draft_rows = draft_rows.rename(columns=lambda c: c if c == "unit_id" else f"draft_{c}")
        units = units.merge(draft_rows, on="unit_id", how="left", validate="one_to_one")
    return units.fillna("").to_dict(orient="records")


def render(units: list[dict], title: str) -> str:
    """Fill the HTML template with the units, the label values and the AI-term patterns."""
    data = {
        "title": title,
        "units": units,
        "stages": STAGES,
        "use_types": USE_TYPES,
        "stage_keys": STAGE_KEYS,
        "use_type_keys": USE_TYPE_KEYS,
        # The guide gives `na` to exactly these stages, so the form fills it in.
        "stages_without_use": sorted(STAGES_WITHOUT_USE),
        "use_type_na": USE_TYPE_NA,
        "guide_stages": guide_stages(GUIDE_PATH.read_text()),
        "questions": GUIDE_QUESTIONS,
        # The project's own patterns, so the page highlights exactly what the
        # Spark extract counted as an AI mention. Their syntax is valid in
        # JavaScript as well as Python.
        "ai_cased": AI_CASED.pattern,
        "ai_anycase": AI_ANYCASE.pattern,
    }
    template = TEMPLATE_PATH.read_text()
    assert template.count(FORM_DATA_MARKER) == 1, "the template must name the data spot exactly once"
    return template.replace(FORM_DATA_MARKER, script_safe_json(data))


def form_path(sheet: str) -> str:
    """Name the form after the sheet it is built from: x.csv gives x_form.html, in the same folder."""
    return sheet.removesuffix(".csv") + "_form.html"


def sheet_name(sheet: str) -> str:
    """Return a sheet's file name without folder or ".csv"; it works for gs:// paths too."""
    return PurePosixPath(sheet).stem


def check_blind(sheets: list[str], drafts: list[str]) -> None:
    """Refuse drafts on a test sheet: a labeller who sees a suggested label drifts towards it."""
    test_sheets = [sheet for sheet in sheets if sheet_name(sheet).startswith(TEST_SHEET_PREFIX)]
    assert not (drafts and test_sheets), f"test sheets are labelled blind, without drafts: {test_sheets}"


def check_wrds_text_stays_private(units: list[dict], output: str, data_root: str) -> None:
    """Refuse to write call text anywhere but under data_root.

    A unit id names its source ("..._call_3"), so the check needs nothing
    the sheet might have left out.
    """
    has_wrds_text = any(source_of_unit_id(unit["unit_id"]) in WRDS_SOURCES for unit in units)
    assert not has_wrds_text or is_under_folder(output, data_root), (
        f"{output} would hold earnings-call text outside data_root ({data_root})"
    )


def write_form(sheets: list[str], drafts: list[str], data_root: str) -> str:
    """Build one form from the sheets and write it next to the first one. Returns the form's path."""
    check_blind(sheets, drafts)
    units = load_units(sheets, drafts)
    output = form_path(sheets[0])
    check_wrds_text_stays_private(units, output, data_root)
    write_text(render(units, sheet_name(sheets[0])), output)
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("sheets", nargs="+", help="CSVs of units to label (local paths or gs://)")
    parser.add_argument("--drafts", nargs="*", default=[], help="CSVs of draft labels")
    args = parser.parse_args()

    output = write_form(args.sheets, args.drafts, load_config().data_root)
    print(f"Wrote the form to {output}")


if __name__ == "__main__":
    main()
