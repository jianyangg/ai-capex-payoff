# AI Capex Payoff

Is Big Tech's AI spending paying off? This is the final project for EECS E6893 Big Data Analytics (Columbia, Fall 2026) by Jian Yang Lim, Vy Dang and William Deng.

The project reads SEC filings, earnings calls and market data for US companies. A Spark job pulls the passages that mention AI out of the filings, and a language model labels how far each company has got with AI. The analysis then answers three questions:

1. **Q1.** How much AI revenue do the stock prices of Microsoft, Alphabet, Amazon, Meta and Oracle require, and has any large company ever grown that fast?
2. **Q2.** Did companies in AI-exposed industries pull ahead after ChatGPT's release on 30 Nov 2022, and do the companies that actually use AI do better than the ones that don't?
3. **Q3.** Do shareholders and lenders react when these companies spend more than analysts expected?

The same code runs in two places, and only a settings file changes between them. The trial run uses a laptop and 106 companies: the 6 Big Tech firms plus 100 drawn at random. The full run uses Google Cloud and all 1,764 study firms.

## Where the project stands

The laptop trial finished on 23 Nov 2026, and the full cloud run has not started. The preliminary results of the trial are summarised under [Preliminary results](#preliminary-results-trial-run) at the end of this README, with charts in `results/figures/` and tables in `results/`. Every number in this README comes from the trial, so it may change in the full run. Each chart checks its own title against the data, so a chart whose finding no longer holds stops with an error instead of printing an out-of-date title.

| Date | Milestone | Status |
|---|---|---|
| 13 Nov 2026 | Proposal presented | Done |
| 14 to 23 Nov 2026 | Laptop trial of every step | Done |
| By 7 Dec 2026 | Full cloud run, hand-labelled accuracy check, results frozen | Not started |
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
| `notebooks/` | The Colab notebook that labels earnings-call text on a GPU. |
| `labeling/` | The labelling guide and the hand-labelled SEC passages. |
| `data_public/` | Small tables built by hand from SEC filings and company investor pages. |
| `results/` | Result tables and figures. Every number in them covers at least 5 companies. |
| `docs/` | The execution plan and the progress dashboard. |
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

Before the first cloud run, replace `REPLACE_ME_BUCKET` in `config/cloud.yaml` with the real bucket name.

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

In the trial, 4,882 SEC units and 5,091 call units were labelled. The blind accuracy check against 250 hand-labelled units (Step 18) has not been done yet, so the stages are not yet validated.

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

- The full run on Google Cloud with all 1,764 study firms.
- The blind accuracy check of the AI labels against 250 hand-labelled units (Step 18).
- The Spark scaling test on 2, 4 and 8 cloud machines (Step 21) and the full labelling speed and cost test (Step 19).
- Loading the results into BigQuery (Step 28), the interactive explorer (Step 29), the paper, the demo and the video (Steps 30 to 32).
