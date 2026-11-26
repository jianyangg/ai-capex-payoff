# AI Capex Payoff

Is Big Tech's AI spending paying off? This is the final project for EECS E6893 Big Data Analytics (Columbia, Fall 2026) by Jian Yang Lim, Vy Dang and William Deng.

The project reads SEC filings, earnings calls and market data for 1,764 US companies. A Spark job pulls the passages that mention AI out of the filings. Language models then label how far each company has got with AI, from only talking about it to using it in regular work. The analysis uses those labels and the companies' results to answer three questions:

1. **Q1.** How much AI revenue do the share prices of Microsoft, Alphabet, Amazon, Meta and Oracle require, and has any large company ever grown that fast?
2. **Q2.** Did companies in AI-exposed industries pull ahead after ChatGPT's release on 30 Nov 2022, and do the companies that actually use AI do better than the ones that don't?
3. **Q3.** Do shareholders and lenders react when these companies spend more than analysts expected?

The same code ran twice. The laptop trial (finished 23 Nov 2026) used 106 companies, i.e. the 6 Big Tech firms plus 100 drawn at random. The full run on Google Cloud (24 to 25 Nov 2026) used all 1,764 study firms. Only a settings file differs between the two.

To set the project up and run it yourself, follow [SETUP.md](SETUP.md).

## Where to look

| To see | Open |
|---|---|
| How to install and run every step, on a laptop or on Google Cloud | [SETUP.md](SETUP.md) |
| Each step's status, what it does, its result and the decisions made | The progress dashboard, [`docs/progress-dashboard/index.html`](docs/progress-dashboard/index.html). It opens in any browser with no server. Add `?run=cloud` to the address for the full run, or leave it off for the trial. |
| An illustrated tour of the project from data to results | [`docs/walkthrough.html`](docs/walkthrough.html), also opens in a browser |
| Why each step is done the way it is, step by step | [`docs/execution-plan.md`](docs/execution-plan.md) |
| What is left to do, with deadlines | [`TODO.md`](TODO.md) |
| How a passage gets its AI stage | [`labeling/labeling_guide.md`](labeling/labeling_guide.md) |
| The full run's result tables and charts | [`results/`](results/) and [`results/figures/`](results/figures/) |
| The trial's result tables and charts, kept for comparison | [`results/trial/`](results/trial/) and [`results/trial/figures/`](results/trial/figures/) |

## What the full run found

Every number below comes from the full run and is in a table in `results/`. The trial's number is given next to it where the two differ, since 106 companies are far fewer than 1,764 and some trial results moved. All p-values come from the scripts named in [SETUP.md](SETUP.md), step 7.

### The AI labels

109,419 AI passages were labelled with a stage. `gpt-6-luna` labelled the 57,407 passages from SEC filings, and Qwen3-8B, run on our own Colab GPU, labelled the 52,012 from earnings calls, since call text is licensed and may not go to a hosted model. On 250 SEC test passages, the model got 81.2% of stages right (Cohen's kappa 0.605, i.e. agreement beyond what chance would give), against 58.4% (kappa 0.076) for fixed keyword rules. The reference labels for that test come from Claude Fable 5.2 working blind from the labelling guide, a team decision in place of labelling by hand. The model is cautious. It calls 49 test passages `using` where the reference has 66, and 43 of its 49 are right. So it misses about a third of real users, which makes every gap between users and non-users below a lower bound.

The share of company-quarters at `using` rose every year, from 12.0% in 2022 to 35.1% in 2026, and 1,141 of the 1,762 labelled firms reach `using` at least once ([`stage_by_industry_quarter.csv`](results/stage_by_industry_quarter.csv)).

### Q1. What the share prices require

| | Full run | Trial |
|---|---|---|
| AI revenue a year needed by 2035 to justify the five builders' prices | $1.7tn to $6.8tn (prices of 23 Nov 2026) | $1.6tn to $6.5tn (prices of 20 Nov 2026) |
| Of 506 companies with at least $31bn of sales since 1980, how many kept 20% real growth a year for 9 years | 12 | 12 |
| The most the five largest firms ever sold together in one year | $3.05tn (2025 dollars, in 2012) | Same |

The required revenue is at the level of the five largest firms' all-time record combined sales, and almost no large company has ever grown fast enough to get there. The charts are [`q1_required_path`](results/figures/q1_required_path.png), [`q1_base_rate`](results/figures/q1_base_rate.png) and [`q1_level_check`](results/figures/q1_level_check.png).

### Q2. Did AI-exposed firms do better after ChatGPT?

The main test compares the third of firms whose industries are most exposed to AI (563 firms) with the least exposed third (588), before and after ChatGPT, each firm against its own normal level. Exposure is the industry average of a published per-job AI exposure rating (Eloundou et al. 2023), weighted by employment.

| Measure | Full run (1,151 firms) | Trial (70 firms) |
|---|---|---|
| Operating margin | +2.1 points, p 0.16 | -1.1 points, p 0.71 |
| Revenue per employee | 0.0%, p 0.99 | -1.2%, p 0.92 |
| Analyst forecast revisions | +0.027, p 0.29 | -0.02, p 0.73 |
| Smallest margin effect the test could detect | 3.5 points | 7.8 points |

None of the three is significant, and none passes the equivalence test (a check that the effect is too small to matter), so the answer is "not yet visible", not "no effect". Revenue per employee was already drifting before ChatGPT (p 0.003), so that measure is weak. Four of the alternative ways of measuring exposure find small gains, and every significant result points up. The charts are [`q2_event_study`](results/figures/q2_event_study.png) and [`q2_robustness`](results/figures/q2_robustness.png).

The AI labels show who actually adopted. Among the most exposed firms the share of company-quarters at `using` went from 23.7% in 2022 to 65.8% in 2026, against 4.2% to 23.8% for the least exposed ([`q2_adoption`](results/figures/q2_adoption.png)). Firms that use AI did not clearly do better than firms that don't (margin +0.5 points, p 0.59). Heavier users did somewhat better on two measures, i.e. firms that were `using` in more of the quarters from 2022 Q4 to 2024 Q4 (revenue per employee +7.8%, p 0.024; forecast revisions +0.067, p 0.015). That result gets stronger when chip and computer makers such as Nvidia are left out, so they do not drive it. It is a link, not a cause, because firms choose how much to use AI ([`q2_usage_effect`](results/figures/q2_usage_effect.png)).

### Q3. Do shareholders and lenders react?

None of the 40 estimates is significant, the same as in the trial. Those cover share price, CDS and bond reactions to capital spending above the analysts' forecast, for all events and for heavy and light borrowers ([`q3_reactions`](results/figures/q3_reactions.png)).

## How the system is built

| Part | Tool | Where it runs | Size in the full run |
|---|---|---|---|
| Download SEC filings | Python, at the SEC's limit of 10 requests a second | Laptop, into a private Cloud Storage bucket | 51,829 filings |
| Pull out AI passages | Spark | Dataproc, 8 workers | 61,888 passages in 14.7 minutes |
| Pull company, call and lender data | SQL on WRDS | Laptop | 1,764 firms, 2019 to 2026 |
| Label SEC passages | `gpt-6-luna` through the OpenAI API | Laptop | 57,407 passages, about 5.3 a second |
| Label call passages | Qwen3-8B on vLLM | Colab, one L4 GPU | 52,012 passages, 2.43 a second |
| Analysis | pandas, pyfixest, SciPy | Laptop | 52,054 company-quarters |
| Run every step in order | Airflow 2.10.5 | Laptop | 21 tasks |
| Query the results | BigQuery | Google Cloud | 13 public tables, dataset `capex` |

## What is in this repository

| Path | What it holds |
|---|---|
| `config/` | `trial.yaml` for the laptop and `cloud.yaml` for Google Cloud, with the same keys and different values |
| `src/common/` | Shared helpers that load the settings, read and write files on disk or in the bucket, start Spark, connect to WRDS and follow the SEC's download rules |
| `src/ingest/` | Scripts that download SEC filings and public files, and pull tables from WRDS |
| `src/spark/` | The Spark job that pulls AI passages out of the filings, and its checks |
| `src/llm/` | The labelling prompt and client, the keyword baseline, the accuracy check and the stage table |
| `src/analysis/` | The company panel, one script for each question, and the Spark speed test's table |
| `src/charts/` | `make_charts.py`, which draws every figure, and `load_bigquery.py` |
| `dags/` | The Airflow pipeline |
| `scripts/` | The Dataproc scripts for the Spark job and the Spark speed test |
| `notebooks/` | The Colab notebook that labels earnings-call text on a GPU |
| `labeling/` | The labelling guide, the hand-labelled development passages, the 250 test passages and their reference labels |
| `data_public/` | Small tables built by hand from SEC filings and company investor pages |
| `results/` | The full run's result tables and charts, with the trial's in `results/trial/` |
| `docs/` | The execution plan, the progress dashboard and the walkthrough |
| `tests/` | `pytest` tests on made-up data |
| `data/` | The trial's local data. Scripts create it, and it is never committed. |

## Data rules

Most of the data comes from WRDS (Wharton Research Data Services) under Columbia's licence, so four rules apply to everything this repository holds or publishes.

- No WRDS data goes into git. `.gitignore` keeps out `data/`, every Parquet file and every CSV file except the labelling files, `data_public/` and the result tables.
- Every published number is a total over at least 5 companies, and smaller groups are dropped, counts included. Each analysis script, each chart and the BigQuery loader check this before writing.
- Earnings-call text is WRDS data, so it is only ever read by a model we run ourselves (Qwen3-8B in Colab). Text from SEC filings is public and goes to a hosted model.
- Quotes come from SEC filings and company investor pages only, never from earnings calls.

## What is not done yet

- The Spark speed test on 1, 2, 4 and 8 machines (Step 21), running on 26 Nov 2026.
- The LLM speed and cost test in Colab (Step 19).
- One complete Airflow run in cloud mode with a screenshot (Step 27).
- The interactive results explorer (Step 29), the paper (draft due 1 Dec, final 18 Dec), the slides and demo (11 Dec) and the video.

| Date | Milestone | Status |
|---|---|---|
| 13 Nov 2026 | Proposal presented | Done |
| 14 to 23 Nov 2026 | Laptop trial of every step | Done |
| 24 to 25 Nov 2026 | Full cloud run of labelling and analysis | Done |
| 1 Dec 2026 | Paper draft | Not started |
| 7 Dec 2026 | Results frozen | In progress |
| 11 Dec 2026 | Oral presentation and working demo | Not started |
| 18 Dec 2026 | Paper (10 pages), code, YouTube video | Not started |
