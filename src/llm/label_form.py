"""Turn a labelling sheet into a one-page form for hand labelling (Steps 14, 15, 18).

Run with:  python -m src.llm.label_form labeling/guide_check_10.csv
           [--drafts labeling/guide_check_10_drafts.csv]

A sheet is a CSV with unit_id, company_name, form, filed_date and text, such
as the one draw_guide_check.py writes. Filling in a 4,000-character text
cell in a spreadsheet is slow and easy to get wrong, so this writes a static
HTML page next to the sheet (<sheet>_form.html) instead:

- one card per unit, with the AI terms highlighted, so the labeller finds
  the sentences that matter fast;
- buttons for stage and use type, limited to the values in labels.py;
- a box for the evidence sentence and an optional note;
- a "Copy my answers" button that puts the answers on the clipboard as CSV,
  to paste into a file or a chat.

The page saves answers in the browser as you go (localStorage), so closing
the tab loses nothing.

--drafts takes a CSV of draft labels (unit_id, stage, use_type, evidence,
why) and prefills the form with them, showing the reason for each. Drafts
pull a labeller towards them, so use them only to test the guide and the
form, never for labels that measure agreement or accuracy.

Only SEC filing text may go in a form. Call text is WRDS data and must not
be written to a file outside the private data folder.
"""

import argparse
import json
from pathlib import Path

import pandas as pd

from src.llm.labels import STAGES, USE_TYPES
from src.spark.extract_ai_passages import AI_ANYCASE, AI_CASED

SHEET_COLUMNS = ["unit_id", "company_name", "form", "filed_date", "text"]
DRAFT_COLUMNS = ["unit_id", "stage", "use_type", "evidence", "why"]

# Questions about the guide itself, asked once at the top of the form. Each
# open decision in labeling_guide.md gets an entry; delete it once settled.
GUIDE_QUESTIONS = [
    {
        "id": "bare_use",
        "question": 'Does a bare "we use AI", with no purpose or tool named, count as using?',
        "options": [
            "No: using needs a named purpose or tool (recommended)",
            "Yes: any plain statement of use counts",
        ],
    }
]

TEMPLATE_PATH = Path(__file__).with_name("label_form_template.html")


def load_units(sheet: Path, drafts: Path | None) -> list[dict]:
    """Read the sheet, attach any drafts by unit_id, and return one dict per unit."""
    units = pd.read_csv(sheet, usecols=SHEET_COLUMNS, dtype=str)
    if drafts is not None:
        draft_rows = pd.read_csv(drafts, usecols=DRAFT_COLUMNS, dtype=str)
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
        "questions": GUIDE_QUESTIONS,
        # The project's own patterns, so the page highlights exactly what the
        # Spark extract counted as an AI mention. Their syntax is valid in
        # JavaScript as well as Python.
        "ai_cased": AI_CASED.pattern,
        "ai_anycase": AI_ANYCASE.pattern,
    }
    # "</" is escaped so a text containing "</script>" cannot end the script early.
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return TEMPLATE_PATH.read_text().replace("__FORM_DATA__", payload)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("sheet", type=Path, help="CSV of units to label")
    parser.add_argument("--drafts", type=Path, help="CSV of draft labels to prefill")
    args = parser.parse_args()

    units = load_units(args.sheet, args.drafts)
    output = args.sheet.with_name(f"{args.sheet.stem}_form.html")
    output.write_text(render(units, args.sheet.stem))
    print(f"Wrote a form for {len(units)} units to {output}")


if __name__ == "__main__":
    main()
