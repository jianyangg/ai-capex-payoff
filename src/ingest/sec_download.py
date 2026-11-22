"""Download the main document of every listed SEC filing (Step 7 of the execution plan).

Run with:  python -m src.ingest.sec_download            (everything still missing)
           python -m src.ingest.sec_download --limit 50 (a timing test)

It reads <data_root>/raw/sec_filing_list.parquet (written by sec_index.py)
and writes, under <data_root>/raw/:

- sec/year=YYYY/part-NNNNN.parquet  the filings, 500 per file ("shard"),
                                    grouped by the year they were filed;
- sec_failed.csv                    the filings that could not be downloaded;
- sec_download_stats.json           speed and size of this run, and what
                                    they imply for the full study.

How the work is split: a few threads download, and the main thread alone
writes files. Downloading is mostly waiting for the network, so threads
help even though Python runs one thread at a time. Having a single writer
means no two threads can ever write the same shard, so the writing code
needs no locks.

Restarting: the shards themselves are the record of what is done. On start
the script reads the cik and accession columns of every shard and skips
those filings, so there is no separate list that could disagree with the
data. It is safe to stop the script at any time and run it again.

The filing HTML is stored exactly as downloaded. Cleaning it is Step 8's
job, in Spark, where it runs in parallel.
"""

import argparse
import json
import time
from collections import defaultdict
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import requests
from tqdm import tqdm

from src.common.config import Config, load_config
from src.common.paths import data_path, list_files, move_file, open_file, read_parquet
from src.common.sec import REQUEST_TIMEOUT_SECONDS, RateLimiter, request_headers
from src.ingest.sec_index import filing_list_path

# A filing's .txt file holds every document of the submission one after
# another: the report itself first, then exhibits, images and data files.
# Each one ends with this tag, so everything before the first tag is the
# report. Stopping there skips most of a file that can be tens of megabytes.
DOCUMENT_END_TAG = b"</DOCUMENT>"
# How much of the response is read at a time: 64 KB.
CHUNK_BYTES = 1 << 16

# Filings are HTML in UTF-8 (older ones in plain ASCII, which is the same
# bytes). A byte that is not valid UTF-8 becomes the visible replacement
# character U+FFFD rather than stopping a download that is otherwise fine.
HTML_ENCODING = "utf-8"
UNDECODABLE_BYTES = "replace"

# A failed request is tried again this many times, so a filing gets at most
# 1 + MAX_RETRIES requests. The pause gives a short network or server
# problem time to pass.
MAX_RETRIES = 3
RETRY_PAUSE_SECONDS = 5
# A few filings failing is normal. More than this share means something is
# wrong (for example the SEC is blocking us) and needs a look before going on.
MAX_FAILURE_SHARE = 0.01

# 500 filings per shard keeps each file a size Spark splits well: a handful
# of large files rather than thousands of tiny ones.
SHARD_SIZE = 500
# A row group is the smallest block Spark reads at once. One filing's HTML
# can be several megabytes, so 50 rows is already a large block; with
# Parquet's usual row groups (many thousands of rows) Spark runs out of memory.
ROW_GROUP_SIZE = 50
COMPRESSION = "zstd"

# cik and accession together identify one downloaded filing. The accession
# number alone is not enough: a parent company and its subsidiary sometimes
# file one report jointly, and the index then lists it once under each CIK.
FILING_KEY = ["cik", "accession"]
SHARD_SCHEMA = pa.schema(
    [
        ("cik", pa.int64()),
        ("accession", pa.string()),
        ("form", pa.string()),
        ("filed_date", pa.string()),
        ("company_name", pa.string()),
        # A normal Arrow string column holds at most 2 GB in total, which 500
        # large filings could pass. large_string has no such limit, and the
        # Parquet file comes out the same.
        ("html", pa.large_string()),
    ]
)
# A shard is written under this extra suffix and renamed when complete.
UNFINISHED_SUFFIX = ".tmp"
# The glob wildcard, used to list shards (see shard_path).
ANY = "*"

FAILED_COLUMNS = [*FILING_KEY, "url", "error"]
BYTES_PER_MB = 1e6
BYTES_PER_GB = 1e9
SECONDS_PER_HOUR = 3600


@dataclass(frozen=True)
class Download:
    """The outcome of one filing: either its HTML, or the error that stopped it."""

    filing: dict[str, Any]  # one row of the filing list
    html: str | None
    n_bytes: int
    error: str | None


@dataclass(frozen=True)
class RunTotals:
    n_done: int
    downloaded_bytes: int  # size of the HTML before compression
    stored_bytes: int  # size of the Parquet shards written
    elapsed_seconds: float
    failures: list[Download]


# ---------------------------------------------------------------- downloading


def read_primary_document(response: requests.Response) -> bytes:
    """Return the bytes of a filing up to the first </DOCUMENT> tag.

    The response is read chunk by chunk and reading stops at the tag, so the
    exhibits after it are never downloaded.
    """
    received = bytearray()
    for chunk in response.iter_content(chunk_size=CHUNK_BYTES):
        # The tag can be cut in two by a chunk boundary, so the search starts
        # a few bytes before the new chunk. Starting there, rather than at 0,
        # also avoids searching the same megabytes again for every chunk.
        search_from = max(0, len(received) - len(DOCUMENT_END_TAG) + 1)
        received += chunk
        tag_position = received.find(DOCUMENT_END_TAG, search_from)
        if tag_position != -1:
            return bytes(received[:tag_position])
    raise ValueError(f"no {DOCUMENT_END_TAG.decode()} tag in {response.url}")


def fetch_primary_document(url: str, headers: dict[str, str], limiter: RateLimiter) -> bytes:
    """Send one rate-limited request and return the filing's main document.

    No connection is kept open between requests. Leaving the `with` block
    before the whole file has arrived closes the connection, which is what
    skips the exhibits, so there would be nothing left to reuse.
    """
    limiter.wait()
    with requests.get(url, headers=headers, stream=True, timeout=REQUEST_TIMEOUT_SECONDS) as response:
        response.raise_for_status()
        return read_primary_document(response)


def download_filing(
    filing: dict[str, Any], headers: dict[str, str], limiter: RateLimiter
) -> Download:
    """Download one filing, trying again after a network or HTTP error.

    Runs in a worker thread. It returns a failed Download instead of raising,
    so one bad filing is written down and the other downloads carry on. Only
    request errors are handled that way; any other error is a bug and stops
    the run.
    """
    for retries_left in range(MAX_RETRIES, -1, -1):
        try:
            document = fetch_primary_document(filing["url"], headers, limiter)
        except requests.RequestException as error:
            if retries_left == 0:
                return Download(filing, html=None, n_bytes=0, error=repr(error))
            time.sleep(RETRY_PAUSE_SECONDS)
        else:
            html = document.decode(HTML_ENCODING, errors=UNDECODABLE_BYTES)
            return Download(filing, html, n_bytes=len(document), error=None)


def finished_downloads(
    filings: pd.DataFrame, cfg: Config, pool: ThreadPoolExecutor
) -> Iterator[Download]:
    """Hand every filing to the thread pool and yield each result as it finishes.

    All threads share one RateLimiter, so together they stay under the SEC's
    limit however many threads there are.

    The tasks go to as_completed() as a generator on purpose. A task object
    (a "future") keeps its result, here a whole filing's HTML, for as long as
    anything refers to it. as_completed() lets go of each future as it yields
    it, and because we keep no list of them ourselves, a filing's HTML can be
    freed as soon as its shard is written.
    """
    headers = request_headers(cfg)
    limiter = RateLimiter(cfg.sec.max_rps)
    futures = (
        pool.submit(download_filing, filing, headers, limiter)
        for filing in filings.to_dict("records")
    )
    for future in as_completed(futures):
        yield future.result()


# -------------------------------------------------------------------- shards


def shard_path(cfg: Config, year: str, number: str) -> str:
    """Return the path of one finished shard.

    Passing ANY for the year or the number turns the path into a glob
    pattern that matches every year or every shard number.
    """
    return data_path(cfg, "raw", "sec", f"year={year}", f"part-{number}.parquet")


def write_shard(rows: list[dict[str, Any]], path: str) -> int:
    """Write one shard and return its size in bytes.

    A crash while writing must not leave a broken file that looks finished.
    So the shard is written under a temporary name and renamed only once it
    is complete. A crash leaves at worst a `.tmp` file, which the restart
    check does not count because its name does not end in `.parquet`. Its
    filings are simply downloaded again, and the next shard written with
    that number replaces the leftover file.
    """
    table = pa.Table.from_pylist(rows, schema=SHARD_SCHEMA)
    unfinished_path = path + UNFINISHED_SUFFIX
    with open_file(unfinished_path, "wb") as f:
        pq.write_table(table, f, compression=COMPRESSION, row_group_size=ROW_GROUP_SIZE)
        n_bytes = f.tell()
    move_file(unfinished_path, path)
    return n_bytes


class ShardWriter:
    """Collect downloaded filings and write a shard for every SHARD_SIZE of one year.

    Used only by the main thread, so it needs no lock.
    """

    def __init__(self, cfg: Config) -> None:
        self._cfg = cfg
        self._waiting: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.stored_bytes = 0

    def add(self, download: Download) -> None:
        filing = download.filing
        # filed_date is text in the form YYYY-MM-DD.
        year = filing["filed_date"][:4]
        row = {name: filing[name] for name in SHARD_SCHEMA.names if name != "html"}
        self._waiting[year].append(row | {"html": download.html})
        if len(self._waiting[year]) == SHARD_SIZE:
            self._write(year)

    def flush(self) -> None:
        """Write the filings still waiting, as one smaller shard per year."""
        for year in list(self._waiting):
            self._write(year)

    def _write(self, year: str) -> None:
        # Shards are numbered 0, 1, 2, ... within a year, so the number of
        # finished shards is the next free number. Counting the files, rather
        # than remembering a number, also gives the right answer after a restart.
        shard_number = len(list_files(shard_path(self._cfg, year, ANY)))
        path = shard_path(self._cfg, year, f"{shard_number:05d}")
        self.stored_bytes += write_shard(self._waiting.pop(year), path)


def finished_filings(shard_paths: list[str]) -> set[tuple[int, str]]:
    """Return the (cik, accession) of every filing already stored in a shard.

    Only the two small key columns are read. Parquet stores columns
    separately, so the HTML is never loaded.
    """
    return {
        key
        for path in tqdm(shard_paths, desc="Reading finished shards", unit="shard")
        for key in read_parquet(path, columns=FILING_KEY).itertuples(index=False, name=None)
    }


def pending_filings(filing_list: pd.DataFrame, done: set[tuple[int, str]]) -> pd.DataFrame:
    """Return the listed filings that are not stored yet."""
    is_done = [key in done for key in zip(*(filing_list[column] for column in FILING_KEY))]
    return filing_list[~pd.Series(is_done, index=filing_list.index, dtype=bool)]


def timing_sample(pending: pd.DataFrame, limit: int, random_seed: int) -> pd.DataFrame:
    """Return up to `limit` pending filings, drawn at random, oldest first.

    Drawn at random rather than taken from the top because the list is
    sorted by date. The first filings would all be from early 2019, and
    their sizes would say little about the average filing.
    """
    drawn = pending.sample(n=min(limit, len(pending)), random_state=random_seed)
    return drawn.sort_values("filed_date")


# -------------------------------------------------------------- the main loop


def download_and_store(pending: pd.DataFrame, cfg: Config) -> RunTotals:
    """Download the pending filings and write them to shards. Returns the run's totals."""
    writer = ShardWriter(cfg)
    failures: list[Download] = []
    n_done = downloaded_bytes = 0
    started = time.monotonic()

    pool = ThreadPoolExecutor(max_workers=cfg.sec.download_threads)
    try:
        progress = tqdm(
            finished_downloads(pending, cfg, pool),
            total=len(pending),
            desc="SEC filings",
            unit="filing",
        )
        for download in progress:
            if download.error is not None:
                failures.append(download)
                continue
            writer.add(download)
            n_done += 1
            downloaded_bytes += download.n_bytes
            progress.set_postfix_str(f"{downloaded_bytes / BYTES_PER_MB:,.0f} MB", refresh=False)
        writer.flush()
    finally:
        # If the loop stops early (Ctrl-C or a bug), drop the downloads that
        # have not started. Without this the program would sit and finish
        # every queued download before exiting.
        pool.shutdown(cancel_futures=True)

    return RunTotals(
        n_done=n_done,
        downloaded_bytes=downloaded_bytes,
        stored_bytes=writer.stored_bytes,
        elapsed_seconds=time.monotonic() - started,
        failures=failures,
    )


def report_failures(failures: list[Download], n_attempted: int, cfg: Config) -> None:
    """Write sec_failed.csv for this run and warn if too many filings failed.

    The file is rewritten on every run, also when nothing failed, so it
    always describes the latest run. A failed filing is in no shard, so the
    next run tries it again by itself.
    """
    rows = [failure.filing | {"error": failure.error} for failure in failures]
    with open_file(data_path(cfg, "raw", "sec_failed.csv"), "w") as f:
        pd.DataFrame(rows, columns=FAILED_COLUMNS).to_csv(f, index=False)

    failure_share = len(failures) / n_attempted
    print(f"Failed filings: {len(failures)} of {n_attempted} ({failure_share:.2%})")
    if failure_share > MAX_FAILURE_SHARE:
        print(
            f"WARNING: more than {MAX_FAILURE_SHARE:.0%} of filings failed. "
            "Read sec_failed.csv and find the cause before continuing."
        )


def run_stats(totals: RunTotals, n_listed_filings: int, cfg: Config) -> dict[str, float]:
    """Return this run's speed and size, and the projection to the full study.

    The projection scales the number of listed filings by the ratio of study
    firms to sample firms. In the cloud run the two are the same, so the
    ratio is 1 and the projection is simply the whole list.
    """
    n_sample_firms = len(read_parquet(data_path(cfg, "wrds", "sample_firms.parquet")))
    n_study_firms = len(read_parquet(data_path(cfg, "wrds", "study_firms.parquet")))
    full_study_filings = n_listed_filings * n_study_firms / n_sample_firms
    filings_per_second = totals.n_done / totals.elapsed_seconds
    mean_bytes = totals.downloaded_bytes / totals.n_done
    mean_stored_bytes = totals.stored_bytes / totals.n_done
    return {
        "filings_done": totals.n_done,
        "filings_failed": len(totals.failures),
        "total_bytes": totals.downloaded_bytes,
        "mean_bytes_per_filing": mean_bytes,
        "stored_bytes": totals.stored_bytes,
        "elapsed_seconds": totals.elapsed_seconds,
        "filings_per_second": filings_per_second,
        "sample_firms": n_sample_firms,
        "study_firms": n_study_firms,
        "listed_filings": n_listed_filings,
        "full_study_filings": full_study_filings,
        "full_study_hours": full_study_filings / filings_per_second / SECONDS_PER_HOUR,
        "full_study_gb": full_study_filings * mean_bytes / BYTES_PER_GB,
        "full_study_stored_gb": full_study_filings * mean_stored_bytes / BYTES_PER_GB,
    }


def print_stats(stats: dict[str, float]) -> None:
    print(f"Filings downloaded: {stats['filings_done']:,} (failed: {stats['filings_failed']:,})")
    print(
        f"HTML downloaded: {stats['total_bytes'] / BYTES_PER_MB:,.1f} MB, "
        f"{stats['mean_bytes_per_filing'] / BYTES_PER_MB:.2f} MB per filing on average"
    )
    print(f"Stored as compressed Parquet: {stats['stored_bytes'] / BYTES_PER_MB:,.1f} MB")
    print(
        f"Elapsed: {stats['elapsed_seconds']:,.1f} s "
        f"({stats['filings_per_second']:.2f} filings per second)"
    )
    print(
        f"Projection for the full study ({stats['study_firms']:,} firms, about "
        f"{stats['full_study_filings']:,.0f} filings): {stats['full_study_hours']:.1f} hours, "
        f"{stats['full_study_gb']:.1f} GB of HTML, "
        f"{stats['full_study_stored_gb']:.1f} GB stored"
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Download the listed SEC filings.")
    parser.add_argument(
        "--limit",
        type=int,
        help="download at most this many filings, drawn at random (for a timing test)",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    cfg = load_config()

    filing_list = read_parquet(filing_list_path(cfg))
    done = finished_filings(list_files(shard_path(cfg, ANY, ANY)))
    pending = pending_filings(filing_list, done)
    print(f"Filings listed: {len(filing_list):,}. Still to download: {len(pending):,}")
    if args.limit is not None:
        pending = timing_sample(pending, args.limit, cfg.sample.random_seed)
    if pending.empty:
        print("Nothing to download.")
        return

    totals = download_and_store(pending, cfg)
    report_failures(totals.failures, len(pending), cfg)

    stats = run_stats(totals, len(filing_list), cfg)
    with open_file(data_path(cfg, "raw", "sec_download_stats.json"), "w") as f:
        json.dump(stats, f, indent=2)
    print_stats(stats)


if __name__ == "__main__":
    main()
