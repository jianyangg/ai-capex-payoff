"""Load the public result tables into BigQuery for the demo (Step 28).

Run with:  python -m src.charts.load_bigquery --project <gcp-project-id>

BigQuery is Google Cloud's SQL database. The analysis never reads from it:
every result already sits in results/*.csv. It is loaded so the demo can
query the results with SQL, as in homework 0. (The explorer page of Step 29
does not read BigQuery: it reads docs/explorer/data.js, which
build_explorer.py writes from the same result files.)

What goes in: the result files named in PUBLIC_TABLES, one BigQuery table
per file, named after the file (results/q2_main.csv becomes table q2_main).
Those files are the public outputs: each number covers at least 5 firms
and none holds a firm-level WRDS value (the analysis scripts check this
before writing, and check_group_sizes checks it again here). Nothing from
data/ or the private bucket is loaded: this script only reads the listed
files in results/, and an unlisted CSV there stops the run. Only the cloud
run's results are public: the script stops if CAPEX_CONFIG names the trial
config, whose results folder is results/trial/.

How: the Python client (google-cloud-bigquery), not the `bq` command-line
tool. The client signs in with Application Default Credentials, the same
sign-in gcsfs uses for the bucket, so it works without a `gcloud` login.
Each load replaces the table (WRITE_TRUNCATE), so a rerun after the results
change leaves BigQuery equal to results/, never a mix of old and new rows.
Column types are detected from the file (autodetect).

Cost: loading files is free, and storing a few hundred kilobytes and
querying them sit far inside BigQuery's free tier (10 GB stored and 1 TB
queried a month).
"""

import argparse
import re
from pathlib import Path

import pandas as pd
from google.cloud import bigquery

from src.common.config import CLOUD_CONFIG_PATH, CONFIG_ENV_VAR, Config, load_config
from src.common.paths import results_path

# The only files that may be loaded. A fixed list, not "every CSV in
# results/", so a firm-level file saved there by mistake can never reach
# BigQuery: an unlisted CSV stops the run instead. Add a file here only
# after checking it holds aggregates of at least 5 firms.
PUBLIC_TABLES = [
    "q1_base_rate", "q1_base_rate_exceedance", "q1_base_rate_level", "q1_customer_payoff",
    "q1_productivity_history", "q1_profit_growth_history", "q1_profit_levels", "q1_profits_and_prices",
    "q1_required_path",
    "q2_adoption", "q2_event_coefficients", "q2_hype_gap", "q2_main", "q2_robustness",
    "q2_usage", "q2_usage_association", "q2_usage_checks", "q3_reactions", "stage_by_industry_quarter",
    # The Spark speed test (Step 21): run timings and Google's list prices,
    # about the system itself, with no company data at all.
    "spark_scaling", "spark_scaling_prices",
    # The labelling speed and cost of each LLM setup (Step 19): counts of
    # units and tokens, hours and list prices. No unit, no text, no company.
    "llm_runs",
    # The paper's confidence intervals and tests (Step 30), one number per
    # row. Every Q2 number is a total over many firms, and its only firm
    # counts are Q1 base-rate counts out of 506 and 27 firms (12 and 0
    # reaching the bar), which the 5-firm rule allows.
    "paper_stats",
]
# Columns that give how many firms a row's number rests on. Counts of firms
# that met some bar inside a group (e.g. n_firms_achieving) may be 0 and are
# not group sizes, so they are not checked.
GROUP_SIZE_COLUMNS = ["n_firms", "n_firms_high", "n_firms_low", "n_firms_using", "n_firms_not_using"]
MIN_FIRMS = 5  # the licence rule: every published number covers at least 5 firms
DATASET = "capex"
# The bucket's region, so the results and the data they came from stay in one place.
LOCATION = "us-east1"
# BigQuery table names may hold only letters, digits and underscores.
VALID_TABLE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def table_name(stem: str) -> str:
    """Return the table name for a results file; stop on a name BigQuery would refuse."""
    if not VALID_TABLE_NAME.match(stem):
        raise ValueError(f"results/{stem}.csv cannot be a BigQuery table name; rename the file")
    return stem


def cloud_results_folder(cfg: Config) -> Path:
    """Return the results folder of the loaded config; stop unless it is the cloud run's.

    BigQuery is the public demo database, so it may only ever hold the full
    cloud run's numbers. The trial run covers about 100 firms and writes
    files of the same names to results/trial/, so loading them would
    replace every table with trial numbers without any error. The cloud
    folder is read from config/cloud.yaml itself, not written here a second
    time, so the two can never drift apart.
    """
    folder = results_path(cfg)
    cloud_folder = results_path(load_config(CLOUD_CONFIG_PATH))
    if folder != cloud_folder:
        raise ValueError(f"the loaded config writes results to {folder}, not to the cloud run's {cloud_folder}. "
                         f"Only cloud results go to BigQuery: rerun with {CONFIG_ENV_VAR}={CLOUD_CONFIG_PATH}; "
                         "nothing was loaded.")
    return folder


def files_to_load(results: Path) -> list[Path]:
    """Return the listed result files; stop if one is missing or an unlisted CSV sits in the results folder."""
    # glob("*.csv") looks at this folder only, never at folders inside it.
    # That matters because results/ holds the trial's archive in results/trial/
    # (the same file names): a recursive search would count those too.
    on_disk = {path.stem for path in results.glob("*.csv")}
    unlisted = on_disk - set(PUBLIC_TABLES)
    if unlisted:
        raise ValueError(f"{results} holds CSVs not in PUBLIC_TABLES: {sorted(unlisted)}. "
                         "Check they are public aggregates, then add them; nothing was loaded.")
    missing = set(PUBLIC_TABLES) - on_disk
    if missing:
        raise FileNotFoundError(f"missing result files {sorted(missing)}; run the analysis steps first")
    return [results / f"{name}.csv" for name in PUBLIC_TABLES]


def check_group_sizes(path: Path) -> None:
    """Stop if any row of a result file rests on fewer than MIN_FIRMS firms (a second lock behind the analysis scripts)."""
    table = pd.read_csv(path)
    for column in set(GROUP_SIZE_COLUMNS) & set(table.columns):
        if (table[column] < MIN_FIRMS).any():
            raise ValueError(f"{path.name}: some rows of {column} are below {MIN_FIRMS} firms; nothing was loaded")


def ready_dataset(client: bigquery.Client, project: str) -> None:
    """Create the dataset in LOCATION, or stop if one of that name already exists elsewhere."""
    dataset = bigquery.Dataset(f"{project}.{DATASET}")
    dataset.location = LOCATION
    dataset = client.create_dataset(dataset, exists_ok=True)
    # exists_ok returns the existing dataset as it is; a different region
    # would make every load fail later with a confusing "not found".
    if dataset.location.lower() != LOCATION:
        raise ValueError(f"dataset {project}.{DATASET} already exists in {dataset.location}, not {LOCATION}")


def load_job_config() -> bigquery.LoadJobConfig:
    return bigquery.LoadJobConfig(
        source_format=bigquery.SourceFormat.CSV,
        skip_leading_rows=1,  # the header row holds the column names
        autodetect=True,
        write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--project", required=True, help="the Google Cloud project that holds the dataset")
    project = parser.parse_args().project

    # Every check runs before anything is sent, so a failed check loads nothing.
    files = files_to_load(cloud_results_folder(load_config()))
    for path in files:
        check_group_sizes(path)

    client = bigquery.Client(project=project, location=LOCATION)
    ready_dataset(client, project)
    for path in files:
        table_id = f"{project}.{DATASET}.{table_name(path.stem)}"
        with path.open("rb") as source:
            job = client.load_table_from_file(source, table_id, job_config=load_job_config())
        job.result()  # waits, and raises if BigQuery rejected the file
        table = client.get_table(table_id)
        print(f"{table_id}: {table.num_rows:,} rows, {len(table.schema)} columns")
    print(f"Loaded {len(files)} tables into {project}.{DATASET} ({LOCATION}).")


if __name__ == "__main__":
    main()
