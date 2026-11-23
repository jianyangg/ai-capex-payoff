"""Checks the hand-labelling form: drafts attach to the right units, and filing text can't break the page."""

import json
import re

import pandas as pd
import pytest

from src.llm.label_form import load_units, render

SHEET = pd.DataFrame(
    {
        "unit_id": ["u1", "u2"],
        "company_name": ["Firm A", "Firm B"],
        "form": ["10-K", "10-Q"],
        "filed_date": ["2024-02-01", "2024-05-01"],
        "text": ["We use AI.", "AI may disrupt us. </script><b>x</b>"],
    }
)


def write_sheet(tmp_path) -> str:
    path = tmp_path / "sheet.csv"
    SHEET.to_csv(path, index=False)
    return path


def test_drafts_attach_by_unit_id_and_missing_drafts_stay_blank(tmp_path) -> None:
    drafts = tmp_path / "drafts.csv"
    pd.DataFrame(
        [{"unit_id": "u1", "stage": "using", "use_type": "internal", "evidence": "We use AI.", "why": "x"}]
    ).to_csv(drafts, index=False)

    units = load_units([write_sheet(tmp_path)], [drafts])

    assert units[0]["draft_stage"] == "using"
    assert units[1]["draft_stage"] == ""


def test_a_draft_for_a_unit_not_in_the_sheet_is_refused(tmp_path) -> None:
    drafts = tmp_path / "drafts.csv"
    pd.DataFrame(
        [{"unit_id": "u9", "stage": "talks", "use_type": "na", "evidence": "", "why": ""}]
    ).to_csv(drafts, index=False)

    with pytest.raises(AssertionError, match="u9"):
        load_units([write_sheet(tmp_path)], [drafts])


def test_filing_text_cannot_end_the_script_early(tmp_path) -> None:
    page = render(load_units([write_sheet(tmp_path)], []), "sheet")

    script = re.search(r"const DATA = (.*);\n", page).group(1)
    assert "<" not in script and ">" not in script
    # The escaped JSON still reads back as the original text.
    assert json.loads(script)["units"][1]["text"] == SHEET["text"][1]
