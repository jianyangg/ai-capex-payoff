"""Label the SEC units through OpenAI's Batch API, at half the live price (Step 16).

Run with:  python -m src.llm.label_units_batch run --source sec                (do everything, batch after batch)
           python -m src.llm.label_units_batch run --source sec --wait-minutes 5
           python -m src.llm.label_units_batch submit --source sec             (start the batches there is room for)
           python -m src.llm.label_units_batch submit --source sec --limit 100 (send at most 100 units)
           python -m src.llm.label_units_batch collect --source sec            (later: fetch and save the labels)
(after `python -m src.llm.build_units`)

Why a second way to label: label_units.py labels "live". It waits for each
reply, so the 57,000 SEC units need the laptop awake for about four hours.
The Batch API takes all the requests as one uploaded file, answers them on
OpenAI's side within 24 hours, and charges half the live price.

The three commands:

- `submit` writes one request per unit that has no saved label yet, uploads
  them and starts as many batches as OpenAI has room for (see "The token
  limit" below; in the full run that is one batch at a time). It records the
  batch ids in a small state file, <data_root>/derived/labels/sec_batches.json.
  Then it ends; nothing has to keep running while OpenAI works.
- `collect` asks OpenAI how each batch is doing. For every batch that has
  ended it downloads the replies and saves the labels in the same folder and
  the same Parquet format as label_units.py. Run it as often as you like: a
  batch still running is left alone, and one already collected is skipped.
- `run` repeats the two: collect, submit if there is room, wait, and so on
  until every unit has a saved row and no batch is running. It can be stopped
  (Ctrl-C) and started again at any point.

The token limit: OpenAI caps how many tokens an organisation may have
waiting in batches of one model at the same time. For gpt-6-luna on this
account that is 20,000,000. The first full submit (24 Nov 2026) cut the
56,307 units into 8 batches by file size alone, about 40 million tokens
each, and OpenAI refused 7 of them at once with `token_limit_exceeded`. So
every batch is now also cut to an estimated token count
(estimated_request_tokens), and `submit` starts a batch only if it fits
beside the batches still running (tokens_enqueued).

What is shared with label_units.py, so that a label is the same whichever
way it was made: the request body (request_body), the reading and checking
of a reply (parse_label), the one-retry rule (label_unit) and the saving
(label_units). Only the column `mode` tells the rows apart: "batch" or "live".

The one-retry rule here: a batch reply that is not a valid label is asked
for once more, live, during `collect`. Few replies fail, and a live retry
finishes within the same `collect` run. A second batch would mean another
wait of up to a day and a record of how often each unit was already asked.

A request with no reply at all (the batch ran out of time, or OpenAI
answered with an error) is different: there is nothing to check, so no row
is saved for it, and the next `submit` sends it again.

Licence rule: only SEC units, which are public text, may be sent. Earnings-
call text is licensed from WRDS and must never reach a hosted model, so both
commands refuse any other source before anything is built or sent
(check_source_may_use_batch, check_units_may_use_batch). This script prints
counts only.
"""

import argparse
import asyncio
import contextlib
import io
import json
import math
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

import pandas as pd
from openai import OpenAI
from openai.types import Batch
from openai.types.chat import ChatCompletion

from src.common.config import Config, LabellerConfig, LlmConfig, load_config
from src.common.paths import data_path, list_files, open_file, read_parquet, write_text
from src.llm.build_units import SOURCE_SEC
from src.llm.label_units import (
    API_MAX_RETRIES,
    SOURCES,
    Ask,
    Reply,
    WrdsLicenceError,
    api_key,
    check_wrds_licence,
    label_units,
    labels_folder,
    openai_ask,
    read_labels,
    reply_from,
    request_body,
    run_summary,
    units_still_to_label,
)
from src.llm.prompt import Prompt, build_prompt

# The only sources whose units may go through the Batch API: public text.
# The Batch API is a hosted service, so WRDS text (source `call`) can never
# be added here.
BATCH_SOURCES = {SOURCE_SEC}

# The live path calls client.chat.completions.create, which sends an HTTP
# POST to this address. A batch must name the same address to run the same
# request. OpenAI's Batch guide lists it among the supported endpoints.
BATCH_ENDPOINT = "/v1/chat/completions"
BATCH_METHOD = "POST"
# How long OpenAI may take to answer a batch. "24h" is the only value the
# API accepts (openai library, Batches.create).
COMPLETION_WINDOW = "24h"
# The purpose an uploaded file must carry to be usable as a batch's requests.
BATCH_FILE_PURPOSE = "batch"

# The two limits on one batch's request file, from OpenAI's Batch guide
# (developers.openai.com/api/docs/guides/batch) and the docstring of
# Batches.create in the installed openai library: "The file can contain up
# to 50,000 requests, and can be up to 200 MB in size."
MAX_REQUESTS_PER_BATCH = 50_000
# "200 MB" could mean 200 x 1,000 x 1,000 bytes or 200 x 1,024 x 1,024. The
# smaller reading is used: a file within it is within the other one too.
# One request is at most 28,190 bytes (measured with prompt version e994d6bc
# and a unit of the full 4,000 characters; the whole prompt is repeated in
# every request). So at least 7,094 requests fit in a file, far fewer than
# the 50,000. Neither limit is reached in practice: the limit on enqueued
# tokens, below, closes a batch at about 2,900 requests (about 75 MB).
MAX_BYTES_PER_BATCH_FILE = 200 * 1000 * 1000

# ---- The limit on tokens waiting in batches ("enqueued tokens").
#
# The limit itself is a setting, labeller.batch_max_enqueued_tokens, because
# it belongs to the account and the model. The two numbers below turn it
# into a batch size.
#
# The share of the limit this script lets itself fill. The other 10% is
# spare room for two things we cannot see: how exactly OpenAI counts a
# request's tokens (our count is an estimate, see estimated_request_tokens),
# and anything else of the same organisation that is waiting in a batch of
# the same model. A batch that goes over is refused whole, so a slightly
# smaller batch costs far less than a refused one.
ENQUEUED_TOKENS_SHARE_TO_USE = 0.9
# How many bytes of a request line make one prompt token, for estimating a
# request's tokens without a tokenizer (the tokenizer library, tiktoken, is
# not among this project's dependencies, and it is not certain it has this
# model's vocabulary).
#
# Measured on the 4,877 trial SEC units labelled live by gpt-6-luna with
# prompt version e994d6bc: request line bytes divided by the prompt tokens
# OpenAI reported was 4.94 on average and never below 4.59. The number here
# is below the lowest measured one on purpose. Fewer bytes per token means
# more tokens per request, so the estimate errs on the high side: about 10%
# too high for a typical request (4.94 / 4.5), and still 2% too high for
# the most token-dense request measured.
#
# Most of a request (24,187 of at most 28,214 bytes) is the instructions,
# which are the same every time, so the ratio hardly moves from unit to
# unit. Measure it again if the prompt gets much shorter or the model changes.
BYTES_PER_TOKEN_LOW_ESTIMATE = 4.5

# What OpenAI reports as a batch's status (openai library, Batch.status).
# These four mean it is still being worked on.
STATUSES_STILL_RUNNING = {"validating", "in_progress", "finalizing", "cancelling"}
# These mean it has ended and may have replies to download. An expired batch
# (not finished within the 24 hours) and a cancelled one keep the replies
# that were finished in time.
STATUSES_WITH_REPLIES = {"completed", "expired", "cancelled"}
# OpenAI refused the whole request file when it checked it (for example the
# account's limit on tokens waiting in batches was exceeded). No request ran.
STATUS_FAILED = "failed"

# The HTTP status code of a request that was answered normally.
HTTP_OK = 200

# `run` stops when this many batches in a row are refused whole. One refusal
# can be bad luck (something else of the organisation filled the queue for
# a moment), and the next round simply sends the units again. Three in a
# row mean the limit or the token estimate is wrong, and trying again every
# few minutes would only upload the same file over and over.
MAX_REFUSED_BATCHES_IN_A_ROW = 3
# How long `run` waits between two rounds unless --wait-minutes says
# otherwise. A batch of about 2,900 requests takes from minutes to hours,
# and asking OpenAI how it is doing costs nothing, so a short wait only
# means the next batch starts sooner after the last one ends.
DEFAULT_WAIT_MINUTES = 10
# The exit code a program conventionally ends with after Ctrl-C (128 + 2).
EXIT_CODE_INTERRUPTED = 130

# The times OpenAI records for a batch, as seconds since 1 January 1970.
# collect copies the ones that are set into the state file, for the speed
# section of the report: in_progress_at to completed_at is the time the
# batch took to run.
BATCH_TIME_FIELDS = [
    "created_at", "in_progress_at", "finalizing_at", "completed_at",
    "expired_at", "cancelled_at", "failed_at",
]


@dataclass
class BatchRecord:
    """What the state file keeps about one batch."""

    batch_id: str
    input_file_id: str
    # The units whose requests are in this batch. While the batch is still
    # running, `submit` leaves these out, so no unit is sent (and paid for) twice.
    unit_ids: list[str]
    submitted_at: str
    # Our estimate of the tokens this batch holds in OpenAI's queue while it
    # runs (the sum of estimated_request_tokens over its requests). None for
    # a batch started before 24 Nov 2026, when this was not yet recorded;
    # tokens_enqueued says how such a batch is counted.
    estimated_tokens: int | None
    # None until `collect` has finished with this batch, then what became of
    # it: its final status, its times and how many replies it gave.
    outcome: dict | None


@dataclass
class BatchState:
    """The whole state file: every batch ever submitted for one source.

    All batches of one file use one prompt version and one model, the same
    rule as for the labels folder (label_units.units_still_to_label).
    """

    prompt_version: str
    model: str
    batches: list[BatchRecord]


# ------------------------------------------------------------ the licence rule


def check_source_may_use_batch(source: str) -> None:
    """Refuse any source but the public ones before anything else happens.

    An `if` and `raise`, not `assert`, because Python drops asserts when run
    with -O (the same choice as label_units.check_wrds_licence).
    """
    if source not in BATCH_SOURCES:
        raise WrdsLicenceError(
            f"The Batch API is a hosted service, so it may only label {sorted(BATCH_SOURCES)} "
            f"units, not {source!r} units. Nothing was sent."
        )


def check_units_may_use_batch(units: pd.DataFrame, labeller: LabellerConfig) -> None:
    """Refuse a units table that holds anything but public units.

    The second lock on the same door: check_source_may_use_batch looks at
    the --source asked for, this looks at the `source` column of the rows
    themselves, so a table that mixes sources stops here too. It runs before
    a single request line is built. A table without the column cannot be
    sent at all (KeyError).
    """
    for source in units["source"].unique():
        check_source_may_use_batch(source)
    check_wrds_licence(units, labeller)


# -------------------------------------------------------------- the state file


def state_path(cfg: Config, source: str) -> str:
    """The state file sits beside the source's labels folder, under data_root, not in the repo."""
    return data_path(cfg, "derived", "labels", f"{source}_batches.json")


def read_state(path: str) -> BatchState | None:
    """Read the state file; None if no batch was ever submitted."""
    if not list_files(path):
        return None
    with open_file(path, "r") as f:
        raw = json.load(f)
    # A record written before estimated_tokens existed has no such key. It
    # is read as None ("not recorded"), never as a made-up number; a record
    # that has the key keeps its own value (the later entry of a dict wins).
    records = [BatchRecord(**{"estimated_tokens": None, **record}) for record in raw["batches"]]
    return BatchState(**{**raw, "batches": records})


def write_state(state: BatchState, path: str) -> None:
    write_text(json.dumps(asdict(state), indent=1), path)


def check_same_prompt_and_model(state: BatchState, prompt: Prompt, labeller: LabellerConfig) -> None:
    """Stop if the batches on file were made with another prompt or model than today's.

    Their replies would be saved as labels of today's prompt version, which
    they are not.
    """
    assert state.prompt_version == prompt.version, (
        f"the batches on file used prompt {state.prompt_version}, not {prompt.version}"
    )
    assert state.model == labeller.model, f"the batches on file used model {state.model}"


def unit_ids_still_in_a_batch(state: BatchState) -> set[str]:
    """Return the units whose batch `collect` has not finished with yet."""
    return {unit_id for record in state.batches if record.outcome is None for unit_id in record.unit_ids}


# ------------------------------------------------------------- the token limit


def estimated_request_tokens(line: bytes, max_completion_tokens: int) -> int:
    """Estimate, on the high side, the tokens one request holds in OpenAI's batch queue.

    Two parts are added up:

    - The prompt: the line's bytes divided by BYTES_PER_TOKEN_LOW_ESTIMATE,
      rounded up. The line also holds a little that is not prompt (the
      custom_id, the field names), which pushes the estimate up further.
    - The reply: the most it can be, max_completion_tokens (400), although
      a real label is about 55 tokens. OpenAI does not say whether the
      queue counts the reply at all, so the larger reading is used.

    Together that is about 6,200 for a typical SEC request against about
    5,370 real tokens (5,315 prompt + 54 reply, measured), so roughly 15%
    too high. The error is meant to go one way only: a batch built to this
    count holds fewer real tokens than the count says.

    One request can still be underestimated: a unit that is almost all
    digits or symbols has more tokens per byte than any unit measured. The
    fixed instructions are six sevenths of every request, so such a unit
    moves its own request by a few percent, and a batch of thousands by far
    less than the 10% left spare (ENQUEUED_TOKENS_SHARE_TO_USE).
    """
    return math.ceil(len(line) / BYTES_PER_TOKEN_LOW_ESTIMATE) + max_completion_tokens


def enqueued_token_budget(labeller: LabellerConfig) -> int:
    """Return how many estimated tokens this script may have waiting in batches at once."""
    if labeller.batch_max_enqueued_tokens is None:
        raise ValueError(
            f"The labeller for model {labeller.model} has no batch_max_enqueued_tokens in the config file, "
            "so there is no telling how large a batch OpenAI accepts. Nothing was sent."
        )
    return int(labeller.batch_max_enqueued_tokens * ENQUEUED_TOKENS_SHARE_TO_USE)


def tokens_enqueued(state: BatchState, labeller: LabellerConfig) -> int:
    """Return the estimated tokens of the batches `collect` has not finished with yet.

    That is every batch still running, and also every batch that has ended
    at OpenAI but was not collected yet: the state file cannot tell the two
    apart. Counting the second kind is on the safe side, and running
    `collect` first takes them out.

    A batch started before estimated_tokens was recorded (None) is counted
    as the whole limit. We do not know its size, and the old code built
    batches of up to 40 million tokens, so "full" is the only safe reading.
    The effect: no new batch is started until `collect` has finished with it.
    """
    enqueued_token_budget(labeller)  # stops here if the config names no limit
    in_progress = [record for record in state.batches if record.outcome is None]
    if any(record.estimated_tokens is None for record in in_progress):
        return labeller.batch_max_enqueued_tokens
    return sum(record.estimated_tokens for record in in_progress)


# ---------------------------------------------------------------------- submit


def request_line(unit_id: str, text: str, prompt: Prompt, llm: LlmConfig, labeller: LabellerConfig) -> bytes:
    """Return one line of a batch request file: one unit's request, as JSON.

    `custom_id` is ours to choose; OpenAI copies it onto the reply, which is
    how `collect` knows which unit a reply belongs to (replies come back in
    any order). `body` is exactly what the live path sends for this unit.

    ensure_ascii=False writes a character such as "é" as itself rather than
    as the six characters "\\u00e9", which keeps the file smaller.
    """
    request = {
        "custom_id": unit_id,
        "method": BATCH_METHOD,
        "url": BATCH_ENDPOINT,
        "body": request_body(labeller, prompt.schema, prompt.messages(text), llm.max_completion_tokens),
    }
    return (json.dumps(request, ensure_ascii=False) + "\n").encode()


def file_tokens(lines: list[tuple[str, bytes]], max_completion_tokens: int) -> int:
    """Return the estimated tokens of one request file: the sum over its requests."""
    return sum(estimated_request_tokens(line, max_completion_tokens) for _, line in lines)


def split_into_files(
    lines: Iterable[tuple[str, bytes]],
    max_tokens: int,
    max_completion_tokens: int,
    max_requests: int = MAX_REQUESTS_PER_BATCH,
    max_bytes: int = MAX_BYTES_PER_BATCH_FILE,
) -> Iterator[list[tuple[str, bytes]]]:
    """Group (unit id, request line) pairs into files that respect all three batch limits.

    The limits: requests per file, bytes per file, and estimated tokens per
    batch (`max_tokens`, see estimated_request_tokens). For the SEC units
    the token limit is the one that decides: about 2,900 requests reach 18
    million estimated tokens, long before 200 MB or 50,000 requests.

    Lines are added to the current file until the next one would break a
    limit; that line then starts a new file. Files are handed out one at a
    time (`yield`), so only one file's lines are in memory at once, and a
    caller that stops after the first file never builds the others.
    """
    current: list[tuple[str, bytes]] = []
    current_bytes = current_tokens = 0
    for unit_id, line in lines:
        tokens = estimated_request_tokens(line, max_completion_tokens)
        assert len(line) <= max_bytes, f"the request of unit {unit_id} alone is over the file size limit"
        # A real possibility, not a programming mistake (a small limit in
        # the config file), so it is an `if` and `raise`.
        if tokens > max_tokens:
            raise ValueError(
                f"The request of unit {unit_id} alone is an estimated {tokens:,} tokens, over the "
                f"{max_tokens:,} one batch may hold. Check batch_max_enqueued_tokens in the config file."
            )
        full = (
            len(current) == max_requests
            or current_bytes + len(line) > max_bytes
            or current_tokens + tokens > max_tokens
        )
        if full:
            yield current
            current, current_bytes, current_tokens = [], 0, 0
        current.append((unit_id, line))
        current_bytes += len(line)
        current_tokens += tokens
    if current:
        yield current


def start_batch(
    client: OpenAI, lines: list[tuple[str, bytes]], estimated_tokens: int, prompt: Prompt, source: str
) -> BatchRecord:
    """Upload one request file, start its batch and return the record for the state file.

    The metadata is a label OpenAI stores with the batch. It lets a batch be
    recognised on OpenAI's dashboard even if this program died before it
    could write the state file.
    """
    file_name = f"label_units_{source}_{prompt.version}.jsonl"
    file_bytes = b"".join(line for _, line in lines)
    uploaded = client.files.create(file=(file_name, file_bytes), purpose=BATCH_FILE_PURPOSE)
    batch = client.batches.create(
        input_file_id=uploaded.id,
        endpoint=BATCH_ENDPOINT,
        completion_window=COMPLETION_WINDOW,
        metadata={"source": source, "prompt_version": prompt.version},
    )
    return BatchRecord(
        batch_id=batch.id,
        input_file_id=uploaded.id,
        unit_ids=[unit_id for unit_id, _ in lines],
        submitted_at=datetime.now(UTC).isoformat(timespec="seconds"),
        estimated_tokens=estimated_tokens,
        outcome=None,
    )


def submit(
    client: OpenAI,
    cfg: Config,
    source: str,
    units: pd.DataFrame,
    prompt: Prompt,
    labeller: LabellerConfig,
    limit: int | None = None,
) -> int:
    """Start batches for units that have no saved label and are in no running batch; return how many were started.

    At most `limit` units are sent, and only as many batches as fit under
    the limit on enqueued tokens. Each batch is cut to the whole budget
    (enqueued_token_budget) and started only if its estimated tokens fit
    into the room the batches still running leave. For the SEC units one
    batch fills the budget, so one `submit` starts one batch, or none while
    one is running. The units that did not go are sent by a later `submit`.

    `units` needs the columns unit_id, text and source. The state file is
    written after each batch is started, not once at the end, so a crash or
    Ctrl-C half-way loses track of no batch that was already started.
    """
    check_source_may_use_batch(source)
    check_units_may_use_batch(units, labeller)
    assert units["unit_id"].is_unique, "two units share an id, so a reply could not be matched to its unit"

    path = state_path(cfg, source)
    state = read_state(path) or BatchState(prompt_version=prompt.version, model=labeller.model, batches=[])
    check_same_prompt_and_model(state, prompt, labeller)

    saved = read_labels(labels_folder(cfg, source))
    not_saved = units_still_to_label(units, saved, prompt, labeller.model)
    in_a_batch = not_saved["unit_id"].isin(unit_ids_still_in_a_batch(state))
    # iloc[:None] keeps every row, so no --limit means all of them.
    todo = not_saved[~in_a_batch].iloc[:limit]
    budget = enqueued_token_budget(labeller)
    room = budget - tokens_enqueued(state, labeller)
    print(
        f"Units: {len(units):,} asked for, {len(units) - len(not_saved):,} already saved, "
        f"{in_a_batch.sum():,} in a batch not yet collected, {len(todo):,} waiting to be sent."
    )
    print(f"Room for new batches: {max(room, 0):,} of {budget:,} estimated tokens.")
    if room <= 0:
        print("Batches started: 0. No room: run `collect` once a running batch has ended, then `submit` again.")
        return 0

    # A generator: each line is built only when split_into_files asks for it.
    lines = (
        (unit_id, request_line(unit_id, text, prompt, cfg.llm, labeller))
        for unit_id, text in zip(todo["unit_id"], todo["text"])
    )
    n_batches = n_sent = 0
    for file_lines in split_into_files(lines, budget, cfg.llm.max_completion_tokens):
        tokens = file_tokens(file_lines, cfg.llm.max_completion_tokens)
        if tokens > room:
            # Stop at the first batch that does not fit. Trying the smaller
            # ones behind it would send the units out of order for no gain:
            # only the last file of all can be smaller.
            break
        state.batches.append(start_batch(client, file_lines, tokens, prompt, source))
        write_state(state, path)
        room -= tokens
        n_batches += 1
        n_sent += len(file_lines)
        print(f"Batch {n_batches} started with {len(file_lines):,} requests, an estimated {tokens:,} tokens.")
    print(
        f"Batches started: {n_batches}. Units left for a later `submit`: {len(todo) - n_sent:,}. "
        f"State file: {path}"
    )
    return n_batches


# --------------------------------------------------------------------- collect


def reply_or_problem(result: dict) -> Reply | str:
    """Turn one line of a batch's output or error file into a Reply, or into a short reason why there is none.

    A result line has `custom_id`, `response` (with `status_code` and
    `body`) and `error`. A request the batch never ran (e.g. the 24 hours
    ran out) has an `error` with a `code` and no response. A request OpenAI
    answered with an HTTP error has a response whose status is not 200. Only
    a 200 response holds a chat completion, the same object the live path
    gets, so the same function (reply_from) reads it.
    """
    if result["error"] is not None:
        return result["error"]["code"]
    response = result["response"]
    if response["status_code"] != HTTP_OK:
        return f"http_{response['status_code']}"
    return reply_from(ChatCompletion.model_validate(response["body"]))


def read_results(client: OpenAI, batch: Batch) -> tuple[dict[str, Reply], Counter]:
    """Download what a batch that has ended produced: replies by unit id, and a count of each problem.

    A batch writes two files: the output file (requests that were answered)
    and the error file (requests that were not). Either is missing (None)
    when it would be empty.
    """
    replies: dict[str, Reply] = {}
    problems: Counter = Counter()
    for file_id in (batch.output_file_id, batch.error_file_id):
        if file_id is None:
            continue
        for line in client.files.content(file_id).text.splitlines():
            result = json.loads(line)
            outcome = reply_or_problem(result)
            if isinstance(outcome, Reply):
                replies[result["custom_id"]] = outcome
            else:
                problems[outcome] += 1
    return replies, problems


def batch_outcome(batch: Batch, n_requests: int, n_replies: int, problems: Counter) -> dict:
    """Return what the state file records about a batch that has ended."""
    return {
        "status": batch.status,
        "n_requests": n_requests,
        "n_replies": n_replies,
        # Requests with no reply. No row is saved for them, so the next
        # `submit` sends them again.
        "n_without_reply": n_requests - n_replies,
        "problems": dict(problems),
        "times": {name: getattr(batch, name) for name in BATCH_TIME_FIELDS if getattr(batch, name) is not None},
    }


def failed_batch_reasons(batch: Batch) -> Counter:
    """Count the reasons OpenAI gave for refusing a whole request file, by error code."""
    return Counter(error.code for error in batch.errors.data)


def collect(
    client: OpenAI,
    ask: Ask,
    cfg: Config,
    source: str,
    units: pd.DataFrame,
    prompt: Prompt,
    labeller: LabellerConfig,
) -> dict[str, str]:
    """Save the labels of every batch that has ended and was not collected before; return their statuses by batch id.

    Safe to run again at any point. The order of the steps is what makes it so:

    1. Download the replies of the ended batches.
    2. Save their labels with label_units, which skips every unit that
       already has a saved row.
    3. Only then mark those batches as collected in the state file.

    If the program dies during step 2 or before step 3, the next run
    downloads the same replies again, finds some or all of their units
    already saved, saves the rest and marks the batches. No label is saved
    twice and none is lost.

    `ask` is only used for the live retry of a reply that is not a valid label.
    """
    check_source_may_use_batch(source)
    check_units_may_use_batch(units, labeller)

    path = state_path(cfg, source)
    state = read_state(path)
    assert state is not None, f"no batch was submitted yet: {path} does not exist"
    check_same_prompt_and_model(state, prompt, labeller)

    replies: dict[str, Reply] = {}
    outcomes: dict[str, dict] = {}  # by batch id, for the batches that ended
    for record in state.batches:
        if record.outcome is not None:
            continue  # collected by an earlier run
        batch = client.batches.retrieve(record.batch_id)
        counts = batch.request_counts
        print(f"Batch {record.batch_id}: {batch.status}, {counts.completed:,} of {counts.total:,} requests answered.")
        if batch.status in STATUSES_STILL_RUNNING:
            continue
        if batch.status == STATUS_FAILED:
            batch_replies, problems = {}, failed_batch_reasons(batch)
        else:
            assert batch.status in STATUSES_WITH_REPLIES, f"unknown batch status {batch.status!r}"
            batch_replies, problems = read_results(client, batch)
        not_ours = set(batch_replies) - set(record.unit_ids)
        assert not not_ours, f"batch {record.batch_id} answered {len(not_ours):,} requests that were never sent"
        if problems:
            print(f"  Requests without a reply, by reason: {dict(problems)}")
        replies.update(batch_replies)
        outcomes[record.batch_id] = batch_outcome(batch, len(record.unit_ids), len(batch_replies), problems)

    answered = units[units["unit_id"].isin(set(replies))]
    assert len(answered) == len(replies), "a reply belongs to a unit that is not in the units table"
    # Skipped when no batch gave a reply (all still running, or refused):
    # there is nothing to save, and `run` gets here every few minutes.
    if replies:
        asyncio.run(label_units(ask, answered, prompt, cfg.llm, labeller, labels_folder(cfg, source), replies))

    for record in state.batches:
        if record.batch_id in outcomes:
            record.outcome = outcomes[record.batch_id]
    write_state(state, path)
    n_running = sum(record.outcome is None for record in state.batches)
    n_without_reply = sum(outcome["n_without_reply"] for outcome in outcomes.values())
    print(
        f"Batches collected now: {len(outcomes)}, still running: {n_running}. "
        f"Requests without a reply (run `submit` again to resend them): {n_without_reply:,}."
    )
    return {batch_id: outcome["status"] for batch_id, outcome in outcomes.items()}


# ------------------------------------------------------------------------- run


@dataclass
class Progress:
    """The counts `run` prints after each round."""

    n_saved: int  # units with a saved row: a label or a logged error
    n_left: int  # units with no saved row yet, in a batch or not
    n_batches_running: int  # batches `collect` has not finished with
    tokens_enqueued: int  # the estimated tokens of those batches

    @property
    def done(self) -> bool:
        return self.n_left == 0 and self.n_batches_running == 0


def progress(cfg: Config, source: str, units: pd.DataFrame, prompt: Prompt, labeller: LabellerConfig) -> Progress:
    """Count where the labelling stands, from the labels folder and the state file."""
    saved = read_labels(labels_folder(cfg, source))
    n_left = len(units_still_to_label(units, saved, prompt, labeller.model))
    state = read_state(state_path(cfg, source))
    in_progress = [] if state is None else [record for record in state.batches if record.outcome is None]
    return Progress(
        n_saved=len(units) - n_left,
        n_left=n_left,
        n_batches_running=len(in_progress),
        tokens_enqueued=0 if state is None else tokens_enqueued(state, labeller),
    )


def batch_ids_on_file(cfg: Config, source: str) -> set[str]:
    """Return the ids of every batch in the state file, collected or not."""
    state = read_state(state_path(cfg, source))
    return set() if state is None else {record.batch_id for record in state.batches}


def refused_in_a_row(so_far: int, statuses: Iterable[str]) -> int:
    """Return how many batches in a row OpenAI has now refused whole, given the batches just collected."""
    for status in statuses:
        so_far = so_far + 1 if status == STATUS_FAILED else 0
    return so_far


def run(
    client: OpenAI,
    ask: Ask,
    cfg: Config,
    source: str,
    units: pd.DataFrame,
    prompt: Prompt,
    labeller: LabellerConfig,
    wait_seconds: float,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Repeat collect, submit and wait until every unit has a saved row and no batch is running.

    One round: `collect` saves the labels of the batches that have ended,
    which frees their tokens; `submit` then starts the next batch if there
    is room; one line of counts is printed; the program sleeps. A unit whose
    request got no reply has no saved row, so a later round sends it again.

    Stopping it (Ctrl-C, a closed laptop, a crash) loses nothing: `collect`
    and `submit` each leave the state file correct at every step, the
    batches keep running at OpenAI, and the next `run` picks up from the
    state file.

    What `collect` and `submit` print themselves is not shown, to keep this
    to one line per round. Run either of them by hand to see each batch's
    state; the reasons for requests without a reply are in the state file.

    `sleep` is a parameter only so that the tests can run without waiting.
    """
    check_source_may_use_batch(source)
    check_units_may_use_batch(units, labeller)

    # Batches from before this run are left out of the count of refusals:
    # the 7 oversized ones of 24 Nov say nothing about the batches built now.
    older_batches = batch_ids_on_file(cfg, source)
    n_refused = 0
    round_number = 0
    while True:
        round_number += 1
        # Nothing to collect before the first submit ever: there is no state file yet.
        collecting = read_state(state_path(cfg, source)) is not None
        with contextlib.redirect_stdout(io.StringIO()):
            statuses = collect(client, ask, cfg, source, units, prompt, labeller) if collecting else {}

        # Checked before the next submit, so that no further batch is sent after the last refusal.
        ours = [status for batch_id, status in statuses.items() if batch_id not in older_batches]
        n_refused = refused_in_a_row(n_refused, ours)
        if n_refused >= MAX_REFUSED_BATCHES_IN_A_ROW:
            raise RuntimeError(
                f"OpenAI refused {n_refused} batches in a row. The reasons are in the state file "
                f"({state_path(cfg, source)}). If they say token_limit_exceeded, something else is using the "
                "organisation's batch queue or batch_max_enqueued_tokens in the config file is too high."
            )

        with contextlib.redirect_stdout(io.StringIO()):
            n_started = submit(client, cfg, source, units, prompt, labeller)

        now = progress(cfg, source, units, prompt, labeller)
        print(
            f"Round {round_number} at {datetime.now().strftime('%H:%M')}: {now.n_saved:,} labels saved, "
            f"{now.n_left:,} units left, {len(statuses)} batches collected, {n_started} started, "
            f"{now.n_batches_running} running, {now.tokens_enqueued:,} estimated tokens enqueued."
        )
        if now.done:
            print("Done: every unit has a saved label or a logged error, and no batch is running.")
            return
        sleep(wait_seconds)


# ------------------------------------------------------------------------ main


def batch_client(labeller: LabellerConfig) -> OpenAI:
    """Return the client for uploading files and starting and reading batches.

    Not the async client of the live path: these are a handful of calls made
    one after the other, so there is nothing to run side by side.
    """
    return OpenAI(base_url=labeller.base_url, api_key=api_key(labeller), max_retries=API_MAX_RETRIES)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=["submit", "collect", "run"])
    # Every source can be named, so that asking for `call` gets the licence
    # error with its reason rather than a bare "invalid choice".
    parser.add_argument("--source", choices=SOURCES, required=True, help="only sec may use the Batch API")
    parser.add_argument("--limit", type=int, help="with submit: send at most N of the units still to label")
    parser.add_argument(
        "--wait-minutes", type=float, help=f"with run: minutes between two rounds (default {DEFAULT_WAIT_MINUTES})"
    )
    args = parser.parse_args()
    if args.limit is not None and args.action != "submit":
        parser.error("--limit works with submit only")
    if args.wait_minutes is not None and args.action != "run":
        parser.error("--wait-minutes works with run only")
    if args.wait_minutes is not None and args.wait_minutes <= 0:
        parser.error("--wait-minutes must be more than 0")
    return args


def main() -> None:
    args = parse_args()
    check_source_may_use_batch(args.source)

    cfg = load_config()
    labeller = cfg.llm.labeller(args.source)
    prompt = build_prompt()
    print(f"Prompt version {prompt.version}, labeller {args.source}: model {labeller.model}")

    units = read_parquet(data_path(cfg, "derived", "units.parquet"), columns=["unit_id", "text", "source"])
    units = units[units["source"] == args.source]
    client = batch_client(labeller)

    if args.action == "submit":
        submit(client, cfg, args.source, units, prompt, labeller, args.limit)
        return
    ask = openai_ask(labeller, prompt.schema)
    if args.action == "collect":
        collect(client, ask, cfg, args.source, units, prompt, labeller)
    else:
        wait_minutes = DEFAULT_WAIT_MINUTES if args.wait_minutes is None else args.wait_minutes
        try:
            run(client, ask, cfg, args.source, units, prompt, labeller, wait_seconds=wait_minutes * 60)
        except KeyboardInterrupt:
            # Nothing to clean up: the state file is written after every
            # batch start and every collect, so it is already correct.
            print("\nStopped. Batches already started keep running at OpenAI; `run` again picks up from here.")
            raise SystemExit(EXIT_CODE_INTERRUPTED) from None
    print(run_summary(read_labels(labels_folder(cfg, args.source))))


if __name__ == "__main__":
    main()
