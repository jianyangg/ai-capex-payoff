# AI Capex Payoff

Is Big Tech's AI spending paying off? This is the final project for EECS E6893 Big Data Analytics (Columbia, Fall 2026) by Jian Yang Lim, Vy Dang and William Deng.

Start with [the paper](paper/main.pdf), [the results explorer](https://jianyangg.github.io/ai-capex-payoff/docs/explorer/), [the live demo](https://jianyangg.github.io/ai-capex-payoff/docs/demo/) and [the walkthrough](https://jianyangg.github.io/ai-capex-payoff/docs/walkthrough.html). The three pages run in the browser from these links, which GitHub Pages serves from this repository. In a clone they also open by double-clicking.

## The answer

**Not visibly yet. For it to pay off at the level today's share prices assume, US company profits must grow faster than they ever have when starting from a record high. In the central case, AI must make US companies 28% more profitable in 2035 than they would otherwise be.**

- **What the share prices require (Q1).** The share prices of Microsoft, Alphabet, Amazon, Meta and Oracle (called the five builders below) on 23 Nov 2026 only make sense if AI brings them $1.7tn to $6.8tn of revenue a year by 2035, $3.2tn in the central case. No US firm of similar size has kept up that growth for nine years since 1980. In the central case, US businesses would pay about $1.3tn for AI in 2035, so their profits would have to grow 6.2% a year after inflation for nine years, against the usual 3.3%. That happened in only 2 of the 70 nine-year stretches since 1947, namely 1958 to 1967 (7.1%) and 2001 to 2010 (6.9%). Both started just after a fall in profits, so part of their growth may be a rebound. The AI case has no such head start, since it starts from 2025, when profits were the highest on record. Whole industries have been priced this way before. In 1845 British railway share prices implied revenue growing 39% to 58% a year to 1852, and revenue grew 14% (Odlyzko, 2010).
- **Whether customers are gaining (Q2).** Firms are adopting AI fast. Counting each firm once per quarter, the share whose filings or calls show AI in regular use rose from 12.0% in 2022 to 28.3% in 2025. But firms in AI-exposed industries show no clear gain since ChatGPT (operating margin +2.1 points, p 0.16). The heaviest users are ahead by 7.8% on revenue per employee, a link rather than proof.
- **Whether investors react (Q3).** Shareholders and lenders show no measurable reaction to the builders spending more than analysts expected, so the people funding the buildout are not yet worried.

So AI spending has not visibly paid off yet, and it is too early to rule out that it will. The central case asks the five builders to sell about 50 times the AI revenue Microsoft and Amazon report today, and asks US profits to grow faster than they ever have from a record high. Margins at AI-exposed firms are 2.1 points ahead against the roughly 1 point needed, but that could still be chance, so the margin gap is the number to watch as new quarters arrive. A slow start is not new. Electricity raised factory productivity only about four decades after the first central power station (David, 1990), while today's share prices give AI until 2035.

## How we answered it

The project reads SEC filings, earnings calls and market data for 1,764 US firms. A Spark job pulls the passages that mention AI out of the filings. Language models then label how far each firm has got with AI, from only talking about it to using it in regular work. The analysis uses those labels and the firms' results to answer three questions:

1. **Q1.** How much AI revenue do the share prices of Microsoft, Alphabet, Amazon, Meta and Oracle require, and has any large firm ever grown that fast?
2. **Q2.** Did firms in AI-exposed industries pull ahead after ChatGPT's release on 30 Nov 2022, and do the firms that actually use AI do better than the ones that don't?
3. **Q3.** Do shareholders and lenders react when these firms spend more than analysts expected?

## What the full run found

Every number below comes from the full run and is in a table in `results/`. The trial's number is given next to it where the two differ, since 106 firms are far fewer than 1,764 and some trial results moved. All p-values come from the scripts named in [SETUP.md](SETUP.md), step 7, and are wild cluster bootstrap p-values unless stated.

### The AI labels

109,419 AI passages were labelled with a stage. `gpt-6-luna` labelled the 57,407 passages from SEC filings, and Qwen3-8B, run on our own Colab GPU, labelled the 52,012 from earnings calls, since call text is licensed and may not go to a hosted model. On 250 SEC test passages, the model got 81.2% of stages right (Cohen's kappa 0.605, i.e. agreement beyond what chance would give), against 58.4% (kappa 0.076) for fixed keyword rules. The plan's bar was a kappa of 0.7, so the labels fall short of it, and the paper reports that as it is. The reference labels for the test come from Claude Fable 5.2 working blind from the labelling guide, a team decision in place of labelling by hand. Call labels have no blind test. The model is cautious. It calls 49 test passages `using` (AI in regular use for a named purpose) where the reference has 66, and 43 of its 49 are right. So it misses about a third of real users. Those firms end up counted as non-users, which probably makes every gap between users and non-users below smaller than it really is.

Counting each firm once per quarter, the share at `using` rose every year, from 12.0% in 2022 to 17.3% in 2023, 22.9% in 2024 and 28.3% in 2025. 2026 is left out of that comparison because only part of the year is reported so far. 1,141 of the 1,762 labelled firms reach `using` at least once ([`stage_by_industry_quarter.csv`](results/stage_by_industry_quarter.csv)).

### Q1. What the share prices require

| | Full run | Trial |
|---|---|---|
| AI revenue a year needed by 2035 to justify the five builders' prices | $1.7tn to $6.8tn (prices of 23 Nov 2026) | $1.6tn to $6.5tn (prices of 20 Nov 2026) |
| Of 506 firms with at least $31bn of real sales in some year since 1980, how many kept 20% real growth a year for 9 years | 12 | 12 |
| The most the five largest firms ever sold together in one year | $3.05tn (2025 dollars, in 2012) | Same |

The required revenue is at the level of the five largest firms' all-time record combined sales, and almost no large firm has ever grown fast enough to get there.

### From the builders' revenue to their customers' profits

`q1_customer_payoff.py` turns the required revenue round and asks what the paying customers, US businesses, must earn from AI. Three assumptions carry it, each given as a low, central and high value. The first is the share of the builders' revenue paid by US customers (51%, 56%, 61%, from their 10-K filings). The second is the share that businesses must earn back with new value, since consumer subscriptions and advertising money moved from elsewhere need none (60%, 75%, 90%). The third is how much extra cash flow customers want per $1 paid ($1, $1.50, $2). Each case also takes the matching required revenue, i.e. the lowest ($1.68tn), the middle ($3.16tn) or the highest ($6.83tn) of the 18 Q1 cases.

| Case | AI bill paid by US businesses in 2035 | Of every $100 of sales | Profits in 2035 must be higher by | Real profit growth needed a year (normal 3.3%) | Share of 9-year stretches since 1947 that reached it |
|---|---|---|---|---|---|
| Low | $0.52tn | $0.75 | 7% | 4.1% | 31% (22 of 70) |
| Central | $1.34tn | $1.92 | 28% | 6.2% | 3% (2 of 70) |
| High | $3.77tn | $5.42 | 105% | 11.9% | None |

The two stretches that reached the central case's 6.2% are 1958 to 1967 (7.1%, the best on record) and 2001 to 2010 (6.9%). Both started just after a fall in profits. Profits fell 11% in 1958 and 5% in 2001, so part of each stretch's growth may be a rebound. The AI case starts from 2025, when profits were the highest on record ($4.02tn), so it has no such head start and the bar is harder than the count of 2 suggests (BEA corporate profits, FRED `A051RC1A027NBEA`). Fast profit growth did not always lift share prices. After inflation, the S&P 500 rose 6.2% a year in 1958 to 1967 but fell 2.8% a year in 2001 to 2010, since it started just after the dot-com peak of 2000 (Robert Shiller's free monthly S&P 500 data). The results explorer draws both lines since 1947, from [`q1_profits_and_prices.csv`](results/q1_profits_and_prices.csv). In the high case profits would have to double, which has never happened.

The profit figures count the gain before the AI bill is paid, i.e. the extra cash flow AI must create. Profits are BEA corporate profits (FRED `A051RC1A027NBEA`), projected to 2035 at their own 1995 to 2025 growth. As a cross-check in productivity terms, the central case needs output per hour worked to grow about 0.5 points a year faster, about a third of the extra growth of the 1995 to 2004 computer and internet boom. The chart is [`q1_customer_payoff`](results/figures/q1_customer_payoff.png), and the tables are [`q1_customer_payoff.csv`](results/q1_customer_payoff.csv), [`q1_profit_growth_history.csv`](results/q1_profit_growth_history.csv) and [`q1_productivity_history.csv`](results/q1_productivity_history.csv). The Q1 charts are [`q1_required_path`](results/figures/q1_required_path.png), [`q1_base_rate`](results/figures/q1_base_rate.png) and [`q1_level_check`](results/figures/q1_level_check.png).

### Q2. Did AI-exposed firms do better after ChatGPT?

The main test compares the third of firms whose industries are most exposed to AI (563 firms) with the least exposed third (588), before and after ChatGPT, each firm against its own normal level. Exposure is the industry average of a published per-job AI exposure rating (Eloundou et al. 2023), weighted by employment. Forecast revisions are the analysts raising their earnings forecast minus those cutting it, per 100 analysts following the firm.

| Measure | Full run (1,151 firms) | Trial (70 firms) |
|---|---|---|
| Operating margin | +2.1 points, p 0.16 | -1.1 points, p 0.71 |
| Revenue per employee | 0.0%, p 0.99 | -1.2%, p 0.92 |
| Analyst forecast revisions | +2.7 points, p 0.29 | -2.0 points, p 0.73 |
| Smallest margin effect the test could detect | 3.5 points | 7.8 points |

None of the three is significant, and none passes the equivalence test (a check that the effect is too small to matter), so the answer is "not yet visible", not "no effect". Revenue per employee was already drifting before ChatGPT (p 0.003 over the last two years before it), so that measure is weak. The 28 other versions of the test each change one choice, e.g. a different exposure rating. Four of them have p below 0.10 and all four point up, but only one is below 0.05 (forecast revisions under the Felten et al. exposure score, +4.8 points, p 0.044). The charts are [`q2_event_study`](results/figures/q2_event_study.png) and [`q2_robustness`](results/figures/q2_robustness.png).

The AI labels show who actually adopted. Among the most exposed firms, counting each firm once per quarter, the share at `using` went from 23.7% in 2022 to 51.9% in 2025, against 4.2% to 13.0% for the least exposed ([`q2_adoption`](results/figures/q2_adoption.png)). Firms that use AI did not clearly do better than firms that don't (margin +0.5 points, p 0.59). Heavier users, i.e. firms that were `using` in more of the quarters from 2022 Q4 to 2024 Q4, did better on two measures (revenue per employee +7.8%, p 0.024; forecast revisions +6.7 points, p 0.015). That result gets stronger when the 157 makers of computers, chips and electronics (industry code NAICS 334, e.g. Nvidia) are left out (revenue per employee +10.3%, p 0.004), and holds when each measure's top and bottom 1% of firms are dropped (+9.1%, p 0.012), so a few firms do not drive it ([`q2_usage_checks.csv`](results/q2_usage_checks.csv)). It is a link, not a cause, because firms choose how much to use AI ([`q2_usage_effect`](results/figures/q2_usage_effect.png)).

### Q3. Do shareholders and lenders react?

None of the 40 estimates has a clustered p-value below 0.05, and the smallest is 0.25, the same answer as in the trial. The estimates cover share price, CDS (the price of insuring a firm's debt) and bond reactions to capital spending above the analysts' forecast, for 22 builders (the five plus chip, server, network and data-centre firms), for all events and for heavy and light borrowers ([`q3_reactions`](results/figures/q3_reactions.png)). With a few hundred events the intervals are wide, so moderate reactions cannot be ruled out.

## How the system is built

| Part | Tool | Where it runs | Size in the full run |
|---|---|---|---|
| Download SEC filings | Python, at the SEC's limit of 10 requests a second | Laptop, into a private Cloud Storage bucket | 51,829 filings |
| Pull out AI passages | Spark | Dataproc, 8 workers | 61,888 passages in 14.7 minutes |
| Pull company, call and lender data | SQL on WRDS | Laptop | 1,764 firms, 2019 to 2026 |
| Label SEC passages | `gpt-6-luna` through the OpenAI API | Laptop | 57,407 passages, about 4.9 a second |
| Label call passages | Qwen3-8B on vLLM | Colab, one L4 GPU | 52,012 passages, 2.43 a second |
| Analysis | pandas, pyfixest, SciPy | Laptop | 52,054 rows, one per firm and quarter |
| Run every step in order | Airflow 2.10.5 | Laptop | 23 tasks, of which 16 ran and the 7 download tasks were skipped on purpose, 1 h 22 min ([screenshot](docs/screenshots/airflow_cloud_run.png)) |
| Query the results | BigQuery | Google Cloud | 23 public tables, dataset `capex` |

The labelling runs themselves give the speed and cost of each way of running a language model (Step 19 of the execution plan). The three rows use different models on different text, so they describe the setups as used, not a ranking.

| Setup | Units | Units an hour | Hours | Cost per 1,000 units at list prices |
|---|---|---|---|---|
| `gpt-6-luna`, OpenAI live API, 7 requests at a time | 51,583 SEC | 17,496 | 2.9 | $0.56 |
| `gpt-6-luna`, OpenAI Batch API | 5,824 SEC | 231 | 25.2 | $0.28 |
| Qwen3-8B on vLLM, one Colab L4 GPU, 32 requests at a time | 52,012 call | 8,748 | 5.9 | $0.03 |

The Batch API costs half as much per token, but OpenAI let this account have only 20 million tokens waiting at once, so the batches ran one after another and took 4 to 10 hours each. That is why the run switched to live requests. Our own GPU was the cheapest per unit, and it is also the only option the licence allows for call text. The API costs in the table are list prices times the tokens in the label files, $28.84 for the live run and $1.63 for the batches. The real OpenAI bill for every request in the project was $12.82 (OpenAI usage page, 26 Nov 2026), because every request starts with the same labelling guide and 93% of input tokens were served from OpenAI's cheaper prompt cache. The GPU cost counts labelling hours only. The chart is [`sys_llm_runs`](results/figures/sys_llm_runs.png), and the table is [`llm_runs.csv`](results/llm_runs.csv).

The Spark speed test (Step 21 of the execution plan) ran the same job on the 2024 filings (0.91 GB) on four cluster sizes, twice each. Times are the average of the two runs.

| Cluster | CPUs running Spark tasks | Run time | Speed-up against one machine | Cost per GB of input |
|---|---|---|---|---|
| One `e2-highmem-4` machine | 4 | 10.1 minutes | 1.0 | $0.04 |
| 2 workers | 4 | 9.7 minutes | 1.04 | $0.06 |
| 4 workers | 8 | 6.4 minutes | 1.59 | $0.06 |
| 8 workers | 16 | 5.0 minutes | 2.03 | $0.08 |

Four times the CPUs made the job twice as fast, at almost twice the cost per GB. Two things do not get faster with more machines. Every run lists and reads the same files from the bucket, and Spark spends time starting the job and handing out tasks. On a job this small those parts are a large share of the run time. The chart is [`sys_spark_scaling`](results/figures/sys_spark_scaling.png), and the table is [`spark_scaling.csv`](results/spark_scaling.csv).

## Run it yourself

Follow [SETUP.md](SETUP.md) to install the code and run every step, on a laptop or on Google Cloud. The same code ran twice. The laptop trial (14 to 23 Nov 2026) used 106 firms, i.e. the 6 Big Tech firms plus 100 drawn at random. The full run on Google Cloud (24 to 26 Nov 2026) used all 1,764 study firms. Only a settings file differs between the two. The WRDS steps need your own WRDS account.

## How to read this repository

Read the files in this order. Each one goes deeper than the one before it.

1. This README gives the question, the answer, the main numbers, how the system is built and a map of the folders. Everything in the repository serves one question, "Is Big Tech's AI spending paying off?", which the project splits into Q1 to Q3 (listed under "How we answered it").
2. [`paper/main.pdf`](paper/main.pdf) is the 9-page report and the fullest account of the methods, results and limits. GitHub shows it in the browser. Its LaTeX source is [`paper/main.tex`](paper/main.tex).
3. [`docs/demo/index.html`](docs/demo/index.html) is the live demo for the class presentation. It shows how we got the answer. It is a guided, 3-minute replay of the recorded full run that follows one paragraph of one SEC report through each stage of the pipeline (download, Spark, the language-model label, the adoption timeline) and ends on the answer. The presenter moves through it with the arrow keys, and only one thing is on screen at a time. Press `d` for the notes behind each step.
4. [`docs/explorer/index.html`](docs/explorer/index.html) is the results explorer. It shows what we found, and lets you test it. It opens with the question and the short answer, then lays out the 10 result sections under the five questions that build the answer (what the share prices require, whether customers could pay, whether customers are gaining, whether investors react, and how we know), and closes with the answer so far. Every control can be changed, e.g. the discount rate or the sector, so a reader can check how much the answer depends on our choices.

   Both pages keep the main question, "Is Big Tech's AI spending paying off?", in view, and each part says what it adds to the answer. Both open from a clone by double-clicking, with no server and no internet, and both show the full run. GitHub only shows HTML files as source code.
5. [`docs/walkthrough.html`](docs/walkthrough.html) is an illustrated tour of the project from the data to the results. Open it from a clone in the same way.
6. [SETUP.md](SETUP.md) says how to install the code and run every step, on a laptop or on Google Cloud.
7. For depth, three documents explain the choices behind each step.
   - [`docs/execution-plan.md`](docs/execution-plan.md) says why each step is done the way it is, step by step.
   - The progress dashboard, [`docs/progress-dashboard/index.html?run=cloud`](docs/progress-dashboard/index.html), gives each step's status, result and the decisions made on the way. Open the file in a browser and add `?run=cloud` to the address for the full run. Without it, the page shows the laptop trial.
   - [`labeling/labeling_guide.md`](labeling/labeling_guide.md) says how a passage gets its AI stage.
8. For the code, start at [`dags/capex_pipeline.py`](dags/capex_pipeline.py), the Airflow pipeline. It lists the pipeline's 23 tasks, and its last lines give the order they run in. Most tasks run one script in `src/` as `python -m src.<folder>.<script>`. Two differ. `spark_extract` runs the Spark job on the laptop in the trial, and through [`scripts/run_spark_on_dataproc.sh`](scripts/run_spark_on_dataproc.sh) on Dataproc in the full run. `wait_for_call_labels` only waits until the Colab notebook has labelled every call passage. A few steps are run by hand and are not in the pipeline. These are the accuracy check (`src/llm/draw_test_set.py` and `src/llm/score_accuracy.py`), the BigQuery load, the explorer and demo builds, the paper's statistics (`src/analysis/paper_stats.py`) and the Spark speed test. [SETUP.md](SETUP.md) gives the command for each.

Other places to look:

| To see | Open |
|---|---|
| What is left to do, with deadlines | [`TODO.md`](TODO.md) |
| The full run's result tables and charts | [`results/`](results/) and [`results/figures/`](results/figures/) |
| The trial's result tables and charts, kept for comparison | [`results/trial/`](results/trial/) and [`results/trial/figures/`](results/trial/figures/) |
| The Airflow screenshots of the trial run and the cloud run | [`docs/screenshots/`](docs/screenshots/) |

## What is in this repository

| Path | What it holds |
|---|---|
| `config/` | `trial.yaml` for the laptop and `cloud.yaml` for Google Cloud, with the same keys and different values |
| `src/common/` | Shared helpers that load the settings, read and write files on disk or in the bucket, start Spark, connect to WRDS and follow the SEC's download rules |
| `src/ingest/` | Scripts that download SEC filings and public files, and pull tables from WRDS |
| `src/spark/` | The Spark job that pulls AI passages out of the filings, and its checks |
| `src/llm/` | The labelling prompt and scripts (live and Batch API), the keyword baseline, the accuracy check and the stage table |
| `src/analysis/` | The firm panel, one script for each question, the Spark speed test's and labelling runs' tables, and `paper_stats.py`, which works out the paper's intervals and tests |
| `src/charts/` | `make_charts.py`, which draws every figure (with `--paper`, the paper's figures in its STIX font), `build_explorer.py`, which bundles the public result tables into the explorer page, `build_demo.py`, which does the same for the live demo page, and `load_bigquery.py` |
| `dags/` | The Airflow pipeline |
| `scripts/` | The Dataproc scripts for the Spark job and the Spark speed test |
| `notebooks/` | The Colab notebook that labels earnings-call text on a GPU |
| `labeling/` | The labelling guide, the hand-labelled development passages, the 250 test passages and their reference labels |
| `data_public/` | Small tables built by hand from SEC filings and company investor pages, the language-model price list, and the live demo's three input files |
| `results/` | The full run's result tables and charts, with the trial's in `results/trial/` |
| `docs/` | The execution plan, the progress dashboard, the walkthrough, the results explorer, the live demo page (`docs/demo/`) and the Airflow screenshots |
| `paper/` | The IEEE paper (`main.tex`, built as `main.pdf`), its references and its figures |
| `tests/` | `pytest` tests on made-up data |
| `data/` | The trial's local data. Scripts create it, and it is never committed. |

## Data rules

Most of the data comes from WRDS (Wharton Research Data Services) under Columbia's licence, so four rules apply to everything this repository holds or publishes.

- No WRDS data goes into git. `.gitignore` keeps out `data/`, every Parquet file and every CSV file except the labelling files, `data_public/` and the result tables.
- Every published number is a total over at least 5 firms, and smaller groups are dropped, counts included. Each analysis script, each chart, the explorer build and the BigQuery loader check this before writing.
- Earnings-call text is WRDS data, so it is only ever read by a model we run ourselves (Qwen3-8B in Colab). Text from SEC filings is public and goes to a hosted model.
- Quotes come from SEC filings and company investor pages only, never from earnings calls.

## AI assistance

The research question, the direction of the study and the methods are ours, and we made every design decision. We used an AI coding assistant (Claude) as a pair programmer to turn those ideas into working code, mostly the syntax-heavy parts such as the Spark jobs, the Airflow pipeline and the D3 pages. Claude drafted much of the code and the documentation. We discussed the approach with it, then reviewed, questioned, edited and ran what it wrote ourselves. We checked each piece of code and made sure it was sound before running it, first on a small trial on a laptop and then on the full cloud run. The 631 automated tests in [`tests/`](tests/) check that the code does what we meant. Every number in the paper and on the pages comes from our own runs.

We wrote the research question, the argument and the findings in the paper. Claude helped turn our drafts into the IEEE LaTeX template and edited the text with us. We read and approved every change.

No WRDS data went to an AI service we do not run ourselves. Claude never saw a WRDS row, because every script that reads WRDS data prints only counts and group averages. Earnings-call text, the most sensitive WRDS data, was labelled only by Qwen3-8B on a Colab GPU we rented, and the text was never used to train a model. The hosted OpenAI model received only passages from public SEC filings. [`docs/execution-plan.md`](docs/execution-plan.md) lists the rules in full. Claude Fable 5.2 also appears in the paper as the reference labeller for SEC text, which is part of the method and separate from the help with code.

## What is not done yet

- The paper is drafted in [`paper/main.tex`](paper/main.tex) (9 pages, built as [`paper/main.pdf`](paper/main.pdf)). It still needs the three authors' UNIs and the video link.
- The live demo page is built ([`docs/demo/index.html`](docs/demo/index.html)). The YouTube video is not.

| Date | Milestone | Status |
|---|---|---|
| 13 Nov 2026 | Proposal presented | Done |
| 14 to 23 Nov 2026 | Laptop trial of every step | Done |
| 24 to 26 Nov 2026 | Full cloud run of every step | Done |
| 1 Dec 2026 | Our own deadline for the full paper draft (nothing is submitted) | Done (26 Nov) |
| 7 Dec 2026 | Results frozen | Every result final since 26 Nov |
| 11 Dec 2026 | Oral presentation and working demo | Demo page built, slides not started |
| 18 Dec 2026 | Paper (under 10 pages), code, YouTube video of at most 10 minutes | Paper drafted, code written but not public, video not started |
