"""Checks the labelling runner with made-up replies, so no LLM server is needed."""

import asyncio
import json
import re
from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest

from src.common.config import PROJECT_ROOT, LabellerConfig, load_config
from src.llm.label_units import (
    NO_LABEL,
    UNUSED_API_KEY,
    Reply,
    RunStats,
    WrdsLicenceError,
    api_key,
    check_context_window,
    check_label,
    compare_with_humans,
    dev_report,
    dev_scores,
    dev_units,
    evidence_in_text,
    label_units,
    new_run_id,
    part_file_name,
    read_labels,
    sampling_settings,
    speed_report,
    stage_confusion,
    write_part,
)
from src.llm.prompt import EVIDENCE_MAX_CHARS, WORKED_EXAMPLE_IDS, Prompt, label_schema, read_dev_set

PROMPT = Prompt(system="instructions", schema=label_schema(), version="v1")
# Two labels per file, so a handful of units is enough to fill several files.
LLM = replace(load_config(PROJECT_ROOT / "config" / "trial.yaml").llm, labels_per_file=2)
# The trial config's two labellers: the hosted one for SEC text and the
# self-hosted one for call text. Only their settings are used; no server is.
HOSTED = LLM.labeller("sec")
SELF_HOSTED = LLM.labeller("call")

GOOD = json.dumps({"evidence": "We use AI to price cars.", "stage": "using", "use_type": "product"})
NOT_JSON = '{"evidence": "We use AI to'  # a reply cut off at the token limit
BREAKS_THE_GUIDE = json.dumps({"evidence": "AI is a risk.", "stage": "talks", "use_type": "product"})

# A run id as new_run_id makes it: the UTC start time, then 8 random
# characters, e.g. 20261125T113000Z-a1b2c3d4.
RUN_ID_PATTERN = r"\d{8}T\d{6}Z-[0-9a-f]{8}"
# A label file's name: the run id, then the file's number within its run.
PART_FILE_PATTERN = re.compile(rf"part-({RUN_ID_PATTERN})-(\d{{5}})\.parquet")


def run_ids_and_numbers(folder: Path) -> list[tuple[str, str]]:
    """Return (run id, file number) for every file in a labels folder, sorted."""
    return sorted(PART_FILE_PATTERN.fullmatch(p.name).groups() for p in folder.iterdir())


def units(*unit_ids: str, source: str = "sec") -> pd.DataFrame:
    return pd.DataFrame(
        {"unit_id": unit_ids, "text": "Intro. We use AI to price cars. More.", "source": source}
    )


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


def run(
    server: FakeServer, table: pd.DataFrame, folder: Path, labeller: LabellerConfig = HOSTED
) -> pd.DataFrame:
    asyncio.run(label_units(server.ask, table, PROMPT, LLM, labeller, str(folder)))
    return read_labels(str(folder)).set_index("unit_id")


# ------------------------------------------------------------------- one unit


def test_good_reply_becomes_a_label_row(tmp_path: Path) -> None:
    server = FakeServer(GOOD)
    row = run(server, units("u1"), tmp_path).loc["u1"]
    assert [row.stage, row.use_type, row.evidence] == ["using", "product", "We use AI to price cars."]
    assert pd.isna(row.error) and row.attempts == 1 and row.evidence_in_text
    assert [row.prompt_version, row.model, row["mode"]] == ["v1", HOSTED.model, "live"]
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


def test_evidence_longer_than_the_limit_is_refused() -> None:
    # The schema's maxLength says the same, but not every server enforces it.
    check_label({"evidence": "x" * EVIDENCE_MAX_CHARS, "stage": "talks", "use_type": "na"})
    with pytest.raises(ValueError, match="longer than"):
        check_label({"evidence": "x" * (EVIDENCE_MAX_CHARS + 1), "stage": "talks", "use_type": "na"})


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
    # One run: one run id, and its files numbered from 0.
    (run_id, first), (_, second), (_, third) = run_ids_and_numbers(tmp_path)
    assert [first, second, third] == ["00000", "00001", "00002"]
    assert {run_id for run_id, _ in run_ids_and_numbers(tmp_path)} == {run_id}
    assert len(pd.read_parquet(tmp_path / part_file_name(run_id, 0))) == LLM.labels_per_file
    assert sorted(labels.index) == ["u1", "u2", "u3", "u4", "u5"]


def test_a_run_id_is_the_utc_start_time_and_a_random_part() -> None:
    assert re.fullmatch(RUN_ID_PATTERN, new_run_id())
    assert new_run_id() != new_run_id()  # the random part differs even within one second
    assert part_file_name("20261125T113000Z-a1b2c3d4", 7) == "part-20261125T113000Z-a1b2c3d4-00007.parquet"


def test_two_runs_writing_into_one_folder_at_once_keep_all_their_labels(tmp_path: Path) -> None:
    """Two writers, as when `collect` saves batch labels while a live run is going.

    asyncio.gather runs the two side by side. Both start while the folder is
    still empty, which is the case that used to lose labels: both numbered
    their first file 00000, and one file replaced the other.
    """
    first, second = FakeServer(GOOD), FakeServer(GOOD)

    async def both_at_once() -> None:
        await asyncio.gather(
            label_units(first.ask, units("u1", "u2", "u3"), PROMPT, LLM, HOSTED, str(tmp_path)),
            label_units(second.ask, units("u4", "u5", "u6"), PROMPT, LLM, HOSTED, str(tmp_path)),
        )

    asyncio.run(both_at_once())

    assert sorted(read_labels(str(tmp_path))["unit_id"]) == ["u1", "u2", "u3", "u4", "u5", "u6"]
    # Each run wrote two files (2 labels + 1), each under its own run id.
    files = run_ids_and_numbers(tmp_path)
    assert len(files) == 4 and len({run_id for run_id, _ in files}) == 2


def test_a_file_that_is_already_there_is_never_replaced(tmp_path: Path) -> None:
    run(FakeServer(GOOD), units("u1"), tmp_path)
    ((run_id, _),) = run_ids_and_numbers(tmp_path)

    with pytest.raises(FileExistsError, match="already exists"):
        write_part([], str(tmp_path), run_id, 0)

    assert list(read_labels(str(tmp_path))["unit_id"]) == ["u1"]  # the file is as it was


def test_files_named_the_old_way_are_still_read(tmp_path: Path) -> None:
    run(FakeServer(GOOD), units("u1", "u2"), tmp_path)
    (new_file,) = tmp_path.iterdir()
    new_file.rename(tmp_path / "part-00000.parquet")  # the name used before run ids

    restarted = FakeServer(GOOD)
    labels = run(restarted, units("u1", "u2", "u3"), tmp_path)

    assert len(restarted.requests) == 1  # u1 and u2 were found in the old file
    assert sorted(labels.index) == ["u1", "u2", "u3"]
    assert (tmp_path / "part-00000.parquet").exists()


def test_restart_skips_units_already_saved(tmp_path: Path) -> None:
    run(FakeServer(GOOD), units("u1", "u2", "u3"), tmp_path)

    restarted = FakeServer(GOOD)
    labels = run(restarted, units("u1", "u2", "u3", "u4", "u5"), tmp_path)

    assert len(restarted.requests) == 2  # only u4 and u5 were sent
    assert sorted(labels.index) == ["u1", "u2", "u3", "u4", "u5"]
    # The first run saved two files; the restart added one under a run id of its own.
    files = run_ids_and_numbers(tmp_path)
    assert len(files) == 3 and len({run_id for run_id, _ in files}) == 2


def test_restart_does_not_ask_again_for_a_unit_saved_as_an_error(tmp_path: Path) -> None:
    run(FakeServer(NOT_JSON), units("u1"), tmp_path)
    restarted = FakeServer(GOOD)
    labels = run(restarted, units("u1"), tmp_path)
    assert restarted.requests == [] and pd.isna(labels.loc["u1", "stage"])


def test_restart_with_a_different_prompt_is_refused(tmp_path: Path) -> None:
    run(FakeServer(GOOD), units("u1"), tmp_path)
    other_prompt = replace(PROMPT, version="v2")
    with pytest.raises(AssertionError):
        asyncio.run(
            label_units(FakeServer(GOOD).ask, units("u2"), other_prompt, LLM, HOSTED, str(tmp_path))
        )


def test_restart_with_a_different_model_is_refused(tmp_path: Path) -> None:
    run(FakeServer(GOOD), units("u1"), tmp_path)
    other_model = replace(HOSTED, model="another-model")
    with pytest.raises(AssertionError, match="labels of model"):
        run(FakeServer(GOOD), units("u2"), tmp_path, other_model)


def test_no_more_requests_in_flight_than_the_config_allows(tmp_path: Path) -> None:
    server = FakeServer(GOOD)
    run(server, units(*(f"u{i}" for i in range(10))), tmp_path, replace(HOSTED, max_concurrent_requests=3))
    assert server.most_in_flight == 3


# ------------------------------------------------------------ the WRDS licence


def test_call_units_are_refused_by_a_labeller_that_may_not_receive_wrds_text(tmp_path: Path) -> None:
    server = FakeServer(GOOD)
    assert not HOSTED.may_receive_wrds
    with pytest.raises(WrdsLicenceError, match="Nothing was sent"):
        run(server, units("c1", source="call"), tmp_path, HOSTED)
    # Refused before any request: the server never saw the call text.
    assert server.requests == []
    assert not tmp_path.exists() or list(tmp_path.iterdir()) == []


def test_one_call_unit_among_sec_units_stops_the_whole_run(tmp_path: Path) -> None:
    server = FakeServer(GOOD)
    mixed = pd.concat([units("s1", "s2"), units("c1", source="call")], ignore_index=True)
    with pytest.raises(WrdsLicenceError):
        run(server, mixed, tmp_path, HOSTED)
    assert server.requests == []


def test_a_labeller_that_may_receive_wrds_text_labels_call_units(tmp_path: Path) -> None:
    assert SELF_HOSTED.may_receive_wrds
    labels = run(FakeServer(GOOD), units("c1", source="call"), tmp_path, SELF_HOSTED)
    assert labels.loc["c1", "stage"] == "using"
    assert labels.loc["c1", "model"] == SELF_HOSTED.model


def test_units_without_a_source_cannot_be_labelled(tmp_path: Path) -> None:
    # Without the source column there is no way to tell call text from SEC text.
    with pytest.raises(KeyError):
        run(FakeServer(GOOD), units("u1").drop(columns="source"), tmp_path)


def test_dev_units_are_all_public_sec_text() -> None:
    # Why either labeller may label the development set, the hosted one too.
    dev = dev_units(read_dev_set())
    assert set(dev["source"]) == {"sec"}
    assert list(dev.columns) == ["unit_id", "text", "source"]


# ------------------------------------------------------ requests, the labeller's way


def test_hosted_labeller_sends_its_own_length_field_and_no_temperature() -> None:
    assert sampling_settings(HOSTED, 400) == {"max_completion_tokens": 400}


def test_self_hosted_labeller_sends_max_tokens_and_temperature_zero() -> None:
    assert sampling_settings(SELF_HOSTED, 400) == {"max_tokens": 400, "temperature": 0}


def test_api_key_comes_from_the_named_environment_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(HOSTED.api_key_env, "test-key-not-real")
    assert api_key(HOSTED) == "test-key-not-real"
    monkeypatch.delenv(HOSTED.api_key_env)
    with pytest.raises(KeyError):
        api_key(HOSTED)
    # A server we run ourselves needs no key; the client is given a placeholder.
    assert api_key(SELF_HOSTED) == UNUSED_API_KEY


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
# The units whose answer the prompt gives away; the --dev report leaves them out.
SHOWN = {EXAMPLE_ID}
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
    pairs = compare_with_humans(MODEL, HUMAN, SHOWN)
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
    same = compare_with_humans(labels_table(("a", "talks", "na"), ("b", "using", "both")), human, SHOWN)
    assert dev_scores(same)["stage_kappa"] == 1
    # A model that says `talks` every time is half right here, by luck alone.
    always_talks = compare_with_humans(labels_table(("a", "talks", "na"), ("b", "talks", "na")), human, SHOWN)
    assert dev_scores(always_talks) == {"stage_accuracy": 0.5, "stage_kappa": 0, "use_type_agreement": 0.5}


def test_confusion_table_lists_every_stage_in_guide_order() -> None:
    table = stage_confusion(compare_with_humans(MODEL, HUMAN, SHOWN))
    assert list(table.index) == ["none", "talks", "testing", "using"]
    assert list(table.columns) == ["none", "talks", "testing", "using", NO_LABEL]
    assert table.loc["talks", "using"] == 1 and table.loc["using", NO_LABEL] == 1
    assert table.to_numpy().sum() == 4


def test_dev_report_lists_each_disagreement_with_the_model_evidence() -> None:
    report = dev_report(MODEL, HUMAN, SHOWN)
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
