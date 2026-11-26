"""Turn the full run's saved labels into results/llm_runs.csv: speed and cost of each labelling setup (Step 19).

Run with:  CAPEX_CONFIG=config/cloud.yaml python -m src.analysis.llm_runs
(after every SEC and call unit has a saved label, and every batch is collected)

The plan's Step 19 was a test of vLLM against Ollama on two kinds of GPU. No
A100 GPU could be had, so on 26 Nov 2026 the team replaced it with this
table. It answers, for each of the three ways the full run really labelled
its units, how many units an hour it labelled and what 1,000 units cost.

    1. gpt-6-luna through OpenAI's live API     (SEC units)
    2. gpt-6-luna through OpenAI's Batch API    (SEC units)
    3. Qwen3-8B on vLLM, on one Colab L4 GPU    (call units)

Caveat, to be repeated wherever the table is shown. The three rows use
different models on different text. Rows 1 and 2 are a hosted model reading
SEC filings; row 3 is our own model reading earnings calls. So the rows
describe each setup as it was used. They are not a ranking of the models,
and nothing here says how good the labels are (Step 18 measures that).

What it reads, all under data_root (the bucket in the cloud run):

- derived/labels/sec/*.parquet and derived/labels/call/*.parquet, the saved
  labels. Only the columns in LABEL_NUMBER_COLUMNS, plus `mode` where a file
  has it. The `evidence` column quotes the unit's text, which for call units
  is licensed WRDS text, and this script never loads it;
- the name of each label file and the time the file was written;
- derived/labels/sec_batches.json, the record of every Batch API batch
  (src/llm/batch_state.py), for the times OpenAI gave each batch.

It also reads data_public/llm_prices.csv, the hand-filled prices with their
quotes and URLs. A row marked "not verified" there stops the script. No
price is written into this code.

What it writes: results/llm_runs.csv, one row per setup. Counts, times and
prices only; no unit, no text and no company.

How a row's reply is told to be "live" or "batch" (derive_mode). Newer files
say so in their `mode` column. Files saved before the Batch API path existed
have no such column, and every row in them was labelled live, the only way
there was (the same rule as label_units.read_label_file). That is checked,
not assumed. A live reply always has its own waiting time in `seconds` and a
batch reply never has one, so a row whose mode and `seconds` disagree stops
the script.

How the hours are measured. The honest clock differs between the setups.

- Live (rows 1 and 3). Each run of label_units.py names its files after the
  moment it started, e.g. part-20261125T113000Z-a1b2c3d4-00000.parquet, and
  saves a file every llm.labels_per_file labels. A run's time is from that
  start to the moment its last file was written. Where two runs overlap, the
  shared time is counted once. Time between runs (a crash, a night) is not
  labelling time and is left out. This was chosen over "units divided by the
  sum of each request's seconds, times the requests in flight" because the
  number in flight changed between the SEC runs (5, 7 and 8 on different
  days) and is not saved with the labels.
- Live, files with the older name part-00000.parquet, which do not say when
  their run started. All 105 call files of the full run are named this way,
  because the Colab notebook ran the code as it was before run ids. Here the
  clock is the gap between one file's write and the next (write_gap_clock).
  A file is saved the moment its last label arrives, so the gap before a
  file is the time its labels took, and its units are its rows. The first
  file has no file before it and so no gap. A gap longer than
  PAUSE_GAP_MULTIPLE times the median gap is a pause (the run was stopped
  and started again later), not labelling time, and the file after it is
  left untimed as well. n_pauses_dropped counts those gaps. With fewer than
  MIN_GAPS_FOR_WRITE_GAP_CLOCK gaps the median is not trusted and these
  files are left untimed. A stop shorter
  than that cannot be told from slow labelling and stays in, which can only
  make the speed look slower, never faster.
- Live rows with no clock at all are counted in n_units but not in the
  speed: the first older-named file, the file after each pause, and the few
  live retries inside a file written by `label_units_batch collect`.
- Batch (row 2). The time of a batch is from OpenAI's `created_at` (the
  request file is handed over) to the time it ended, both from the state
  file. That is the wait a person sees. Batches that gave no reply at all
  (refused within seconds) are left out. The account may hold only 20
  million tokens in batches at once, so batches ran one after another, and
  the row's speed is that of one batch at a time.

What the columns mean (a "doc" in two column names is one labelling unit;
the names are the ones the chart in make_charts.py reads):

- config            the setup's label on the chart.
- source            which units it labelled, `sec` or `call`.
- model             the model name saved with the labels.
- serving           what answered the requests.
- hardware          where the model ran.
- concurrency       requests in flight at once, from the config file as it
                    is today (max_concurrent_requests). Empty for the Batch
                    API, where OpenAI decides. Earlier SEC runs used other
                    values, see above.
- n_units           label rows this setup produced.
- n_errors          of those, rows saved with no label and a reason in `error`.
- n_units_timed     the units behind wall_hours (see "How the hours are
                    measured"). For the Batch API these are the replies the
                    batches gave, which can exceed n_units by the few replies
                    that were retried live.
- timed_hours       hours on the clock while those n_units_timed units were
                    labelled. Measured, nothing added.
- docs_per_hour     n_units_timed divided by timed_hours.
- wall_hours        the hours all n_units took. Equal to timed_hours when
                    every unit has a clock. Otherwise n_units divided by
                    docs_per_hour, i.e. timed_hours scaled up to cover the
                    units without a clock at the measured speed. Chosen over
                    adding one median gap for the first file, which would
                    still leave the files after a pause uncovered.
- clock_method      how timed_hours was measured, one of the three ways
                    under "How the hours are measured", or two joined by "+".
- n_pauses_dropped  gaps between file writes left out as pauses. 0 where the
                    write-gap clock was not used.
- mean_prompt_tokens, mean_completion_tokens
                    average tokens read and written per unit, as the server
                    counted them.
- output_tokens_per_second
                    docs_per_hour times mean_completion_tokens, per second.
                    All requests in flight together, not one request's speed.
- mean_request_seconds
                    average seconds from sending a unit's request to having
                    its reply, over the live rows. Empty for the Batch API,
                    where nobody waits for a single reply. Not used for any
                    other column; main() prints concurrency divided by it as
                    a second, rougher speed to hold against docs_per_hour.
- usd_total         API rows: every row's prompt tokens times the input
                    price plus its completion tokens times the output price,
                    at the live or the Batch price. GPU row: wall_hours times
                    the L4's compute units an hour times the price of one
                    compute unit.
- usd_per_1000_docs usd_total divided by n_units, times 1,000.
- price_basis       the prices used, when they were read, and what the cost
                    leaves out.

What the costs leave out. The API costs are list prices times saved token
counts, not the invoice. The files do not record how many prompt tokens
OpenAI served from its prompt cache (billed at a tenth of the input price),
so all are priced as plain input. For a unit asked twice, only the second
reply's tokens were saved. The GPU cost covers labelling time only, not the
minutes the runtime spent downloading and loading the model.
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import fsspec
import pandas as pd
import pyarrow.parquet as pq
from tqdm import tqdm

from src.common.config import CLOUD_CONFIG_PATH, CONFIG_ENV_VAR, PROJECT_ROOT, Config, load_config
from src.common.paths import open_file, results_path
from src.llm.batch_state import BatchState, read_state, state_path
from src.llm.build_units import SOURCE_CALL, SOURCE_SEC
from src.llm.label_units import MODE_BATCH, MODE_LIVE, RUN_ID_TIME_FORMAT, label_files, labels_folder

RESULT_FILE = "llm_runs.csv"
PRICES_PATH = PROJECT_ROOT / "data_public" / "llm_prices.csv"

# ------------------------------------------------------------------ label files

# The only label columns this script loads. `evidence` is left out on
# purpose (see the module docstring), and so are the labels themselves, which
# a table about speed and cost has no use for.
LABEL_NUMBER_COLUMNS = ["error", "model", "prompt_tokens", "completion_tokens", "seconds"]
MODE_COLUMN = "mode"
MODES = {MODE_LIVE, MODE_BATCH}

# The two ways a label file can be named (label_units.part_file_name). The
# newer name holds the run id, which is the run's start time in UTC and 8
# random characters. The older name is only a counter.
RUN_FILE_NAME = re.compile(r"part-(?P<run_id>(?P<started>\d{8}T\d{6}Z)-[0-9a-f]{8})-\d{5}\.parquet")
OLD_FILE_NAME = re.compile(r"part-\d{5}\.parquet")
# The run id given to rows of an older file, which name no run.
NO_RUN = None

# The write-gap clock (write_gap_clock) calls a gap between two file writes
# a pause when it is longer than this many times the median gap. Every full
# file holds the same number of units (llm.labels_per_file) labelled at a
# steady speed, so real gaps sit close together: in the full call run 8 of
# 10 were within 5% of the 206-second median. The two real stops were 13 and
# 51 times the median. 5 lies far from both groups, so slow labelling is not
# thrown out and a stop is not counted as work.
PAUSE_GAP_MULTIPLE = 5
# The fewest gaps the write-gap clock needs before it trusts their median.
# The median is the "normal" gap only while pauses are a small minority. With
# a handful of files, one pause can be the median itself and would then count
# as work. Below this number the older-named files are left untimed.
MIN_GAPS_FOR_WRITE_GAP_CLOCK = 10

# The values of the clock_method column.
CLOCK_RUN_ID = "run start to last file write"
CLOCK_WRITE_GAPS = "gaps between file writes"
CLOCK_BATCH = "batch created to batch ended"

# The times OpenAI records when a batch stops, whatever the reason
# (label_units_batch.BATCH_TIME_FIELDS). A batch has exactly one of them.
BATCH_START_FIELD = "created_at"
BATCH_END_FIELDS = ["completed_at", "expired_at", "cancelled_at", "failed_at"]

# ------------------------------------------------------------------ units

SECONDS_PER_HOUR = 3600
TOKENS_PER_MILLION = 10**6
PER_THOUSAND_UNITS = 1000

# ------------------------------------------------------------------ prices

PRICE_COLUMNS = ["item", "applies_to", "value", "unit", "status", "quote", "url", "date_read", "note"]
# A price may be used if it was copied from the seller's page, or if the
# seller publishes none and we measured it ourselves. Anything else in the
# status column, "not verified" included, stops the script.
USABLE_PRICE_STATUSES = {"verified", "measured"}

LIVE_INPUT_PRICE = "live_input_usd_per_million_tokens"
LIVE_OUTPUT_PRICE = "live_output_usd_per_million_tokens"
BATCH_INPUT_PRICE = "batch_input_usd_per_million_tokens"
BATCH_OUTPUT_PRICE = "batch_output_usd_per_million_tokens"
COLAB_USD_PER_PURCHASE = "colab_usd_per_purchase"
COLAB_UNITS_PER_PURCHASE = "colab_compute_units_per_purchase"
L4_UNITS_PER_HOUR = "l4_compute_units_per_hour"
PRICE_ITEMS = [
    LIVE_INPUT_PRICE, LIVE_OUTPUT_PRICE, BATCH_INPUT_PRICE, BATCH_OUTPUT_PRICE,
    COLAB_USD_PER_PURCHASE, COLAB_UNITS_PER_PURCHASE, L4_UNITS_PER_HOUR,
]
# Which two prices each kind of API reply is billed at (input, output).
API_PRICE_ITEMS = {
    MODE_LIVE: (LIVE_INPUT_PRICE, LIVE_OUTPUT_PRICE),
    MODE_BATCH: (BATCH_INPUT_PRICE, BATCH_OUTPUT_PRICE),
}

# ------------------------------------------------------------------ the setups

# What the table says about how each setup was served. These are facts about
# how the full run was done, which the label files do not record. The call
# units were labelled by notebooks/label_calls_colab.ipynb, which starts vLLM
# on the runtime's one GPU and is saved with the runtime type L4.
API_SERVING = {MODE_LIVE: "OpenAI live API", MODE_BATCH: "OpenAI Batch API"}
API_CHART_LABEL = {MODE_LIVE: "live API", MODE_BATCH: "Batch API"}
API_HARDWARE = "OpenAI's servers"
GPU_SERVING = "vLLM"
GPU_HARDWARE = "one Colab L4 GPU"
GPU_CHART_LABEL = "vLLM on one L4"

RESULT_COLUMNS = [
    "config", "source", "model", "serving", "hardware", "concurrency",
    "n_units", "n_errors", "n_units_timed", "timed_hours", "docs_per_hour", "wall_hours",
    "clock_method", "n_pauses_dropped",
    "mean_prompt_tokens", "mean_completion_tokens", "output_tokens_per_second", "mean_request_seconds",
    "usd_total", "usd_per_1000_docs", "price_basis",
]


# ================================================================== prices


@dataclass(frozen=True)
class Price:
    """One usable row of data_public/llm_prices.csv."""

    value: float
    applies_to: str  # the model or machine the price is for
    status: str  # "verified" or "measured"
    date_read: str


def read_prices(path: Path = PRICES_PATH) -> dict[str, Price]:
    """Read the hand-filled price file and return its prices by item name.

    Stops unless every price this script needs is there exactly once with a
    usable status. A missing or unverified price is never replaced by a
    guess, because every cost in the table would then rest on that guess.
    """
    table = pd.read_csv(path, comment="#", dtype={"status": "string", "date_read": "string"})
    if list(table.columns) != PRICE_COLUMNS:
        raise ValueError(f"{path} has columns {list(table.columns)}, expected {PRICE_COLUMNS}")

    not_usable = table[~table["status"].isin(USABLE_PRICE_STATUSES)]
    if not not_usable.empty:
        found = [f"{row.item} ({row.status})" for row in not_usable.itertuples()]
        raise ValueError(
            f"{path} has prices that may not be used: {found}. Look each one up on the seller's own "
            f"pricing page, fill in its value, quote, url and date_read, and set its status to one of "
            f"{sorted(USABLE_PRICE_STATUSES)}. No table was written."
        )

    counts = table["item"].value_counts()
    wrong = {item: int(counts.get(item, 0)) for item in PRICE_ITEMS if counts.get(item, 0) != 1}
    if wrong:
        raise ValueError(f"{path} must hold each of these prices exactly once, but holds {wrong} (item to rows found)")
    if table["value"].isna().any() or (table["value"] <= 0).any():
        raise ValueError(f"{path} has a price that is empty, zero or negative")

    return {
        row.item: Price(float(row.value), row.applies_to, row.status, row.date_read)
        for row in table.itertuples()
    }


def api_cost_usd(prompt_tokens: int, completion_tokens: int, input_price: Price, output_price: Price) -> float:
    """Return what the tokens cost at prices quoted per million tokens."""
    return (prompt_tokens * input_price.value + completion_tokens * output_price.value) / TOKENS_PER_MILLION


def gpu_usd_per_hour(prices: dict[str, Price]) -> float:
    """Return what one hour of the Colab L4 costs.

    Colab sells "compute units" and charges a GPU some units an hour. So the
    hourly cost is the price of one unit (the purchase price divided by the
    units it buys) times the L4's units an hour.
    """
    usd_per_compute_unit = prices[COLAB_USD_PER_PURCHASE].value / prices[COLAB_UNITS_PER_PURCHASE].value
    return usd_per_compute_unit * prices[L4_UNITS_PER_HOUR].value


def check_price_is_for(price: Price, item: str, model: str) -> None:
    """Stop if a token price was looked up for another model than the one that wrote the labels."""
    if price.applies_to != model:
        raise ValueError(
            f"The labels were made by {model!r}, but the price {item} in {PRICES_PATH.name} is for "
            f"{price.applies_to!r}. Look up {model!r} on the pricing page and update the file."
        )


# ================================================================== label files


def run_of_file(path: str) -> tuple[str | None, datetime | None]:
    """Return the run id and start time in a label file's name, or NO_RUN twice for an older name.

    ".../part-20261125T113000Z-a1b2c3d4-00002.parquet" gives
    ("20261125T113000Z-a1b2c3d4", 25 Nov 2026 11:30:00 UTC). A name of
    neither kind stops the script, since it is not a file label_units.py
    wrote and nothing is known about what it holds.
    """
    name = path.rsplit("/", 1)[-1]
    match = RUN_FILE_NAME.fullmatch(name)
    if match is not None:
        started = datetime.strptime(match.group("started"), RUN_ID_TIME_FORMAT).replace(tzinfo=UTC)
        return match.group("run_id"), started
    if OLD_FILE_NAME.fullmatch(name) is None:
        raise ValueError(f"{path} is not named like a label file (part-<run id>-<number>.parquet or part-<number>.parquet)")
    return NO_RUN, NO_RUN


def written_at(path: str) -> datetime:
    """Return when a file was last written, on the clock of the place that stores it.

    fsspec gives this for a local file and for a bucket object alike. In the
    bucket it is the object's `updated` time, set by Google when the upload
    finished. A label file is written once and never changed, so `updated`
    equals the object's `timeCreated` and is the moment its labels were saved.
    """
    fs, fs_path = fsspec.core.url_to_fs(path)
    written = fs.modified(fs_path)
    if written.tzinfo is None:
        raise ValueError(f"The write time of {path} has no time zone, so it cannot be compared with a run's UTC start")
    return written


def read_label_numbers(path: str) -> pd.DataFrame:
    """Read the count, time and model columns of one label file, and nothing else.

    Parquet stores each column apart, so naming the columns means the bytes
    of `evidence` are never fetched from the bucket at all. The file's list
    of column names (its schema) is read first, to learn whether it has a
    `mode` column; the schema holds names and types, no values.
    """
    with open_file(path, "rb") as f:
        parquet = pq.ParquetFile(f)
        in_file = set(parquet.schema_arrow.names)
        missing = [column for column in LABEL_NUMBER_COLUMNS if column not in in_file]
        if missing:
            raise KeyError(f"{path} has no column {missing}; it is not a label file of label_units.py")
        columns = LABEL_NUMBER_COLUMNS + ([MODE_COLUMN] if MODE_COLUMN in in_file else [])
        return parquet.read(columns=columns).to_pandas()


def derive_mode(table: pd.DataFrame, path: str) -> pd.Series:
    """Return "live" or "batch" for every row of one label file, or stop.

    A file with a `mode` column says it outright. A file without one was
    saved before the Batch API path existed, so its rows are live (see the
    module docstring).

    Either way the answer is checked against `seconds`. label_units.label_unit
    gives a live reply the time it waited and a batch reply none (NaN). A
    row where the two disagree cannot be placed on one side honestly. It
    stops the script, because a wrong side would bill its tokens at the
    wrong price.
    """
    if MODE_COLUMN in table.columns:
        mode = table[MODE_COLUMN]
        unknown = ~mode.isin(MODES)
        if unknown.any():
            raise ValueError(f"{path}: {int(unknown.sum()):,} rows have a mode that is neither {sorted(MODES)}")
    else:
        mode = pd.Series(MODE_LIVE, index=table.index)

    has_seconds = table["seconds"].notna()
    disagree = (mode == MODE_LIVE) != has_seconds
    if disagree.any():
        how = f"mode column {'present' if MODE_COLUMN in table.columns else 'absent, so every row was taken as live'}"
        raise ValueError(
            f"{path}: for {int(disagree.sum()):,} rows the mode cannot be told ({how}). A live reply must "
            "have its waiting time in `seconds` and a batch reply must have none. No table was written."
        )
    return mode.astype("string")


def read_source_rows(cfg: Config, source: str) -> pd.DataFrame:
    """Read every label file of one source into one table of numbers, one row per saved label.

    Columns: file, run_id and run_started (empty for an older file name),
    written (when the row's file was saved), mode, is_error, model,
    prompt_tokens, completion_tokens and seconds.
    """
    folder = labels_folder(cfg, source)
    paths = label_files(folder)
    if not paths:
        raise FileNotFoundError(f"No label files in {folder}; label the {source} units first")

    parts = []
    run_ids: dict[str, str | None] = {}
    run_starts: dict[str, datetime | None] = {}
    writes: dict[str, datetime] = {}
    for path in tqdm(paths, desc=f"Reading {source} label files", unit="file"):
        table = read_label_numbers(path)
        parts.append(pd.DataFrame({
            "file": path,
            "mode": derive_mode(table, path),
            # Only whether there is an error is kept. The reason is text and
            # is dropped here, so no text column goes any further.
            "is_error": table["error"].notna(),
            "model": table["model"],
            "prompt_tokens": table["prompt_tokens"],
            "completion_tokens": table["completion_tokens"],
            "seconds": table["seconds"],
        }))
        run_ids[path], run_starts[path] = run_of_file(path)
        writes[path] = written_at(path)
    rows = pd.concat(parts, ignore_index=True)
    # What is known about a file holds for each of its rows.
    return rows.assign(
        run_id=rows["file"].map(run_ids), run_started=rows["file"].map(run_starts), written=rows["file"].map(writes))


def the_only_model(rows: pd.DataFrame, what: str) -> str:
    """Return the one model that made these labels, or stop. Two models cannot share one row of the table."""
    models = sorted(set(rows["model"]))
    if len(models) != 1:
        raise ValueError(f"The {what} labels name {len(models)} models ({models}); expected exactly one")
    return models[0]


# ================================================================== hours


Interval = tuple[datetime, datetime]


def union_hours(intervals: list[Interval]) -> float:
    """Return how many hours the intervals cover together, counting an overlap once.

    Sorted by start, each interval either begins inside the stretch built so
    far, and then can only push its end later, or begins after it, and then
    closes that stretch and opens a new one.
    """
    total_seconds = 0.0
    stretch_start, stretch_end = None, None
    for start, end in sorted(intervals):
        if stretch_end is None or start > stretch_end:
            if stretch_end is not None:
                total_seconds += (stretch_end - stretch_start).total_seconds()
            stretch_start, stretch_end = start, end
        else:
            stretch_end = max(stretch_end, end)
    if stretch_end is not None:
        total_seconds += (stretch_end - stretch_start).total_seconds()
    return total_seconds / SECONDS_PER_HOUR


def timed_live_runs(rows: pd.DataFrame) -> tuple[list[Interval], pd.DataFrame]:
    """Return the time each live run took, and the rows those runs saved.

    A run counts if its files carry a run id (so its start is known) and all
    its rows are live. A run that holds batch replies is a `collect` run,
    whose clock measures downloading, not labelling. A run's time is from
    its start to the last write of any of its files.

    A file written before its own run started would mean the two clocks
    (this computer's for the name, the bucket's for the write) disagree, or
    that the file was copied later. Neither gives a time to trust, so it
    stops the script.
    """
    intervals: list[Interval] = []
    timed_parts = []
    # groupby leaves out rows with no run id, which is what is wanted here.
    for run_id, run_rows in rows.groupby("run_id"):
        if (run_rows["mode"] != MODE_LIVE).any():
            continue
        started, last_write = run_rows["run_started"].iloc[0], run_rows["written"].max()
        if last_write < started:
            raise ValueError(f"Run {run_id} started at {started} but its last file was written at {last_write}")
        intervals.append((started, last_write))
        timed_parts.append(run_rows)
    timed = pd.concat(timed_parts) if timed_parts else rows.iloc[:0]
    return intervals, timed


@dataclass(frozen=True)
class Clock:
    """What was measured about a setup's speed: so many units in so many hours, and how."""

    n_units: int
    hours: float
    methods: tuple[str, ...]
    n_pauses_dropped: int = 0


def write_gap_clock(rows: pd.DataFrame) -> Clock:
    """Time the live files that name no run by the gaps between their writes.

    The files are put in the order they were written. Each file after the
    first took the time since the file before it was written, and labelled
    as many units as it has rows (see the module docstring). A gap above
    PAUSE_GAP_MULTIPLE times the median gap is a pause, and neither its time
    nor the file after it is counted.

    Only files whose rows are all live take part. A file that holds batch
    replies was written by `collect` and its write time says nothing about
    labelling. With fewer than MIN_GAPS_FOR_WRITE_GAP_CLOCK gaps nothing is
    timed, since a pause could not be told from work.
    """
    no_run = rows[rows["run_id"].isna()]
    if no_run.empty:
        return Clock(0, 0.0, ())
    files = no_run.groupby("file").agg(
        written=("written", "first"), n_units=("mode", "size"), all_live=("mode", lambda mode: (mode == MODE_LIVE).all()))
    files = files[files["all_live"]].sort_values(["written", "n_units"])
    gap_seconds = files["written"].diff().dt.total_seconds().iloc[1:]
    if len(gap_seconds) < MIN_GAPS_FOR_WRITE_GAP_CLOCK:
        return Clock(0, 0.0, ())
    is_pause = gap_seconds > PAUSE_GAP_MULTIPLE * gap_seconds.median()
    worked = gap_seconds[~is_pause]
    return Clock(
        n_units=int(files.loc[worked.index, "n_units"].sum()), hours=worked.sum() / SECONDS_PER_HOUR,
        methods=(CLOCK_WRITE_GAPS,), n_pauses_dropped=int(is_pause.sum()),
    )


def live_clock(rows: pd.DataFrame) -> Clock:
    """Return the clock of a live setup: its runs with a run id, plus its older-named files by write gaps.

    The two parts never share a file, since a file name has a run id or has
    none, so their units and hours are simply added. A part that timed
    nothing is not named in the method.
    """
    intervals, timed = timed_live_runs(rows)
    by_run = Clock(len(timed), union_hours(intervals), (CLOCK_RUN_ID,))
    by_gaps = write_gap_clock(rows)
    used = [clock for clock in (by_run, by_gaps) if clock.n_units]
    return Clock(
        n_units=sum(clock.n_units for clock in used), hours=sum(clock.hours for clock in used),
        methods=tuple(method for clock in used for method in clock.methods),
        n_pauses_dropped=by_gaps.n_pauses_dropped,
    )


def timed_batches(state: BatchState, path: str) -> tuple[list[Interval], int]:
    """Return the time each batch took at OpenAI, and how many replies those batches gave.

    Every batch must have been collected, or its replies are not yet among
    the saved labels and the row would describe half a job. A batch that
    gave no reply (OpenAI refused the file within seconds) labelled nothing
    and is left out.
    """
    intervals: list[Interval] = []
    n_replies = 0
    for record in state.batches:
        if record.outcome is None:
            raise ValueError(
                f"Batch {record.batch_id} in {path} is not collected yet. Run "
                "`python -m src.llm.label_units_batch collect --source sec` first. No table was written."
            )
        if record.outcome["n_replies"] == 0:
            continue
        times = record.outcome["times"]
        ends = [times[field] for field in BATCH_END_FIELDS if field in times]
        if BATCH_START_FIELD not in times or len(ends) != 1:
            raise ValueError(f"Batch {record.batch_id} in {path} has times {sorted(times)}; expected "
                             f"{BATCH_START_FIELD} and exactly one of {BATCH_END_FIELDS}")
        # OpenAI gives times as seconds since 1 January 1970, UTC.
        intervals.append((datetime.fromtimestamp(times[BATCH_START_FIELD], UTC), datetime.fromtimestamp(ends[0], UTC)))
        n_replies += record.outcome["n_replies"]
    return intervals, n_replies


# ================================================================== the table


def check_has_a_clock(clock: Clock, label: str, n_labels: int) -> None:
    """Stop if nothing about a setup's speed was measured. No speed is made up in its place."""
    if clock.n_units == 0 or clock.hours <= 0:
        raise ValueError(
            f"The setup {label!r} has {n_labels:,} labels but none with a clock: no live run whose files carry "
            "a run id, too few older-named live files to time by their write gaps, or no batch with replies. Its speed cannot be measured."
        )


def wall_hours(n_units: int, clock: Clock) -> float:
    """Return the hours all `n_units` took: the measured hours, scaled up if some units had no clock.

    The units without a clock (say, the first file of the write-gap clock)
    were labelled by the same setup, so they are given the measured speed.
    When the clock covers every unit, or more (the Batch API's replies that
    were retried live), the measured hours stand as they are.
    """
    if clock.n_units >= n_units:
        return clock.hours
    return n_units / (clock.n_units / clock.hours)


def setup_row(
    *, label: str, source: str, rows: pd.DataFrame, serving: str, hardware: str, concurrency: int | None,
    clock: Clock, usd_total: float, price_basis: str,
) -> dict:
    """Build one row of the table from a setup's label rows, its clock and its cost."""
    docs_per_hour = clock.n_units / clock.hours
    mean_completion_tokens = rows["completion_tokens"].mean()
    return {
        "config": label,
        "source": source,
        "model": the_only_model(rows, label),
        "serving": serving,
        "hardware": hardware,
        "concurrency": concurrency,
        "n_units": len(rows),
        "n_errors": int(rows["is_error"].sum()),
        "n_units_timed": clock.n_units,
        "timed_hours": clock.hours,
        "docs_per_hour": docs_per_hour,
        "wall_hours": wall_hours(len(rows), clock),
        "clock_method": " + ".join(clock.methods),
        "n_pauses_dropped": clock.n_pauses_dropped,
        "mean_prompt_tokens": rows["prompt_tokens"].mean(),
        "mean_completion_tokens": mean_completion_tokens,
        "output_tokens_per_second": docs_per_hour * mean_completion_tokens / SECONDS_PER_HOUR,
        # Empty for the Batch API, whose rows have no `seconds` (mean of nothing is NaN).
        "mean_request_seconds": rows["seconds"].mean(),
        "usd_total": usd_total,
        "usd_per_1000_docs": usd_total / len(rows) * PER_THOUSAND_UNITS,
        "price_basis": price_basis,
    }


def api_row(
    rows: pd.DataFrame, mode: str, prices: dict[str, Price], *,
    concurrency: int | None, clock: Clock,
) -> dict:
    """Build the row of one hosted setup: the SEC labels whose reply came the given way."""
    of_mode = rows[rows["mode"] == mode]
    if of_mode.empty:
        raise ValueError(f"No SEC label came through the {API_SERVING[mode]}; the table needs all three setups")
    model = the_only_model(of_mode, f"SEC {mode}")
    check_has_a_clock(clock, f"{model}, {API_CHART_LABEL[mode]}", len(of_mode))
    input_item, output_item = API_PRICE_ITEMS[mode]
    input_price, output_price = prices[input_item], prices[output_item]
    check_price_is_for(input_price, input_item, model)
    check_price_is_for(output_price, output_item, model)
    usd_total = api_cost_usd(
        int(of_mode["prompt_tokens"].sum()), int(of_mode["completion_tokens"].sum()), input_price, output_price)
    return setup_row(
        label=f"{model}, {API_CHART_LABEL[mode]}", source=SOURCE_SEC, rows=of_mode,
        serving=API_SERVING[mode], hardware=API_HARDWARE, concurrency=concurrency,
        clock=clock, usd_total=usd_total,
        price_basis=(
            f"OpenAI list prices read {input_price.date_read}: US${input_price.value:g} per 1M input tokens and "
            f"US${output_price.value:g} per 1M output tokens ({API_SERVING[mode]}). Every prompt token priced as "
            "plain input, since cached tokens were not recorded. Tokens of each unit's last reply only. "
            "An estimate from list prices, not the invoice."
        ),
    )


def gpu_row(rows: pd.DataFrame, prices: dict[str, Price], *, concurrency: int) -> dict:
    """Build the row of our own model on the Colab GPU: the call labels."""
    if (rows["mode"] != MODE_LIVE).any():
        # label_units_batch.py refuses call units, so this would mean the
        # files are not what this script takes them for.
        raise ValueError("Some call labels are marked as Batch API replies, which call units can never be")
    # The model's name on Hugging Face is "organisation/model"; the chart shows the model part.
    label = f"{the_only_model(rows, 'call').rsplit('/', 1)[-1]}, {GPU_CHART_LABEL}"
    clock = live_clock(rows)
    check_has_a_clock(clock, label, len(rows))
    usd_per_hour = gpu_usd_per_hour(prices)
    purchase, units, rate = prices[COLAB_USD_PER_PURCHASE], prices[COLAB_UNITS_PER_PURCHASE], prices[L4_UNITS_PER_HOUR]
    return setup_row(
        label=label, source=SOURCE_CALL, rows=rows,
        serving=GPU_SERVING, hardware=GPU_HARDWARE, concurrency=concurrency,
        # The GPU is paid by the hour, so its cost is the hours all the units took.
        clock=clock, usd_total=wall_hours(len(rows), clock) * usd_per_hour,
        price_basis=(
            f"{purchase.applies_to} at US${purchase.value:g} for {units.value:g} compute units (read "
            f"{purchase.date_read}); L4 at {rate.value:g} compute units an hour ({rate.status} {rate.date_read}). "
            f"That is US${usd_per_hour:.4f} an hour. Labelling hours only, not the time to download and load the model."
        ),
    )


def runs_table(cfg: Config, prices: dict[str, Price]) -> pd.DataFrame:
    """Build the three rows of results/llm_runs.csv from the saved labels under cfg.data_root."""
    sec_rows = read_source_rows(cfg, SOURCE_SEC)
    call_rows = read_source_rows(cfg, SOURCE_CALL)

    path = state_path(cfg, SOURCE_SEC)
    state = read_state(path)
    if state is None:
        raise FileNotFoundError(f"{path} does not exist, so no batch was ever submitted and the Batch API row has no data")
    batch_intervals, n_batch_replies = timed_batches(state, path)
    n_batch_rows = int((sec_rows["mode"] == MODE_BATCH).sum())
    if n_batch_rows > n_batch_replies:
        raise ValueError(
            f"{n_batch_rows:,} SEC labels are marked as Batch API replies, but the batches in {path} gave only "
            f"{n_batch_replies:,} replies. The label files and the state file do not describe the same run."
        )

    sec, call = cfg.llm.labeller(SOURCE_SEC), cfg.llm.labeller(SOURCE_CALL)
    table = pd.DataFrame([
        api_row(sec_rows, MODE_LIVE, prices, concurrency=sec.max_concurrent_requests,
                clock=live_clock(sec_rows)),
        # OpenAI decides how many batch requests it runs at once, so there is no number of ours to report.
        api_row(sec_rows, MODE_BATCH, prices, concurrency=None,
                clock=Clock(n_batch_replies, union_hours(batch_intervals), (CLOCK_BATCH,))),
        gpu_row(call_rows, prices, concurrency=call.max_concurrent_requests),
    ], columns=RESULT_COLUMNS)
    # Int64 is pandas' whole-number type that allows an empty value, so the
    # Batch API's empty concurrency does not turn 7 into 7.0 in the file.
    return table.astype({"concurrency": "Int64"})


def check_is_cloud_run(cfg: Config) -> None:
    """Stop unless the loaded config is the cloud run's.

    The table states that the call units ran on vLLM on a Colab L4 and that
    some SEC units went through the Batch API. Both are true of the full
    cloud run only. The trial labelled its call units with Ollama on the
    laptop, so the same rows built from trial labels would be false.
    """
    if results_path(cfg) != results_path(load_config(CLOUD_CONFIG_PATH)):
        raise ValueError(f"llm_runs describes the cloud run only. Rerun with {CONFIG_ENV_VAR}={CLOUD_CONFIG_PATH}; "
                         "no table was written.")


def main() -> None:
    cfg = load_config()
    check_is_cloud_run(cfg)
    # Prices first. A price that cannot be used stops the run before a single file is read.
    prices = read_prices()
    table = runs_table(cfg, prices)

    results = results_path(cfg)
    results.mkdir(parents=True, exist_ok=True)
    table.to_csv(results / RESULT_FILE, index=False)

    print(f"{len(table)} setups written to {results / RESULT_FILE}")
    print(table.drop(columns="price_basis").round(4).T.to_string(header=False))
    print("Units a second: " + ", ".join(
        f"{row.config} {row.docs_per_hour / SECONDS_PER_HOUR:.2f}" for row in table.itertuples()))
    # A rougher speed to compare by eye. If every place was busy the whole
    # time, units a second would be the places divided by the seconds one
    # request took. Not saved, because the number of places changed between
    # the SEC runs (see the module docstring).
    live = table.dropna(subset=["concurrency", "mean_request_seconds"])
    print("Units a second if every request place was always busy: " + ", ".join(
        f"{row.config} {row.concurrency / row.mean_request_seconds:.2f}" for row in live.itertuples()))
    untimed = table["n_units"] - table["n_units_timed"]
    print("Units with no clock (a first file, a file after a pause, or live retries inside a collect run): "
          + ", ".join(f"{row.config} {max(gap, 0):,}" for row, gap in zip(table.itertuples(), untimed)))


if __name__ == "__main__":
    main()
