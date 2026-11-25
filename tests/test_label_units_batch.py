"""Checks the Batch API labelling with a made-up OpenAI client, so nothing is sent or paid for."""

import asyncio
import json
from dataclasses import replace
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import httpx2
import pandas as pd
import pytest
from openai import AsyncOpenAI
from openai.types import Batch

from src.common.config import PROJECT_ROOT, Config, LabellerConfig, load_config
from src.llm import label_units as live
from src.llm.label_units import (
    MODE_BATCH,
    MODE_LIVE,
    Reply,
    WrdsLicenceError,
    labels_folder,
    openai_ask,
    read_labels,
    request_body,
    units_not_in_a_running_batch,
)
from src.llm.label_units_batch import (
    BATCH_ENDPOINT,
    ENQUEUED_TOKENS_SHARE_TO_USE,
    check_source_may_use_batch,
    collect,
    enqueued_token_budget,
    estimated_request_tokens,
    file_tokens,
    read_state,
    request_line,
    run,
    split_into_files,
    state_path,
    submit,
    tokens_enqueued,
    write_state,
)
from src.llm.prompt import Prompt, label_schema

PROMPT = Prompt(system="instructions", schema=label_schema(), version="v1")
TRIAL = load_config(PROJECT_ROOT / "config" / "trial.yaml")
# Two labels per file, so a handful of units is enough to fill several files.
LLM = replace(TRIAL.llm, labels_per_file=2)
HOSTED = LLM.labeller("sec")
SELF_HOSTED = LLM.labeller("call")

UNIT_TEXT = "Intro. We use AI to price cars. More."
GOOD = json.dumps({"evidence": "We use AI to price cars.", "stage": "using", "use_type": "product"})
NOT_JSON = '{"evidence": "We use AI to'  # a reply cut off at the token limit


def units(*unit_ids: str, source: str = "sec") -> pd.DataFrame:
    return pd.DataFrame({"unit_id": unit_ids, "text": UNIT_TEXT, "source": source})


def config(tmp_path: Path) -> Config:
    """The trial config with data_root moved to a test folder, so labels and state land there."""
    return replace(TRIAL, data_root=str(tmp_path), llm=LLM)


# ------------------------------------------------------- the made-up OpenAI side


def completion(content: str | None) -> dict:
    """A chat completion as OpenAI returns it, live or inside a batch output line."""
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "created": 0,
        "model": HOSTED.model,
        "choices": [
            {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content}}
        ],
        "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
    }


def output_line(unit_id: str, content: str | None = GOOD) -> dict:
    """One line of a batch output file: a request that was answered."""
    return {
        "id": "batch_req_1",
        "custom_id": unit_id,
        "response": {"status_code": 200, "request_id": "req_1", "body": completion(content)},
        "error": None,
    }


def error_line(unit_id: str, code: str = "batch_expired") -> dict:
    """One line of a batch error file: a request the batch never ran."""
    return {"id": "batch_req_1", "custom_id": unit_id, "response": None, "error": {"code": code, "message": "x"}}


def http_error_line(unit_id: str, status_code: int = 500) -> dict:
    """One line of a batch error file: a request OpenAI answered with an HTTP error."""
    body = {"error": {"message": "x", "type": "server_error"}}
    return {
        "id": "batch_req_1",
        "custom_id": unit_id,
        "response": {"status_code": status_code, "request_id": "req_1", "body": body},
        "error": None,
    }


class FakeOpenAI:
    """Stands in for the OpenAI client: keeps uploaded files and started batches in memory.

    `files` and `batches` are both this same object, so client.files.create
    and client.batches.create land in the two methods below by their
    keyword arguments.
    """

    def __init__(self) -> None:
        self.files = SimpleNamespace(create=self.upload, content=self.download)
        self.batches = SimpleNamespace(create=self.start, retrieve=self.look_up)
        self.uploads: dict[str, bytes] = {}  # file id -> the uploaded request file
        self.started: list[dict] = []  # the arguments of each batches.create
        self.results: dict[str, str] = {}  # file id -> text of an output or error file
        self.batch_now: dict[str, Batch] = {}  # batch id -> what retrieve reports
        self.retrieved: list[str] = []

    def upload(self, file: tuple[str, bytes], purpose: str) -> SimpleNamespace:
        assert purpose == "batch"
        file_id = f"file-{len(self.uploads) + 1}"
        self.uploads[file_id] = file[1]
        return SimpleNamespace(id=file_id)

    def start(self, **arguments) -> SimpleNamespace:
        self.started.append(arguments)
        return SimpleNamespace(id=f"batch-{len(self.started)}")

    def look_up(self, batch_id: str) -> Batch:
        self.retrieved.append(batch_id)
        return self.batch_now[batch_id]

    def download(self, file_id: str) -> SimpleNamespace:
        return SimpleNamespace(text=self.results[file_id])

    def requests_of(self, file_id: str) -> list[dict]:
        return [json.loads(line) for line in self.uploads[file_id].decode().splitlines()]

    def finish(
        self, batch_id: str, status: str = "completed", output: list[dict] = (), errors: list[dict] = ()
    ) -> None:
        """Make `batch_id` end with this status and these output and error lines."""
        file_ids = {}
        for kind, lines in (("output", output), ("error", errors)):
            file_ids[kind] = f"{batch_id}-{kind}" if lines else None
            if lines:
                self.results[file_ids[kind]] = "\n".join(json.dumps(line) for line in lines) + "\n"
        self.set_status(
            batch_id, status, output_file_id=file_ids["output"], error_file_id=file_ids["error"],
            in_progress_at=1_000, completed_at=4_600, n_completed=len(output), n_total=len(output) + len(errors),
        )

    def set_status(self, batch_id: str, status: str, n_completed: int = 0, n_total: int = 0, **fields) -> None:
        self.batch_now[batch_id] = Batch.model_validate(
            {
                "id": batch_id,
                "object": "batch",
                "endpoint": BATCH_ENDPOINT,
                "completion_window": "24h",
                "created_at": 900,
                "input_file_id": "file-1",
                "status": status,
                "request_counts": {"completed": n_completed, "failed": n_total - n_completed, "total": n_total},
                **fields,
            }
        )


class FakeLive:
    """Stands in for the live server during collect: answers every retry with one prepared reply."""

    def __init__(self, content: str = GOOD) -> None:
        self.content = content
        self.requests: list[list[dict[str, str]]] = []

    async def ask(self, messages: list[dict[str, str]], max_tokens: int) -> Reply:
        self.requests.append(messages)
        return Reply(content=self.content, prompt_tokens=111, completion_tokens=22)


def run_submit(
    client: FakeOpenAI, cfg: Config, table: pd.DataFrame, labeller: LabellerConfig = HOSTED, **options
) -> int:
    return submit(client, cfg, "sec", table, PROMPT, labeller, **options)


def run_collect(client: FakeOpenAI, cfg: Config, table: pd.DataFrame, server: FakeLive | None = None) -> pd.DataFrame:
    collect(client, (server or FakeLive()).ask, cfg, "sec", table, PROMPT, HOSTED)
    return read_labels(labels_folder(cfg, "sec")).set_index("unit_id")


# ------------------------------------------------- the request is the live request


def body_the_live_path_sends(labeller: LabellerConfig, monkeypatch: pytest.MonkeyPatch) -> dict:
    """Run the real live path (openai_ask and the OpenAI client) and return the JSON body it puts on the wire.

    The client is given a transport that never touches the network: it keeps
    the request it was handed and answers with a prepared completion.
    """
    sent: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(200, json=completion(GOOD))

    offline = partial(AsyncOpenAI, http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(answer)))
    monkeypatch.setattr(live, "AsyncOpenAI", offline)
    if labeller.api_key_env is not None:
        monkeypatch.setenv(labeller.api_key_env, "test-key-not-real")

    ask = openai_ask(labeller, PROMPT.schema)
    asyncio.run(ask(PROMPT.messages(UNIT_TEXT), LLM.max_completion_tokens))
    (request,) = sent
    assert request.url.path.endswith("/chat/completions")
    return json.loads(request.content)


@pytest.mark.parametrize("labeller", [HOSTED, SELF_HOSTED], ids=["hosted", "self-hosted"])
def test_request_body_is_what_the_live_path_sends(labeller: LabellerConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    on_the_wire = body_the_live_path_sends(labeller, monkeypatch)
    assert on_the_wire == request_body(labeller, PROMPT.schema, PROMPT.messages(UNIT_TEXT), LLM.max_completion_tokens)
    # The fields the labels depend on are really there, not merely equal on both sides.
    assert on_the_wire["response_format"]["json_schema"] == {"name": "label", "schema": PROMPT.schema, "strict": True}
    assert on_the_wire["model"] == labeller.model
    assert on_the_wire[labeller.max_tokens_field] == LLM.max_completion_tokens
    for field, value in labeller.request_extras.items():
        assert on_the_wire[field] == value


def test_batch_line_carries_the_live_body_under_the_unit_id(monkeypatch: pytest.MonkeyPatch) -> None:
    line = json.loads(request_line("u1", UNIT_TEXT, PROMPT, LLM, HOSTED))
    assert line == {
        "custom_id": "u1",
        "method": "POST",
        "url": "/v1/chat/completions",
        "body": body_the_live_path_sends(HOSTED, monkeypatch),
    }


def test_request_line_is_one_line_of_utf8_json() -> None:
    line = request_line("u1", "Café.\nSecond line.", PROMPT, LLM, HOSTED)
    assert line.endswith(b"\n") and line.count(b"\n") == 1
    assert "Café.\nSecond line." in json.loads(line)["body"]["messages"][1]["content"]


# ---------------------------------------------------------------------- submit


def test_submit_uploads_one_request_per_unit_and_records_the_batch(tmp_path: Path) -> None:
    client, cfg = FakeOpenAI(), config(tmp_path)
    run_submit(client, cfg, units("u1", "u2", "u3"))

    assert [request["custom_id"] for request in client.requests_of("file-1")] == ["u1", "u2", "u3"]
    assert client.started == [
        {
            "input_file_id": "file-1",
            "endpoint": "/v1/chat/completions",
            "completion_window": "24h",
            "metadata": {"source": "sec", "prompt_version": "v1"},
        }
    ]
    state = read_state(state_path(cfg, "sec"))
    assert [state.prompt_version, state.model] == ["v1", HOSTED.model]
    (record,) = state.batches
    assert [record.batch_id, record.input_file_id, record.unit_ids] == ["batch-1", "file-1", ["u1", "u2", "u3"]]
    assert record.outcome is None
    # The state file is under data_root, beside the labels folder, not inside it.
    assert state_path(cfg, "sec") == f"{tmp_path}/derived/labels/sec_batches.json"


def test_submit_skips_units_already_saved_by_a_live_run(tmp_path: Path) -> None:
    client, cfg = FakeOpenAI(), config(tmp_path)
    asyncio.run(live.label_units(FakeLive().ask, units("u1", "u2"), PROMPT, LLM, HOSTED, labels_folder(cfg, "sec")))
    run_submit(client, cfg, units("u1", "u2", "u3", "u4"))
    assert [request["custom_id"] for request in client.requests_of("file-1")] == ["u3", "u4"]


def test_submit_does_not_send_a_unit_twice_while_its_batch_is_running(tmp_path: Path) -> None:
    client, cfg = FakeOpenAI(), config(tmp_path)
    run_submit(client, cfg, units("u1", "u2"))
    run_submit(client, cfg, units("u1", "u2", "u3"))
    assert [request["custom_id"] for request in client.requests_of("file-2")] == ["u3"]
    # A third run has nothing left: no empty file is uploaded and no batch started.
    run_submit(client, cfg, units("u1", "u2", "u3"))
    assert len(client.uploads) == 2 and len(client.started) == 2


def test_submit_limit_sends_at_most_that_many_of_the_units_still_to_label(tmp_path: Path) -> None:
    client, cfg = FakeOpenAI(), config(tmp_path)
    run_submit(client, cfg, units("u1", "u2", "u3"), limit=2)
    run_submit(client, cfg, units("u1", "u2", "u3"), limit=2)
    assert [request["custom_id"] for request in client.requests_of("file-1")] == ["u1", "u2"]
    assert [request["custom_id"] for request in client.requests_of("file-2")] == ["u3"]


def test_submit_with_a_different_prompt_than_the_batches_on_file_is_refused(tmp_path: Path) -> None:
    client, cfg = FakeOpenAI(), config(tmp_path)
    run_submit(client, cfg, units("u1"))
    with pytest.raises(AssertionError, match="used prompt v1"):
        submit(client, cfg, "sec", units("u2"), replace(PROMPT, version="v2"), HOSTED)
    assert len(client.started) == 1


def lines_of(*sizes: int) -> list[tuple[str, bytes]]:
    return [(f"u{i}", b"x" * size) for i, size in enumerate(sizes)]


# For the tests of the two older limits: a token limit no test file reaches.
NO_TOKEN_LIMIT = {"max_tokens": 10**9, "max_completion_tokens": 0}


def test_files_are_split_at_the_request_limit() -> None:
    files = list(split_into_files(lines_of(1, 1, 1, 1, 1), max_requests=2, max_bytes=100, **NO_TOKEN_LIMIT))
    assert [[unit_id for unit_id, _ in file] for file in files] == [["u0", "u1"], ["u2", "u3"], ["u4"]]


def test_files_are_split_at_the_size_limit() -> None:
    files = list(split_into_files(lines_of(40, 40, 40, 60, 100), max_requests=10, max_bytes=100, **NO_TOKEN_LIMIT))
    # 40 + 40 fits, a third 40 would not; 40 + 60 is exactly the limit; 100 alone is too.
    assert [[len(line) for _, line in file] for file in files] == [[40, 40], [40, 60], [100]]


def test_a_request_larger_than_a_whole_file_is_refused() -> None:
    with pytest.raises(AssertionError, match="over the file size limit"):
        list(split_into_files(lines_of(101), max_requests=10, max_bytes=100, **NO_TOKEN_LIMIT))


# ------------------------------------------------------------- the token limit

# What one test request counts as: every unit has the same text, so every
# request line has the same length (the unit ids are all two characters).
REQUEST_TOKENS = estimated_request_tokens(
    request_line("u1", UNIT_TEXT, PROMPT, LLM, HOSTED), LLM.max_completion_tokens
)


def labeller_with_room_for(n_requests: int) -> LabellerConfig:
    """The hosted labeller with a token limit under which exactly `n_requests` test requests fit."""
    # The script fills only a share of the limit, so the limit is set that
    # much higher; the + 1 keeps rounding down from costing a request.
    limit = int(n_requests * REQUEST_TOKENS / ENQUEUED_TOKENS_SHARE_TO_USE) + 1
    labeller = replace(HOSTED, batch_max_enqueued_tokens=limit)
    assert enqueued_token_budget(labeller) // REQUEST_TOKENS == n_requests
    return labeller


def test_the_token_estimate_is_above_what_openai_measured_for_a_real_request() -> None:
    # The longest SEC request of the trial: 28,214 bytes, 6,118 prompt tokens
    # (the most any request had) and at most 216 reply tokens.
    assert estimated_request_tokens(b"x" * 28_214, max_completion_tokens=400) > 6_118 + 216
    # The most token-dense request measured had 4.593 bytes per token.
    assert estimated_request_tokens(b"x" * 4_593, max_completion_tokens=0) > 1_000


def test_the_budget_is_a_share_of_the_limit_and_a_labeller_without_a_limit_is_refused() -> None:
    assert enqueued_token_budget(replace(HOSTED, batch_max_enqueued_tokens=20_000_000)) == 18_000_000
    with pytest.raises(ValueError, match="no batch_max_enqueued_tokens"):
        enqueued_token_budget(SELF_HOSTED)


def test_files_are_split_at_the_token_limit_and_never_go_over_it() -> None:
    # Lines of many sizes, so that files close at different fill levels.
    lines = lines_of(*[1 + (37 * i) % 400 for i in range(300)])
    files = list(split_into_files(lines, max_tokens=500, max_completion_tokens=7))

    assert [pair for file in files for pair in file] == lines  # every line once, in order
    assert len(files) > 1
    assert all(file_tokens(file, 7) <= 500 for file in files)
    # No file was closed early: the first line of the next file would not have fit.
    for file, next_file in zip(files, files[1:]):
        assert file_tokens(file, 7) + file_tokens(next_file[:1], 7) > 500


def test_a_request_over_the_token_limit_on_its_own_is_refused() -> None:
    with pytest.raises(ValueError, match="alone is an estimated"):
        list(split_into_files(lines_of(100), max_tokens=10, max_completion_tokens=0))


def test_submit_starts_one_batch_when_there_is_room_and_leaves_the_rest(tmp_path: Path) -> None:
    client, cfg, labeller = FakeOpenAI(), config(tmp_path), labeller_with_room_for(2)
    table = units("u1", "u2", "u3", "u4", "u5")

    assert run_submit(client, cfg, table, labeller) == 1

    assert [request["custom_id"] for request in client.requests_of("file-1")] == ["u1", "u2"]
    (record,) = read_state(state_path(cfg, "sec")).batches
    assert record.estimated_tokens == 2 * REQUEST_TOKENS
    assert tokens_enqueued(read_state(state_path(cfg, "sec")), labeller) == 2 * REQUEST_TOKENS


def test_submit_starts_nothing_while_running_batches_leave_no_room(tmp_path: Path) -> None:
    client, cfg, labeller = FakeOpenAI(), config(tmp_path), labeller_with_room_for(2)
    table = units("u1", "u2", "u3", "u4", "u5")
    run_submit(client, cfg, table, labeller)

    assert run_submit(client, cfg, table, labeller) == 0  # batch-1 is still running

    assert len(client.uploads) == 1 and len(client.started) == 1
    assert len(read_state(state_path(cfg, "sec")).batches) == 1


def test_submit_starts_the_next_batch_once_the_running_one_is_collected(tmp_path: Path) -> None:
    client, cfg, labeller = FakeOpenAI(), config(tmp_path), labeller_with_room_for(2)
    table = units("u1", "u2", "u3", "u4", "u5")
    run_submit(client, cfg, table, labeller)
    client.finish("batch-1", output=[output_line("u1"), output_line("u2")])
    collect(client, FakeLive().ask, cfg, "sec", table, PROMPT, labeller)

    assert run_submit(client, cfg, table, labeller) == 1
    assert [request["custom_id"] for request in client.requests_of("file-2")] == ["u3", "u4"]


def test_submit_fills_room_that_a_smaller_running_batch_leaves(tmp_path: Path) -> None:
    client, cfg, labeller = FakeOpenAI(), config(tmp_path), labeller_with_room_for(3)
    run_submit(client, cfg, units("u1", "u2", "u3"), labeller, limit=1)  # one request of three is in use

    # Two more fit, but the next file is cut to three requests, so it has to wait.
    assert run_submit(client, cfg, units("u1", "u2", "u3", "u4"), labeller) == 0
    # A file of two does fit.
    assert run_submit(client, cfg, units("u1", "u2", "u3"), labeller) == 1
    assert [request["custom_id"] for request in client.requests_of("file-2")] == ["u2", "u3"]


def forget_the_token_count(cfg: Config) -> None:
    """Rewrite the state file as the code before 24 Nov 2026 wrote it: records with no estimated_tokens."""
    path = Path(state_path(cfg, "sec"))
    raw = json.loads(path.read_text())
    for record in raw["batches"]:
        del record["estimated_tokens"]
    path.write_text(json.dumps(raw))


def test_a_running_batch_from_before_tokens_were_recorded_counts_as_the_whole_limit(tmp_path: Path) -> None:
    client, cfg = FakeOpenAI(), config(tmp_path)
    table = units("u1", "u2")
    run_submit(client, cfg, table, limit=1)
    forget_the_token_count(cfg)

    state = read_state(state_path(cfg, "sec"))
    assert state.batches[0].estimated_tokens is None
    assert tokens_enqueued(state, HOSTED) == HOSTED.batch_max_enqueued_tokens
    # One tiny old batch is running, yet nothing new is started: its size is not known.
    assert run_submit(client, cfg, table) == 0
    assert len(client.started) == 1

    # Once it is collected it no longer counts, whatever its size was.
    client.finish("batch-1", output=[output_line("u1")])
    run_collect(client, cfg, table)
    assert tokens_enqueued(read_state(state_path(cfg, "sec")), HOSTED) == 0
    assert run_submit(client, cfg, table) == 1
    assert [request["custom_id"] for request in client.requests_of("file-2")] == ["u2"]


# ------------------------------------------------------------------------- run


class OpenAIThatAnswers(FakeOpenAI):
    """A made-up OpenAI on which every batch is found finished, each unit answered, when first looked up."""

    def look_up(self, batch_id: str) -> Batch:
        if batch_id not in self.batch_now:
            file_id = self.started[int(batch_id.removeprefix("batch-")) - 1]["input_file_id"]
            self.finish(batch_id, output=[output_line(request["custom_id"]) for request in self.requests_of(file_id)])
        return super().look_up(batch_id)


class OpenAIThatRefuses(FakeOpenAI):
    """A made-up OpenAI that refuses every batch whole, as on 24 Nov 2026."""

    def look_up(self, batch_id: str) -> Batch:
        refusal = {"object": "list", "data": [{"code": "token_limit_exceeded", "message": "x"}]}
        self.set_status(batch_id, "failed", errors=refusal, failed_at=950)
        return super().look_up(batch_id)


def run_loop(client: FakeOpenAI, cfg: Config, table: pd.DataFrame, labeller: LabellerConfig) -> list[float]:
    """Run the loop without waiting; return the waits it asked for, one per round but the last."""
    waits: list[float] = []
    run(client, FakeLive().ask, cfg, "sec", table, PROMPT, labeller, wait_seconds=600, sleep=waits.append)
    return waits


def test_run_sends_one_batch_at_a_time_and_stops_when_nothing_is_left(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    client, cfg, labeller = OpenAIThatAnswers(), config(tmp_path), labeller_with_room_for(2)
    table = units("u1", "u2", "u3", "u4", "u5")

    waits = run_loop(client, cfg, table, labeller)

    # Three batches of at most two requests, each started only after the one before was collected.
    sent = [[request["custom_id"] for request in client.requests_of(f"file-{n}")] for n in (1, 2, 3)]
    assert sent == [["u1", "u2"], ["u3", "u4"], ["u5"]]
    assert sorted(read_labels(labels_folder(cfg, "sec"))["unit_id"]) == ["u1", "u2", "u3", "u4", "u5"]
    assert all(record.outcome is not None for record in read_state(state_path(cfg, "sec")).batches)
    # Round 1 starts batch 1; rounds 2 and 3 collect one and start the next; round 4 collects the last and stops.
    assert waits == [600, 600, 600]
    printed = capsys.readouterr().out.splitlines()
    assert [line.split(" at ")[0] for line in printed[:-1]] == ["Round 1", "Round 2", "Round 3", "Round 4"]
    assert "0 labels saved, 5 units left" in printed[0] and "1 running" in printed[0]
    assert "5 labels saved, 0 units left" in printed[3] and "0 running, 0 estimated tokens" in printed[3]
    assert printed[-1].startswith("Done")
    # Counts only: no unit text is printed.
    assert UNIT_TEXT not in "\n".join(printed)


def test_run_with_nothing_left_stops_in_the_first_round_without_touching_openai(tmp_path: Path) -> None:
    client, cfg = FakeOpenAI(), config(tmp_path)
    asyncio.run(live.label_units(FakeLive().ask, units("u1", "u2"), PROMPT, LLM, HOSTED, labels_folder(cfg, "sec")))

    assert run_loop(client, cfg, units("u1", "u2"), HOSTED) == []
    assert client.uploads == {} and client.started == [] and client.retrieved == []


def test_run_picks_up_a_batch_that_an_earlier_run_left_running(tmp_path: Path) -> None:
    client, cfg, labeller = OpenAIThatAnswers(), config(tmp_path), labeller_with_room_for(2)
    table = units("u1", "u2", "u3")
    run_submit(client, cfg, table, labeller)  # as if `run` had been stopped right after this batch start

    run_loop(client, cfg, table, labeller)

    assert len(client.started) == 2  # u1 and u2 were not sent a second time
    assert [request["custom_id"] for request in client.requests_of("file-2")] == ["u3"]
    assert sorted(read_labels(labels_folder(cfg, "sec"))["unit_id"]) == ["u1", "u2", "u3"]


def test_run_stops_when_openai_refuses_three_batches_in_a_row(tmp_path: Path) -> None:
    client, cfg = OpenAIThatRefuses(), config(tmp_path)
    with pytest.raises(RuntimeError, match="refused 3 batches in a row"):
        run_loop(client, cfg, units("u1"), HOSTED)
    assert len(client.started) == 3  # no fourth batch was sent after the third refusal
    assert read_labels(labels_folder(cfg, "sec")).empty  # a refusal never becomes a label


def test_run_does_not_count_batches_refused_before_it_started(tmp_path: Path) -> None:
    refusing, cfg = OpenAIThatRefuses(), config(tmp_path)
    for _ in range(3):  # three batches of the old kind, each refused, none collected yet
        run_submit(refusing, cfg, units("u1", "u2", "u3"), limit=1)
    forget_the_token_count(cfg)
    for batch_id in ("batch-1", "batch-2", "batch-3"):
        refusing.look_up(batch_id)
    client = OpenAIThatAnswers()
    client.uploads, client.started, client.batch_now = refusing.uploads, refusing.started, refusing.batch_now

    run_loop(client, cfg, units("u1", "u2", "u3"), HOSTED)

    assert sorted(read_labels(labels_folder(cfg, "sec"))["unit_id"]) == ["u1", "u2", "u3"]


def test_run_refuses_the_call_source(tmp_path: Path) -> None:
    client = FakeOpenAI()
    with pytest.raises(WrdsLicenceError):
        run(client, FakeLive().ask, config(tmp_path), "call", units("c1", source="call"), PROMPT, SELF_HOSTED, 600)
    assert client.uploads == {} and client.retrieved == []


# ----------------------------------------------------------- the licence rule


def test_only_the_sec_source_may_use_the_batch_path() -> None:
    check_source_may_use_batch("sec")
    with pytest.raises(WrdsLicenceError, match="Nothing was sent"):
        check_source_may_use_batch("call")


@pytest.mark.parametrize("labeller", [HOSTED, SELF_HOSTED], ids=["hosted", "self-hosted"])
def test_submit_refuses_the_call_source_before_anything_is_uploaded(tmp_path: Path, labeller: LabellerConfig) -> None:
    # Even the labeller that may receive WRDS text live may not: the Batch API is hosted.
    client, cfg = FakeOpenAI(), config(tmp_path)
    with pytest.raises(WrdsLicenceError):
        submit(client, cfg, "call", units("c1", source="call"), PROMPT, labeller)
    assert client.uploads == {} and client.started == []
    assert read_state(state_path(cfg, "call")) is None


def test_submit_refuses_a_sec_table_that_holds_one_call_unit(tmp_path: Path) -> None:
    client, cfg = FakeOpenAI(), config(tmp_path)
    mixed = pd.concat([units("s1", "s2"), units("c1", source="call")], ignore_index=True)
    with pytest.raises(WrdsLicenceError):
        run_submit(client, cfg, mixed)
    assert client.uploads == {} and client.started == []


def test_collect_refuses_the_call_source(tmp_path: Path) -> None:
    client, server = FakeOpenAI(), FakeLive()
    with pytest.raises(WrdsLicenceError):
        collect(client, server.ask, config(tmp_path), "call", units("c1", source="call"), PROMPT, SELF_HOSTED)
    assert client.retrieved == [] and server.requests == []


def test_units_without_a_source_cannot_be_submitted(tmp_path: Path) -> None:
    client = FakeOpenAI()
    with pytest.raises(KeyError):
        run_submit(client, config(tmp_path), units("u1").drop(columns="source"))
    assert client.uploads == {}


# --------------------------------------------------------------------- collect


def test_collect_saves_batch_replies_in_the_live_format(tmp_path: Path) -> None:
    client, cfg, server = FakeOpenAI(), config(tmp_path), FakeLive()
    run_submit(client, cfg, units("u1", "u2", "u3"))
    # Replies come back in any order; custom_id says which unit each belongs to.
    client.finish("batch-1", output=[output_line("u3"), output_line("u1"), output_line("u2", json.dumps(
        {"evidence": "", "stage": "none", "use_type": "na"}))])

    labels = run_collect(client, cfg, units("u1", "u2", "u3"), server)

    assert server.requests == []  # every reply was a valid label: nothing was asked live
    row = labels.loc["u1"]
    assert [row.stage, row.use_type, row.evidence] == ["using", "product", "We use AI to price cars."]
    assert pd.isna(row.error) and row.attempts == 1 and row.evidence_in_text
    assert [row.prompt_version, row.model, row["mode"]] == ["v1", HOSTED.model, MODE_BATCH]
    assert [row.prompt_tokens, row.completion_tokens] == [100, 20]
    assert pd.isna(row.seconds)  # nobody waited for this one reply
    assert labels.loc["u2", "stage"] == "none" and labels.loc["u3", "stage"] == "using"
    # Same columns and files as a live run: later steps read both the same way.
    assert list(read_labels(labels_folder(cfg, "sec")).columns) == live.LABEL_COLUMNS
    # Three labels at two per file: two files, both of this one collect run.
    names = sorted(p.name for p in (tmp_path / "derived" / "labels" / "sec").iterdir())
    assert len(names) == 2 and all(name.startswith("part-") and name.endswith(".parquet") for name in names)
    assert [name[-len("00000.parquet"):] for name in names] == ["00000.parquet", "00001.parquet"]

    outcome = read_state(state_path(cfg, "sec")).batches[0].outcome
    assert outcome == {
        "status": "completed", "n_requests": 3, "n_replies": 3, "n_without_reply": 0, "problems": {},
        "times": {"created_at": 900, "in_progress_at": 1_000, "completed_at": 4_600},
    }


def test_a_batch_reply_that_is_no_label_is_retried_live_once(tmp_path: Path) -> None:
    client, cfg, server = FakeOpenAI(), config(tmp_path), FakeLive(GOOD)
    run_submit(client, cfg, units("u1", "u2"))
    client.finish("batch-1", output=[output_line("u1", NOT_JSON), output_line("u2")])

    labels = run_collect(client, cfg, units("u1", "u2"), server)

    assert server.requests == [PROMPT.messages(UNIT_TEXT)]  # only u1, and only once
    retried = labels.loc["u1"]
    assert retried.stage == "using" and pd.isna(retried.error) and retried.attempts == 2
    # The saved reply is the live one, so the row says so and carries its tokens and time.
    assert retried["mode"] == MODE_LIVE and retried.prompt_tokens == 111 and retried.seconds >= 0
    assert labels.loc["u2", "mode"] == MODE_BATCH and labels.loc["u2", "attempts"] == 1


@pytest.mark.parametrize("bad_reply", [NOT_JSON, None], ids=["not JSON", "no text"])
def test_a_bad_batch_reply_and_a_bad_retry_are_an_error_with_no_label(tmp_path: Path, bad_reply: str | None) -> None:
    client, cfg, server = FakeOpenAI(), config(tmp_path), FakeLive(NOT_JSON)
    run_submit(client, cfg, units("u1"))
    client.finish("batch-1", output=[output_line("u1", bad_reply)])

    row = run_collect(client, cfg, units("u1"), server).loc["u1"]

    assert len(server.requests) == 1  # asked live once, never a third time
    assert pd.isna(row.stage) and pd.isna(row.use_type) and pd.isna(row.evidence)
    assert isinstance(row.error, str) and row.attempts == 2
    # Saved as an error, so no later submit sends it again (the live path's rule).
    run_submit(client, cfg, units("u1"))
    assert len(client.started) == 1


def test_requests_without_a_reply_are_not_saved_and_are_sent_again(tmp_path: Path) -> None:
    client, cfg = FakeOpenAI(), config(tmp_path)
    table = units("u1", "u2", "u3", "u4")
    run_submit(client, cfg, table)
    # The 24 hours ran out after u1; u3 got an HTTP error from OpenAI.
    client.finish(
        "batch-1", status="expired", output=[output_line("u1")],
        errors=[error_line("u2"), http_error_line("u3"), error_line("u4")],
    )

    labels = run_collect(client, cfg, table)

    assert list(labels.index) == ["u1"]  # no row, and so no made-up label, for the other three
    outcome = read_state(state_path(cfg, "sec")).batches[0].outcome
    assert [outcome["status"], outcome["n_replies"], outcome["n_without_reply"]] == ["expired", 1, 3]
    assert outcome["problems"] == {"batch_expired": 2, "http_500": 1}

    run_submit(client, cfg, table)
    assert [request["custom_id"] for request in client.requests_of("file-2")] == ["u2", "u3", "u4"]


def test_a_batch_openai_refused_saves_nothing_and_its_units_are_sent_again(tmp_path: Path) -> None:
    client, cfg = FakeOpenAI(), config(tmp_path)
    run_submit(client, cfg, units("u1", "u2"))
    refusal = {"object": "list", "data": [{"code": "token_limit_exceeded", "message": "x"}]}
    client.set_status("batch-1", "failed", errors=refusal, failed_at=950)

    labels = run_collect(client, cfg, units("u1", "u2"))

    assert labels.empty
    outcome = read_state(state_path(cfg, "sec")).batches[0].outcome
    assert [outcome["status"], outcome["n_without_reply"]] == ["failed", 2]
    assert outcome["problems"] == {"token_limit_exceeded": 1}
    run_submit(client, cfg, units("u1", "u2"))
    assert [request["custom_id"] for request in client.requests_of("file-2")] == ["u1", "u2"]


@pytest.mark.parametrize("status", ["validating", "in_progress", "finalizing", "cancelling"])
def test_a_batch_still_running_is_left_for_a_later_collect(tmp_path: Path, status: str) -> None:
    client, cfg = FakeOpenAI(), config(tmp_path)
    run_submit(client, cfg, units("u1"))
    client.set_status("batch-1", status, n_total=1)

    assert run_collect(client, cfg, units("u1")).empty
    assert read_state(state_path(cfg, "sec")).batches[0].outcome is None

    client.finish("batch-1", output=[output_line("u1")])
    assert list(run_collect(client, cfg, units("u1")).index) == ["u1"]


def test_collect_handles_one_ended_and_one_running_batch_together(tmp_path: Path) -> None:
    client, cfg = FakeOpenAI(), config(tmp_path)
    run_submit(client, cfg, units("u1", "u2"), limit=1)
    run_submit(client, cfg, units("u1", "u2"))
    client.finish("batch-1", output=[output_line("u1")])
    client.set_status("batch-2", "in_progress", n_total=1)

    assert list(run_collect(client, cfg, units("u1", "u2")).index) == ["u1"]
    first, second = read_state(state_path(cfg, "sec")).batches
    assert first.outcome["status"] == "completed" and second.outcome is None


def test_collect_run_again_saves_nothing_twice_and_asks_openai_nothing(tmp_path: Path) -> None:
    client, cfg = FakeOpenAI(), config(tmp_path)
    run_submit(client, cfg, units("u1", "u2", "u3"))
    client.finish("batch-1", output=[output_line(unit_id) for unit_id in ("u1", "u2", "u3")])
    run_collect(client, cfg, units("u1", "u2", "u3"))

    labels = run_collect(client, cfg, units("u1", "u2", "u3"))

    assert sorted(labels.index) == ["u1", "u2", "u3"]  # still one row each
    assert client.retrieved == ["batch-1"]  # the collected batch was not looked up again


def test_collect_that_died_before_marking_the_batch_can_be_run_again(tmp_path: Path) -> None:
    client, cfg, server = FakeOpenAI(), config(tmp_path), FakeLive()
    run_submit(client, cfg, units("u1", "u2", "u3"))
    client.finish("batch-1", output=[output_line("u1", NOT_JSON), output_line("u2"), output_line("u3")])
    run_collect(client, cfg, units("u1", "u2", "u3"), server)
    # Put the state file back to how a run that died after saving, before
    # marking, would have left it: labels saved, batch not marked.
    state = read_state(state_path(cfg, "sec"))
    state.batches[0].outcome = None
    write_state(state, state_path(cfg, "sec"))

    labels = run_collect(client, cfg, units("u1", "u2", "u3"), server)

    assert sorted(labels.index) == ["u1", "u2", "u3"]
    assert len(server.requests) == 1  # u1's live retry was not paid for a second time
    assert read_state(state_path(cfg, "sec")).batches[0].outcome["status"] == "completed"


def test_collect_before_any_submit_is_refused(tmp_path: Path) -> None:
    with pytest.raises(AssertionError, match="no batch was submitted yet"):
        run_collect(FakeOpenAI(), config(tmp_path), units("u1"))


def test_collect_with_a_different_prompt_than_the_batches_is_refused(tmp_path: Path) -> None:
    client, cfg = FakeOpenAI(), config(tmp_path)
    run_submit(client, cfg, units("u1"))
    client.finish("batch-1", output=[output_line("u1")])
    with pytest.raises(AssertionError, match="used prompt v1"):
        collect(client, FakeLive().ask, cfg, "sec", units("u1"), replace(PROMPT, version="v2"), HOSTED)
    assert read_labels(labels_folder(cfg, "sec")).empty


def test_a_reply_to_a_request_that_was_never_sent_stops_collect(tmp_path: Path) -> None:
    client, cfg = FakeOpenAI(), config(tmp_path)
    run_submit(client, cfg, units("u1"))
    client.finish("batch-1", output=[output_line("u1"), output_line("someone-else")])
    with pytest.raises(AssertionError, match="never sent"):
        run_collect(client, cfg, units("u1"))
    assert read_labels(labels_folder(cfg, "sec")).empty


# ------------------------------------------------- live and batch labels together


def test_labels_saved_before_the_mode_column_existed_read_as_live(tmp_path: Path) -> None:
    client, cfg = FakeOpenAI(), config(tmp_path)
    folder = labels_folder(cfg, "sec")
    asyncio.run(live.label_units(FakeLive().ask, units("u1", "u2"), PROMPT, LLM, HOSTED, folder))
    # Rewrite the file as the live path saved it before batch labelling
    # existed: without the `mode` column, and under the old kind of name.
    (new_file,) = (tmp_path / "derived" / "labels" / "sec").iterdir()
    old_file = new_file.with_name("part-00000.parquet")
    pd.read_parquet(new_file).drop(columns="mode").to_parquet(old_file, index=False)
    new_file.unlink()

    run_submit(client, cfg, units("u1", "u2", "u3"))
    client.finish("batch-1", output=[output_line("u3")])
    labels = run_collect(client, cfg, units("u1", "u2", "u3"))

    assert labels["mode"].to_dict() == {"u1": MODE_LIVE, "u2": MODE_LIVE, "u3": MODE_BATCH}


# ------------------------------------------- a live run while a batch is running


def test_live_run_leaves_out_units_in_a_batch_not_yet_collected(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    client, cfg, server = FakeOpenAI(), config(tmp_path), FakeLive()
    table = units("u1", "u2", "u3")
    run_submit(client, cfg, units("u1", "u2"))  # the batch is now running at OpenAI

    # What `label_units --source sec` does: drop the units in the batch, then label the rest live.
    to_label = units_not_in_a_running_batch(table, cfg, "sec")
    asyncio.run(live.label_units(server.ask, to_label, PROMPT, LLM, HOSTED, labels_folder(cfg, "sec")))

    assert list(to_label["unit_id"]) == ["u3"]
    assert "in a batch not yet collected: 2" in capsys.readouterr().out
    assert len(server.requests) == 1  # u1 and u2 were not asked for, so not paid for, a second time
    assert list(read_labels(labels_folder(cfg, "sec"))["unit_id"]) == ["u3"]

    # The batch's own collect still saves its two units, beside the live file.
    client.finish("batch-1", output=[output_line("u1"), output_line("u2")])
    labels = run_collect(client, cfg, table)
    assert labels["mode"].to_dict() == {"u1": MODE_BATCH, "u2": MODE_BATCH, "u3": MODE_LIVE}


def test_live_run_takes_a_unit_again_once_its_batch_is_collected(tmp_path: Path) -> None:
    client, cfg = FakeOpenAI(), config(tmp_path)
    run_submit(client, cfg, units("u1", "u2"))
    client.finish("batch-1", status="expired", output=[output_line("u1")], errors=[error_line("u2")])
    run_collect(client, cfg, units("u1", "u2"))

    # u2 got no reply and its batch is finished with, so a live run may label it.
    # (u1 comes back too; label_units is what skips a unit that is already saved.)
    assert list(units_not_in_a_running_batch(units("u1", "u2"), cfg, "sec")["unit_id"]) == ["u1", "u2"]


def test_live_run_keeps_every_unit_when_no_batch_was_ever_submitted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    kept = units_not_in_a_running_batch(units("u1", "u2"), config(tmp_path), "sec")
    assert list(kept["unit_id"]) == ["u1", "u2"]
    assert capsys.readouterr().out == ""  # no state file: nothing to report


def test_live_call_run_never_looks_for_a_state_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cfg = config(tmp_path)
    # A state file that should not exist: call units may never use the Batch
    # API. Even so, it must not change which call units are labelled.
    run_submit(FakeOpenAI(), cfg, units("u1"))
    Path(state_path(cfg, "sec")).rename(state_path(cfg, "call"))
    capsys.readouterr()  # forget what submit printed

    call_units = units("u1", "u2", source="call")
    assert units_not_in_a_running_batch(call_units, cfg, "call") is call_units
    assert capsys.readouterr().out == ""
