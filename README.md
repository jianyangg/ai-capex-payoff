# AI Capex Payoff

Is Big Tech's AI spending paying off? This is the final project for EECS E6893 Big Data Analytics (Columbia, Fall 2026) by Jian Yang Lim, Vy Dang and William Deng.

The project reads SEC filings, earnings calls and market data for US companies. A Spark job pulls the passages that mention AI out of the filings, and a language model labels how far each company has got with AI. The analysis then answers three questions:

1. **Q1.** How much AI revenue do the stock prices of Microsoft, Alphabet, Amazon, Meta and Oracle require, and has any large company ever grown that fast?
2. **Q2.** Did companies in AI-exposed industries pull ahead after ChatGPT's release on 30 Nov 2022, and do the companies that actually use AI do better than the ones that don't?
3. **Q3.** Do shareholders and lenders react when these companies spend more than analysts expected?

The same code runs in two places, and only a settings file changes between them. The trial run uses a laptop and 106 companies: the 6 Big Tech firms plus 100 drawn at random. The full run uses Google Cloud and all 1,764 study firms.

## Where the project stands

The laptop trial finished on 23 Nov 2026, and the full cloud run started on 24 Nov 2026. So far it has downloaded the data for all 1,764 firms, pulled 61,888 AI passages out of 51,829 SEC filings with Spark on 8 Dataproc workers (14.7 minutes for the job), and built 109,419 labelling units (57,407 from SEC filings, 52,012 from earnings calls). Labelling is under way:

- SEC units: 1,000 were labelled live by `gpt-6-luna` as a cost check (0 errors). A test batch of 100 more was sent to OpenAI's Batch API on 24 Nov and had not been answered by the end of that day; the remaining 56,307 go in once the test batch comes back clean.
- Call units: Qwen3-8B is set up on a Colab L4 GPU. On the 60 hand-labelled development units (SEC passages, since only those have hand labels), it got 89.4% of AI stages right with Cohen's kappa 0.622 (agreement beyond what chance would give), against 83.6% and 0.586 for `gpt-6-luna` on the same units. Both scores count only the 47 units that are not worked examples inside the prompt. At the speed of that check (1.8 units a second, 32 at a time), labelling all 52,012 call units takes about 7.9 hours; the full run has not started.

The preliminary results of the trial are summarised under [Preliminary results](#preliminary-results-trial-run) at the end of this README, with charts in `results/figures/` and tables in `results/`. Every number in this README comes from the trial, so it may change in the full run. Each chart checks its own title against the data, so a chart whose finding no longer holds stops with an error instead of printing an out-of-date title.

| Date | Milestone | Status |
|---|---|---|
| 13 Nov 2026 | Proposal presented | Done |
| 14 to 23 Nov 2026 | Laptop trial of every step | Done |
| By 7 Dec 2026 | Full cloud run, hand-labelled accuracy check, results frozen | In progress |
| 1 Dec 2026 | Paper draft | Not started |
| 11 Dec 2026 | Oral presentation and working demo | Not started |
| 18 Dec 2026 | Paper (10 pages), public code release, YouTube video | Not started |

The step-by-step plan is in [`docs/execution-plan.md`](docs/execution-plan.md). The live progress of each step is in [`docs/progress-dashboard/index.html`](docs/progress-dashboard/index.html), which opens in any browser.

## What is in this repository

| Path | What it holds |
|---|---|
| `config/` | `trial.yaml` for the laptop and `cloud.yaml` for Google Cloud. Both have the same keys with different values. |
| `src/common/` | Shared helpers. They load the settings, read and write files on disk or in a Google Cloud bucket, start Spark, connect to WRDS and follow the SEC's download rules. |
| `src/ingest/` | Scripts that download SEC filings and public files, and pull tables from WRDS. |
| `src/spark/` | The Spark job that pulls AI passages out of the filings, and its checks. |
| `src/llm/` | The labelling prompt, the labelling client, the keyword baseline and the hand-labelling tools. |
| `src/analysis/` | The company panel and one script for each research step (Q1, Q2, Q3). |
| `src/charts/` | The chart code: `make_charts.py` draws every figure from the result tables. |
| `dags/` | The Airflow pipeline that runs every script in order. |
| `scripts/` | `run_spark_on_dataproc.sh`, which runs the Spark job on a Google Cloud cluster. |
| `notebooks/` | The Colab notebook that labels earnings-call text on a GPU. |
| `labeling/` | The labelling guide and the hand-labelled SEC passages. |
| `data_public/` | Small tables built by hand from SEC filings and company investor pages. |
| `results/` | Result tables and figures. Every number in them covers at least 5 companies. |
| `docs/` | The execution plan, the progress dashboard and [`walkthrough.html`](docs/walkthrough.html), an illustrated tour of the whole project from data to results (open it in a browser). |
| `TODO.md` | What is left to do until the end of the project, with deadlines. |
| `tests/` | `pytest` tests, 348 in total. |
| `data/` | Local data of the trial run. The scripts create it, and it is never committed (see the next section). |

## Data rules

Most of the data comes from WRDS (Wharton Research Data Services) under Columbia's licence, so four rules apply to everything this repository holds or publishes:

- No WRDS data goes into git. `.gitignore` keeps out `data/`, every Parquet file and every CSV file except the hand labels, `data_public/` and `results/`.
- Every published number is a total over at least 5 companies, and smaller groups are dropped, counts included. Each analysis script and each chart checks this before writing.
- Earnings-call text is WRDS data, so it is only ever read by a model we run ourselves (Qwen3-8B on vLLM in Colab). Text from SEC filings is public and goes to a hosted model (`gpt-6-luna`).
- Quotes come from SEC filings and company investor pages only, never from earnings calls.

## Setup

The code needs Python 3.11 and Java 11 or later, since Spark runs on Java. From the repository root:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
pytest
```

`pip install -e .` installs the `src` folder as a package, so every script runs as a module, e.g. `python -m src.ingest.sec_index`, and picks up code changes without reinstalling. `pytest` should print `348 passed`.

You must supply three things the repository does not hold:

| What | Where it goes | Needed for |
|---|---|---|
| A WRDS account through Columbia | Username in the `WRDS_USER` environment variable or in `~/.pgpass`; password in `~/.pgpass` | Every `wrds_*` script |
| An OpenAI API key | The environment variable `OPENAI_API_KEY_2` | Labelling SEC passages |
| A Google Colab account with an L4 GPU | Colab | Labelling earnings-call passages |

The settings file is picked by the environment variable `CAPEX_CONFIG`. Without it, the scripts use `config/trial.yaml`:

```bash
export CAPEX_CONFIG=config/cloud.yaml   # the full run on Google Cloud
unset CAPEX_CONFIG                      # back to the laptop trial
```

The cloud run needs a few more steps first, listed under [Running on Google Cloud](#running-on-google-cloud).

## Running the pipeline, step by step

The steps below run in the order of the execution plan, and the step numbers match it. Each script prints counts and timings only, never a company's data. Run every command from the repository root.

### 1. Pick the companies (Step 6)

`wrds_sample.py` decides which companies the study covers. It sends SQL queries to WRDS and keeps US companies that are not banks or utilities, that were worth at least $300M at the end of 2022 and that stock analysts follow. In the trial this gave 1,764 study firms, a trial sample of 106 and a list of 434 study firms in the S&P 500.

```bash
python -m src.ingest.wrds_sample
```

### 2. Download the SEC filings (Step 7)

`sec_index.py` lists every annual and quarterly report (10-K and 10-Q) of the sample firms from 2019 to 2026. `sec_download.py` then downloads the main document of each one, at most 10 requests a second as the SEC asks. Downloading can be stopped and restarted, since files already saved are skipped.

```bash
python -m src.ingest.sec_index
python -m src.ingest.sec_download
```

### 3. Pull the AI passages out with Spark (Step 8)

`extract_ai_passages.py` is a Spark job. For every filing it removes the SEC header, turns the HTML into paragraphs and finds the paragraphs that contain an AI term. It keeps each such paragraph with one paragraph on either side for context, and packs the text into passages of at most 4,000 characters without losing any of it. Filings are independent of each other, so Spark only has to spread them over the CPU cores. On the laptop Spark runs on 4 cores, and in the full run on a Dataproc cluster (Google's managed Spark). `check_passages.py` prints the checks to run on its output.

```bash
python -m src.spark.extract_ai_passages
python -m src.spark.check_passages
```

### 4. Score each industry's exposure to AI (Step 9)

`public_download.py` fetches the public files: the AI exposure rating of each job (Eloundou et al. 2023, with Felten et al. as a check), a table that maps 2017 industry codes to 2022 ones, and three FRED series (the 10-year Treasury yield, consumer prices and expected inflation) that Q1 uses. `exposure.py` then gives each 4-digit industry the average AI exposure of its jobs, weighted by how many people do each job (BLS May 2022 data). The industries are split into thirds, and the most and least exposed thirds are compared in Q2.

```bash
python -m src.ingest.public_download
python -m src.analysis.exposure
```

### 5. Pull the WRDS data (Steps 10 to 12)

These scripts pull company results and analyst forecasts (`wrds_pull.py`), the AI-related parts of earnings calls (`wrds_calls.py`) and the lender data for Q3: capex forecasts, CDS spreads (the price of insuring a company's debt) and bond trades (`wrds_lenders.py`). `panel.py` joins the results into one table with a row per company and quarter.

```bash
python -m src.ingest.wrds_pull
python -m src.ingest.wrds_calls
python -m src.ingest.wrds_lenders
python -m src.analysis.panel
```

### 6. Label how far each company has got with AI (Steps 13 to 20)

Each passage gets one of four stages: `none`, `talks` (mentions AI as a trend, risk or plan), `testing` (a named pilot or trial) or `using` (AI in regular use for a named purpose). The stages are defined with examples in [`labeling/labeling_guide.md`](labeling/labeling_guide.md).

1. `build_units.py` turns SEC passages and call speaker turns into labelling units of at most 4,000 characters.
2. People hand-label a development set of 60 SEC units with `draw_sheet.py`, `label_form.py` and `collect_labels.py`. The worked examples in the prompt come from this set.
3. `label_units.py --source sec` sends the SEC units to the hosted model. The call units are labelled by Qwen3-8B on a Colab GPU with [`notebooks/label_calls_colab.ipynb`](notebooks/label_calls_colab.ipynb).
4. `keyword_baseline.py` labels every unit with fixed keyword rules, the baseline the model has to beat.
5. `build_stage_table.py` gives each company one stage per quarter: the highest stage across its filings and calls.

```bash
python -m src.llm.build_units
python -m src.llm.label_units --source sec
python -m src.llm.keyword_baseline
python -m src.llm.build_stage_table
```

**Labelling SEC units without a computer left running.** `label_units.py` waits for every reply, so the full run's 57,000 SEC units would need the laptop awake for about four hours. `label_units_batch.py` sends the same requests through OpenAI's Batch API instead, which answers within 24 hours at half the price. `submit` uploads requests for SEC units that have no saved label yet and writes the batch ids to `<data_root>/derived/labels/sec_batches.json`. `collect`, run any time later, saves the labels of every batch that has ended into the same folder and format as `label_units.py`; the column `mode` says `batch` or `live`. A batch reply that is not a valid label is asked for once more, live, as in `label_units.py`. A request that got no reply (the 24 hours ran out, or OpenAI returned an error) is not saved, and the next `submit` sends it again. OpenAI sends no email or other notice when a batch ends, so running `collect` is how you find out; it prints each batch's state and how many of its requests have been answered. Only `--source sec` is accepted: call text is WRDS data and never goes to a hosted service. The two ways can be used side by side on the same folder. `label_units --source sec` leaves out every unit that is in a batch not yet collected (it reads `sec_batches.json`) and prints how many, so no unit is paid for twice. Each run names its label files after itself, e.g. `part-20261125T113000Z-a1b2c3d4-00000.parquet` (UTC start time, 8 random characters, then the file's number within that run), so `collect` and a live run writing at the same time never replace each other's files. Files named `part-00000.parquet` by earlier runs are read as before.

The units cannot all be sent at once. OpenAI limits how many tokens one organisation may have waiting in batches of one model at the same time. For `gpt-6-luna` on this account the limit is 20,000,000 tokens (measured on 24 Nov 2026: the first full submit made 8 batches of about 40 million tokens each, and OpenAI refused 7 of them straight away with the error `token_limit_exceeded`). It is not a daily quota: the room comes back as soon as a batch finishes. The limit is the setting `batch_max_enqueued_tokens` in the config file. `submit` now cuts each batch to at most 90% of it, which is about 2,900 SEC units, and starts a batch only if it fits beside the batches still running. So the batches go one at a time, about 20 of them for the 56,307 units that were left. The script has no tokenizer, so it estimates a request's tokens from its size in bytes, on the high side (about 15% above what OpenAI counted for the trial's units).

`run` does the repeating for you. Every 10 minutes (`--wait-minutes` changes that) it runs `collect`, then `submit` if there is room, and prints one line of counts: labels saved, units left, batches running and estimated tokens waiting. It ends when every unit has a saved label or a logged error and no batch is running. The computer has to stay on only for `run` to start the next batch; a batch already started keeps running at OpenAI either way. `run` can be stopped with Ctrl-C and started again at any time, and running `collect` and `submit` by hand does the same job. It stops with an error if OpenAI refuses three batches in a row.

```bash
python -m src.llm.label_units_batch run --source sec        # collect and submit, batch after batch, until all are labelled
python -m src.llm.label_units_batch submit --source sec     # by hand: start the next batch if there is room; --limit N sends at most N units
python -m src.llm.label_units_batch collect --source sec    # by hand: save what has ended; safe to run again and again
```

In the trial, 4,882 SEC units and 5,091 call units were labelled. The blind accuracy check against 250 hand-labelled units (Step 18) has not been done yet, so the stages are not yet validated.

**Blind accuracy check (Step 18).** Once both sources are labelled and `keyword_baseline.py` has run, draw the test set: 250 SEC units and 100 call units the model labelled, none of them on an earlier sheet, the same number from each year 2022 to 2026.

```bash
python -m src.llm.draw_test_set --source sec    # writes labeling/test_250_sheet_<name>.csv and ..._form.html
python -m src.llm.draw_test_set --source call   # writes the same files under <data_root>/labeling/ only
```

Each of the three labellers (`jl`, `vd`, `wd`) gets 100 SEC units and 33 or 34 call units. 50 of the SEC units are on two people's sheets, unmarked, to measure how often two people agree. No form shows the model's or the keyword rules' label. Each labeller opens their own `..._form.html` in a browser, labels every unit following the guide (keys `0` to `3` pick the stage, `I`/`P`/`B`/`N` the use type, Enter moves on; answers are saved in the browser as they go), presses "Download my answers" and puts the downloaded `..._answers.csv` next to their sheet. Earnings-call text is WRDS data: copy the call form from the bucket to your own laptop, outside the repo, copy the answers file back to the same bucket folder, then delete both from the laptop. Never put either in `labeling/`.

```bash
gcloud storage cp gs://$BUCKET/labeling/test_calls_100_sheet_jl_form.html ~/Downloads/
gcloud storage cp ~/Downloads/test_calls_100_sheet_jl_answers.csv gs://$BUCKET/labeling/
python -m src.llm.score_accuracy --sources sec call   # after all three have finished both
```

`score_accuracy.py` writes `results/llm_accuracy.json`: for SEC and for calls, accuracy, Cohen's kappa and a confusion table for the model against people and for the keyword baseline against people, kappa between two people on the 50 shared SEC units, and whether the plan's pass rule holds (model kappa at least 0.7 and above the baseline's). Where two people disagree on a shared unit, the lower stage counts, as the guide's rule 2 says. It also writes `labeling/test_250.csv`, the SEC test units with their human, model and baseline stages.

### 7. Answer the three questions (Steps 22 to 26)

| Script | Step | What it works out | Writes |
|---|---|---|---|
| `q1_reverse_dcf.py` | 22 | The AI revenue path each year to 2035 that today's share prices require, over a range of discount rates and AI profit margins | `results/q1_required_path.csv` |
| `q1_base_rate.py` | 23 | How many large companies since 1980 kept up that growth for 9 years, after inflation | `results/q1_base_rate*.csv` |
| `q2_event_study.py` | 24 | Quarter by quarter, how far the AI-exposed firms moved ahead of the least exposed after ChatGPT, with 10 robustness checks | `results/q2_main.csv`, `q2_robustness.csv`, `q2_event_coefficients.csv` |
| `q2_usage.py` | 25 | How many firms use AI over time, the gap between talking about AI and using it, and whether users did better than non-users | `results/q2_usage*.csv`, `q2_adoption.csv`, `q2_hype_gap.csv` |
| `q3_lenders.py` | 26 | Share price, CDS and bond moves in the two days around an announcement of capital spending above the analysts' forecast | `results/q3_reactions.csv` |

```bash
python -m src.analysis.q1_reverse_dcf
python -m src.analysis.q1_base_rate
python -m src.analysis.q2_event_study
python -m src.analysis.q2_usage
python -m src.analysis.q3_lenders
```

### 8. Draw the charts (Step 28)

`make_charts.py` draws every figure from the result tables into `results/figures/`, as PNG and PDF. Two charts about the system (Spark speed-up and labelling cost) wait for data from the full run, and the script says so when it skips them.

```bash
python -m src.charts.make_charts
```

### 9. Or run everything at once with Airflow (Step 27)

The Airflow pipeline in `dags/capex_pipeline.py` runs every step above in the right order. Airflow lives in its own environment, `airflow_venv/`, so that its pinned packages never clash with the project's:

```bash
python3.11 -m venv airflow_venv
airflow_venv/bin/pip install "apache-airflow==2.10.5" \
  --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-2.10.5/constraints-3.11.txt"
export PATH="$PWD/airflow_venv/bin:$PATH"
export AIRFLOW_HOME=$PWD/airflow_home AIRFLOW__CORE__DAGS_FOLDER=$PWD/dags AIRFLOW__CORE__LOAD_EXAMPLES=False
airflow standalone
```

The web page at http://localhost:8080 shows the pipeline `capex_pipeline`, which only runs when started by hand because the WRDS steps need a phone sign-in approval. Its run setting `refresh_ingest` decides whether the download steps run. Set it to false to rerun everything after the downloads on data already pulled. Airflow can't start the Colab notebook, so the step `wait_for_call_labels` checks every 30 minutes until the call labels are in.

The trial run on 23 Nov 2026 passed all 14 processing and analysis steps and skipped the 7 download steps on purpose (screenshot: `results/figures/airflow_trial_run.jpg`).

## Running on Google Cloud

The full run uses the same scripts as the trial, with `CAPEX_CONFIG=config/cloud.yaml`. That settings file puts every input and output in a private Cloud Storage bucket (Google's file storage) instead of `data/`. The scripts read and write `gs://` paths through the Python library `gcsfs`, so the code does not change. Three kinds of machine share the work:

| Where | What runs there | Why there |
|---|---|---|
| Your laptop | Every step except the two below, including the Airflow pipeline. The scripts read and write the bucket. | WRDS sign-in needs a phone approval, and the remaining steps are small enough for one machine. |
| A Dataproc cluster (Google's managed Spark) | The Spark job of pipeline step 3 above | It reads every filing of 1,764 companies, which is the one job that needs many machines. |
| Colab with an L4 GPU | Labelling the earnings-call units with Qwen3-8B | Earnings-call text is WRDS data and may only reach a model we run ourselves. |

None of this has run on Google Cloud yet. The commands below were written from the Google Cloud documentation as of 23 Nov 2026 and reviewed once, but are untested. Two things in particular are unchecked until the first run: that the cluster installs the pinned packages within Dataproc's 10-minute limit for creating a cluster, and that its Spark 3.5.3 works with pandas 2.3.3 and pyarrow 26 (the laptop runs Spark 3.5.9 with them).

### One-time setup

The project is set up once, and then each teammate sets up their own laptop.

**The project (done on 23 Nov 2026).** The Google Cloud project is `eecs6893-final-project-515623`, paid from the $300 course credit, with a $50 budget alert. Jian Yang is the owner, and Vy and William are members with the Writer role. The project may run 32 virtual CPUs at once, more than the 20 that a cluster of 8 workers needs, so one full-size cluster can run at a time. The Dataproc, Compute Engine and Cloud Storage services are on. The private bucket `gs://eecs6893-final-project-515623-data` is in `us-east1`, and the cluster's machines may use it. `data_root` in `config/cloud.yaml` points at it. The commands that did this are in Step 2 of [`docs/execution-plan.md`](docs/execution-plan.md) and in the next paragraph, for a new project.

For a new project, one person runs, after the console steps:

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

The last command gives the cluster's machines the Dataproc Worker role. The last three create a Cloud NAT gateway and turn on Private Google Access. Columbia's settings forbid public addresses on machines, so the cluster's machines are private: the gateway lets them download Python packages, and Private Google Access lets them reach the bucket. The machines run as the project's default Compute Engine service account (a Google account for programs, not people), and the role lets them run jobs and read and write the bucket. Then point `data_root` in `config/cloud.yaml` at the new bucket and commit the change, since the Dataproc script and the Colab notebook both run the committed code.

**Each teammate's laptop.** Every person who runs a step does this once:

1. Install the Google Cloud CLI (https://cloud.google.com/sdk/docs/install). Then run `gcloud init`, choose "Create a new configuration", name it `capex-payoff`, sign in with your Columbia account and pick the project `eecs6893-final-project-515623`. A separate configuration keeps your other Google Cloud projects' settings as they were. Switch between them with `gcloud config configurations activate <name>`.

2. Let the Python scripts use your Google login. `gcloud init` signs in the `gcloud` command only. `gcsfs` (the library behind every `gs://` read and write) looks for a separate login called application default credentials, which this command creates:

```bash
gcloud auth application-default login
```

3. Add these lines to `~/.zshrc`, so every new terminal has the names that later commands use, then open a new terminal:

```bash
export PROJECT_ID=eecs6893-final-project-515623
export REGION=us-east1
export BUCKET=${PROJECT_ID}-data
```

4. Check that you can reach the bucket. This prints the bucket's top-level folders, or nothing while it is empty, and no error:

```bash
gcloud storage ls gs://$BUCKET
```

Columbia accounts have to sign in again every so often. When a command says "Reauthentication required", run `gcloud auth login`, and if a Python script fails to reach the bucket, run `gcloud auth application-default login` again.

### The full run, in order

Run every command from the repository folder, since `CAPEX_CONFIG=config/cloud.yaml` is a path from there.

1. Download and pull the data (pipeline steps 1, 2, 4 and 5 above) from the laptop, with the cloud settings:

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

The `gcloud storage cp` line copies the BLS jobs file, which `exposure` needs. The BLS website refuses scripts, so `public_download` cannot fetch that file: it was downloaded once by hand in a browser for the trial (see Step 9 of the execution plan) and is copied up from there. Each `wrds_` script asks for one Duo approval. The SEC download takes about 70 minutes and the other scripts can run in a second terminal at the same time, since only the SEC download uses the SEC's limit of 10 requests a second.

2. Run the Spark job (pipeline step 3) on Dataproc. The argument is the number of worker machines, 2 or more, or 0 for a single machine:

```bash
scripts/run_spark_on_dataproc.sh 8
```

[`scripts/run_spark_on_dataproc.sh`](scripts/run_spark_on_dataproc.sh) does five things:

- It stops at once if `data_root` in `cloud.yaml` is not `gs://$BUCKET`, or if `src/` or `cloud.yaml` has uncommitted changes, since the cluster only gets committed code.
- It packs the committed `src` folder into `src.zip` and copies it, the job script and `cloud.yaml` to `gs://$BUCKET/code/`.
- It creates a cluster named after you and the time, e.g. `capex-spark-jianyang-143005`, so two teammates' runs never touch each other's cluster. The cluster uses Dataproc image 2.2 (Spark 3.5 and Python 3.11, the versions `requirements.txt` pins) and installs the job's Python packages at the exact versions in `requirements.txt`. Its machines have private addresses only, since Columbia's Google Cloud settings forbid public ones. They download the packages through the project's Cloud NAT gateway, which lets private machines reach the internet while nothing outside can connect in.
- It submits the job with `src.zip` and `cloud.yaml` attached and prints the job's output in the terminal.
- It saves a record of the run to `gs://$BUCKET/logs/<cluster name>/`, since the console forgets a cluster once it is deleted and the report needs these details: `cluster.yaml` (machine types and number of workers), `job.yaml` (the job's state and timings), `job_output.txt` (what the job printed) and `spark-events/` (Spark's own log with the time of every stage, which the speed-up chart uses).
- It deletes the cluster when the job ends, whether it passed or failed.

To take screenshots for the report first, start it with `PAUSE_BEFORE_DELETE=1 scripts/run_spark_on_dataproc.sh 8`. The script then waits for Enter before deleting the cluster. While it waits, the cluster's Web Interfaces tab in the console opens Spark's own pages (stages, workers, timings). Screenshots go in `docs/screenshots/`.

If the script itself is stopped, the cluster deletes itself after 30 minutes with no job running, or after 6 hours in any case. To check that nothing is left running, and so costing money:

```bash
gcloud dataproc clusters list --region=$REGION
```

3. Build the labelling units (step 6) from the laptop, as in the trial. Then label the SEC units through the Batch API, at half the live price (see "Labelling SEC units without a computer left running" in step 6). OpenAI lets this account have only 20,000,000 tokens waiting in batches at a time, so the units go as about 20 batches, one after the other. `run` sends each batch when the one before has ended and stops when every unit is labelled:

```bash
python -m src.llm.label_units_batch run --source sec        # add --wait-minutes N to change the 10 minutes between checks
```

If the laptop cannot stay on, stop `run` with Ctrl-C and start it again later, or run the two steps by hand:

```bash
python -m src.llm.label_units_batch collect --source sec    # save the labels of the batches that have ended
python -m src.llm.label_units_batch submit --source sec     # start the next batch if there is room
```

4. Label the call units in Colab. Make `code.zip` from the committed code and copy it to the bucket, where the notebook fetches it:

```bash
git archive --format=zip -o code.zip HEAD
gcloud storage cp code.zip gs://$BUCKET/code/colab/code.zip
```

`--format=zip` matters only if the output name does not end in `.zip`: without it, `git archive` picks the format from the file name and writes a tar file, which `unzip` in the notebook rejects.

Open [`notebooks/label_calls_colab.ipynb`](notebooks/label_calls_colab.ipynb) in Colab on any Google account with an L4 GPU, change the runtime type to L4, set `RUN = "cloud"` in the first code cell and run the cells in order. The first cell prints a Google sign-in link: open it, sign in with the account that can read the bucket (e.g. a Columbia account), and paste the code it shows back into the box under the cell. Colab's own sign-in pop-up is not used, because it only offers the account that owns the Colab session, and a personal Colab Pro account cannot read the bucket. The notebook then checks that it can read the bucket before vLLM starts, reads the units from the bucket and writes the labels back to it.

The notebook first labels the 60 hand-labelled call units and prints the accuracy against the people's labels, so you can check the model before the long run. The full run labels about 52,000 call units in about 7.9 hours (projected from the speed of the 60-unit check on an L4, not yet measured on the full data). On Colab Pro the L4 used about 2.33 compute units an hour on 24 Nov, so the run needs about 18 units. Colab Pro (unlike Pro+) has no background execution, so the runtime may be stopped if the notebook's browser tab is closed or the computer sleeps; keep both open. The labels are written to the bucket in files of 500 (`llm.labels_per_file` in `cloud.yaml`), and a restart skips every unit that already has a saved label. So a disconnect loses at most the last 500 labels' work: signing in again and rerunning the cells continues from there.

5. Finish pipeline step 6 and run steps 7 and 8 from the laptop, as in the trial.

Instead of steps 1 to 5 by hand, the Airflow pipeline (pipeline step 9) runs them all, except the Colab notebook it waits for. Start `airflow standalone` from a terminal where `CAPEX_CONFIG=config/cloud.yaml`, `REGION` and `BUCKET` are set and `gcloud` works, since every task inherits that terminal's settings. Its `spark_extract` task then calls `run_spark_on_dataproc.sh`, and the run setting `dataproc_workers` (default 8) sets the cluster's size.

### Spark speed test (Step 21)

The speed test measures how much faster the Spark job gets with more machines. It runs the job on the 2024 filings only, on one machine and on 2, 4 and 8 workers, twice each, one cluster at a time:

```bash
scripts/run_spark_speed_test.sh
CAPEX_CONFIG=config/cloud.yaml python -m src.analysis.spark_scaling
```

The first command calls `run_spark_on_dataproc.sh` eight times and lists each finished run in `gs://$BUCKET/logs/speed-test/manifest.csv`. If one run fails, the test stops there. Running the command again skips the runs already in that list and repeats the failed one. The second command reads each run's record from the bucket and writes `results/spark_scaling.csv`: per run, the seconds the job took, the speed-up against one machine and the cost per GB of input. It takes today's prices from Google's price list (the Cloud Billing Catalog API), signed in as you through `gcloud auth application-default login`, and saves the prices it used in `results/spark_scaling_prices.csv`. If Google answers that the Cloud Billing API is not turned on for the project, run `gcloud services enable cloudbilling.googleapis.com` once. The second command is untested against the real price list (see the notes at the top of `src/analysis/spark_scaling.py` for what it looks for).

## Preliminary results (trial run)

These are preliminary results from the trial run on 106 companies, and the full run may change them. Each finding links to its chart in `results/figures/` (PNG, with a PDF beside it). The numbers behind every chart are in the tables in `results/`, listed with the script that writes them in step 7 above.

| Question | Finding | Figure |
|---|---|---|
| Q1 | The five builders' share prices need $1.6tn to $6.5tn a year of AI revenue by 2035, with middle cases of $2.8tn to $3.2tn. | [`q1_required_path`](results/figures/q1_required_path.png) |
| Q1 | After inflation, that means 43 to 70% growth a year from reported AI revenue ($62bn), or 12 to 30% from all cloud revenue ($469bn). No company in the data since 1980 grew that fast over 9 years. Of 506 companies with at least $31bn in sales, 12 ever kept up 20% a year. | [`q1_base_rate`](results/figures/q1_base_rate.png) |
| Q1 | In 2025 dollars, the required 2035 AI revenue is close to the most the five largest companies ever sold together in one year: $3.05tn, in 2012. | [`q1_level_check`](results/figures/q1_level_check.png) |
| Q2 | Firms in AI-exposed industries did not pull ahead after ChatGPT on operating margin (p = 0.71), revenue per employee (p = 0.92) or analyst forecast revisions (p = 0.73). Margin gains above about 4 points are ruled out; smaller ones are not. | [`q2_event_study`](results/figures/q2_event_study.png) |
| Q2 | All 10 alternative ways of running the comparison give the same answer. | [`q2_robustness`](results/figures/q2_robustness.png) |
| Q2 | AI use is real: since ChatGPT, the share of firms using AI rose from 24% to 63% in AI-exposed industries and from 7% to 25% in the least exposed (averages over four quarters, to 2026 Q2). | [`q2_adoption`](results/figures/q2_adoption.png) |
| Q2 | More firms talk about AI than use it: 18 to 37 in every 100, depending on the sector. | [`q2_talk_vs_use`](results/figures/q2_talk_vs_use.png) |
| Q2 | Firms using AI did no better after ChatGPT than firms not using it (48 against 38 firms), however "using" is defined. | [`q2_usage_effect`](results/figures/q2_usage_effect.png) |
| Q3 | Neither shareholders nor lenders react when the AI builders spend more than analysts expected. Spending 10 points above the forecast moves CDS spreads by at most 0.26 basis points and bond prices by at most 0.03%. | [`q3_reactions`](results/figures/q3_reactions.png) |

Two limits matter for reading Q2. First, in the two years before ChatGPT the AI-exposed firms were already drifting down against the others on forecast revisions (p = 0.03) and revenue per employee (p = 0.05); removing that drift still shows no gain. Second, the comparison of AI users with non-users shows a link, not a cause, because stronger firms can afford AI sooner.

## What is not done yet

- Labelling the full run's units: the SEC units through the Batch API and the call units in Colab, then steps 7 and 8 on all 1,764 study firms.
- The blind accuracy check of the AI labels against 250 hand-labelled units (Step 18).
- The Spark scaling test on 2, 4 and 8 cloud machines (Step 21) and the full labelling speed and cost test (Step 19).
- Loading the results into BigQuery (Step 28), the interactive explorer (Step 29), the paper, the demo and the video (Steps 30 to 32).
