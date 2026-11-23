"""Download the public files that Step 9 (the AI exposure score), Step 22 and Step 23 need.

Run with:  python -m src.ingest.public_download

The files are saved under <data_root>/raw/public/ with their original names.
One more Step 9 input, the BLS employment file `oesm22in4.zip`, is not
downloaded here: the BLS site answers 403 (forbidden) to scripts, so a person
downloads it in a browser and puts it in the same folder.

Why this is a separate script: `src/analysis/exposure.py` then only reads
files under data_root, so it behaves the same on a laptop and on a bucket,
and a rerun of the analysis never depends on GitHub being reachable.

Why each GitHub URL names a commit instead of a branch: a branch such as
`main` moves when the authors push a change. The long hexadecimal id names
one exact version of the repository, so every run downloads the same bytes.
The Census Bureau has no such versions; its file is the official, final
table for the 2022 revision and is not expected to change.
"""

import requests
from tqdm import tqdm

from src.common.config import Config, load_config
from src.common.paths import data_path, open_file

# Eloundou, Manning, Mishkin and Rock (2023), "GPTs are GPTs": for each job,
# the share of its tasks a language model could speed up.
ELOUNDOU_FILE = "occ_level.csv"
ELOUNDOU_URL = (
    "https://raw.githubusercontent.com/openai/GPTs-are-GPTs/"
    "9ed4148d15f4c4a2666f45bf0006e56b3a3b9f70/data/occ_level.csv"
)

# Felten, Raj and Seamans (2023): AI exposure by job and by industry, built
# from a different method. %20 is how a space is written inside a URL.
FELTEN_FILE = "Language Modeling AIOE and AIIE.xlsx"
FELTEN_URL = (
    "https://raw.githubusercontent.com/AIOE-Data/AIOE/"
    "adca5fc2cd0e9a659ff05278b7fa7a53f4f324c1/"
    "Language%20Modeling%20AIOE%20and%20AIIE.xlsx"
)

# US Census Bureau: which 2022 NAICS industry each 2017 NAICS industry became.
# NAICS is revised every five years. Felten et al. and some Compustat firms
# use 2017 codes, while the BLS May 2022 file uses 2022 codes.
CONCORDANCE_FILE = "2017_to_2022_NAICS.xlsx"
CONCORDANCE_URL = "https://www.census.gov/naics/concordances/2017_to_2022_NAICS.xlsx"

# FRED (Federal Reserve Bank of St. Louis): the daily 10-year Treasury yield,
# for Step 22's interest-rate adjustment. FRED adds a row every trading day,
# so unlike the files above this one grows; earlier values do not change.
DGS10_FILE = "DGS10.csv"
DGS10_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10"

# FRED: the monthly US consumer price index, to turn Step 23's historical
# sales into 2025 dollars. It grows the same way as DGS10.
CPI_FILE = "CPIAUCSL.csv"
CPI_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=CPIAUCSL"

# FRED: the daily 10-year breakeven inflation rate, i.e. the inflation the bond
# market expects over the next 10 years (nominal minus inflation-protected
# Treasury yield). Step 23 uses it to take inflation out of Step 22's required
# growth, so both sides of the comparison are real growth. It grows like DGS10.
BREAKEVEN_FILE = "T10YIE.csv"
BREAKEVEN_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=T10YIE"

PUBLIC_FILES = {
    ELOUNDOU_FILE: ELOUNDOU_URL,
    FELTEN_FILE: FELTEN_URL,
    CONCORDANCE_FILE: CONCORDANCE_URL,
    DGS10_FILE: DGS10_URL,
    CPI_FILE: CPI_URL,
    BREAKEVEN_FILE: BREAKEVEN_URL,
}

# Give up if the server sends nothing for this long, so a stuck connection
# cannot hang the script for ever.
REQUEST_TIMEOUT_SECONDS = 60


def public_path(cfg: Config, file_name: str) -> str:
    """Return where a public input file lives under data_root."""
    return data_path(cfg, "raw", "public", file_name)


def download(url: str, destination: str) -> None:
    """Save the file at `url` to `destination` (a local or gs:// path)."""
    response = requests.get(url, timeout=REQUEST_TIMEOUT_SECONDS)
    # Turn an HTTP error (404, 500, ...) into an exception. Without this an
    # error page would be saved as if it were the data file.
    response.raise_for_status()
    with open_file(destination, "wb") as f:
        f.write(response.content)


def main() -> None:
    cfg = load_config()
    for file_name, url in tqdm(PUBLIC_FILES.items(), desc="Public files"):
        download(url, public_path(cfg, file_name))


if __name__ == "__main__":
    main()
