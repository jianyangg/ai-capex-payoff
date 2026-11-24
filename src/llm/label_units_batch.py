"""Label the SEC units through OpenAI's Batch API, with no computer left running (Step 16).

Run with:  python -m src.llm.label_units_batch submit --source sec             (send every unit not yet labelled)
           python -m src.llm.label_units_batch submit --source sec --limit 100 (send at most 100 of them)
           python -m src.llm.label_units_batch collect --source sec            (later: fetch and save the labels)
(after `python -m src.llm.build_units`)

Why a second way to label: label_units.py labels "live". It waits for each
reply, so the 57,000 SEC units need the laptop awake for about four hours.
The Batch API takes all the requests as one uploaded file, answers them on
OpenAI's side within 24 hours, and charges half the live price.

The two commands:

- `submit` writes one request per unit that has no saved label yet, uploads
  them and starts the batches. It records the batch ids in a small state
  file, <data_root>/derived/labels/sec_batches.json. Then it ends; nothing
  has to keep running.
- `collect` asks OpenAI how each batch is doing. For every batch that has
  ended it downloads the replies and saves the labels in the same folder and
  the same Parquet format as label_units.py. Run it as often as you like: a
  batch still running is left alone, and one already collected is skipped.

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
import json
from collections import Counter
from collections.abc import Iterable, Iterator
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
# every request). So this limit, not the 50,000, decides: at least 7,094
# requests fit in a file, and the 56,407 SEC units still to label need about
# eight batches.
MAX_BYTES_PER_BATCH_FILE = 200 * 1000 * 1000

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
    return BatchState(**{**raw, "batches": [BatchRecord(**record) for record in raw["batches"]]})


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


def split_into_files(
    lines: Iterable[tuple[str, bytes]],
    max_requests: int = MAX_REQUESTS_PER_BATCH,
    max_bytes: int = MAX_BYTES_PER_BATCH_FILE,
) -> Iterator[list[tuple[str, bytes]]]:
    """Group (unit id, request line) pairs into files that respect both batch limits.

    Lines are added to the current file until the next one would break a
    limit; that line then starts a new file. Files are handed out one at a
    time (`yield`), so only one file's lines are in memory at once.
    """
    current: list[tuple[str, bytes]] = []
    current_bytes = 0
    for unit_id, line in lines:
        assert len(line) <= max_bytes, f"the request of unit {unit_id} alone is over the file size limit"
        if len(current) == max_requests or current_bytes + len(line) > max_bytes:
            yield current
            current, current_bytes = [], 0
        current.append((unit_id, line))
        current_bytes += len(line)
    if current:
        yield current


def start_batch(client: OpenAI, lines: list[tuple[str, bytes]], prompt: Prompt, source: str) -> BatchRecord:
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
) -> None:
    """Send every unit that has no saved label and is in no running batch; at most `limit` of them.

    `units` needs the columns unit_id, text and source. The state file is
    written after each batch is started, not once at the end, so a crash
    half-way loses track of no batch that was already started.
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
    print(
        f"Units: {len(units):,} asked for, {len(units) - len(not_saved):,} already saved, "
        f"{in_a_batch.sum():,} in a batch not yet collected, {len(todo):,} to submit now."
    )

    # A generator: each line is built only when split_into_files asks for it.
    lines = (
        (unit_id, request_line(unit_id, text, prompt, cfg.llm, labeller))
        for unit_id, text in zip(todo["unit_id"], todo["text"])
    )
    n_batches = 0
    for file_lines in split_into_files(lines):
        state.batches.append(start_batch(client, file_lines, prompt, source))
        write_state(state, path)
        n_batches += 1
        print(f"Batch {n_batches} started with {len(file_lines):,} requests.")
    print(f"Batches started: {n_batches}. State file: {path}")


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
) -> None:
    """Save the labels of every batch that has ended and was not collected before.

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


# ------------------------------------------------------------------------ main


def batch_client(labeller: LabellerConfig) -> OpenAI:
    """Return the client for uploading files and starting and reading batches.

    Not the async client of the live path: these are a handful of calls made
    one after the other, so there is nothing to run side by side.
    """
    return OpenAI(base_url=labeller.base_url, api_key=api_key(labeller), max_retries=API_MAX_RETRIES)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=["submit", "collect"])
    # Every source can be named, so that asking for `call` gets the licence
    # error with its reason rather than a bare "invalid choice".
    parser.add_argument("--source", choices=SOURCES, required=True, help="only sec may use the Batch API")
    parser.add_argument("--limit", type=int, help="with submit: send at most N of the units still to label")
    args = parser.parse_args()
    if args.limit is not None and args.action != "submit":
        parser.error("--limit works with submit only")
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
    else:
        collect(client, openai_ask(labeller, prompt.schema), cfg, args.source, units, prompt, labeller)
        print(run_summary(read_labels(labels_folder(cfg, args.source))))


if __name__ == "__main__":
    main()
