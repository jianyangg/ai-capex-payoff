"""Checks that the prompt is the guide's own text and that the schema matches labels.py."""

import pandas as pd

from src.llm.labels import STAGES, USE_TYPES
from src.llm.prompt import (
    EVIDENCE_MAX_CHARS,
    GUIDE_PATH,
    GUIDE_SECTIONS,
    WORKED_EXAMPLE_IDS,
    build_prompt,
    guide_section,
    label_schema,
    prompt_version,
    read_dev_set,
    system_prompt,
    units_shown_in_prompt,
)

GUIDE = GUIDE_PATH.read_text()
DEV_SET = read_dev_set()

SMALL_GUIDE = (
    "# Title\n\n## Stages\n\nstage text\n\n## Use type\n\nuse text\n\n"
    "## Other\n\nskip me\n\n## Rules\n\n1. rule one\n\n"
    "## Hard cases and the decision taken\n\n1. case one\n"
)
SMALL_DEV_SET = pd.DataFrame(
    {
        "unit_id": ["u1", "u2"],
        "stage": ["talks", "using"],
        "use_type": ["na", "product"],
        "evidence": ["AI may hurt us.", "Our AI tool “Ada” is on sale."],
        "text": ["Risks. AI may hurt us.", "Our AI tool “Ada” is on sale. More text."],
    }
)


def test_guide_section_stops_at_the_next_heading() -> None:
    assert guide_section(SMALL_GUIDE, "Stages") == "## Stages\n\nstage text"
    assert guide_section(SMALL_GUIDE, "Rules") == "## Rules\n\n1. rule one"
    # The last section runs to the end of the file.
    assert guide_section(SMALL_GUIDE, "Hard cases and the decision taken").endswith("1. case one")


def test_prompt_holds_the_guide_sections_word_for_word() -> None:
    system = build_prompt().system
    for heading in GUIDE_SECTIONS:
        section = guide_section(GUIDE, heading)
        assert section in GUIDE  # really the guide's own text
        assert section in system
    # Spot checks that each section was cut whole, down to its last line.
    assert "| `na` | For `none` and `talks`, where there is no use to classify. |" in system
    assert "make adoption look higher than it is." in system
    assert "Rule 5 lowers the stage only when the AI itself is in the future." in system
    # The guide's other sections are for people, not for the prompt.
    assert "## Agreement check" not in system and "## Worked examples from our filings" not in system


def test_prompt_follows_an_edit_to_the_guide() -> None:
    edited = GUIDE.replace("When unsure between two stages", "If in doubt between two stages")
    assert "If in doubt between two stages" in system_prompt(edited, DEV_SET, WORKED_EXAMPLE_IDS)


def test_worked_examples_show_the_unit_and_its_human_label() -> None:
    system = system_prompt(SMALL_GUIDE, SMALL_DEV_SET, ["u2"])
    assert "<unit>\nOur AI tool “Ada” is on sale. More text.\n</unit>" in system
    # The curly quotes stay as they are, so the evidence still matches the unit.
    assert (
        'Answer: {"evidence": "Our AI tool “Ada” is on sale.", '
        '"stage": "using", "use_type": "product"}' in system
    )
    assert "AI may hurt us." not in system  # u1 was not chosen


def test_chosen_examples_cover_the_stages_and_the_rule_4_trap() -> None:
    examples = DEV_SET.set_index("unit_id").loc[WORKED_EXAMPLE_IDS]
    assert 3 <= len(examples) <= 5
    assert {"talks", "testing", "using"} <= set(examples["stage"])
    # The trap: a part-owned company's machine learning, which is only `talks`.
    assert examples.loc["007549_2023Q3_sec_0", "stage"] == "talks"
    assert "NOVI" in examples.loc["007549_2023Q3_sec_0", "evidence"]


def test_prompt_ends_by_asking_for_json_only() -> None:
    last_part = build_prompt().system.rsplit("\n\n", 1)[-1]
    assert last_part.startswith("Return JSON only")


def test_messages_put_the_unit_after_the_fixed_instructions() -> None:
    prompt = build_prompt()
    system_message, user_message = prompt.messages("Some unit text.")
    assert system_message == {"role": "system", "content": prompt.system}
    assert user_message == {"role": "user", "content": "<unit>\nSome unit text.\n</unit>"}


def test_schema_allows_exactly_the_values_of_labels_py() -> None:
    schema = label_schema()
    assert schema["properties"]["stage"]["enum"] == STAGES
    assert schema["properties"]["use_type"]["enum"] == USE_TYPES
    assert schema["properties"]["evidence"] == {"type": "string", "maxLength": EVIDENCE_MAX_CHARS}
    # Exactly these three fields: all required, and no others allowed.
    assert set(schema["properties"]) == set(schema["required"]) == {"stage", "use_type", "evidence"}
    assert schema["additionalProperties"] is False


def test_longest_human_evidence_fits_the_evidence_limit() -> None:
    assert DEV_SET["evidence"].str.len().max() <= EVIDENCE_MAX_CHARS


def test_prompt_version_changes_with_the_prompt_or_the_schema() -> None:
    schema = label_schema()
    version = prompt_version("some prompt", schema)
    assert version == prompt_version("some prompt", schema)  # same input, same version
    assert version != prompt_version("some prompt.", schema)
    wider_schema = {**schema, "required": []}
    assert version != prompt_version("some prompt", wider_schema)
    assert build_prompt().version == build_prompt().version


def test_units_the_prompt_answers_are_the_worked_examples_and_the_cited_hard_cases() -> None:
    # A hard case that cites a development unit by id gives its answer away,
    # just as a worked example does, so neither may be scored.
    shown = units_shown_in_prompt(build_prompt().system, DEV_SET)
    assert set(WORKED_EXAMPLE_IDS) <= shown
    assert "170617_2023Q4_sec_11" in shown  # hard case 10's unnamed AI technology
    assert shown < set(DEV_SET["unit_id"])
