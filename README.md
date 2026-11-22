# AI Capex Payoff

Final project for EECS E6893 Big Data Analytics (Columbia, Fall 2026). It asks whether Big Tech's AI spending is paying off, using SEC filings, WRDS data and public BLS files. A Spark job pulls the AI-related passages out of the filings and a self-hosted LLM labels them.

The same code runs a small trial on a laptop (6 Big Tech firms plus 100 random firms) and the full study on Google Cloud. Only the settings file changes.

## Folders

| Folder | Holds |
|---|---|
| `config/` | `trial.yaml` (laptop) and `cloud.yaml` (Google Cloud). Same keys, different values. |
| `src/common/` | Shared helpers: `config.py` loads the settings, `paths.py` reads and writes files locally or on `gs://`. `sec.py` holds the SEC's User-Agent and rate-limit rules. `spark.py` starts Spark from the `spark` settings. |
| `src/ingest/` | Scripts that download SEC filings and pull WRDS tables. `public_download.py` fetches the two public AI-exposure files from GitHub. |
| `src/spark/` | `extract_ai_passages.py` is the Spark job that extracts AI-related passages from filings. `check_passages.py` prints the checks to run on its output. |
| `src/llm/` | Prompt, labeling client and keyword baseline. |
| `src/analysis/` | Panel construction and the analysis for each research question. `exposure.py` builds the AI exposure score of each firm's industry from public BLS data. |
| `src/charts/` | Chart scripts. |
| `dags/` | Airflow pipeline definition. |
| `notebooks/` | The Colab labeling notebook. |
| `labeling/` | Labeling guide and hand-labeled samples. |
| `tests/` | `pytest` tests. |
| `data/` | Local data for the trial run. Created by the scripts and never committed. |

`dags/`, `notebooks/` and `labeling/` are empty for now. Git does not store empty folders, so they appear in a fresh clone once their first file is added.

## Setup

Needs Python 3.11. Run from the repository root:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
pytest
```

`pip install -e .` installs `src` as a package in editable mode, so scripts run as modules and pick up code changes without reinstalling:

```bash
python -m src.ingest.sec_index
```

## Switching configs

The environment variable `CAPEX_CONFIG` names the settings file. If it is not set, `config/trial.yaml` is used.

```bash
export CAPEX_CONFIG=config/cloud.yaml   # full run on Google Cloud
unset CAPEX_CONFIG                      # back to the laptop trial
```

Before the first cloud run, replace `REPLACE_ME_BUCKET` in `config/cloud.yaml` with the real bucket name.

Scripts read settings like this:

```python
from src.common.config import load_config
from src.common.paths import data_path, read_parquet

cfg = load_config()
filings = read_parquet(data_path(cfg, "raw", "sec", "filing_list.parquet"))
```

Run scripts from the repository root. `data_root: data/trial` and a relative `CAPEX_CONFIG` are both resolved from the folder you run in.

## Credentials

Nothing secret goes in `config/` or in git. The WRDS username is read from the `WRDS_USER` environment variable, or from the matching line in `~/.pgpass`. The password is read from `~/.pgpass` by PostgreSQL itself.
