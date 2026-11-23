"""Ask the local LLM to label every unit with how far the firm has got with AI (Step 16).

Run with:  python -m src.llm.label_units --dev        (the 60 development units, then scores)
           python -m src.llm.label_units --limit 200  (the first 200 units)
           python -m src.llm.label_units              (every unit)
(after `python -m src.llm.build_units`)

For each unit the model is sent the prompt of src/llm/prompt.py and must
reply with a stage, a use type and the evidence sentence, as JSON. The
labels are saved under <data_root>/derived/labels/ as part-00000.parquet,
part-00001.parquet, ... with llm.labels_per_file labels in each file.

How it stays fast: one request takes seconds, almost all of it spent
waiting for the server. So requests are sent with `asyncio`: while one
waits for its reply, the program sends the next. A semaphore (a counter of
free places) keeps at most llm.max_concurrent_requests in flight. The same
code serves a laptop (Ollama) and the cloud (vLLM), because both speak the
OpenAI API; what differs between them is in the config file.

How it survives a crash: labels are saved every llm.labels_per_file units,
and a restart skips every unit that already has a saved row.

What it never does: invent a label. A reply that is not valid JSON, or that
breaks a rule of the guide, is asked for once more. If the second reply is
bad too, the unit is saved with empty labels and the reason in `error`.

Before any unit is labelled, the context window is checked (see
check_context_window): Ollama silently cuts a prompt that is longer than its
window, and the model would then label without having seen the guide.

Licence rule: earnings-call text comes from WRDS, so this script prints
counts and scores only. The exception is --dev: the development set holds
SEC filings only, which are public, so its evidence sentences are printed.
"""

import argparse
import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import partial
from itertools import count

import pandas as pd
from openai import AsyncOpenAI
from sklearn.metrics import cohen_kappa_score
from tqdm import tqdm

from src.common.config import Config, LlmConfig, load_config
from src.common.paths import data_path, list_files, read_parquet, write_parquet
from src.llm.labels import STAGES, USE_TYPES, use_type_fits_stage
from src.llm.prompt import LABEL_FIELDS, WORKED_EXAMPLE_IDS, Prompt, build_prompt, read_dev_set

# A unit is asked at most this many times: the first try and one retry.
MAX_ATTEMPTS = 2

# Ollama and vLLM ask for no key, but the OpenAI client refuses to start without one.
UNUSED_API_KEY = "not-needed"

# The first stage in labels.py, "none": the only one that needs no evidence.
STAGE_NONE = STAGES[0]

# Shown in place of the model's stage when a unit ended as an error. Used
# only in the printed scores, never saved: an error is not a label.
NO_LABEL = "error"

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
}
NO_LABELS_YET = pd.DataFrame(columns=LABEL_COLUMNS).astype(LABEL_COLUMN_TYPES)

# For the context-window check: the word the test prompts repeat, and how
# many times the first, small prompt repeats it.
FILLER_WORD = " hello"
CALIBRATION_WORDS = 100
# The check only needs the server to count the prompt, not to answer it.
PROBE_COMPLETION_TOKENS = 1

SECONDS_PER_HOUR = 3600


@dataclass(frozen=True)
class Reply:
    """What the runner needs from one server reply."""

    content: str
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


def openai_ask(llm: LlmConfig, schema: dict) -> Ask:
    """Return the `ask` function that talks to the server named in the config.

    Every request carries three things besides the messages:

    - temperature: 0 makes the model always take its most likely next
      token, so the same unit gets the same label on every run;
    - response_format: the JSON schema. The server only lets the model
      write text that fits it ("structured output");
    - extra_body: llm.request_extras, the fields that Ollama and vLLM spell
      differently, such as the one that turns off Qwen3's thinking mode.
    """
    client = AsyncOpenAI(base_url=llm.base_url, api_key=UNUSED_API_KEY)
    response_format = {
        "type": "json_schema",
        "json_schema": {"name": "label", "schema": schema, "strict": True},
    }

    async def ask(messages: list[dict[str, str]], max_tokens: int) -> Reply:
        response = await client.chat.completions.create(
            model=llm.model,
            messages=messages,
            temperature=llm.temperature,
            max_tokens=max_tokens,
            response_format=response_format,
            extra_body=llm.request_extras,
        )
        return Reply(
            content=response.choices[0].message.content,
            prompt_tokens=response.usage.prompt_tokens,
            completion_tokens=response.usage.completion_tokens,
        )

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
            "See the request_extras comment in the config file for how to set it."
        )


# ------------------------------------------------------------------- one unit


def check_label(label: object) -> None:
    """Raise ValueError unless `label` is a complete label that follows the guide.

    The JSON schema already limits each field to its allowed values. Checked
    again here because the schema is enforced by the server, and a label
    must not depend on every server enforcing it the same way. Two rules the
    schema cannot express are checked only here: the use type must fit the
    stage, and every stage but `none` needs its evidence sentence (rule 6).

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
    if stage != STAGE_NONE and not label["evidence"].strip():
        raise ValueError(f"stage {stage!r} has no evidence")


def parse_label(content: str) -> dict[str, str]:
    """Turn the model's reply into a checked label, or raise ValueError.

    json.loads raises json.JSONDecodeError on text that is not JSON, e.g. a
    reply cut off at the token limit. That error is a kind of ValueError, so
    the caller catches both problems the same way.
    """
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


async def label_unit(ask: Ask, prompt: Prompt, llm: LlmConfig, unit_id: str, text: str) -> dict:
    """Label one unit and return its row for the labels table.

    The loop is the one-retry rule: ask, and if the reply is not a valid
    label, ask once more. After MAX_ATTEMPTS bad replies the label fields
    stay empty and `error` says why. The tokens are those of the last reply.
    `seconds` runs from the first request to the last reply, so it includes
    any time the request waited in the server's own queue.
    """
    started = time.perf_counter()
    for attempt in range(1, MAX_ATTEMPTS + 1):
        reply = await ask(prompt.messages(text), llm.max_completion_tokens)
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
        "model": llm.model,
        "prompt_tokens": reply.prompt_tokens,
        "completion_tokens": reply.completion_tokens,
        "seconds": time.perf_counter() - started,
    }


# ------------------------------------------------------------------- the files


def labels_folder(cfg: Config) -> str:
    return data_path(cfg, "derived", "labels")


def dev_labels_folder(cfg: Config, prompt: Prompt) -> str:
    """One folder per prompt version, so trying a new wording never mixes with an old one."""
    return data_path(cfg, "derived", "labels_dev", prompt.version)


def label_files(folder: str) -> list[str]:
    return list_files(f"{folder}/*.parquet")


def read_labels(folder: str) -> pd.DataFrame:
    """Read every saved label in a folder; an empty table if there are none yet."""
    parts = [read_parquet(path) for path in label_files(folder)]
    return pd.concat([NO_LABELS_YET, *parts], ignore_index=True)


def write_part(rows: list[dict], folder: str, part: int) -> None:
    labels = pd.DataFrame(rows, columns=LABEL_COLUMNS).astype(LABEL_COLUMN_TYPES)
    write_parquet(labels, f"{folder}/part-{part:05d}.parquet")


def units_still_to_label(units: pd.DataFrame, saved: pd.DataFrame, prompt: Prompt) -> pd.DataFrame:
    """Drop the units a previous run already saved, so a restart continues where it stopped.

    A unit saved as an error is also skipped: asking again would only repeat
    the same two failures. Saved labels made with a different prompt stop
    the run: one folder must hold labels of one prompt version, or the
    firm-quarter stages would mix two standards.
    """
    other_versions = set(saved["prompt_version"]) - {prompt.version}
    assert not other_versions, f"folder already holds labels of prompt {other_versions}"
    return units[~units["unit_id"].isin(saved["unit_id"])]


async def label_units(
    ask: Ask, units: pd.DataFrame, prompt: Prompt, llm: LlmConfig, folder: str
) -> RunStats:
    """Label every unit not yet saved in `folder`, saving a file every llm.labels_per_file labels.

    `units` needs the columns unit_id and text.
    """
    saved = read_labels(folder)
    todo = units_still_to_label(units, saved, prompt)
    print(f"Units: {len(units):,} asked for, {len(units) - len(todo):,} already saved.")

    free_places = asyncio.Semaphore(llm.max_concurrent_requests)

    async def label_when_free(unit_id: str, text: str) -> dict:
        # "async with" waits here until fewer than max_concurrent_requests
        # units are being labelled, and gives the place back when done.
        async with free_places:
            return await label_unit(ask, prompt, llm, unit_id, text)

    started = time.perf_counter()
    tasks = [
        asyncio.create_task(label_when_free(unit_id, text))
        for unit_id, text in zip(todo["unit_id"], todo["text"])
    ]
    # New files are numbered on from the ones a previous run saved.
    part_numbers = count(len(label_files(folder)))
    rows: list[dict] = []
    # as_completed hands back each unit as soon as its label arrives, in
    # whatever order the server finishes them.
    for finished in tqdm(asyncio.as_completed(tasks), total=len(tasks), desc="Labelling", unit="unit"):
        rows.append(await finished)
        if len(rows) == llm.labels_per_file:
            write_part(rows, folder, next(part_numbers))
            rows = []
    if rows:  # the last, shorter batch
        write_part(rows, folder, next(part_numbers))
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


def compare_with_humans(labels: pd.DataFrame, dev_set: pd.DataFrame) -> pd.DataFrame:
    """Put each development unit's human label next to the model's.

    The worked examples are left out: the model was shown their answers in
    the prompt, so getting them right proves nothing. A unit that ended as
    an error keeps a row, with NO_LABEL as the model's stage and use type, so
    it counts as a disagreement instead of quietly dropping out of the score.
    """
    human = dev_set[~dev_set["unit_id"].isin(WORKED_EXAMPLE_IDS)]
    model = labels[["unit_id", *LABEL_FIELDS]].fillna({"stage": NO_LABEL, "use_type": NO_LABEL})
    return human[["unit_id", "stage", "use_type"]].merge(
        model, on="unit_id", validate="one_to_one", suffixes=("_human", "_model")
    )


def dev_scores(pairs: pd.DataFrame) -> dict[str, float]:
    """Score the model's labels against the human ones.

    Accuracy is the share of units with the same stage. Cohen's kappa
    corrects it for luck: most development units are `talks`, so a model
    that answered `talks` every time would score a high accuracy and a kappa
    of 0. Kappa is 1 for full agreement and 0 for agreement no better than
    chance.
    """
    return {
        "stage_accuracy": (pairs["stage_human"] == pairs["stage_model"]).mean(),
        "stage_kappa": cohen_kappa_score(pairs["stage_human"], pairs["stage_model"]),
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


def dev_report(labels: pd.DataFrame, dev_set: pd.DataFrame) -> str:
    """Return the full text report of a --dev run."""
    pairs = compare_with_humans(labels, dev_set)
    scores = dev_scores(pairs)
    lines = [
        f"Development units labelled: {len(labels)}, of which errors: {labels['error'].notna().sum()}",
        f"Scored: the {len(pairs)} units that are not worked examples in the prompt.",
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
    ask: Ask, units: pd.DataFrame, prompt: Prompt, llm: LlmConfig, folder: str
) -> RunStats:
    await check_context_window(ask, llm)
    return await label_units(ask, units, prompt, llm, folder)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    which = parser.add_mutually_exclusive_group()
    which.add_argument("--dev", action="store_true", help="label and score the development set")
    which.add_argument("--limit", type=int, help="label only the first N units")
    args = parser.parse_args()

    cfg = load_config()
    prompt = build_prompt()
    print(f"Prompt version {prompt.version}, model {cfg.llm.model}")
    units_path = data_path(cfg, "derived", "units.parquet")

    if args.dev:
        dev_set = read_dev_set()
        units, folder = dev_set[["unit_id", "text"]], dev_labels_folder(cfg, prompt)
        # partial fixes dev_report's second argument, so both reports are
        # called the same way below: report(labels).
        report = partial(dev_report, dev_set=dev_set)
    else:
        # iloc[:None] keeps every row, so no --limit means all units.
        units = read_parquet(units_path, columns=["unit_id", "text"]).iloc[: args.limit]
        folder, report = labels_folder(cfg), run_summary

    ask = openai_ask(cfg.llm, prompt.schema)
    stats = asyncio.run(check_then_label(ask, units, prompt, cfg.llm, folder))

    print(report(read_labels(folder)))
    if stats.n_labelled:  # a run that found everything already saved has no speed
        n_all_units = len(read_parquet(units_path, columns=["unit_id"]))
        print(speed_report(stats, n_all_units))


if __name__ == "__main__":
    main()
