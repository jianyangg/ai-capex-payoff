"""Ask an LLM to label every unit with how far the firm has got with AI (Step 16).

Run with:  python -m src.llm.label_units --source sec             (every SEC unit)
           python -m src.llm.label_units --source call --limit 200 (the first 200 call units)
           python -m src.llm.label_units --dev sec                 (the 60 development units
                                                                     with the sec labeller, then scores)
(after `python -m src.llm.build_units`)

This script labels "live": it waits for each reply. The SEC units can also be
labelled through OpenAI's Batch API, which needs no computer left running:
see src/llm/label_units_batch.py, which reuses the request, the checks and
the saving code of this file.

Each source has its own labeller (llm.labellers in the config): SEC units go
to a cheap hosted model, call units to Qwen3-8B on a server we run ourselves.
For each unit the model is sent the prompt of src/llm/prompt.py and must
reply with a stage, a use type and the evidence sentence, as JSON. The
labels are saved under <data_root>/derived/labels/<source>/ with
llm.labels_per_file labels in each file. A file is named after the run that
wrote it, e.g. part-20261125T113000Z-a1b2c3d4-00000.parquet (see
part_file_name), so two runs writing into the same folder at the same time
never replace each other's files.

How it stays fast: one request takes seconds, almost all of it spent
waiting for the server. So requests are sent with `asyncio`: while one
waits for its reply, the program sends the next. A semaphore (a counter of
free places) keeps at most max_concurrent_requests in flight. The same code
serves Ollama, vLLM and the OpenAI API, because all three speak the OpenAI
API; what differs between them is in the labeller's config.

How it survives a crash: labels are saved every llm.labels_per_file units,
and a restart skips every unit that already has a saved row.

How it avoids paying twice: a unit that is inside a batch still running at
OpenAI (label_units_batch.py) is left out of a --source run. That unit is
already paid for, and `label_units_batch collect` saves its label later
(see units_not_in_a_running_batch).

What it never does: invent a label. A reply that is not valid JSON, or that
breaks a rule of the guide, is asked for once more. If the second reply is
bad too, the unit is saved with empty labels and the reason in `error`.

Before any unit is labelled by a labeller that sets check_context_window,
the window is checked: Ollama silently cuts a prompt that is longer than its
window, and the model would then label without having seen the guide.

Licence rule: earnings-call text comes from WRDS. It may only go to a
labeller whose config says may_receive_wrds: true, i.e. a server we run
ourselves, and label_units refuses any other before a request is sent
(check_wrds_licence). This script also prints counts and scores only. The
exception is --dev: the development set holds SEC filings only, which are
public, so its evidence sentences are printed, and either labeller may
label it. `--dev call` is therefore the one way to measure the call
labeller against human labels.
"""

import argparse
import asyncio
import json
import os
import secrets
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from itertools import count

import pandas as pd
from openai import AsyncOpenAI
from openai.types.chat import ChatCompletion
from sklearn.metrics import cohen_kappa_score
from tqdm import tqdm

from src.common.config import Config, LabellerConfig, LlmConfig, load_config
from src.common.paths import data_path, list_files, read_parquet, write_parquet
from src.llm.batch_state import BATCH_SOURCES, read_state, state_path, unit_ids_still_in_a_batch
from src.llm.build_units import SOURCE_CALL, SOURCE_SEC
from src.llm.labels import STAGES, USE_TYPES, use_type_fits_stage
from src.llm.prompt import (
    EVIDENCE_MAX_CHARS,
    LABEL_FIELDS,
    Prompt,
    build_prompt,
    read_dev_set,
    units_shown_in_prompt,
)

# A unit is asked at most this many times: the first try and one retry.
MAX_ATTEMPTS = 2

# How often the OpenAI client re-sends a request the server turned away for
# being busy (HTTP 429 rate limit, 5xx), waiting longer each time and as long
# as the server asks. The default is 2, and a burst over the hosted API's
# tokens-per-minute limit outlasted that and stopped a whole run. This is not
# MAX_ATTEMPTS above, which re-asks after a reply that is not a valid label.
API_MAX_RETRIES = 5

# Ollama and vLLM ask for no key, but the OpenAI client refuses to start without one.
UNUSED_API_KEY = "not-needed"

# The unit sources, which are also the labeller names in the config.
SOURCES = [SOURCE_SEC, SOURCE_CALL]
# The sources whose text is licensed from WRDS and must never reach a hosted model.
WRDS_SOURCES = {SOURCE_CALL}
# A unit id is gvkey_quarter_source_number (build_units.unit_ids), so the
# source is its third part. Only the development set needs this: it has no
# source column of its own.
UNIT_ID_PARTS_SEPARATOR = "_"
UNIT_ID_SOURCE_PART = 2

# The first stage in labels.py, "none": the only one that needs no evidence.
STAGE_NONE = STAGES[0]

# Shown in place of the model's stage when a unit ended as an error. Used
# only in the printed scores, never saved: an error is not a label.
NO_LABEL = "error"

# How the reply saved in a row was obtained. "live": this program sent the
# request and waited for the reply. "batch": the reply came out of OpenAI's
# Batch API (label_units_batch.py), which answers within 24 hours at half the
# price. The speed and cost section of the report needs to tell them apart;
# no later step treats the two differently.
MODE_LIVE = "live"
MODE_BATCH = "batch"

LABEL_COLUMNS = [
    "unit_id",
    *LABEL_FIELDS,
    "evidence_in_text",
    "error",
    "attempts",
    "prompt_version",
    "model",
    "prompt_tokens",
    "completion_tokens",
    "seconds",
    "mode",
]
# The type of every label column. Set by hand because a file in which no
# unit failed has an all-empty `error` column, and pandas cannot guess that
# an all-empty column holds text. "string" and "boolean" are pandas' types
# that allow a missing value (<NA>).
LABEL_COLUMN_TYPES = {
    "unit_id": "string",
    "evidence": "string",
    "stage": "string",
    "use_type": "string",
    "evidence_in_text": "boolean",
    "error": "string",
    "attempts": "int64",
    "prompt_version": "string",
    "model": "string",
    "prompt_tokens": "int64",
    "completion_tokens": "int64",
    "seconds": "float64",
    "mode": "string",
}
NO_LABELS_YET = pd.DataFrame(columns=LABEL_COLUMNS).astype(LABEL_COLUMN_TYPES)

# The two parts of a run id (new_run_id), which goes into the name of every
# file a run saves. The time is written like 20261125T113000Z: year, month,
# day, "T", hour, minute, second, and "Z" for UTC, the one clock that reads
# the same on every computer.
RUN_ID_TIME_FORMAT = "%Y%m%dT%H%M%SZ"
# 4 random bytes, written as 8 characters (hexadecimal: 0-9 and a-f). Two
# runs get the same 8 characters once in about 4 billion (2 to the power 32)
# tries, and they would also have to start within the same second.
RUN_ID_RANDOM_BYTES = 4

# `seconds` of a row whose reply came from a batch: empty (NaN, "not a
# number"). Nobody waited for that one reply, so it has no time of its own.
# How long a whole batch took is in the batch state file instead.
NO_SECONDS = float("nan")

# For the context-window check: the word the test prompts repeat, and how
# many times the first, small prompt repeats it.
FILLER_WORD = " hello"
CALIBRATION_WORDS = 100
# The check only needs the server to count the prompt, not to answer it.
PROBE_COMPLETION_TOKENS = 1

SECONDS_PER_HOUR = 3600


class WrdsLicenceError(Exception):
    """Raised before WRDS text could be sent to a labeller that may not receive it."""


@dataclass(frozen=True)
class Reply:
    """What the runner needs from one server reply.

    `content` is None when the model wrote no text at all, e.g. it refused
    to answer. parse_label treats that like any other reply that is not a label.
    """

    content: str | None
    prompt_tokens: int
    completion_tokens: int


# "Ask" is any function that sends chat messages and awaits the reply:
# ask(messages, max_tokens) -> Reply. The real one talks to the server
# (openai_ask). The tests pass a fake one, so they need no server.
Ask = Callable[[list[dict[str, str]], int], Awaitable[Reply]]


@dataclass(frozen=True)
class RunStats:
    """How much one run labelled and how long it took, for the speed report."""

    n_labelled: int
    seconds: float


# ------------------------------------------------------------------ the server


def api_key(labeller: LabellerConfig) -> str:
    """Return the labeller's API key from the environment variable its config names.

    The key is only handed to the OpenAI client, never printed or saved. A
    missing variable raises KeyError, whose message names the variable, not
    the key.
    """
    if labeller.api_key_env is None:
        return UNUSED_API_KEY
    return os.environ[labeller.api_key_env]


def sampling_settings(labeller: LabellerConfig, max_tokens: int) -> dict:
    """Return the request fields that limit and steer the reply, spelled the labeller's way.

    Servers disagree on these, so the config says how: the name of the
    reply-length field, and whether a temperature is sent at all (None = the
    model accepts only its own fixed temperature).
    """
    settings: dict = {labeller.max_tokens_field: max_tokens}
    if labeller.temperature is not None:
        settings["temperature"] = labeller.temperature
    return settings


def response_format(schema: dict) -> dict:
    """Return the request field that makes the server enforce the label's JSON schema.

    The server only lets the model write text that fits the schema
    ("structured output"). "strict" asks it to enforce the schema exactly;
    the schema already meets strict mode's rules (every field required, no
    extra fields).
    """
    return {"type": "json_schema", "json_schema": {"name": "label", "schema": schema, "strict": True}}


def request_fields(
    labeller: LabellerConfig, schema: dict, messages: list[dict[str, str]], max_tokens: int
) -> dict:
    """Return the fields of one labelling request that every OpenAI-style server knows.

    Besides the model and the messages:

    - response_format: the JSON schema (see response_format);
    - the sampling settings (see sampling_settings): the reply-length cap
      and, where the model allows it, temperature 0, which makes the model
      always take its most likely next token, so the same unit gets the same
      label on every run.
    """
    return {
        "model": labeller.model,
        "messages": messages,
        "response_format": response_format(schema),
        **sampling_settings(labeller, max_tokens),
    }


def request_body(
    labeller: LabellerConfig, schema: dict, messages: list[dict[str, str]], max_tokens: int
) -> dict:
    """Return the whole JSON body of one labelling request, as it travels to the server.

    That is request_fields plus the labeller's request_extras: the fields
    that servers spell differently, such as the one that turns off thinking
    mode. The live path (openai_ask) hands the two parts to the OpenAI
    client, which merges them into this same body. The batch path
    (label_units_batch.py) writes this body into its request file. Both
    build on request_fields, so a unit gets the same request either way;
    tests/test_label_units_batch.py compares the two bodies.
    """
    return {**request_fields(labeller, schema, messages, max_tokens), **labeller.request_extras}


def reply_from(completion: ChatCompletion) -> Reply:
    """Pick out of a chat completion what the runner needs: the text and the token counts."""
    return Reply(
        content=completion.choices[0].message.content,
        prompt_tokens=completion.usage.prompt_tokens,
        completion_tokens=completion.usage.completion_tokens,
    )


def openai_ask(labeller: LabellerConfig, schema: dict) -> Ask:
    """Return the `ask` function that talks to the labeller's server.

    Every request is built by request_fields. The labeller's request_extras
    go in as `extra_body`, the OpenAI client's way of adding fields it does
    not know by name; it merges them into the request body (see request_body).
    """
    client = AsyncOpenAI(base_url=labeller.base_url, api_key=api_key(labeller), max_retries=API_MAX_RETRIES)

    async def ask(messages: list[dict[str, str]], max_tokens: int) -> Reply:
        response = await client.chat.completions.create(
            **request_fields(labeller, schema, messages, max_tokens),
            extra_body=labeller.request_extras,
        )
        return reply_from(response)

    return ask


async def filler_prompt_tokens(ask: Ask, n_words: int) -> int:
    """Send a prompt of `n_words` repeated words and return the tokens the server counted."""
    messages = [{"role": "user", "content": FILLER_WORD * n_words}]
    return (await ask(messages, PROBE_COMPLETION_TOKENS)).prompt_tokens


async def check_context_window(ask: Ask, llm: LlmConfig) -> None:
    """Stop unless the server really reads prompts as long as llm.context_length allows.

    Why: Ollama's default window is 4,096 tokens, and it cuts a longer
    prompt without any error. The labels would look normal but come from a
    model that never saw the start of the prompt, i.e. the guide.

    How: a prompt of one word repeated n times has a token count that grows
    in a straight line with n. Two small prompts (n and 2n words) give that
    line: tokens per word, and the few fixed tokens the chat format adds.
    From the line we know how many tokens a prompt that fills the whole
    window must have. We send exactly that prompt and compare. A server
    that cut it reports fewer tokens than predicted. (vLLM never cuts: it
    rejects a prompt that is too long, which also stops the run here.)

    "Fills the window" means context_length minus max_completion_tokens: the
    longest prompt that still leaves room for a full reply.
    """
    small = await filler_prompt_tokens(ask, CALIBRATION_WORDS)
    double = await filler_prompt_tokens(ask, 2 * CALIBRATION_WORDS)
    tokens_per_word = (double - small) / CALIBRATION_WORDS
    fixed_tokens = small - CALIBRATION_WORDS * tokens_per_word

    longest_prompt = llm.context_length - llm.max_completion_tokens
    n_words = int((longest_prompt - fixed_tokens) / tokens_per_word)
    expected = round(fixed_tokens + n_words * tokens_per_word)
    reported = await filler_prompt_tokens(ask, n_words)

    print(f"Context window check: sent a {expected:,}-token prompt, server read {reported:,}.")
    if reported != expected:
        raise RuntimeError(
            f"The server cut a {expected:,}-token prompt to {reported:,} tokens, so its context "
            f"window is smaller than llm.context_length = {llm.context_length:,}. "
            "See the request_extras comment of the labeller in the config file for how to set it."
        )


# ------------------------------------------------------------------- one unit


def check_label(label: object) -> None:
    """Raise ValueError unless `label` is a complete label that follows the guide.

    The JSON schema already limits each field to its allowed values. Checked
    again here because the schema is enforced by the server, and a label
    must not depend on every server enforcing it the same way. Two rules the
    schema cannot express are checked only here: the use type must fit the
    stage, and every stage but `none` needs its evidence sentence (rule 6).
    The evidence length limit is in the schema (maxLength) too, but some
    servers do not enforce that keyword, so it is checked here as well.

    No message quotes the evidence: it may be earnings-call text.
    """
    if not isinstance(label, dict) or set(label) != set(LABEL_FIELDS):
        raise ValueError("the reply is not an object with exactly the label fields")
    stage, use_type = label["stage"], label["use_type"]
    if stage not in STAGES or use_type not in USE_TYPES:
        raise ValueError(f"unknown value: stage {stage!r}, use_type {use_type!r}")
    if not use_type_fits_stage(stage, use_type):
        raise ValueError(f"use_type {use_type!r} does not fit stage {stage!r}")
    if not isinstance(label["evidence"], str):
        raise ValueError("the evidence is not text")
    if len(label["evidence"]) > EVIDENCE_MAX_CHARS:
        raise ValueError(f"the evidence is longer than {EVIDENCE_MAX_CHARS:,} characters")
    if stage != STAGE_NONE and not label["evidence"].strip():
        raise ValueError(f"stage {stage!r} has no evidence")


def parse_label(content: str | None) -> dict[str, str]:
    """Turn the model's reply into a checked label, or raise ValueError.

    A reply with no text at all (the model refused, or wrote nothing) is not
    a label either. json.loads raises json.JSONDecodeError on text that is
    not JSON, e.g. a reply cut off at the token limit. That error is a kind
    of ValueError, so the caller catches all three problems the same way.
    """
    if content is None:
        raise ValueError("the reply has no text")
    label = json.loads(content)
    check_label(label)
    return label


def same_words(text: str) -> str:
    """Return the text with every run of spaces and line breaks made one space."""
    return " ".join(text.split())


def evidence_in_text(evidence: str | None, text: str) -> bool | None:
    """Say whether the evidence appears word for word in the unit.

    A language model can "quote" a sentence that is not there, so each quote
    is checked. Spacing and line breaks are ignored; every word and
    punctuation mark must match. Returns None when there is no evidence to
    look for (a `none` unit or an error), so those do not count as found or
    as missing.
    """
    if not evidence:
        return None
    return same_words(evidence) in same_words(text)


async def label_unit(
    ask: Ask,
    prompt: Prompt,
    llm: LlmConfig,
    model: str,
    unit_id: str,
    text: str,
    batch_reply: Reply | None = None,
) -> dict:
    """Label one unit and return its row for the labels table.

    The loop is the one-retry rule: ask, and if the reply is not a valid
    label, ask once more. After MAX_ATTEMPTS bad replies the label fields
    stay empty and `error` says why. The tokens are those of the last reply.
    `seconds` runs from the first request to the last reply, so it includes
    any time the request waited in the server's own queue. `model` is the
    labeller's model name, saved with every row.

    `batch_reply` is a reply to this unit's request that the Batch API has
    already produced (label_units_batch.py). It then counts as the first
    attempt, so nothing is sent for it. If it is not a valid label, the
    retry is asked live, exactly as after a bad live reply. `mode` says
    where the reply saved in the row came from, and so at which price its
    tokens were billed.
    """
    started = time.perf_counter()
    for attempt in range(1, MAX_ATTEMPTS + 1):
        if attempt == 1 and batch_reply is not None:
            reply, mode = batch_reply, MODE_BATCH
        else:
            reply, mode = await ask(prompt.messages(text), llm.max_completion_tokens), MODE_LIVE
        try:
            label, error = parse_label(reply.content), None
            break
        except ValueError as problem:
            label = dict.fromkeys(LABEL_FIELDS)  # every field None: no label
            error = f"{type(problem).__name__}: {problem}"
    return {
        "unit_id": unit_id,
        **label,
        "evidence_in_text": evidence_in_text(label["evidence"], text),
        "error": error,
        "attempts": attempt,
        "prompt_version": prompt.version,
        "model": model,
        "prompt_tokens": reply.prompt_tokens,
        "completion_tokens": reply.completion_tokens,
        "seconds": NO_SECONDS if mode == MODE_BATCH else time.perf_counter() - started,
        "mode": mode,
    }


# ------------------------------------------------------------------- the files


def labels_folder(cfg: Config, source: str) -> str:
    """One folder per source, because each source has its own labeller."""
    return data_path(cfg, "derived", "labels", source)


def dev_labels_folder(cfg: Config, labeller_name: str, prompt: Prompt) -> str:
    """One folder per labeller and prompt version, so no two models or wordings ever mix."""
    return data_path(cfg, "derived", "labels_dev", labeller_name, prompt.version)


def label_files(folder: str) -> list[str]:
    return list_files(f"{folder}/*.parquet")


def read_label_file(path: str) -> pd.DataFrame:
    """Read one file of saved labels.

    Files saved before the Batch API path existed have no `mode` column.
    Every one of them was written by the live path, the only path there was,
    so their rows are marked "live". This is a fact about those files, not a
    guess: a file that has the column is never changed here.
    """
    labels = read_parquet(path)
    if "mode" not in labels.columns:
        labels = labels.assign(mode=MODE_LIVE)
    return labels.astype(LABEL_COLUMN_TYPES)


def read_labels(folder: str) -> pd.DataFrame:
    """Read every saved label in a folder; an empty table if there are none yet."""
    parts = [read_label_file(path) for path in label_files(folder)]
    return pd.concat([NO_LABELS_YET, *parts], ignore_index=True)


def new_run_id() -> str:
    """Return a name for one labelling run that no other run has, e.g. 20261125T113000Z-a1b2c3d4.

    The start time in UTC to the second, then 8 random characters. The time
    alone would not do: two runs can start within the same second. The
    random part alone would do, but the time lets a person see at a glance
    which files a run wrote and when.
    """
    started = datetime.now(UTC).strftime(RUN_ID_TIME_FORMAT)
    return f"{started}-{secrets.token_hex(RUN_ID_RANDOM_BYTES)}"


def part_file_name(run_id: str, part: int) -> str:
    """Return the name of a run's file number `part`, e.g. part-20261125T113000Z-a1b2c3d4-00000.parquet.

    Why the run id is in the name: files used to be numbered on from how
    many the folder already held (part-00000.parquet, part-00001.parquet,
    ...). Two programs writing into one folder at the same time, such as a
    live run and `label_units_batch collect`, both counted the same files
    at their start, so both picked the same next number, and the file of
    one silently replaced the file of the other. Those labels were lost.
    With the run id, each run numbers only its own files, from 0, and no
    two runs can pick the same name.

    The name still ends in .parquet, so label_files finds old and new files
    alike. Nothing reads meaning from a file's name or from how many files
    there are; the unit ids are inside the files.
    """
    return f"part-{run_id}-{part:05d}.parquet"


def write_part(rows: list[dict], folder: str, run_id: str, part: int) -> None:
    """Save one file of labels; stop instead of replacing a file that is already there.

    part_file_name makes a clash of names all but impossible. Should one
    happen all the same, replacing the file would lose its labels without a
    trace, so the run stops here with the reason. An `if` and `raise`, not
    `assert`, because Python drops asserts when run with -O. Stopping loses
    only the labels of this one unsaved file, and a restart asks for them again.
    """
    path = f"{folder}/{part_file_name(run_id, part)}"
    if list_files(path):
        raise FileExistsError(f"{path} already exists. Nothing was replaced; start the run again.")
    labels = pd.DataFrame(rows, columns=LABEL_COLUMNS).astype(LABEL_COLUMN_TYPES)
    write_parquet(labels, path)


def units_still_to_label(
    units: pd.DataFrame, saved: pd.DataFrame, prompt: Prompt, model: str
) -> pd.DataFrame:
    """Drop the units a previous run already saved, so a restart continues where it stopped.

    A unit saved as an error is also skipped: asking again would only repeat
    the same two failures. Saved labels made with a different prompt or a
    different model stop the run: one folder must hold labels of one prompt
    version and one model, or the firm-quarter stages would mix two standards.
    """
    other_versions = set(saved["prompt_version"]) - {prompt.version}
    assert not other_versions, f"folder already holds labels of prompt {other_versions}"
    other_models = set(saved["model"]) - {model}
    assert not other_models, f"folder already holds labels of model {other_models}"
    return units[~units["unit_id"].isin(saved["unit_id"])]


def units_not_in_a_running_batch(units: pd.DataFrame, cfg: Config, source: str) -> pd.DataFrame:
    """Drop the units that are inside a Batch API batch which has not been collected yet.

    Why: such a unit was sent to OpenAI by `label_units_batch submit` and is
    already paid for. Its label is saved later, by `label_units_batch
    collect`. It has no saved row until then, so without this step a live
    run would take it for unlabelled, ask for it again and pay a second time.

    The batch script keeps the list of those units in its state file
    (src/llm/batch_state.py). Only the sources in BATCH_SOURCES may use the
    Batch API at all, so for any other source (`call`) no state file is
    looked for and the units come back unchanged. The same holds when the
    source has no state file: no batch was ever submitted.

    Only the live --source run calls this (see main). label_units itself
    must not: `collect` saves a batch's replies through label_units, and at
    that moment the batch is still marked as running in the state file, so
    the check would drop the very units `collect` is there to save.

    A unit whose batch request got no reply (e.g. the batch ran out of time)
    is dropped here as well, for as long as its batch is not collected.
    Once `collect` has run, that unit is in no running batch any more, and
    the next live run or the next `submit` labels it.
    """
    if source not in BATCH_SOURCES:
        return units
    state = read_state(state_path(cfg, source))
    if state is None:
        return units
    in_a_batch = units["unit_id"].isin(unit_ids_still_in_a_batch(state))
    print(
        f"Units skipped because they are in a batch not yet collected: {in_a_batch.sum():,}. "
        f"`python -m src.llm.label_units_batch collect --source {source}` saves their labels."
    )
    return units[~in_a_batch]


def check_wrds_licence(units: pd.DataFrame, labeller: LabellerConfig) -> None:
    """Refuse to label WRDS units with a labeller that may not receive them.

    This is what makes the licence rule hold by construction: label_units
    calls it before it creates a single request, so a wrong --source, a
    wrong config or a units table that mixes sources all stop here with
    nothing sent. It reads the units' own `source` column, so a table
    without one cannot be labelled at all (KeyError). An `if` and `raise`,
    not `assert`, because Python drops asserts when run with -O.
    """
    n_wrds_units = units["source"].isin(WRDS_SOURCES).sum()
    if n_wrds_units and not labeller.may_receive_wrds:
        raise WrdsLicenceError(
            f"{n_wrds_units:,} units are WRDS text, but labeller {labeller.model} has "
            "may_receive_wrds: false. Nothing was sent."
        )


async def label_units(
    ask: Ask,
    units: pd.DataFrame,
    prompt: Prompt,
    llm: LlmConfig,
    labeller: LabellerConfig,
    folder: str,
    batch_replies: dict[str, Reply] | None = None,
) -> RunStats:
    """Label every unit not yet saved in `folder`, saving a file every llm.labels_per_file labels.

    `units` needs the columns unit_id, text and source.

    `batch_replies` holds, by unit id, the replies the Batch API has already
    produced (label_units_batch.py). A unit found there is not sent again:
    its batch reply is its first attempt (see label_unit). The live path
    passes none, so every unit is asked live.
    """
    check_wrds_licence(units, labeller)
    replies_in_hand = batch_replies or {}
    saved = read_labels(folder)
    todo = units_still_to_label(units, saved, prompt, labeller.model)
    print(f"Units: {len(units):,} asked for, {len(units) - len(todo):,} already saved.")

    free_places = asyncio.Semaphore(labeller.max_concurrent_requests)

    async def label_when_free(unit_id: str, text: str) -> dict:
        # "async with" waits here until fewer than max_concurrent_requests
        # units are being labelled, and gives the place back when done.
        async with free_places:
            return await label_unit(
                ask, prompt, llm, labeller.model, unit_id, text, replies_in_hand.get(unit_id)
            )

    started = time.perf_counter()
    tasks = [
        asyncio.create_task(label_when_free(unit_id, text))
        for unit_id, text in zip(todo["unit_id"], todo["text"])
    ]
    # This run's files are numbered from 0 under its own run id, so they can
    # never take the name of a file another run saves (see part_file_name).
    run_id, part_numbers = new_run_id(), count()
    rows: list[dict] = []
    # as_completed hands back each unit as soon as its label arrives, in
    # whatever order the server finishes them.
    for finished in tqdm(asyncio.as_completed(tasks), total=len(tasks), desc="Labelling", unit="unit"):
        rows.append(await finished)
        if len(rows) == llm.labels_per_file:
            write_part(rows, folder, run_id, next(part_numbers))
            rows = []
    if rows:  # the last, shorter batch
        write_part(rows, folder, run_id, next(part_numbers))
    return RunStats(n_labelled=len(todo), seconds=time.perf_counter() - started)


# --------------------------------------------------------------------- reports
# Counts and scores only, except dev_report, whose units are all public SEC text.


def evidence_found_rate(labels: pd.DataFrame) -> float:
    """Return the share of quoted evidence that is in its unit, over units that quote any.

    The column is empty (<NA>) where there was nothing to look for. As
    numbers, True is 1, False is 0 and <NA> is skipped by mean().
    """
    return labels["evidence_in_text"].astype("float64").mean()


def run_summary(labels: pd.DataFrame) -> str:
    """Count the saved labels by stage. No text, so it is safe for call units."""
    stages = labels["stage"].fillna(NO_LABEL).value_counts()
    lines = [
        f"Labels saved: {len(labels):,}, of which errors: {labels['error'].notna().sum():,}",
        f"Evidence found word for word in its unit: {evidence_found_rate(labels):.1%}",
        f"Longest prompt: {labels['prompt_tokens'].max():,} tokens",
        "Units per stage:",
        stages.to_string(),
    ]
    return "\n".join(lines)


def speed_report(stats: RunStats, n_all_units: int) -> str:
    """Return the labelling speed of this run and what it means for the full job."""
    units_per_second = stats.n_labelled / stats.seconds
    hours = n_all_units / units_per_second / SECONDS_PER_HOUR
    return (
        f"Speed: {units_per_second:.3f} units per second "
        f"({stats.n_labelled:,} units in {stats.seconds:,.0f} seconds)\n"
        f"Projected time for all {n_all_units:,} units at this speed: {hours:.1f} hours"
    )


def compare_with_humans(labels: pd.DataFrame, dev_set: pd.DataFrame, shown: set[str]) -> pd.DataFrame:
    """Put each development unit's human label next to the model's.

    The units in `shown` are left out: the model can read their answers in
    the prompt (worked examples, hard cases cited by id), so getting them
    right proves nothing. A unit that ended as an error keeps a row, with
    NO_LABEL as the model's stage and use type, so it counts as a
    disagreement instead of quietly dropping out of the score.
    """
    human = dev_set[~dev_set["unit_id"].isin(shown)]
    model = labels[["unit_id", *LABEL_FIELDS]].fillna({"stage": NO_LABEL, "use_type": NO_LABEL})
    return human[["unit_id", "stage", "use_type"]].merge(
        model, on="unit_id", validate="one_to_one", suffixes=("_human", "_model")
    )


def stage_scores(pairs: pd.DataFrame) -> dict[str, float]:
    """Score one set of stages (`stage_model`) against the human ones (`stage_human`).

    Accuracy is the share of units with the same stage. Cohen's kappa
    corrects it for luck: most units are `talks`, so a labeller that answered
    `talks` every time would score a high accuracy and a kappa of 0. Kappa is
    1 for full agreement and 0 for agreement no better than chance.

    Shared with the Step 18 accuracy check (score_accuracy.py), which scores
    the LLM, the keyword baseline and a second human with this same function.
    """
    return {
        "stage_accuracy": (pairs["stage_human"] == pairs["stage_model"]).mean(),
        "stage_kappa": cohen_kappa_score(pairs["stage_human"], pairs["stage_model"]),
    }


def dev_scores(pairs: pd.DataFrame) -> dict[str, float]:
    """Score the model's labels against the human ones: the stage scores plus use-type agreement."""
    return {
        **stage_scores(pairs),
        "use_type_agreement": (pairs["use_type_human"] == pairs["use_type_model"]).mean(),
    }


def stage_confusion(pairs: pd.DataFrame) -> pd.DataFrame:
    """Count units by human stage (rows) and model stage (columns), in guide order."""
    table = pd.crosstab(pairs["stage_human"].rename("human"), pairs["stage_model"].rename("model"))
    return table.reindex(index=STAGES, columns=[*STAGES, NO_LABEL], fill_value=0)


def disagreements(pairs: pd.DataFrame) -> pd.DataFrame:
    differs = (pairs["stage_human"] != pairs["stage_model"]) | (
        pairs["use_type_human"] != pairs["use_type_model"]
    )
    return pairs[differs]


def dev_report(labels: pd.DataFrame, dev_set: pd.DataFrame, shown: set[str]) -> str:
    """Return the full text report of a --dev run; `shown` are the units the prompt answers."""
    pairs = compare_with_humans(labels, dev_set, shown)
    scores = dev_scores(pairs)
    lines = [
        f"Development units labelled: {len(labels)}, of which errors: {labels['error'].notna().sum()}",
        f"Scored: the {len(pairs)} units whose answer is not in the prompt.",
        f"Stage accuracy:     {scores['stage_accuracy']:.1%}",
        f"Stage Cohen's kappa: {scores['stage_kappa']:.3f}",
        f"Use type agreement: {scores['use_type_agreement']:.1%}",
        f"Evidence found word for word in its unit: {evidence_found_rate(labels):.1%}",
        f"Longest prompt: {labels['prompt_tokens'].max():,} tokens",
        "\nStages, human (rows) against model (columns):",
        stage_confusion(pairs).to_string(),
        "\nDisagreements (human -> model):",
    ]
    for row in disagreements(pairs).itertuples():
        lines.append(
            f"- {row.unit_id}: {row.stage_human}/{row.use_type_human} -> "
            f"{row.stage_model}/{row.use_type_model}\n    model evidence: {row.evidence}"
        )
    return "\n".join(lines)


# ------------------------------------------------------------------------ main


async def check_then_label(
    ask: Ask,
    units: pd.DataFrame,
    prompt: Prompt,
    llm: LlmConfig,
    labeller: LabellerConfig,
    folder: str,
) -> RunStats:
    if labeller.check_context_window:
        await check_context_window(ask, llm)
    return await label_units(ask, units, prompt, llm, labeller, folder)


def source_of_unit_id(unit_id: str) -> str:
    return unit_id.split(UNIT_ID_PARTS_SEPARATOR)[UNIT_ID_SOURCE_PART]


def dev_units(dev_set: pd.DataFrame) -> pd.DataFrame:
    """Return the development units with the source their ids name (all `sec` today)."""
    return dev_set[["unit_id", "text"]].assign(source=dev_set["unit_id"].map(source_of_unit_id))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--source", choices=SOURCES, help="label this source's units with its labeller")
    which.add_argument(
        "--dev", choices=SOURCES, metavar="LABELLER",
        help="label and score the development set with this labeller (sec or call)",
    )
    parser.add_argument("--limit", type=int, help="with --source: label only the first N units")
    args = parser.parse_args()
    if args.limit is not None and args.source is None:
        parser.error("--limit works with --source only")
    return args


def main() -> None:
    args = parse_args()
    # The labeller is named after the source it labels; --dev names it directly.
    labeller_name = args.dev or args.source

    cfg = load_config()
    labeller = cfg.llm.labeller(labeller_name)
    prompt = build_prompt()
    print(f"Prompt version {prompt.version}, labeller {labeller_name}: model {labeller.model}")
    units_path = data_path(cfg, "derived", "units.parquet")

    if args.dev:
        dev_set = read_dev_set()
        units, folder = dev_units(dev_set), dev_labels_folder(cfg, labeller_name, prompt)
        # partial fixes dev_report's second argument, so both reports are
        # called the same way below: report(labels).
        report = partial(dev_report, dev_set=dev_set, shown=units_shown_in_prompt(prompt.system, dev_set))
    else:
        units = read_parquet(units_path, columns=["unit_id", "text", "source"])
        # iloc[:None] keeps every row, so no --limit means all of the source's units.
        units = units[units["source"] == args.source].iloc[: args.limit]
        # After --limit, like the skipping of saved units: --limit names the
        # first N units of the source, whatever has become of them so far.
        units = units_not_in_a_running_batch(units, cfg, args.source)
        folder, report = labels_folder(cfg, args.source), run_summary

    ask = openai_ask(labeller, prompt.schema)
    stats = asyncio.run(check_then_label(ask, units, prompt, cfg.llm, labeller, folder))

    print(report(read_labels(folder)))
    if stats.n_labelled:  # a run that found everything already saved has no speed
        # The projection is for every unit this labeller will label: its source's units.
        sources = read_parquet(units_path, columns=["source"])["source"]
        print(speed_report(stats, (sources == labeller_name).sum()))


if __name__ == "__main__":
    main()
