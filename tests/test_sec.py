"""Checks the SEC index and download code on made-up data. No network, no WRDS data."""

import threading
import time
from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from src.common.config import PROJECT_ROOT, Config, load_config
from src.common.paths import list_files, read_parquet
from src.common.sec import ARCHIVES_URL, CONTACT_EMAIL_VARIABLE, RateLimiter, request_headers
from src.ingest.sec_download import (
    ANY,
    CHUNK_BYTES,
    DOCUMENT_END_TAG,
    SHARD_SCHEMA,
    SHARD_SIZE,
    UNFINISHED_SUFFIX,
    Download,
    ShardWriter,
    finished_filings,
    pending_filings,
    read_primary_document,
    shard_path,
)
from src.ingest.sec_index import (
    index_quarters,
    normalise_ciks,
    parse_master_index,
    select_filings,
)

# The top of a real master.idx file, followed by made-up filings. One company
# name holds the character U+0085, which str.splitlines() would wrongly treat
# as a line break.
MASTER_INDEX_TEXT = """Description:           Master Index of EDGAR Dissemination Feed
Last Data Received:    March 31, 2025
Comments:              webmaster@sec.gov
Anonymous FTP:         ftp://ftp.sec.gov/edgar/
Cloud HTTP:            https://www.sec.gov/Archives/

 
 
 
CIK|Company Name|Form Type|Date Filed|Filename
--------------------------------------------------------------------------------
1001|ALPHA CORP|10-K|2025-02-14|edgar/data/1001/0000000001-25-000001.txt
1001|ALPHA CORP|10-K/A|2025-03-01|edgar/data/1001/0000000001-25-000002.txt
1001|ALPHA CORP|8-K|2025-03-02|edgar/data/1001/0000000001-25-000003.txt
1002|BETA \u0085 INC|10-Q|2025-03-03|edgar/data/1002/0000000002-25-000004.txt
1003|GAMMA LLC|NT 10-K|2025-03-04|edgar/data/1003/0000000003-25-000005.txt
1003|GAMMA LLC|10-Q|2025-03-05|edgar/data/1003/0000000003-25-000006.txt
"""


# ------------------------------------------------------------------ the index


def test_parse_master_index_skips_the_header() -> None:
    index = parse_master_index(MASTER_INDEX_TEXT)

    assert len(index) == 6
    assert index.iloc[0].to_dict() == {
        "cik": 1001,
        "company_name": "ALPHA CORP",
        "form": "10-K",
        "filed_date": "2025-02-14",
        "filename": "edgar/data/1001/0000000001-25-000001.txt",
    }


def test_select_filings_keeps_exact_forms_of_wanted_firms() -> None:
    filings = select_filings(parse_master_index(MASTER_INDEX_TEXT), ciks={1001, 1002})

    # Out: the amendment (10-K/A), the 8-K, and firm 1003, which is not wanted.
    assert filings["accession"].tolist() == ["0000000001-25-000001", "0000000002-25-000004"]
    assert filings["form"].tolist() == ["10-K", "10-Q"]
    assert filings["url"].iloc[0] == ARCHIVES_URL + "edgar/data/1001/0000000001-25-000001.txt"


def test_normalise_ciks_drops_leading_zeros() -> None:
    compustat_style = pd.Series(["0000789019", "0001652044"])
    edgar_style = pd.Series(["789019", "1652044"])

    assert normalise_ciks(compustat_style).tolist() == [789019, 1652044]
    assert normalise_ciks(compustat_style).equals(normalise_ciks(edgar_style))


def test_normalise_ciks_rejects_a_missing_cik() -> None:
    with pytest.raises((TypeError, ValueError)):
        normalise_ciks(pd.Series(["0000789019", None]))


def test_index_quarters_stop_at_the_current_quarter() -> None:
    quarters = index_quarters(2019, 2026, today=date(2026, 5, 20))
    assert quarters[0] == (2019, 1)
    assert quarters[-1] == (2026, 2)
    assert len(quarters) == 7 * 4 + 2

    # A last_year that is already over is listed in full.
    assert index_quarters(2019, 2019, today=date(2026, 5, 20))[-1] == (2019, 4)


# ----------------------------------------------------------- the rate limiter


class FakeClock:
    """A clock that only moves when someone sleeps, so the test takes no real time."""

    def __init__(self) -> None:
        self.now = 0.0

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def assert_never_over_limit(send_times: list[float], max_per_second: int) -> None:
    """Check that no one-second stretch holds more than `max_per_second` requests.

    Equivalent test: any request and the one `max_per_second` places after it
    are at least a full second apart.
    """
    for earlier, later in zip(send_times, send_times[max_per_second:]):
        assert later - earlier >= 1.0


def test_user_agent_takes_the_email_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    # The settings hold only the project name; each person's email comes from the environment.
    monkeypatch.setenv(CONTACT_EMAIL_VARIABLE, "someone@example.edu")
    cfg = load_config(PROJECT_ROOT / "config" / "trial.yaml")
    assert request_headers(cfg) == {"User-Agent": f"{cfg.sec.user_agent} someone@example.edu"}
    assert "@" not in cfg.sec.user_agent


def test_user_agent_without_an_email_stops_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    # The SEC refuses requests with no contact email, so the run stops before the first one.
    monkeypatch.delenv(CONTACT_EMAIL_VARIABLE, raising=False)
    with pytest.raises(SystemExit, match=CONTACT_EMAIL_VARIABLE):
        request_headers(load_config(PROJECT_ROOT / "config" / "trial.yaml"))


def test_rate_limiter_never_exceeds_its_limit() -> None:
    # 4 a second makes the interval 0.25 s, which floating point holds exactly.
    max_per_second = 4
    clock = FakeClock()
    limiter = RateLimiter(max_per_second, clock=clock.time, sleep=clock.sleep)

    send_times = []
    for _ in range(20):
        limiter.wait()
        send_times.append(clock.now)

    assert_never_over_limit(send_times, max_per_second)
    # It also must not be slower than the limit allows.
    assert send_times[-1] == pytest.approx(19 / max_per_second)


def test_rate_limiter_does_not_save_up_unused_time() -> None:
    max_per_second = 4
    clock = FakeClock()
    limiter = RateLimiter(max_per_second, clock=clock.time, sleep=clock.sleep)

    clock.sleep(60)  # a long quiet spell must not allow a burst afterwards
    send_times = []
    for _ in range(10):
        limiter.wait()
        send_times.append(clock.now)

    assert_never_over_limit(send_times, max_per_second)


def test_rate_limiter_holds_across_threads() -> None:
    # A short test on the real clock: 8 threads share one limiter.
    max_per_second, n_threads, calls_per_thread = 200, 8, 5
    limiter = RateLimiter(max_per_second)
    send_times: list[float] = []

    def worker() -> None:
        for _ in range(calls_per_thread):
            limiter.wait()
            send_times.append(time.monotonic())  # list.append is thread-safe

    threads = [threading.Thread(target=worker) for _ in range(n_threads)]
    started = time.monotonic()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    # 40 requests need 39 gaps of 1/200 s, whichever threads sent them.
    n_requests = n_threads * calls_per_thread
    assert len(send_times) == n_requests
    assert time.monotonic() - started >= (n_requests - 1) / max_per_second


# ------------------------------------------------------ the </DOCUMENT> cut-off


class FakeResponse:
    """Stands in for requests.Response: hands out fixed chunks and counts them."""

    url = "https://example.test/filing.txt"

    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = chunks
        self.chunks_read = 0

    def iter_content(self, chunk_size: int) -> Iterator[bytes]:
        assert chunk_size == CHUNK_BYTES
        for chunk in self._chunks:
            self.chunks_read += 1
            yield chunk


def test_document_is_cut_at_the_first_end_tag() -> None:
    response = FakeResponse(
        [b"<DOCUMENT>main ", b"report" + DOCUMENT_END_TAG + b"<DOCUMENT>exhibit", b"more exhibit"]
    )

    assert read_primary_document(response) == b"<DOCUMENT>main report"
    # Reading stopped at the tag: the third chunk was never asked for.
    assert response.chunks_read == 2


def test_end_tag_split_across_two_chunks_is_found() -> None:
    half = len(DOCUMENT_END_TAG) // 2
    response = FakeResponse(
        [b"main report" + DOCUMENT_END_TAG[:half], DOCUMENT_END_TAG[half:] + b"exhibit"]
    )

    assert read_primary_document(response) == b"main report"


def test_missing_end_tag_raises() -> None:
    with pytest.raises(ValueError, match="DOCUMENT"):
        read_primary_document(FakeResponse([b"no tag ", b"anywhere"]))


# ------------------------------------------------------- shards and restarting


@pytest.fixture
def cfg(tmp_path: Path) -> Config:
    """The trial settings, with data_root pointed at an empty temp folder."""
    return replace(load_config(PROJECT_ROOT / "config" / "trial.yaml"), data_root=str(tmp_path))


def made_up_filings(n_filings: int, year: int = 2020) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "cik": range(1, n_filings + 1),
            "company_name": "MADE UP CORP",
            "form": "10-K",
            "filed_date": f"{year}-03-01",
            "accession": [f"0000000000-20-{i:06d}" for i in range(n_filings)],
            "url": "https://example.test/filing.txt",
        }
    )


def store(filings: pd.DataFrame, writer: ShardWriter) -> None:
    for filing in filings.to_dict("records"):
        writer.add(Download(filing, html="<html>report</html>", n_bytes=19, error=None))


def test_restart_skips_filings_already_in_shards(cfg: Config) -> None:
    filings = made_up_filings(5)
    writer = ShardWriter(cfg)
    store(filings.iloc[:3], writer)
    writer.flush()

    done = finished_filings(list_files(shard_path(cfg, ANY, ANY)))
    pending = pending_filings(filings, done)

    assert pending["accession"].tolist() == filings["accession"].iloc[3:].tolist()


def test_same_accession_under_another_cik_is_still_pending(cfg: Config) -> None:
    # A jointly filed report is listed once per company, with one accession.
    filings = made_up_filings(2).assign(accession="0000000000-20-000000")
    writer = ShardWriter(cfg)
    store(filings.iloc[:1], writer)
    writer.flush()

    pending = pending_filings(filings, finished_filings(list_files(shard_path(cfg, ANY, ANY))))

    assert pending["cik"].tolist() == [2]


def test_shards_fill_per_year_and_keep_their_numbers_after_a_restart(cfg: Config) -> None:
    writer = ShardWriter(cfg)
    store(made_up_filings(SHARD_SIZE + 1, year=2020), writer)
    # The full shard is written as soon as it fills, before any flush.
    assert len(list_files(shard_path(cfg, "2020", ANY))) == 1
    store(made_up_filings(1, year=2021), writer)
    writer.flush()

    # A second run (a new writer) must continue the numbering, not overwrite.
    restarted = ShardWriter(cfg)
    store(made_up_filings(1, year=2020), restarted)
    restarted.flush()

    names = [path.split("/raw/sec/")[1] for path in list_files(shard_path(cfg, ANY, ANY))]
    assert names == [
        "year=2020/part-00000.parquet",
        "year=2020/part-00001.parquet",
        "year=2020/part-00002.parquet",
        "year=2021/part-00000.parquet",
    ]
    first_shard = read_parquet(shard_path(cfg, "2020", "00000"))
    assert len(first_shard) == SHARD_SIZE
    assert first_shard.columns.tolist() == SHARD_SCHEMA.names


def test_half_written_shard_is_not_counted_as_done(cfg: Config) -> None:
    # What a crash in the middle of a write leaves behind: a .tmp file only.
    writer = ShardWriter(cfg)
    store(made_up_filings(2), writer)
    writer.flush()
    leftover = Path(shard_path(cfg, "2020", "00001") + UNFINISHED_SUFFIX)
    leftover.write_bytes(b"half a Parquet file")

    assert len(finished_filings(list_files(shard_path(cfg, ANY, ANY)))) == 2

    # The next shard takes the leftover's number and replaces it.
    store(made_up_filings(1, year=2020).assign(cik=99), writer)
    writer.flush()
    assert not leftover.exists()
    assert len(finished_filings(list_files(shard_path(cfg, ANY, ANY)))) == 3
