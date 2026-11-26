"""Checks the labelling speed and cost table on made-up label files, a made-up batch record and made-up prices.

Nothing here reads the bucket or data/. Every label file is written into a
test folder, with its write time set by hand so the hours are known exactly.
"""

import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from src.analysis import llm_runs
from src.analysis.llm_runs import (
    PRICE_COLUMNS,
    PRICE_ITEMS,
    RESULT_COLUMNS,
    Price,
    api_cost_usd,
    check_is_cloud_run,
    derive_mode,
    gpu_usd_per_hour,
    read_label_numbers,
    read_prices,
    run_of_file,
    runs_table,
    timed_batches,
    union_hours,
    wall_hours,
    write_gap_clock,
)
from src.common.config import PROJECT_ROOT, Config, load_config
from src.llm.batch_state import BatchRecord, BatchState, state_path, write_state
from src.llm.label_units import LABEL_COLUMN_TYPES, LABEL_COLUMNS, MODE_BATCH, MODE_LIVE, labels_folder

TRIAL = load_config(PROJECT_ROOT / "config" / "trial.yaml")
HOSTED_MODEL = "gpt-6-luna"
OWN_MODEL = "Qwen/Qwen3-8B"
# A sentence that stands for licensed call text. No test may find it in what the script loads or writes.
SECRET_EVIDENCE = "MADE-UP LICENSED SENTENCE"
PROMPT_TOKENS, COMPLETION_TOKENS = 1000, 100


def config(tmp_path: Path) -> Config:
    """The trial config with data_root moved to a test folder."""
    return replace(TRIAL, data_root=str(tmp_path))


def utc(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=UTC)


def write_labels(
    cfg: Config, source: str, name: str, modes: list[str], written: datetime, *,
    model: str, with_mode_column: bool = True, seconds: list[float | None] | None = None,
) -> str:
    """Write one made-up label file with a row per entry of `modes`, and set the time it was written.

    Unless `seconds` says otherwise, a live row waited 2 seconds and a batch
    row has no time, as label_units.py saves them.
    """
    if seconds is None:
        seconds = [2.0 if mode == MODE_LIVE else None for mode in modes]
    rows = pd.DataFrame({
        "unit_id": [f"{name}-{i}" for i in range(len(modes))],
        "evidence": SECRET_EVIDENCE, "stage": "using", "use_type": "product", "evidence_in_text": True,
        "error": None, "attempts": 1, "prompt_version": "v1", "model": model,
        "prompt_tokens": PROMPT_TOKENS, "completion_tokens": COMPLETION_TOKENS,
        "seconds": seconds, "mode": modes,
    }, columns=LABEL_COLUMNS).astype(LABEL_COLUMN_TYPES)
    if not with_mode_column:
        rows = rows.drop(columns="mode")
    folder = Path(labels_folder(cfg, source))
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    rows.to_parquet(path, index=False)
    os.utime(path, (written.timestamp(), written.timestamp()))
    return str(path)


def batch_record(batch_id: str, n_replies: int, times: dict[str, datetime] | None) -> BatchRecord:
    """A made-up line of the state file; `times` None means the batch is not collected yet."""
    outcome = None if times is None else {
        "status": "completed", "n_requests": n_replies, "n_replies": n_replies, "n_without_reply": 0,
        "problems": {}, "times": {name: int(when.timestamp()) for name, when in times.items()},
    }
    return BatchRecord(batch_id, "file-1", [], "2026-11-25T12:00:00+00:00", None, outcome)


def write_batches(cfg: Config, *records: BatchRecord) -> None:
    write_state(BatchState("v1", HOSTED_MODEL, list(records)), state_path(cfg, "sec"))


def full_run(tmp_path: Path) -> Config:
    """A small copy of the full run: three live SEC runs, one collected batch and one call run.

    SEC, live:
    - an older file with no `mode` column and no run id in its name (2 units, no clock);
    - run A from 10:00, files written at 10:30 and 11:00 (4 units);
    - run B from 10:30, file written at 11:30 (2 units). A and B overlap,
      so together they cover 10:00 to 11:30: 6 units in 1.5 hours.
    SEC, batch:
    - one batch from 12:00 to 16:00 that gave 4 replies. `collect` saved 3
      of them as batch rows and retried the fourth live (run C);
    - one batch OpenAI refused, with no reply.
    Call: run D from 00:00, file written at 02:00 (4 units in 2 hours).
    """
    cfg = config(tmp_path)
    write_labels(cfg, "sec", "part-00000.parquet", [MODE_LIVE] * 2, utc(24, 9), model=HOSTED_MODEL,
                 with_mode_column=False)
    write_labels(cfg, "sec", "part-20261125T100000Z-aaaaaaaa-00000.parquet", [MODE_LIVE] * 2, utc(25, 10, 30),
                 model=HOSTED_MODEL)
    write_labels(cfg, "sec", "part-20261125T100000Z-aaaaaaaa-00001.parquet", [MODE_LIVE] * 2, utc(25, 11),
                 model=HOSTED_MODEL)
    write_labels(cfg, "sec", "part-20261125T103000Z-bbbbbbbb-00000.parquet", [MODE_LIVE] * 2, utc(25, 11, 30),
                 model=HOSTED_MODEL)
    write_labels(cfg, "sec", "part-20261125T200000Z-cccccccc-00000.parquet", [MODE_BATCH] * 3 + [MODE_LIVE],
                 utc(25, 20, 1), model=HOSTED_MODEL)
    write_batches(
        cfg,
        batch_record("batch-1", 4, {"created_at": utc(25, 12), "in_progress_at": utc(25, 12, 5),
                                    "completed_at": utc(25, 16)}),
        batch_record("batch-refused", 0, {"created_at": utc(25, 12), "failed_at": utc(25, 12, 1)}),
    )
    write_labels(cfg, "call", "part-20261126T000000Z-dddddddd-00000.parquet", [MODE_LIVE] * 4, utc(26, 2),
                 model=OWN_MODEL)
    return cfg


def price(value: float, applies_to: str = HOSTED_MODEL) -> Price:
    return Price(value, applies_to, "verified", "2026-11-26")


# Round made-up prices. One Colab purchase of US$10 buys 100 compute units
# and the L4 uses 2 an hour, so an hour of the L4 costs US$0.20.
PRICES = {
    llm_runs.LIVE_INPUT_PRICE: price(1.0), llm_runs.LIVE_OUTPUT_PRICE: price(2.0),
    llm_runs.BATCH_INPUT_PRICE: price(0.5), llm_runs.BATCH_OUTPUT_PRICE: price(1.0),
    llm_runs.COLAB_USD_PER_PURCHASE: price(10.0, "Colab Pro"),
    llm_runs.COLAB_UNITS_PER_PURCHASE: price(100.0, "Colab Pro"),
    llm_runs.L4_UNITS_PER_HOUR: Price(2.0, "Colab L4 GPU", "measured", "2026-11-24"),
}


# ------------------------------------------------------------------ the table


def test_the_table_has_one_row_per_setup_with_its_measured_speed_and_cost(tmp_path: Path) -> None:
    table = runs_table(full_run(tmp_path), PRICES)
    assert list(table.columns) == RESULT_COLUMNS
    live, batch, gpu = (row for _, row in table.iterrows())

    assert live["config"] == "gpt-6-luna, live API"
    # 2 older-file units + 4 of run A + 2 of run B + the 1 live retry inside the collect run.
    assert live["n_units"] == 9
    # Only runs A and B have a clock: 6 units from 10:00 to 11:30, their overlap counted once.
    assert live["n_units_timed"] == 6
    assert live["timed_hours"] == pytest.approx(1.5)
    assert live["docs_per_hour"] == pytest.approx(4.0)
    # The 3 units with no clock are given the measured speed: 9 units at 4 an hour.
    assert live["wall_hours"] == pytest.approx(9 / 4.0)
    assert (live["clock_method"], live["n_pauses_dropped"]) == (llm_runs.CLOCK_RUN_ID, 0)
    assert live["output_tokens_per_second"] == pytest.approx(4.0 * COMPLETION_TOKENS / 3600)
    assert live["mean_request_seconds"] == pytest.approx(2.0)
    # 9 units x (1,000 prompt tokens at $1 + 100 completion tokens at $2, per million tokens).
    assert live["usd_total"] == pytest.approx(9 * (1000 * 1.0 + 100 * 2.0) / 1e6)
    assert live["usd_per_1000_docs"] == pytest.approx(1.2)
    assert live["concurrency"] == TRIAL.llm.labeller("sec").max_concurrent_requests

    assert batch["config"] == "gpt-6-luna, Batch API"
    assert batch["n_units"] == 3
    # The batch gave 4 replies between 12:00 and 16:00; the refused batch counts for nothing.
    assert batch["n_units_timed"] == 4
    assert batch["timed_hours"] == batch["wall_hours"] == pytest.approx(4.0)
    assert batch["docs_per_hour"] == pytest.approx(1.0)
    assert batch["clock_method"] == llm_runs.CLOCK_BATCH
    assert batch["usd_per_1000_docs"] == pytest.approx(0.6)  # half the live prices
    assert pd.isna(batch["concurrency"]) and pd.isna(batch["mean_request_seconds"])

    assert gpu["config"] == "Qwen3-8B, vLLM on one L4"
    assert (gpu["model"], gpu["source"], gpu["n_units"], gpu["n_units_timed"]) == (OWN_MODEL, "call", 4, 4)
    assert gpu["timed_hours"] == gpu["wall_hours"] == pytest.approx(2.0)
    assert gpu["docs_per_hour"] == pytest.approx(2.0)
    # 2 hours at US$0.20 an hour, for 4 units.
    assert gpu["usd_total"] == pytest.approx(0.40)
    assert gpu["usd_per_1000_docs"] == pytest.approx(100.0)
    assert (table["n_errors"] == 0).all()


def test_errors_are_counted_without_keeping_their_text(tmp_path: Path) -> None:
    cfg = full_run(tmp_path)
    path = Path(labels_folder(cfg, "call")) / "part-20261126T000000Z-dddddddd-00000.parquet"
    labels = pd.read_parquet(path)
    labels.loc[0, "error"] = "ValueError: made-up reason"
    labels.to_parquet(path, index=False)
    os.utime(path, (utc(26, 2).timestamp(), utc(26, 2).timestamp()))
    table = runs_table(cfg, PRICES)
    assert list(table["n_errors"]) == [0, 0, 1]
    assert "made-up reason" not in table.to_csv()


# ------------------------------------------------------------------ the licence rule


def test_the_evidence_column_is_never_loaded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = full_run(tmp_path)
    asked_for: list[list[str] | None] = []
    real_read = llm_runs.pq.ParquetFile.read

    def spying_read(self, *args, columns=None, **kwargs):
        asked_for.append(columns)
        return real_read(self, *args, columns=columns, **kwargs)

    monkeypatch.setattr(llm_runs.pq.ParquetFile, "read", spying_read)
    # Any other way of reading a label file would load every column.
    monkeypatch.setattr(pd, "read_parquet", lambda *args, **kwargs: pytest.fail("a label file was read whole"))
    table = runs_table(cfg, PRICES)

    assert len(asked_for) == 6  # the six label files of full_run
    for columns in asked_for:
        assert columns is not None, "a read with no column list loads every column"
        assert set(columns) <= {*llm_runs.LABEL_NUMBER_COLUMNS, llm_runs.MODE_COLUMN}
    assert "evidence" not in llm_runs.LABEL_NUMBER_COLUMNS
    assert SECRET_EVIDENCE not in table.to_csv()


def test_one_label_file_is_read_as_numbers_only(tmp_path: Path) -> None:
    path = write_labels(config(tmp_path), "call", "part-00000.parquet", [MODE_LIVE], utc(24, 9), model=OWN_MODEL)
    numbers = read_label_numbers(path)
    assert set(numbers.columns) == {*llm_runs.LABEL_NUMBER_COLUMNS, llm_runs.MODE_COLUMN}


# ------------------------------------------------------------------ live or batch


def test_a_file_without_a_mode_column_is_live(tmp_path: Path) -> None:
    path = write_labels(config(tmp_path), "sec", "part-00000.parquet", [MODE_LIVE] * 2, utc(24, 9),
                        model=HOSTED_MODEL, with_mode_column=False)
    assert list(derive_mode(read_label_numbers(path), path)) == [MODE_LIVE, MODE_LIVE]


def test_a_file_without_a_mode_column_whose_rows_have_no_seconds_stops_the_script(tmp_path: Path) -> None:
    # No waiting time is the mark of a batch reply, so "live" cannot be right for the second row.
    path = write_labels(config(tmp_path), "sec", "part-00000.parquet", [MODE_LIVE] * 2, utc(24, 9),
                        model=HOSTED_MODEL, with_mode_column=False, seconds=[2.0, None])
    with pytest.raises(ValueError, match="for 1 rows the mode cannot be told"):
        derive_mode(read_label_numbers(path), path)


@pytest.mark.parametrize(("mode", "seconds"), [(MODE_LIVE, None), (MODE_BATCH, 2.0)])
def test_a_mode_that_disagrees_with_seconds_stops_the_script(tmp_path: Path, mode: str, seconds: float | None) -> None:
    path = write_labels(config(tmp_path), "sec", "part-00000.parquet", [mode], utc(24, 9),
                        model=HOSTED_MODEL, seconds=[seconds])
    with pytest.raises(ValueError, match="mode cannot be told"):
        derive_mode(read_label_numbers(path), path)


def test_an_unknown_mode_stops_the_script() -> None:
    table = pd.DataFrame({"seconds": [2.0], "mode": ["flex"]})
    with pytest.raises(ValueError, match="neither"):
        derive_mode(table, "made-up.parquet")


def test_call_labels_marked_as_batch_replies_stop_the_script(tmp_path: Path) -> None:
    cfg = full_run(tmp_path)
    write_labels(cfg, "call", "part-20261126T030000Z-eeeeeeee-00000.parquet", [MODE_BATCH], utc(26, 4),
                 model=OWN_MODEL)
    with pytest.raises(ValueError, match="call units can never be"):
        runs_table(cfg, PRICES)


# ------------------------------------------------------------------ hours


def write_older_named_run(cfg: Config, source: str, gaps_seconds: list[float], model: str, n_rows: int = 5) -> None:
    """Write part-00000, part-00001, ... with `n_rows` live rows each, the given seconds apart."""
    written = utc(25, 0)
    for number, gap in enumerate([0.0, *gaps_seconds]):
        written += timedelta(seconds=gap)
        write_labels(cfg, source, f"part-{number:05d}.parquet", [MODE_LIVE] * n_rows, written, model=model,
                     with_mode_column=False)


def test_older_named_files_are_timed_by_the_gaps_between_their_writes(tmp_path: Path) -> None:
    cfg = config(tmp_path)
    # 13 files: 10 gaps of 200 seconds, then two stops (3 hours and 45 minutes) and their files.
    write_older_named_run(cfg, "call", [200.0] * 5 + [10_800.0] + [200.0] * 3 + [2_700.0] + [200.0] * 2, OWN_MODEL)
    clock = write_gap_clock(llm_runs.read_source_rows(cfg, "call"))
    # The first file and the file after each stop have no clock: 10 of the 13 files, 5 units each.
    assert (clock.n_units, clock.n_pauses_dropped) == (50, 2)
    assert clock.hours == pytest.approx(10 * 200 / 3600)
    assert clock.methods == (llm_runs.CLOCK_WRITE_GAPS,)
    # All 65 units at the measured 50 units per 2,000 seconds.
    assert wall_hours(65, clock) == pytest.approx(65 * 40 / 3600)


def test_the_call_row_uses_the_write_gap_clock_when_its_files_name_no_run(tmp_path: Path) -> None:
    cfg = full_run(tmp_path)
    for path in Path(labels_folder(cfg, "call")).glob("*.parquet"):
        path.unlink()
    write_older_named_run(cfg, "call", [200.0] * 6 + [10_800.0] + [200.0] * 5, OWN_MODEL)
    gpu = runs_table(cfg, PRICES).iloc[2]
    # 13 files of 5 units; 11 gaps of 200 seconds are work, one gap is a stop.
    assert (gpu["n_units"], gpu["n_units_timed"], gpu["n_pauses_dropped"]) == (65, 55, 1)
    assert gpu["clock_method"] == llm_runs.CLOCK_WRITE_GAPS
    assert gpu["docs_per_hour"] == pytest.approx(5 / 200 * 3600)
    assert gpu["timed_hours"] == pytest.approx(11 * 200 / 3600)
    assert gpu["wall_hours"] == pytest.approx(13 * 200 / 3600)
    # The GPU is paid for the hours all 65 units took, at US$0.20 an hour.
    assert gpu["usd_total"] == pytest.approx(13 * 200 / 3600 * 0.20)
    assert gpu["usd_per_1000_docs"] == pytest.approx(13 * 200 / 3600 * 0.20 / 65 * 1000)


def test_a_setup_can_mix_run_id_files_and_older_named_files(tmp_path: Path) -> None:
    cfg = full_run(tmp_path)
    Path(labels_folder(cfg, "sec"), "part-00000.parquet").unlink()
    write_older_named_run(cfg, "sec", [360.0] * 10, HOSTED_MODEL, n_rows=2)
    live = runs_table(cfg, PRICES).iloc[0]
    # Runs A and B as before (6 units, 1.5 hours) plus 10 older files after the first (20 units, 1 hour).
    assert (live["n_units_timed"], live["timed_hours"]) == (26, pytest.approx(2.5))
    assert live["clock_method"] == f"{llm_runs.CLOCK_RUN_ID} + {llm_runs.CLOCK_WRITE_GAPS}"


def test_too_few_older_named_files_are_not_timed(tmp_path: Path) -> None:
    cfg = config(tmp_path)
    # Three gaps cannot say which of them is normal: the long one could be the median's neighbour.
    write_older_named_run(cfg, "call", [200.0, 10_800.0, 200.0], OWN_MODEL)
    assert write_gap_clock(llm_runs.read_source_rows(cfg, "call")).n_units == 0


def test_run_of_file_reads_the_start_time_from_the_name() -> None:
    assert run_of_file("gs://bucket/labels/sec/part-20261125T113000Z-a1b2c3d4-00002.parquet") == (
        "20261125T113000Z-a1b2c3d4", utc(25, 11, 30))
    assert run_of_file("labels/sec/part-00007.parquet") == (None, None)
    with pytest.raises(ValueError, match="not named like a label file"):
        run_of_file("labels/sec/copy of part-00007.parquet")


def test_union_hours_counts_an_overlap_once_and_leaves_gaps_out() -> None:
    assert union_hours([]) == 0
    # 10:00 to 11:30 (two overlapping runs) and 20:00 to 20:30: 2 hours, not the 2.5 of a plain sum.
    intervals = [(utc(25, 10, 30), utc(25, 11, 30)), (utc(25, 20), utc(25, 20, 30)), (utc(25, 10), utc(25, 11))]
    assert union_hours(intervals) == pytest.approx(2.0)


def test_live_labels_with_no_clock_at_all_stop_the_script(tmp_path: Path) -> None:
    cfg = full_run(tmp_path)
    for path in Path(labels_folder(cfg, "call")).glob("*.parquet"):
        path.unlink()
    write_labels(cfg, "call", "part-00000.parquet", [MODE_LIVE] * 2, utc(24, 9), model=OWN_MODEL)
    with pytest.raises(ValueError, match="none with a clock"):
        runs_table(cfg, PRICES)


def test_a_file_written_before_its_run_started_stops_the_script(tmp_path: Path) -> None:
    cfg = full_run(tmp_path)
    write_labels(cfg, "call", "part-20261126T050000Z-ffffffff-00000.parquet", [MODE_LIVE], utc(26, 4),
                 model=OWN_MODEL)
    with pytest.raises(ValueError, match="its last file was written"):
        runs_table(cfg, PRICES)


def test_a_batch_not_yet_collected_stops_the_script() -> None:
    state = BatchState("v1", HOSTED_MODEL, [batch_record("batch-running", 0, None)])
    with pytest.raises(ValueError, match="not collected yet"):
        timed_batches(state, "sec_batches.json")


def test_a_cancelled_batch_is_timed_to_the_moment_it_was_cancelled() -> None:
    state = BatchState("v1", HOSTED_MODEL, [
        batch_record("batch-cancelled", 5, {"created_at": utc(25, 12), "cancelled_at": utc(25, 14)})])
    intervals, n_replies = timed_batches(state, "sec_batches.json")
    assert (union_hours(intervals), n_replies) == (pytest.approx(2.0), 5)


def test_more_batch_labels_than_batch_replies_stop_the_script(tmp_path: Path) -> None:
    cfg = full_run(tmp_path)
    write_batches(cfg, batch_record("batch-1", 2, {"created_at": utc(25, 12), "completed_at": utc(25, 16)}))
    with pytest.raises(ValueError, match="do not describe the same run"):
        runs_table(cfg, PRICES)


# ------------------------------------------------------------------ prices


def test_price_arithmetic() -> None:
    # 2 million prompt tokens at $0.10 and 1 million completion tokens at $0.50 per million.
    assert api_cost_usd(2_000_000, 1_000_000, price(0.10), price(0.50)) == pytest.approx(0.70)
    # US$10 for 100 compute units is US$0.10 a unit; 2 units an hour is US$0.20 an hour.
    assert gpu_usd_per_hour(PRICES) == pytest.approx(0.20)


def write_prices(path: Path, **changes: str) -> Path:
    """Write a complete made-up price file, then overwrite the status of the items named in `changes`."""
    rows = pd.DataFrame({"item": PRICE_ITEMS, "applies_to": HOSTED_MODEL, "value": 1.0, "unit": "US$",
                         "status": "verified", "quote": "a quote", "url": "https://example.com",
                         "date_read": "2026-11-26", "note": ""}, columns=PRICE_COLUMNS)
    for item, status in changes.items():
        rows.loc[rows["item"] == item, "status"] = status
    path.write_text("# a comment line, as in the real file\n" + rows.to_csv(index=False))
    return path


def test_a_price_marked_not_verified_stops_the_script(tmp_path: Path) -> None:
    path = write_prices(tmp_path / "prices.csv", **{llm_runs.L4_UNITS_PER_HOUR: "not verified"})
    with pytest.raises(ValueError, match=r"l4_compute_units_per_hour \(not verified\)"):
        read_prices(path)


def test_a_missing_price_stops_the_script(tmp_path: Path) -> None:
    path = write_prices(tmp_path / "prices.csv")
    lines = [line for line in path.read_text().splitlines() if not line.startswith(llm_runs.BATCH_INPUT_PRICE)]
    path.write_text("\n".join(lines) + "\n")
    with pytest.raises(ValueError, match="exactly once"):
        read_prices(path)


def test_a_price_for_another_model_stops_the_script(tmp_path: Path) -> None:
    cfg = full_run(tmp_path)
    prices = {**PRICES, llm_runs.LIVE_INPUT_PRICE: price(1.0, applies_to="gpt-6-luna-pro")}
    with pytest.raises(ValueError, match="is for 'gpt-6-luna-pro'"):
        runs_table(cfg, prices)


def test_the_hand_filled_price_file_holds_every_price_with_its_source() -> None:
    prices = read_prices()
    assert set(prices) == set(PRICE_ITEMS)
    table = pd.read_csv(llm_runs.PRICES_PATH, comment="#")
    # A price copied from a page must say which page and quote it; "measured" has no page to quote.
    verified = table[table["status"] == "verified"]
    assert verified["quote"].notna().all() and verified["url"].str.startswith("https://").all()
    assert table["date_read"].notna().all()


# ------------------------------------------------------------------ which run


def test_the_trial_config_is_refused() -> None:
    with pytest.raises(ValueError, match="cloud run only"):
        check_is_cloud_run(TRIAL)
    check_is_cloud_run(load_config(PROJECT_ROOT / "config" / "cloud.yaml"))
