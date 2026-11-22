"""List the SEC filings this run will download (Step 7 of the execution plan).

Run with:  python -m src.ingest.sec_index

EDGAR, the SEC's filing system, publishes one index file per quarter that
lists every filing received in that quarter. This script downloads those
index files, keeps the annual (10-K) and quarterly (10-Q) reports of the
firms in sample_firms.parquet, and writes the result to
<data_root>/raw/sec_filing_list.parquet. The download script
(src/ingest/sec_download.py) then fetches every filing on that list.

A deliberate change from the execution plan: the plan lists all 10-K and
10-Q filings of every US company (about 187,000) and downloads them all. But
every later step uses only the study firms, so this script keeps only the
firms in sample_firms.parquet. That one rule gives the right list in both
runs, because sample_firms.parquet holds the 106 trial firms in the trial
run and every study firm in the cloud run.

Licence rule: the firm list comes from WRDS, so only counts of it are
printed. The EDGAR index itself is public.
"""

from datetime import date

import pandas as pd
import requests
from tqdm import tqdm

from src.common.config import Config, load_config
from src.common.paths import data_path, read_parquet, write_parquet
from src.common.sec import (
    ARCHIVES_URL,
    REQUEST_TIMEOUT_SECONDS,
    RateLimiter,
    request_headers,
)

INDEX_URL = ARCHIVES_URL + "edgar/full-index/{year}/QTR{quarter}/master.idx"
QUARTERS = (1, 2, 3, 4)
MONTHS_PER_QUARTER = 3

# Company names in the index are not all valid UTF-8. Latin-1 gives every
# possible byte a character, so decoding can never fail.
INDEX_ENCODING = "latin-1"

# master.idx starts with a few lines of free text, then the column names,
# then a line of dashes. The filings start on the line after the dashes.
HEADER_END_MARK = "-----"
FIELD_SEPARATOR = "|"
INDEX_COLUMNS = ["cik", "company_name", "form", "filed_date", "filename"]

# Only the original annual and quarterly reports. The match is exact, which
# leaves out amendments (10-K/A, 10-Q/A). An amendment is a second filing for
# the same period, often holding only the corrected pages, so counting it
# would count some of a firm's reports twice. The exact match also leaves out
# notices that a report will be late (NT 10-K) and other variants.
FORM_TYPES = ("10-K", "10-Q")

FILING_LIST_COLUMNS = ["cik", "company_name", "form", "filed_date", "accession", "url"]
# The file with a filing's full text is named <accession number>.txt.
FILING_FILE_SUFFIX = ".txt"


def filing_list_path(cfg: Config) -> str:
    return data_path(cfg, "raw", "sec_filing_list.parquet")


def normalise_ciks(ciks: pd.Series) -> pd.Series:
    """Turn CIKs into whole numbers so the two sources can be compared.

    A CIK is the SEC's company id. Compustat stores it as ten characters
    with leading zeros ("0000789019") and EDGAR's index writes it without
    them ("789019"). As text these differ; as the number 789019 they match.
    A missing CIK raises an error here, which is what we want.
    """
    return ciks.astype(int)


def sample_ciks(cfg: Config) -> set[int]:
    """Return the CIKs of the firms this run covers."""
    sample = read_parquet(data_path(cfg, "wrds", "sample_firms.parquet"))
    study = read_parquet(data_path(cfg, "wrds", "study_firms.parquet"))
    # A left join keeps every sample firm. If one had no match among the
    # study firms its cik would be empty, and normalise_ciks would stop the
    # run instead of quietly dropping the firm.
    with_cik = sample.merge(study[["gvkey", "cik"]], on="gvkey", how="left", validate="one_to_one")
    return set(normalise_ciks(with_cik["cik"]))


def index_quarters(first_year: int, last_year: int, today: date) -> list[tuple[int, int]]:
    """Return (year, quarter) from first_year Q1 up to last_year Q4 or the current quarter.

    A quarter that has not started yet has no index file, so the list stops
    at the quarter `today` falls in.
    """
    current = (today.year, (today.month - 1) // MONTHS_PER_QUARTER + 1)
    return [
        (year, quarter)
        for year in range(first_year, last_year + 1)
        for quarter in QUARTERS
        # Tuples compare item by item: first the year, then the quarter.
        if (year, quarter) <= current
    ]


def download_master_index(
    year: int, quarter: int, headers: dict[str, str], limiter: RateLimiter
) -> str:
    """Download one quarter's index file and return its text."""
    limiter.wait()
    response = requests.get(
        INDEX_URL.format(year=year, quarter=quarter),
        headers=headers,
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return response.content.decode(INDEX_ENCODING)


def parse_master_index(text: str) -> pd.DataFrame:
    """Turn the text of one master.idx file into a table, one row per filing.

    Each filing line reads `CIK|Company Name|Form Type|Date Filed|Filename`.
    The text is split on "\\n" by hand because str.splitlines() also breaks
    lines at some unusual characters that can appear inside a company name.
    """
    lines = text.split("\n")
    first_filing_line = 1 + next(
        number for number, line in enumerate(lines) if line.startswith(HEADER_END_MARK)
    )
    rows = [
        line.strip().split(FIELD_SEPARATOR)
        for line in lines[first_filing_line:]
        if line.strip()
    ]
    index = pd.DataFrame(rows, columns=INDEX_COLUMNS)
    return index.assign(cik=normalise_ciks(index["cik"]))


def select_filings(index: pd.DataFrame, ciks: set[int]) -> pd.DataFrame:
    """Keep the 10-K and 10-Q filings of the given firms and add accession and url.

    The accession number is the SEC's id for one filing. It is the file name
    at the end of the index's path, e.g.
    edgar/data/1000045/0000950170-25-021128.txt -> 0000950170-25-021128.
    """
    wanted = index["form"].isin(FORM_TYPES) & index["cik"].isin(ciks)
    filings = index[wanted]
    file_names = filings["filename"].str.rsplit("/", n=1).str[-1]
    return filings.assign(
        accession=file_names.str.removesuffix(FILING_FILE_SUFFIX),
        url=ARCHIVES_URL + filings["filename"],
    )[FILING_LIST_COLUMNS]


def build_filing_list(cfg: Config, ciks: set[int]) -> pd.DataFrame:
    """Download every quarter's index and return the wanted filings, oldest first."""
    headers = request_headers(cfg)
    limiter = RateLimiter(cfg.sec.max_rps)
    quarters = index_quarters(cfg.sec.first_year, cfg.sec.last_year, date.today())
    # Each quarter is cut down to the wanted filings straight away, so the
    # full index (hundreds of thousands of lines a quarter) is never held in
    # memory for more than one quarter.
    per_quarter = [
        select_filings(parse_master_index(download_master_index(*quarter, headers, limiter)), ciks)
        for quarter in tqdm(quarters, desc="EDGAR index files", unit="quarter")
    ]
    # filed_date is text in the form YYYY-MM-DD, which sorts in date order.
    return pd.concat(per_quarter).sort_values(
        ["filed_date", "cik", "accession"], ignore_index=True
    )


def print_counts(filings: pd.DataFrame, n_sample_firms: int) -> None:
    """Print how many filings were listed, by year and form."""
    print(f"Sample firms: {n_sample_firms}")
    print(f"Sample firms with at least one filing listed: {filings['cik'].nunique()}")
    print(f"Filings listed: {len(filings)}")
    filed_year = filings["filed_date"].str[:4].rename("year")
    print(pd.crosstab(filed_year, filings["form"], margins=True, margins_name="total"))


def main() -> None:
    cfg = load_config()
    ciks = sample_ciks(cfg)
    filings = build_filing_list(cfg, ciks)
    write_parquet(filings, filing_list_path(cfg))
    print_counts(filings, len(ciks))


if __name__ == "__main__":
    main()
