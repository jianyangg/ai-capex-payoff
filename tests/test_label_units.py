"""Checks the labelling runner with made-up replies, so no LLM server is needed."""

import asyncio
import json
from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest

from src.common.config import PROJECT_ROOT, LlmConfig, load_config
from src.llm.label_units import (
    NO_LABEL,
    Reply,
    check_context_window,
    check_label,
    compare_with_humans,
    dev_report,
    dev_scores,
    evidence_in_text,
    label_units,
    read_labels,
    speed_report,
    stage_confusion,
    RunStats,
)
from src.llm.prompt import WORKED_EXAMPLE_IDS, Prompt, label_schema

PROMPT = Prompt(system="instructions", schema=label_schema(), version="v1")
# Two labels per file, so a handful of units is enough to fill several files.
LLM = replace(load_config(PROJECT_ROOT / "config" / "trial.yaml").llm, labels_per_file=2)

GOOD = json.dumps({"evidence": "We use AI to price cars.", "stage": "using", "use_type": "product"})
NOT_JSON = '{"evidence": "We use AI to'  # a reply cut off at the token limit
BREAKS_THE_GUIDE = json.dumps({"evidence": "AI is a risk.", "stage": "talks", "use_type": "product"})


def units(*unit_ids: str) -> pd.DataFrame:
    return pd.DataFrame({"unit_id": unit_ids, "text": "Intro. We use AI to price cars. More."})


class FakeServer:
    """Stands in for the LLM server: answers each request with the next prepared reply."""

    def __init__(self, *contents: str) -> None:
        self.contents = list(contents)
        self.requests: list[list[dict[str, str]]] = []
        self.in_flight = 0
        self.most_in_flight = 0

    async def ask(self, messages: list[dict[str, str]], max_tokens: int) -> Reply:
        self.requests.append(messages)
        self.in_flight += 1
        self.most_in_flight = max(self.most_in_flight, self.in_flight)
        # Give control back to the event loop, as a real network call would,
        # so that other requests can start while this one "waits".
        await asyncio.sleep(0)
        self.in_flight -= 1
        # One prepared reply left: keep giving it, however many requests come.
        content = self.contents.pop(0) if len(self.contents) > 1 else self.contents[0]
        return Reply(content=content, prompt_tokens=100, completion_tokens=20)


def run(server: FakeServer, table: pd.DataFrame, folder: Path, llm: LlmConfig = LLM) -> pd.DataFrame:
    asyncio.run(label_units(server.ask, table, PROMPT, llm, str(folder)))
    return read_labels(str(folder)).set_index("unit_id")


# ------------------------------------------------------------------- one unit


def test_good_reply_becomes_a_label_row(tmp_path: Path) -> None:
    server = FakeServer(GOOD)
    row = run(server, units("u1"), tmp_path).loc["u1"]
    assert [row.stage, row.use_type, row.evidence] == ["using", "product", "We use AI to price cars."]
    assert pd.isna(row.error) and row.attempts == 1 and row.evidence_in_text
    assert [row.prompt_version, row.model] == ["v1", LLM.model]
    assert [row.prompt_tokens, row.completion_tokens] == [100, 20]
    assert row.seconds >= 0
    # The model was sent the instructions and this unit's text.
    assert server.requests == [PROMPT.messages("Intro. We use AI to price cars. More.")]


def test_bad_reply_is_retried_once_and_the_retry_is_used(tmp_path: Path) -> None:
    server = FakeServer(NOT_JSON, GOOD)
    row = run(server, units("u1"), tmp_path).loc["u1"]
    assert len(server.requests) == 2
    assert row.stage == "using" and pd.isna(row.error) and row.attempts == 2


@pytest.mark.parametrize("bad_reply", [NOT_JSON, BREAKS_THE_GUIDE], ids=["not JSON", "breaks the guide"])
def test_two_bad_replies_are_recorded_as_an_error_with_no_label(tmp_path: Path, bad_reply: str) -> None:
    server = FakeServer(bad_reply)
    row = run(server, units("u1"), tmp_path).loc["u1"]
    assert len(server.requests) == 2  # asked twice, never a third time
    assert pd.isna(row.stage) and pd.isna(row.use_type) and pd.isna(row.evidence)
    assert pd.isna(row.evidence_in_text)
    assert isinstance(row.error, str) and row.attempts == 2


def test_error_message_never_quotes_the_evidence(tmp_path: Path) -> None:
    # Evidence may be earnings-call text, which must stay out of logs and reports.
    row = run(FakeServer(BREAKS_THE_GUIDE), units("u1"), tmp_path).loc["u1"]
    assert "AI is a risk" not in row.error
    assert "'product' does not fit stage 'talks'" in row.error


# --------------------------------------------------------- the label's own rules


@pytest.mark.parametrize(
    ("stage", "use_type", "allowed"),
    [
        ("none", "na", True),
        ("talks", "na", True),
        ("testing", "internal", True),
        ("using", "both", True),
        ("none", "product", False),  # no use to classify, yet one is given
        ("talks", "internal", False),
        ("testing", "na", False),  # a use is described, yet none is given
        ("using", "na", False),
        ("maybe", "na", False),  # not a stage
        ("using", "everything", False),  # not a use type
    ],
)
def test_use_type_must_fit_the_stage(stage: str, use_type: str, allowed: bool) -> None:
    label = {"evidence": "Some sentence.", "stage": stage, "use_type": use_type}
    if allowed:
        check_label(label)
    else:
        with pytest.raises(ValueError):
            check_label(label)


def test_only_the_stage_none_may_have_no_evidence() -> None:
    check_label({"evidence": "", "stage": "none", "use_type": "na"})
    with pytest.raises(ValueError):
        check_label({"evidence": " ", "stage": "talks", "use_type": "na"})


@pytest.mark.parametrize("reply", [["talks"], {"stage": "talks"}, "talks"])
def test_reply_that_is_not_a_complete_label_is_refused(reply: object) -> None:
    with pytest.raises(ValueError):
        check_label(reply)


def test_evidence_must_be_in_the_unit_word_for_word() -> None:
    text = "Risks.  We use AI\nto price cars. More."
    assert evidence_in_text("We use AI to price cars.", text)  # spacing may differ
    assert not evidence_in_text("We use AI for pricing cars.", text)  # the words may not
    # Nothing to look for: neither found nor missing.
    assert evidence_in_text("", text) is None
    assert evidence_in_text(None, text) is None


# ------------------------------------------------------------ files and restart


def test_labels_are_saved_in_files_of_labels_per_file(tmp_path: Path) -> None:
    labels = run(FakeServer(GOOD), units("u1", "u2", "u3", "u4", "u5"), tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "part-00000.parquet", "part-00001.parquet", "part-00002.parquet"
    ]
    assert len(pd.read_parquet(tmp_path / "part-00000.parquet")) == LLM.labels_per_file
    assert sorted(labels.index) == ["u1", "u2", "u3", "u4", "u5"]


def test_restart_skips_units_already_saved(tmp_path: Path) -> None:
    run(FakeServer(GOOD), units("u1", "u2", "u3"), tmp_path)

    restarted = FakeServer(GOOD)
    labels = run(restarted, units("u1", "u2", "u3", "u4", "u5"), tmp_path)

    assert len(restarted.requests) == 2  # only u4 and u5 were sent
    assert sorted(labels.index) == ["u1", "u2", "u3", "u4", "u5"]
    # The new file is numbered after the two the first run saved.
    assert (tmp_path / "part-00002.parquet").exists()


def test_restart_does_not_ask_again_for_a_unit_saved_as_an_error(tmp_path: Path) -> None:
    run(FakeServer(NOT_JSON), units("u1"), tmp_path)
    restarted = FakeServer(GOOD)
    labels = run(restarted, units("u1"), tmp_path)
    assert restarted.requests == [] and pd.isna(labels.loc["u1", "stage"])


def test_restart_with_a_different_prompt_is_refused(tmp_path: Path) -> None:
    run(FakeServer(GOOD), units("u1"), tmp_path)
    other_prompt = replace(PROMPT, version="v2")
    with pytest.raises(AssertionError):
        asyncio.run(label_units(FakeServer(GOOD).ask, units("u2"), other_prompt, LLM, str(tmp_path)))


def test_no_more_requests_in_flight_than_the_config_allows(tmp_path: Path) -> None:
    server = FakeServer(GOOD)
    run(server, units(*(f"u{i}" for i in range(10))), tmp_path, replace(LLM, max_concurrent_requests=3))
    assert server.most_in_flight == 3


# ------------------------------------------------------- the context-window check


def counting_server(window: int, fixed_tokens: int = 16):
    """Return an `ask` that counts one token per word and cuts prompts longer than `window`."""

    async def ask(messages: list[dict[str, str]], max_tokens: int) -> Reply:
        tokens = fixed_tokens + len(messages[0]["content"].split())
        return Reply(content="{", prompt_tokens=min(tokens, window), completion_tokens=1)

    return ask


def test_context_check_passes_when_the_window_is_as_configured() -> None:
    asyncio.run(check_context_window(counting_server(window=LLM.context_length), LLM))


def test_context_check_stops_a_server_that_cuts_prompts() -> None:
    # Ollama's default window of 4,096 tokens, against the 16,384 in the config.
    with pytest.raises(RuntimeError, match="context window is smaller"):
        asyncio.run(check_context_window(counting_server(window=4096), LLM))


# ------------------------------------------------------------- development scores


def labels_table(*rows: tuple[str, str | None, str | None]) -> pd.DataFrame:
    """Build saved labels from (unit_id, stage, use_type); a stage of None is an error row."""
    return pd.DataFrame(
        {
            "unit_id": [unit_id for unit_id, _, _ in rows],
            "evidence": [None if stage is None else f"evidence of {unit_id}" for unit_id, stage, _ in rows],
            "stage": [stage for _, stage, _ in rows],
            "use_type": [use_type for _, _, use_type in rows],
            "evidence_in_text": [None if stage is None else unit_id != "d2" for unit_id, stage, _ in rows],
            "error": ["ValueError: bad" if stage is None else None for _, stage, _ in rows],
            "prompt_tokens": 100,
        }
    ).astype({"evidence_in_text": "boolean"})


EXAMPLE_ID = WORKED_EXAMPLE_IDS[0]
HUMAN = pd.DataFrame(
    {
        "unit_id": ["d1", "d2", "d3", "d4", EXAMPLE_ID],
        "stage": ["talks", "talks", "using", "using", "talks"],
        "use_type": ["na", "na", "product", "internal", "na"],
    }
)
MODEL = labels_table(
    ("d1", "talks", "na"),  # agrees
    ("d2", "using", "product"),  # stage and use type differ
    ("d3", "using", "internal"),  # stage agrees, use type differs
    ("d4", None, None),  # ended as an error
    (EXAMPLE_ID, "using", "product"),  # a worked example: not scored
)


def test_dev_scores_leave_out_worked_examples_and_count_errors_as_wrong() -> None:
    pairs = compare_with_humans(MODEL, HUMAN)
    assert sorted(pairs["unit_id"]) == ["d1", "d2", "d3", "d4"]
    assert pairs.set_index("unit_id").loc["d4", "stage_model"] == NO_LABEL

    scores = dev_scores(pairs)
    assert scores["stage_accuracy"] == 2 / 4  # d1 and d3
    assert scores["use_type_agreement"] == 1 / 4  # d1 only
    # Kappa by hand. Observed agreement 0.5. Humans say talks 2/4 and using
    # 2/4; the model says talks 1/4, using 2/4 and error 1/4. Agreement by
    # chance = 0.5*0.25 + 0.5*0.5 = 0.375, so kappa = (0.5-0.375)/(1-0.375).
    assert scores["stage_kappa"] == pytest.approx(0.2)


def test_perfect_and_chance_agreement_give_kappa_one_and_zero() -> None:
    human = pd.DataFrame({"unit_id": ["a", "b"], "stage": ["talks", "using"], "use_type": ["na", "both"]})
    same = compare_with_humans(labels_table(("a", "talks", "na"), ("b", "using", "both")), human)
    assert dev_scores(same)["stage_kappa"] == 1
    # A model that says `talks` every time is half right here, by luck alone.
    always_talks = compare_with_humans(labels_table(("a", "talks", "na"), ("b", "talks", "na")), human)
    assert dev_scores(always_talks) == {"stage_accuracy": 0.5, "stage_kappa": 0, "use_type_agreement": 0.5}


def test_confusion_table_lists_every_stage_in_guide_order() -> None:
    table = stage_confusion(compare_with_humans(MODEL, HUMAN))
    assert list(table.index) == ["none", "talks", "testing", "using"]
    assert list(table.columns) == ["none", "talks", "testing", "using", NO_LABEL]
    assert table.loc["talks", "using"] == 1 and table.loc["using", NO_LABEL] == 1
    assert table.to_numpy().sum() == 4


def test_dev_report_lists_each_disagreement_with_the_model_evidence() -> None:
    report = dev_report(MODEL, HUMAN)
    assert "Development units labelled: 5, of which errors: 1" in report
    assert "Stage accuracy:     50.0%" in report
    # Evidence was found for d1, d3 and the example, not for d2; d4 has none.
    assert "Evidence found word for word in its unit: 75.0%" in report
    assert "- d2: talks/na -> using/product\n    model evidence: evidence of d2" in report
    assert "- d3: using/product -> using/internal" in report
    assert "- d1:" not in report and EXAMPLE_ID not in report


def test_speed_report_projects_the_full_run() -> None:
    # 60 units in 600 seconds is 0.1 a second, so 9,000 units take 90,000 s = 25 hours.
    report = speed_report(RunStats(n_labelled=60, seconds=600), n_all_units=9000)
    assert "0.100 units per second" in report and "all 9,000 units at this speed: 25.0 hours" in report
