# Setting up and running the project

This guide takes you from a fresh clone to every result in `results/` and the paper in `paper/`. It covers the laptop trial first, since it needs the least setup, and then the full run on Google Cloud. For what the project is and what it found, see the [README](README.md). For the reasoning behind each step, see the [execution plan](docs/execution-plan.md), whose step numbers this guide uses.

## Contents

1. [What you need](#what-you-need)
2. [Install the code](#install-the-code)
3. [Pick a run, trial or cloud](#pick-a-run-trial-or-cloud)
4. [Run the pipeline step by step](#run-the-pipeline-step-by-step)
5. [Or run everything with Airflow](#or-run-everything-with-airflow)
6. [Set up Google Cloud for the full run](#set-up-google-cloud-for-the-full-run)
7. [The full run on Google Cloud](#the-full-run-on-google-cloud)
8. [System experiments](#system-experiments)
9. [Build the paper](#build-the-paper)
10. [Follow progress on the dashboard](#follow-progress-on-the-dashboard)

## What you need

| What | Version or kind | Needed for |
|---|---|---|
| Python | 3.11 | Every script |
| Java | 11 or later | Spark, which runs on Java |
| A WRDS account through Columbia | Username in the `WRDS_USER` environment variable or in `~/.pgpass`, password in `~/.pgpass` | Every `wrds_*` script (company results, earnings calls, lender data) |
| An OpenAI API key | In the environment variable `OPENAI_API_KEY_2` | Labelling SEC passages with `gpt-6-luna` |
| Your own email address | In the environment variable `SEC_CONTACT_EMAIL`, e.g. `export SEC_CONTACT_EMAIL=you@example.edu` | Downloading from the SEC, which asks every automated client for a contact email and refuses requests without one. Use your own address, so the SEC contacts you, not us, about your downloads |
| A Google Colab account with an L4 GPU | Colab Pro is enough | Labelling earnings-call passages with Qwen3-8B |
| The Google Cloud CLI (`gcloud`) | Any recent version | The full run only |
| A LaTeX installation with `latexmk` | e.g. MacTeX or TeX Live | Building the paper (or upload `paper/` to Overleaf) |

The repository holds none of these credentials and never should. WRDS sign-in also asks for a Duo approval on your phone, so the `wrds_*` scripts cannot run unattended.

### What you can run without a WRDS account

The WRDS data is licensed and is not in the repository, so a reader without WRDS cannot rerun the steps that pull it. This table shows what each part needs.

| Part | Needs |
|---|---|
| The 635 tests (`.venv/bin/python -m pytest -q`), which run on made-up data | Nothing beyond the install |
| The results explorer (`docs/explorer/index.html`), the demo (`docs/demo/index.html`) and the walkthrough (`docs/walkthrough.html`) | Nothing. Open them in a browser, offline |
| Redrawing the charts from the result tables in `results/` (Step 8 below) | Nothing beyond the install |
| Querying the public result tables with SQL | Google Cloud access to the BigQuery dataset `capex` |
| The paper's intervals and tests (`paper_stats.py`), which read the public result tables and `labeling/test_250.csv` | Nothing beyond the install |
| Picking the companies (Step 1), and so every later step that uses that list | A WRDS account |
| Downloading the SEC filings and pulling AI passages with Spark (Steps 2 and 3) | The company list from Step 1; Google Cloud for Dataproc |
| Labelling SEC passages (Step 6) | The passages from Step 3 and an OpenAI API key |
| Company data, earnings calls and lender data (Step 5), and so Q1 to Q3 | A WRDS account |

## Install the code

From the repository root:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
pytest
```

`pip install -e .` installs the `src` folder as a package, so every script runs as a module (e.g. `python -m src.ingest.sec_index`) and picks up code changes without reinstalling. Every test should pass. The tests use made-up data only, so they need no credentials and no network.

## Pick a run, trial or cloud

The same code runs in two places, and only a settings file changes between them. The environment variable `CAPEX_CONFIG` picks the file. Without it, the scripts use the trial settings.

| Run | Settings file | Companies | Data goes to | Public results go to |
|---|---|---|---|---|
| Laptop trial | `config/trial.yaml` | 106 (the 6 Big Tech firms plus 100 drawn at random) | `data/trial/` on the laptop | `results/trial/` |
| Full run | `config/cloud.yaml` | All 1,764 study firms | The private bucket `gs://eecs6893-final-project-515623-data` | `results/` |

```bash
export CAPEX_CONFIG=config/cloud.yaml   # the full run on Google Cloud
unset CAPEX_CONFIG                      # back to the laptop trial
```

The two runs write their public results to different folders, so rerunning the trial never replaces the full run's results.

## Run the pipeline step by step

Run every command from the repository root. Each script prints counts and timings only, never a company's data. The headings number this guide's own steps 1 to 8, and the Step in brackets is the execution plan's step.

### 1. Pick the companies (Step 6)

`wrds_sample.py` decides which companies the study covers. It sends SQL queries to WRDS and keeps US companies that are not banks or utilities, that were worth at least $300M at the end of 2022 and that stock analysts follow. This gives 1,764 study firms, the trial sample of 106 and a list of the 434 study firms in the S&P 500.

```bash
python -m src.ingest.wrds_sample
```

### 2. Download the SEC filings (Step 7)

`sec_index.py` lists every annual and quarterly report (10-K and 10-Q) of the sample firms from 2019 to 2026. `sec_download.py` then downloads the main document of each one, at most 10 requests a second as the SEC asks. A download can be stopped and restarted, since files already saved are skipped. The full run listed 51,829 filings. 3,075 of them were already saved by the trial, and the other 48,754 took 1.7 hours (8.2 a second).

```bash
python -m src.ingest.sec_index
python -m src.ingest.sec_download
```

### 3. Pull the AI passages out with Spark (Step 8)

`extract_ai_passages.py` is a Spark job. For every filing it removes the SEC header, turns the HTML into paragraphs and finds the paragraphs that contain an AI term. It keeps each such paragraph with one paragraph on either side for context, and packs the text into passages of at most 4,000 characters without losing any of it. On the laptop Spark runs on 4 cores. In the full run it runs on a Dataproc cluster (Google's managed Spark), as [The full run on Google Cloud](#the-full-run-on-google-cloud) describes. `check_passages.py` prints checks on the job's output.

```bash
python -m src.spark.extract_ai_passages
python -m src.spark.check_passages
```

### 4. Score each industry's exposure to AI (Step 9)

`public_download.py` fetches the public files. These are the AI exposure rating of each job (Eloundou et al. 2023, with Felten et al. as a check), a table that maps 2017 industry codes to 2022 ones, and three series from FRED, the St. Louis Fed's public data service, that Q1 uses (the 10-year Treasury yield, consumer prices and expected inflation). `exposure.py` then gives each 4-digit industry the average AI exposure of its jobs, weighted by how many people do each job (May 2022 data from the US Bureau of Labor Statistics, BLS).

The BLS website refuses scripts, so its jobs file `oesm22in4.zip` has to be downloaded once by hand in a browser and saved to `<data_root>/raw/public/` (Step 9 of the plan gives the link).

```bash
python -m src.ingest.public_download
python -m src.analysis.exposure
```

### 5. Pull the WRDS data (Steps 10 to 12)

`wrds_pull.py` pulls company results and analyst forecasts. `wrds_calls.py` pulls the AI-related parts of earnings calls. `wrds_lenders.py` pulls the lender data for Q3, which is analysts' forecasts of capital spending (capex), CDS spreads (the price of insuring a company's debt) and bond trades. `panel.py` joins the results into one table with a row per company and quarter. Each `wrds_*` script asks for one Duo approval.

```bash
python -m src.ingest.wrds_pull
python -m src.ingest.wrds_calls
python -m src.ingest.wrds_lenders
python -m src.analysis.panel
```

### 6. Label how far each company has got with AI (Steps 13 to 20)

Each passage gets one of four stages, defined with examples in the [labelling guide](labeling/labeling_guide.md). `none` means no real AI content. `talks` means AI as a trend, risk or plan. `testing` means a named pilot or trial. `using` means AI in regular use for a named purpose.

1. `build_units.py` turns SEC passages and call speaker turns into labelling units of at most 4,000 characters.
2. `label_units.py --source sec` sends the SEC units to `gpt-6-luna`, 7 requests at a time. That number keeps the run under the account's limit of 2,000,000 tokens a minute (see `config/cloud.yaml`). The full run labelled 51,583 SEC units this way in 2.9 hours, about 4.9 units a second. A crash loses little, since labels are saved in small files and a restart skips every unit that has one.
3. The call units are labelled by Qwen3-8B on a Colab GPU with [`notebooks/label_calls_colab.ipynb`](notebooks/label_calls_colab.ipynb). Call text is WRDS data, so it only ever goes to a model we run ourselves.
4. `keyword_baseline.py` labels every unit with fixed keyword rules, the baseline the model has to beat.
5. `score_accuracy.py` scores the model and the keyword rules on 250 SEC test units (see below).
6. `build_stage_table.py` gives each company one stage per quarter, the highest stage across its filings and calls.

```bash
python -m src.llm.build_units
python -m src.llm.label_units --source sec
python -m src.llm.keyword_baseline
python -m src.llm.draw_test_set --source sec
python -m src.llm.score_accuracy --sources sec --answers labeling/test_250_answers_fable.csv
python -m src.llm.build_stage_table
```

**The accuracy check (Step 18).** `draw_test_set.py` draws 250 SEC units the model labelled, 50 from each year 2022 to 2026, none of them used in the prompt's worked examples. The reference labels in `labeling/test_250_answers_fable.csv` come from Claude Fable 5.2, which labelled the 250 units blind, following the labelling guide. This was a team decision on 25 Nov 2026 in place of labelling by hand. Published studies find that a strong language model labels text more accurately than crowd workers and agrees with itself more often than trained human labellers agree with each other ([Gilardi, Alizadeh and Kubli, PNAS 2023](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC10372638/)). `score_accuracy.py` writes `labeling/test_250.csv` (each test unit with its reference, model and keyword stage) and `results/llm_accuracy.json`, which holds accuracy, Cohen's kappa (agreement beyond what chance would give) and a confusion table, for the model and for the keyword rules.

**The Batch API, a slower alternative.** `label_units_batch.py` sends the same SEC requests through OpenAI's Batch API at half the price, with answers due within 24 hours. In the full run each batch took 4 to 10 hours, and OpenAI lets this account have only 20,000,000 tokens waiting at a time, which is about 2,900 units per batch. So the run switched to live requests after 5,824 units. The script has three commands. `run` sends one batch after another, `collect` saves what has ended, and `submit` starts the next batch if there is room. A live run skips units still waiting in a batch, so no unit is paid for twice.

```bash
python -m src.llm.label_units_batch run --source sec
```

### 7. Answer the three questions (Steps 22 to 26)

| Script | Step | What it works out | Writes |
|---|---|---|---|
| `q1_reverse_dcf.py` | 22 | The AI revenue path each year to 2035 that today's share prices require, over a range of discount rates and AI profit margins | `q1_required_path.csv` |
| `q1_base_rate.py` | 23 | How many large companies since 1980 kept up that growth for 9 years, after inflation | `q1_base_rate*.csv` |
| `q2_event_study.py` | 24 | Quarter by quarter, how far the AI-exposed firms moved ahead of the least exposed after ChatGPT, with robustness checks | `q2_main.csv`, `q2_robustness.csv`, `q2_event_coefficients.csv` |
| `q2_usage.py` | 25 | How many firms use AI over time, the gap between talking about AI and using it, and whether users did better than non-users | `q2_usage.csv`, `q2_usage_association.csv`, `q2_usage_checks.csv`, `q2_adoption.csv`, `q2_hype_gap.csv` |
| `q3_lenders.py` | 26 | Share price, CDS and bond moves around an announcement of capital spending above the analysts' forecast | `q3_reactions.csv` |
| `q1_customer_payoff.py` | after 22 and 24 | What the US customers of the five builders (Microsoft, Alphabet, Amazon, Meta and Oracle) must earn back from AI by 2035. It gives the AI bill, the extra corporate profit growth it needs against every 9-year stretch since 1947, the bill per $100 of sales, and the productivity gain. Public statistics only | `q1_customer_payoff.csv`, `q1_profit_growth_history.csv`, `q1_productivity_history.csv` |

```bash
python -m src.analysis.q1_reverse_dcf
python -m src.analysis.q1_base_rate
python -m src.analysis.q2_event_study
python -m src.analysis.q2_usage
python -m src.analysis.q3_lenders
python -m src.analysis.q1_customer_payoff
```

Every table goes to the run's results folder (`results/trial/` or `results/`). Each script drops any group of fewer than 5 companies before writing, as the WRDS licence asks. On the full data `q2_event_study.py` takes about 52 minutes, almost all of it in the wild cluster bootstrap (9,999 repeats, which keep p-values reliable with only 162 industry groups).

### 8. Draw the charts and load BigQuery (Step 28)

`make_charts.py` draws all 12 figures from the result tables into the run's `figures/` folder, as PNG and PDF. Each chart checks its own title against the data, so a chart whose finding no longer holds stops with an error instead of printing an out-of-date title. `load_bigquery.py` loads the full run's public tables into the BigQuery dataset `capex`, so the demo can query them with SQL. It only accepts the full run's results.

```bash
python -m src.charts.make_charts
python -m src.charts.load_bigquery --project eecs6893-final-project-515623
```

The paper uses 4 of the charts, drawn again at the width they are printed at, without titles (the captions carry those) and in the STIX font, which matches the paper's Times text. `--paper` writes them into `paper/figures/` and only works with the full run's settings:

```bash
CAPEX_CONFIG=config/cloud.yaml python -m src.charts.make_charts --paper
```

`build_explorer.py` writes the data file of the results explorer [`docs/explorer/index.html`](docs/explorer/index.html) (Step 29). It copies the numbers the page's 10 sections show from 19 public result tables and `results/llm_accuracy.json` into `docs/explorer/data.js`, and stops if any row covers fewer than 5 companies. Like `load_bigquery.py`, it only accepts the full run's results. Rerun it whenever those tables change, then open the page by double-clicking it.

```bash
CAPEX_CONFIG=config/cloud.yaml python -m src.charts.build_explorer
```

`build_demo.py` writes the data file of the live demo page [`docs/demo/index.html`](docs/demo/index.html), `docs/demo/data.js`. It reads 7 public result tables and three hand-checked files in `data_public/` (the pipeline's figures, the Airflow task times and 4 SEC passages), and stops if a row covers fewer than 5 companies or the output holds a WRDS company id.

```bash
CAPEX_CONFIG=config/cloud.yaml python -m src.charts.build_demo
```

## Or run everything with Airflow

The Airflow pipeline in `dags/capex_pipeline.py` runs every step above in order, one task per script. Airflow lives in its own environment, `airflow_venv/`, so that its pinned packages never clash with the project's:

```bash
python3.11 -m venv airflow_venv
airflow_venv/bin/pip install "apache-airflow==2.10.5" \
  --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-2.10.5/constraints-3.11.txt"
export PATH="$PWD/airflow_venv/bin:$PATH"
export AIRFLOW_HOME=$PWD/airflow_home AIRFLOW__CORE__DAGS_FOLDER=$PWD/dags AIRFLOW__CORE__LOAD_EXAMPLES=False
airflow standalone
```

The web page at http://localhost:8080 shows the pipeline `capex_pipeline`. It runs only when started by hand, because the WRDS steps need a Duo approval. The run setting `refresh_ingest` decides whether the download steps run, so setting it to false reruns everything after the downloads on data already pulled. Airflow cannot start the Colab notebook, so the task `wait_for_call_labels` checks every 30 minutes until the call labels are in. For the full run, start Airflow from a terminal where `CAPEX_CONFIG=config/cloud.yaml`, `REGION` and `BUCKET` are set and `gcloud` works, since every task inherits that terminal's settings. Its `spark_extract` task then calls `run_spark_on_dataproc.sh`, with the cluster size set by the run setting `dataproc_workers` (default 8).

The trial run on 23 Nov 2026 passed all 14 processing and analysis tasks and skipped the 7 download tasks on purpose ([screenshot](docs/screenshots/airflow_trial_run.jpg)). The cloud run on 26 Nov 2026 passed all 16 processing and analysis tasks in 1 h 22 min with 8 Dataproc workers and reproduced every result table and chart exactly ([screenshot](docs/screenshots/airflow_cloud_run.png)). Most of that time is the Spark job (19 minutes) and the Q2 event study (52 minutes, mostly its bootstrap).

## Set up Google Cloud for the full run

The full run puts every input and output in a private Cloud Storage bucket instead of `data/`. The scripts read and write `gs://` paths through the Python library `gcsfs`, so the code does not change. Three kinds of machine share the work:

| Where | What runs there | Why there |
|---|---|---|
| Your laptop | Every step except the two below | WRDS sign-in needs a Duo approval, and the other steps are small enough for one machine |
| A Dataproc cluster | The Spark job (step 3) | It reads every filing of 1,764 companies, the one job that needs many machines |
| Colab with an L4 GPU | Labelling the call units with Qwen3-8B | Call text is WRDS data and may only reach a model we run ourselves |

### Once for the project (done on 23 Nov 2026)

The Google Cloud project is `eecs6893-final-project-515623`, paid from the $300 course credit, with a $50 budget alert. Jian Yang is the owner, and Vy and William are members with the Writer role. The project may run 32 virtual CPUs at once, so one cluster of 8 workers (20 CPUs) can run at a time. The bucket is in `us-east1`. For a new project, one person runs this after creating the project in the console:

```bash
gcloud services enable dataproc.googleapis.com compute.googleapis.com storage.googleapis.com
gcloud storage buckets create gs://$BUCKET --location=$REGION \
    --uniform-bucket-level-access --public-access-prevention
PROJECT_NUMBER=$(gcloud projects describe $PROJECT_ID --format='value(projectNumber)')
gcloud projects add-iam-policy-binding $PROJECT_ID \
    --member=serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com \
    --role=roles/dataproc.worker
gcloud compute routers create capex-router --network=default --region=$REGION
gcloud compute routers nats create capex-nat --router=capex-router --region=$REGION \
    --auto-allocate-nat-external-ips --nat-all-subnet-ip-ranges
gcloud compute networks subnets update default --region=$REGION --enable-private-ip-google-access
```

The role binding lets the cluster's machines run jobs and read and write the bucket. Columbia's settings forbid public addresses on machines, so the last three commands give the private machines a way out. The Cloud NAT gateway lets them download Python packages, and Private Google Access lets them reach the bucket. Then point `data_root` in `config/cloud.yaml` at the new bucket and commit the change, since the Dataproc script and the Colab notebook both run the committed code.

### Once on each laptop

1. Install the Google Cloud CLI (https://cloud.google.com/sdk/docs/install). Run `gcloud init`, choose "Create a new configuration", name it `capex-payoff`, sign in with your Columbia account and pick the project `eecs6893-final-project-515623`.

2. Let the Python scripts use your Google sign-in. `gcloud init` signs in the `gcloud` command only, and `gcsfs` looks for a separate sign-in called application default credentials:

```bash
gcloud auth application-default login
```

3. Add these lines to `~/.zshrc`, then open a new terminal:

```bash
export PROJECT_ID=eecs6893-final-project-515623
export REGION=us-east1
export BUCKET=${PROJECT_ID}-data
```

4. Check that you can reach the bucket. This prints its top-level folders and no error:

```bash
gcloud storage ls gs://$BUCKET
```

Columbia accounts have to sign in again every so often. When a command says "Reauthentication required", run `gcloud auth login`. When a Python script cannot reach the bucket, run `gcloud auth application-default login` again.

## The full run on Google Cloud

Run every command from the repository folder, since `CAPEX_CONFIG=config/cloud.yaml` is a path from there.

1. Download and pull the data (pipeline steps 1, 2, 4 and 5) from the laptop. The SEC download is the slow one, and the WRDS scripts can run in a second terminal at the same time.

```bash
export CAPEX_CONFIG=config/cloud.yaml
python -m src.ingest.wrds_sample
python -m src.ingest.sec_index
python -m src.ingest.sec_download
python -m src.ingest.public_download
gcloud storage cp data/trial/raw/public/oesm22in4.zip gs://$BUCKET/raw/public/
python -m src.analysis.exposure
python -m src.ingest.wrds_pull
python -m src.ingest.wrds_calls
python -m src.ingest.wrds_lenders
```

2. Run the Spark job on Dataproc. The argument is the number of worker machines, 2 or more, or 0 for a single machine. The full run used 8 workers, and the job took 14.7 minutes.

```bash
scripts/run_spark_on_dataproc.sh 8
```

[`scripts/run_spark_on_dataproc.sh`](scripts/run_spark_on_dataproc.sh) stops at once if `src/` or `config/cloud.yaml` has uncommitted changes, since the cluster only gets committed code. It creates a cluster with a name of its own, installs the pinned Python packages, submits the job and prints its output. It saves a record of the run (machine types, timings and Spark's own event log) to `gs://$BUCKET/logs/<cluster name>/`, then deletes the cluster, whether the job passed or failed. If the script itself is stopped, the cluster deletes itself after 30 minutes with no job running, or after 6 hours in any case. To check that nothing is left running, and so costing money:

```bash
gcloud dataproc clusters list --region=$REGION
```

3. Build the units and label the SEC units from the laptop (step 6).

4. Label the call units in Colab. Make `code.zip` from the committed code and copy it to the bucket, where the notebook fetches it:

```bash
git archive --format=zip -o code.zip HEAD
gcloud storage cp code.zip gs://$BUCKET/code/colab/code.zip
```

Open [`notebooks/label_calls_colab.ipynb`](notebooks/label_calls_colab.ipynb) in Colab, change the runtime type to L4, set `RUN = "cloud"` in the first code cell and run the cells in order. The first cell prints a Google sign-in link. Sign in with the account that can read the bucket (e.g. a Columbia account) and paste the code it shows back into the box under the cell. The full run labelled 52,012 call units at 2.43 units a second, about 6 hours. Colab Pro has no background execution, so keep the browser tab open and the computer awake. A restart skips every unit that already has a saved label.

5. Finish step 6 and run steps 7 and 8 from the laptop.

## System experiments

These two tests measure the system itself for the paper's System section.

**Spark speed test (Step 21).** The same Spark job runs on the 2024 filings (0.91 GB) on one machine and on 2, 4 and 8 workers, twice each, one cluster at a time. The one machine is an `e2-highmem-4` (4 CPUs, 32 GB). The plan's 16 GB machine ran out of memory, because a one-machine cluster also runs the Spark driver and Hadoop's services.

```bash
scripts/run_spark_speed_test.sh
CAPEX_CONFIG=config/cloud.yaml python -m src.analysis.spark_scaling
```

The first command lists each finished run in `gs://$BUCKET/logs/speed-test/manifest.csv`. If a run fails, the test stops, and running the command again skips the finished runs. The second command writes `results/spark_scaling.csv` with the seconds, speed-up against one machine and cost per GB of each run. It takes today's prices from Google's price list (the Cloud Billing Catalog API). If Google answers that the Cloud Billing API is off for the project, run `gcloud services enable cloudbilling.googleapis.com` once.

**Language-model speed and cost table (Step 19).** `llm_runs.py` reads the saved label files of the full run (only their token counts, timings and file times, never the text) and writes `results/llm_runs.csv`, which gives units an hour, tokens, hours and cost per 1,000 units for the live API, the Batch API and vLLM on the L4. Prices come from `data_public/llm_prices.csv`, with the source of each.

```bash
CAPEX_CONFIG=config/cloud.yaml python -m src.analysis.llm_runs
```

## Build the paper

The paper is IEEE two-column LaTeX in `paper/`. `paper_stats.py` works out the confidence intervals and tests the paper quotes, from the public result tables and `labeling/test_250.csv`, into `results/paper_stats.csv`. Then `latexmk` builds `paper/main.pdf`:

```bash
CAPEX_CONFIG=config/cloud.yaml python -m src.analysis.paper_stats
cd paper && latexmk -pdf main.tex
```

The draft build marks every item still to fill in (e.g. the authors' UNIs) as a yellow `[TO FILL]` and counts them in a red box on page 1. The folder also builds on Overleaf as it is.

## Follow progress on the dashboard

The progress dashboard shows every step of the plan with its status, what it does in plain words, its technical details, its results and the decisions made along the way. It is one HTML page with no server, so open it straight from the folder:

```bash
open docs/progress-dashboard/index.html
```

That shows the laptop trial. Add `?run=cloud` to the address in the browser to see the full run (`docs/progress-dashboard/index.html?run=cloud`). The trial reads `docs/progress-dashboard/status.js` and the full run reads `cloud_status.js`, so updating a step means editing those files. [`docs/walkthrough.html`](docs/walkthrough.html) is an illustrated tour of the whole project from data to results, and also opens in any browser.
