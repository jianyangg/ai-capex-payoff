"""Checks the hand-labelling form: drafts attach to the right units, and filing text can't break the page."""

import json
import re
import tempfile

import pandas as pd
import pytest

from src.common.config import PROJECT_ROOT
from src.llm.label_form import (
    STAGE_KEYS,
    USE_TYPE_KEYS,
    check_blind,
    check_wrds_text_stays_private,
    form_path,
    guide_stages,
    guide_table,
    load_units,
    render,
    sheet_name,
    write_form,
)
from src.llm.labels import STAGES, USE_TYPES
from src.llm.prompt import GUIDE_PATH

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


def form_data(page: str) -> dict:
    return json.loads(re.search(r"const DATA = (.*);\n", page).group(1))


# ------------------------------------------------------------ the guide's table

GUIDE = """# Guide

## Stages

| Stage | Definition | Example wording |
|---|---|---|
| `none` | No AI text. | A cybersecurity paragraph. |
| `talks` | A plan, see `using` (rule 4). | "We intend to explore AI." |
| `testing` | A pilot. | "We are piloting." |
| `using` | In production. | "Our AI tool processed claims." |

## Use type

| Use type | Meaning |
|---|---|
| `internal` | Own operations. |
"""


def test_guide_table_reads_one_dict_per_row_keyed_by_the_header() -> None:
    rows = guide_table("| A | B |\n|---|:--|\n| 1 | 2 |\n| 3 | 4 |\nnot a table line")

    assert rows == [{"A": "1", "B": "2"}, {"A": "3", "B": "4"}]


def test_a_row_with_the_wrong_number_of_cells_is_refused() -> None:
    with pytest.raises(AssertionError, match="header"):
        guide_table("| A | B |\n|---|---|\n| 1 | 2 | 3 |")


def test_guide_stages_takes_only_the_stages_table_word_for_word() -> None:
    stages = guide_stages(GUIDE)

    assert [s["stage"] for s in stages] == STAGES
    assert stages[1] == {"stage": "talks", "definition": "A plan, see `using` (rule 4).",
                         "example": '"We intend to explore AI."'}


def test_a_guide_whose_stages_differ_from_the_code_is_refused() -> None:
    with pytest.raises(AssertionError, match="labels.py"):
        guide_stages(GUIDE.replace("| `testing` | A pilot. | \"We are piloting.\" |\n", ""))


def test_the_real_guide_parses_and_the_form_shows_its_definitions_unchanged() -> None:
    guide = GUIDE_PATH.read_text()
    page = render(load_units_from(SHEET), "sheet")

    shown = form_data(page)["guide_stages"]
    assert shown == guide_stages(guide)
    for stage in shown:
        assert stage["definition"] in guide and stage["example"] in guide


# --------------------------------------------------------------------- the keys


def test_number_keys_pick_the_stages_in_guide_order_and_letters_the_use_types() -> None:
    assert STAGE_KEYS == {"0": "none", "1": "talks", "2": "testing", "3": "using"}
    assert sorted(USE_TYPE_KEYS.values()) == sorted(USE_TYPES)
    assert not set(STAGE_KEYS) & set(USE_TYPE_KEYS)


# ------------------------------------------------------------- blind and private


def load_units_from(sheet: pd.DataFrame, tmp_name: str = "sheet.csv") -> list[dict]:
    """Run a made-up sheet through load_units without a file of its own on disk."""
    with tempfile.TemporaryDirectory() as folder:
        path = f"{folder}/{tmp_name}"
        sheet.to_csv(path, index=False)
        return load_units([path], [])


def test_labels_already_on_a_sheet_never_reach_the_form() -> None:
    # A sheet's stage, use_type and evidence columns are blank for the
    # labeller to fill in. Even if one came filled, the form must not show it.
    filled = SHEET.assign(stage="using", use_type="internal", evidence="We use AI.", baseline_stage="using")

    units = load_units_from(filled)

    assert all(set(unit) == {"unit_id", "text", "company_name", "form", "filed_date"} for unit in units)
    data = form_data(render(units, "test_250_sheet_jl"))
    assert "internal" not in json.dumps(data["units"]) and "draft_stage" not in json.dumps(data["units"])


def test_a_call_sheet_without_filing_columns_makes_a_form() -> None:
    units = load_units_from(pd.DataFrame({"unit_id": ["000001_2024Q1_call_0"], "text": ["We use AI."]}))

    assert units == [{"unit_id": "000001_2024Q1_call_0", "text": "We use AI.",
                      "company_name": "", "form": "", "filed_date": ""}]


def test_a_sheet_without_text_is_refused(tmp_path) -> None:
    path = tmp_path / "sheet.csv"
    SHEET.drop(columns="text").to_csv(path, index=False)

    with pytest.raises(AssertionError, match="text"):
        load_units([str(path)], [])


def test_drafts_are_refused_on_a_test_sheet_but_allowed_on_a_development_sheet() -> None:
    check_blind(["labeling/dev_50.csv"], ["labeling/dev_50_drafts.csv"])
    check_blind(["gs://bucket/labeling/test_calls_100_sheet_jl.csv"], [])
    with pytest.raises(AssertionError, match="blind"):
        check_blind(["gs://bucket/labeling/test_calls_100_sheet_jl.csv"], ["drafts.csv"])


CALL_UNIT = [{"unit_id": "000001_2024Q1_call_0"}]
SEC_UNIT = [{"unit_id": "000001_2024Q1_sec_0"}]


def test_a_form_with_call_text_may_only_be_written_under_data_root() -> None:
    check_wrds_text_stays_private(CALL_UNIT, "gs://private/labeling/x_form.html", "gs://private")
    check_wrds_text_stays_private(SEC_UNIT, "labeling/x_form.html", "gs://private")
    with pytest.raises(AssertionError, match="outside data_root"):
        check_wrds_text_stays_private(CALL_UNIT, "labeling/x_form.html", "gs://private")
    with pytest.raises(AssertionError, match="outside data_root"):
        check_wrds_text_stays_private([*SEC_UNIT, *CALL_UNIT], str(PROJECT_ROOT / "labeling" / "x.html"), "data/trial")


def test_form_names_work_for_bucket_paths() -> None:
    sheet = "gs://bucket/labeling/test_calls_100_sheet_jl.csv"

    assert form_path(sheet) == "gs://bucket/labeling/test_calls_100_sheet_jl_form.html"
    assert sheet_name(sheet) == "test_calls_100_sheet_jl"


def test_write_form_writes_next_to_the_sheet_and_refuses_call_text_outside_data_root(tmp_path) -> None:
    private, public = tmp_path / "private", tmp_path / "public"
    private.mkdir(), public.mkdir()
    call = pd.DataFrame({"unit_id": ["000001_2024Q1_call_0"], "text": ["We use AI."]})
    for folder in (private, public):
        call.to_csv(folder / "test_calls_100_sheet_jl.csv", index=False)

    written = write_form([str(private / "test_calls_100_sheet_jl.csv")], [], str(private))

    assert form_data(open(written).read())["title"] == "test_calls_100_sheet_jl"
    with pytest.raises(AssertionError, match="outside data_root"):
        write_form([str(public / "test_calls_100_sheet_jl.csv")], [], str(private))
    assert not (public / "test_calls_100_sheet_jl_form.html").exists()
