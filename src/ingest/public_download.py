"""Download the public files that Step 9 (the AI exposure score), Step 22, Step 23 and the customer payoff step need.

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

# ---- FRED series for the customer payoff step (src/analysis/q1_customer_payoff.py),
# which asks what US businesses must gain from AI to pay the builders' AI bill.

# FRED (from the Bureau of Economic Analysis, BEA): yearly US corporate
# profits "with inventory valuation and capital consumption adjustments",
# before tax, in US$ billions. The two adjustments remove price gains on
# stock held in warehouses and replace tax-law depreciation with BEA's own
# estimate, so the series measures profit from running the business in that
# year. That keeps 1950 and 2025 comparable even though tax rules changed.
PROFITS_SERIES = "A051RC1A027NBEA"
PROFITS_FILE = f"{PROFITS_SERIES}.csv"
PROFITS_URL = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={PROFITS_SERIES}"

# FRED (from BEA): quarterly gross output of private industries in US$
# billions at a yearly rate, from 2005. Gross output is an industry's sales
# or receipts, so the total is the closest public figure to "all sales of US
# businesses". Like a company's own revenue line, it counts a sale from one
# business to another as well as a sale to a shopper.
GROSS_OUTPUT_SERIES = "GOPI"
GROSS_OUTPUT_FILE = f"{GROSS_OUTPUT_SERIES}.csv"
GROSS_OUTPUT_URL = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={GROSS_OUTPUT_SERIES}"

# FRED: yearly US gross domestic product (GDP) in US$ billions, not adjusted
# for inflation.
GDP_SERIES = "GDPA"
GDP_FILE = f"{GDP_SERIES}.csv"
GDP_URL = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={GDP_SERIES}"

# FRED (from the Congressional Budget Office, CBO): quarterly "nominal
# potential GDP" in US$ billions, which CBO projects ten years ahead in its
# Budget and Economic Outlook (to 2036 Q4 in the February 2026 edition). It is
# the only CBO projection of the economy's dollar size that FRED carries.
# Unlike the files above, CBO replaces the whole future path with each new
# edition, so a download after the next edition gives different 2035 values.
POTENTIAL_GDP_SERIES = "NGDPPOT"
POTENTIAL_GDP_FILE = f"{POTENTIAL_GDP_SERIES}.csv"
POTENTIAL_GDP_URL = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={POTENTIAL_GDP_SERIES}"

# FRED (from the Bureau of Labor Statistics): quarterly output per hour
# worked in the nonfarm business sector, as an index. This is the standard
# measure of US labour productivity. It grows like DGS10.
PRODUCTIVITY_SERIES = "OPHNFB"
PRODUCTIVITY_FILE = f"{PRODUCTIVITY_SERIES}.csv"
PRODUCTIVITY_URL = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={PRODUCTIVITY_SERIES}"

# Robert Shiller's monthly US stock market data (shillerdata.com): the S&P
# 500 price, earnings and dividends from 1871, plus the same price in today's
# dollars. The explorer sets real share prices beside real profits, to show
# whether investors paid more in the stretches when profits grew fast. The
# file is updated every month, so it grows like DGS10. Shiller's old Yale page
# still links an older copy that stopped at October 2023, so this is the
# address his current site links to.
SHILLER_FILE = "ie_data.xls"
SHILLER_URL = (
    "https://img1.wsimg.com/blobby/go/e5e77e0b-59d1-44d9-ab25-4763ac982e53/"
    "downloads/249997aa-1eef-4237-93ec-2d319f7881ab/ie_data.xls"
)

PUBLIC_FILES = {
    ELOUNDOU_FILE: ELOUNDOU_URL,
    FELTEN_FILE: FELTEN_URL,
    CONCORDANCE_FILE: CONCORDANCE_URL,
    DGS10_FILE: DGS10_URL,
    CPI_FILE: CPI_URL,
    BREAKEVEN_FILE: BREAKEVEN_URL,
    PROFITS_FILE: PROFITS_URL,
    GROSS_OUTPUT_FILE: GROSS_OUTPUT_URL,
    GDP_FILE: GDP_URL,
    POTENTIAL_GDP_FILE: POTENTIAL_GDP_URL,
    PRODUCTIVITY_FILE: PRODUCTIVITY_URL,
    SHILLER_FILE: SHILLER_URL,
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
