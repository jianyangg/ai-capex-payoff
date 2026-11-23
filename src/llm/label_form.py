"""Turn a labelling sheet into a one-page form for hand labelling (Steps 14, 15, 18).

Run with:  python -m src.llm.label_form labeling/dev_50.csv labeling/dev_testing_10.csv
           [--drafts labeling/dev_50_drafts.csv labeling/dev_testing_10_drafts.csv]

A sheet is a CSV with unit_id, company_name, form, filed_date and text, such
as the ones draw_sheet.py writes. Filling in a 4,000-character text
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
# open decision in labeling_guide.md gets an entry, e.g.
#   {"id": "bare_use", "question": "Does a bare 'we use AI' count as using?",
#    "options": ["No", "Yes"]}
# and is deleted once settled.
GUIDE_QUESTIONS = [
    {
        "id": "ai_model_sold",
        "question": "Hard case 10: is a named AI model or AI service the firm built and sells "
        "(e.g. Gemini on Vertex AI) using, product?",
        "options": [
            "Yes: the firm's own AI does the work for its customers (recommended)",
            "No: treat it like chips and cloud capacity (rule 4), so talks",
        ],
    }
]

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


def read_csvs(paths: list[Path], columns: list[str]) -> pd.DataFrame:
    return pd.concat([pd.read_csv(p, usecols=columns, dtype=str) for p in paths], ignore_index=True)


def load_units(sheets: list[Path], drafts: list[Path]) -> list[dict]:
    """Read the sheets (one form can cover several), attach any drafts by unit_id, one dict per unit."""
    units = read_csvs(sheets, SHEET_COLUMNS)
    if drafts:
        draft_rows = read_csvs(drafts, DRAFT_COLUMNS)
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
    template = TEMPLATE_PATH.read_text()
    assert template.count(FORM_DATA_MARKER) == 1, "the template must name the data spot exactly once"
    return template.replace(FORM_DATA_MARKER, script_safe_json(data))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("sheets", type=Path, nargs="+", help="CSVs of units to label")
    parser.add_argument("--drafts", type=Path, nargs="*", default=[], help="CSVs of draft labels")
    args = parser.parse_args()

    units = load_units(args.sheets, args.drafts)
    # The form is named after the first sheet, e.g. dev_50_form.html.
    first = args.sheets[0]
    output = first.with_name(f"{first.stem}_form.html")
    output.write_text(render(units, first.stem))
    print(f"Wrote a form for {len(units)} units to {output}")


if __name__ == "__main__":
    main()
