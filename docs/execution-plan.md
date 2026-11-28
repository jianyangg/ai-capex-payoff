# AI Capex Payoff execution plan

EECS E6893 Big Data Analytics, Columbia, Fall 2026, by Jian Yang Lim, Vy Dang and William Deng.

This document explains, step by step, how the project is built and why each step is done the way it is. It was written on 20 Nov 2026, before the work, and brought up to date on 26 Nov 2026, after the full run on Google Cloud (24 to 26 Nov 2026, 1,764 companies) had replaced the laptop trial (106 companies). Each step now says what the step is for, how it works, and what actually ran and came out. Where a later decision changed a step, the step describes the approach that ran and says why it changed.

Other documents hold the rest. The results and their full reasoning are in the paper, [`paper/main.tex`](../paper/main.tex). The commands to run each step are in [`SETUP.md`](../SETUP.md), which uses the same step numbers. Each step's log of results and decisions is on the progress dashboard, [`progress-dashboard/index.html`](progress-dashboard/index.html) (add `?run=cloud` for the full run). Every number below comes from the full run unless it is marked as the trial's.

---

## WRDS data and the licence rules

Most of the project's company data comes from WRDS (Wharton Research Data Services), a paid research database that Columbia licenses for its students. The licence lets us use the data for research but not pass it on, so the project follows a fixed set of rules about where the data goes and what may be published.

### What WRDS data the project uses

The project reads five kinds of WRDS data. Each team member signs in with their own Columbia WRDS account.

| Data | WRDS source | Used for |
|---|---|---|
| Company accounts, i.e. quarterly and yearly sales, profits, staff, debt, cash and daily share prices | S&P Compustat | Picking the study companies (Step 6), the company panel (Step 10), Q1 |
| Analysts' forecasts, i.e. how many analysts raised or cut their earnings forecasts each month, and their forecasts of capital spending | IBES | Q2's forecast revisions (Step 10), Q3's spending surprises (Step 12) |
| Earnings-call transcripts, i.e. what managers said on their quarterly calls with investors | S&P Capital IQ transcripts | AI labels (Steps 11, 13, 16) |
| The price of insuring a company's debt against default (credit default swaps, CDS) | Markit | Q3 (Step 12) |
| Bond descriptions and bond trades | Mergent FISD and FINRA TRACE | Q3 (Step 12) |

Appendix A lists the size and coverage of the larger tables.

### The rules followed

1. **No WRDS data in the repository.** WRDS data lives only in a private Google Cloud Storage bucket and on the team's laptops. `.gitignore` keeps out `data/`, every Parquet file and every CSV file except the labelling files, `data_public/` and the result tables. All of it is deleted at the end of the term (Step 32).
2. **Only totals over at least 5 companies are published.** Every number in the paper, the charts, the results explorer, BigQuery and this document covers at least 5 companies, and no single company's WRDS value appears anywhere. Each analysis script, the chart script, the BigQuery loader and the explorer's data builder check this before writing, and drop a smaller group whole, its count included.
3. **Earnings-call text never goes to a hosted AI service.** Call text is the most sensitive data in the project. It is labelled only by Qwen3-8B, an open-weights model whose weights we download and run on a GPU we rent in Google Colab, and the text is never used to train a model. Colab's built-in AI assistant stays off while call text is loaded. SEC filings are public, so their text goes to a hosted model (Step 16).
4. **Quotes come from SEC filings and company investor pages only**, never from earnings calls.
5. **Queries run on the WRDS server.** Every query filters by date, company list or keyword inside the WRDS database and downloads only the rows needed. The call-transcript table is 65 GB, so this also saves hours of transfer and keeps text we never use out of our storage.
6. **No credentials in any file.** WRDS passwords stay in each person's own PostgreSQL password file in their home folder, outside the repository. API keys are read from environment variables. [`SETUP.md`](../SETUP.md) explains the setup.

### AI assistance and WRDS data

We used an AI coding assistant (Claude) as a pair programmer. It drafted much of the code, and we discussed, reviewed, edited and ran that code ourselves. We checked each piece of code before running it. Whatever such an assistant sees is sent to the company that runs it, so the assistant wrote and ran scripts but never saw a row of WRDS data.

- Every script that reads WRDS data prints only counts, column names, timings and group averages, never a row, a company or a sample in an error message.
- The assistant may read the database's table and column names, which are not licensed content, and anything public, i.e. SEC filings, BLS job counts, the exposure ratings and the result tables after the 5-company check.
- When a WRDS script failed, a person read the error and passed on only the error type and line number.
- The labelling prompt was tuned on SEC text only (Step 15) and then applied to call text unseen. No person and no hosted model read call text.

### What WRDS told us about AI tools

Before the project started we asked WRDS support whether its data may be used with AI tools. WRDS replied that S&P data, which includes the call transcripts, may be used with AI tools if the work stays in a secure and private environment, preferably one licensed through the university, and that Google Colab and Google Cloud are acceptable. WRDS also said it was concerned about open-source models not protecting the data from being used for training, and it did not say yes or no to our open-weights model. We went ahead with Qwen3-8B run on our own GPU with no training on the text, and nothing in the project claims that WRDS approved the model.

Each passage id starts with the company's gvkey, the company number that Compustat (an S&P database on WRDS) gives every firm. For example, `160329_2024Q1_sec_3` is a passage from the 10-K that Alphabet filed on 31 January 2024. So gvkeys appear in the labelling files in this repository, were seen by the AI coding assistant, and went to OpenAI as the reference tag on each SEC request, which is not part of the text the model reads. A gvkey is only an identifier and carries no financial data. No WRDS rows, values or call text went to any of these places.

---

## 0. Overview

### 0.1 What the project asks

The project asks whether the AI spending of the five largest cloud and AI builders, Microsoft, Alphabet, Amazon, Meta and Oracle, is paying off. It splits that into three questions.

| # | Question | What answers it |
|---|---|---|
| Q1 | How much AI revenue do the five builders' share prices require each year, and has any large company ever grown that fast? | A reverse DCF (work backwards from the market value to the revenue it needs), a count of how often large companies grew that fast, and a step that turns the required revenue into the profit US businesses must earn to pay for it |
| Q2 | Since ChatGPT came out (30 Nov 2022), did companies in industries where AI can do much of the work improve more than companies where it can do little? And do the companies that actually use AI do better? | A before and after comparison of the two groups, plus a new dataset of which companies use AI, built from SEC filings and earnings calls |
| Q3 | Do shareholders and lenders react when these companies spend more than analysts expected? | Share, bond and CDS price moves around each spending announcement, for 23 builders |

The plan treated Q3 as a stretch goal. It was finished in full, bonds included, so nothing from the plan's list of cuts was cut.

### 0.2 Terms used in this plan

| Term | Meaning |
|---|---|
| Study companies | The 1,764 US companies the project covers (Step 6). |
| High-AI and low-AI companies | Companies in the top and bottom third of the AI exposure score (Step 9). The middle third is left out of the main Q2 test. |
| AI exposure score | A number per industry, the share of its jobs' tasks a language model could do, built from public data measured before ChatGPT (Step 9). |
| AI stage | How far a company has got with AI in a quarter, one of `none`, `talks`, `testing`, `using` (Step 14). |
| Passage | A paragraph of an SEC filing that mentions AI, plus one paragraph on each side, as the Spark job cuts it (Step 8). |
| Snippet | One piece of AI text the language model reads at once, either one passage or one earnings-call speaker turn that mentions AI, at most 4,000 characters (Step 13). |
| Reverse DCF | A normal DCF (discounted cash flow) model takes forecasts and gives a value. A reverse DCF takes the market value and solves for the growth that would justify it. |
| Base rate | How often something has happened before, e.g. how many large companies kept up 20% real sales growth for nine years. |
| CDS | Credit default swap, i.e. insurance against a company not repaying its debt. Its price (the spread) rises when lenders see more risk. |
| Capex surprise | Reported capital spending in a quarter minus the analysts' last average forecast before the announcement, divided by that forecast. |
| Cohen's kappa | Agreement between two labellers after removing the agreement chance alone would give. 0.7 or more is the plan's bar for good. |

### 0.3 Deadlines and grading

| Date | Deliverable | Status on 26 Nov 2026 |
|---|---|---|
| 1 Dec | Internal deadline for the full paper draft | Drafted on 26 Nov |
| 7 Dec | Internal deadline for freezing the results | Frozen on 26 Nov |
| 11 Dec | Oral presentation and working demo | Demo page built, slides not started |
| 18 Dec | Paper (fewer than 10 pages), open-source code, YouTube video | Paper drafted (9 pages), video not started |

The course grades the paper on introduction 5%, related work 5%, data and preparation 10%, methods 25%, experiments 20%, system overview 25%, conclusion 5% and writing 5%. System and methods are half the grade, which is why the Spark, Airflow and language-model measurements (Steps 19, 21, 27) are part of the plan and not extras.

### 0.4 Order of the work

The longest chain of steps that wait on each other runs from the company list (Step 6) to the SEC download (7), the Spark job (8), the labelling (13 to 20) and the Q2 usage check (25). Q1 (Steps 22, 23) and Q3 (Steps 12, 26) do not depend on it and ran alongside. The plan had a list of things to cut if time ran short (bond trades, then call labels, then the explorer, then all of Q3). None was needed. Three things were never to be cut, the blind accuracy check (Step 18), the pre-trend check (Step 24) and the speed tests (Steps 19, 21), and all three ran, though Step 19 changed form.

### 0.5 Two runs of the same code

The same code ran twice, and only a settings file differs between the runs. The laptop trial ([`config/trial.yaml`](../config/trial.yaml), finished 23 Nov 2026) used 106 companies, i.e. the 6 Big Tech firms plus 100 study companies drawn at random across sectors. It ran Spark on the laptop and labelled call text on a Colab GPU. The full run ([`config/cloud.yaml`](../config/cloud.yaml), 24 to 26 Nov 2026) used all 1,764 study companies, Spark on Dataproc and the private Cloud Storage bucket. The trial caught most problems cheaply, e.g. that a 12,000-character document per company and quarter cut off text (Step 13). Each run writes its result tables to its own folder, `results/` for the full run and `results/trial/` for the trial, so a rerun of one can never overwrite the other.

---

## Phase 1. Setup

### Step 1. Accounts

Each team member needs a Google account with Google Cloud (new accounts get $300 of credit), a WRDS account through Columbia, and a GitHub account. Whoever labels call text needs Colab compute, bought as Colab Pro compute units.

**What ran.** All accounts were set up. Only one team member's laptop is set up for the cloud run so far, which matters for Step 31's check on a clean machine.

### Step 2. Google Cloud project

One person creates the project, links it to the billing account with the credit, sets a $50 budget with alerts at 50% and 90% before running anything, and adds the other two as editors. The project uses region `us-east1`. The Spark speed test (Step 21) needs 20 virtual CPUs at once, so the CPU quota is checked early, since raising it can take a day.

**What ran.** Done on 23 Nov 2026. One change from the plan was forced by the university. Columbia's Google Cloud organisation forbids public internet addresses on machines, and the first test cluster never started because it asked for one. So cluster machines get private addresses only, reach the internet through a Cloud NAT gateway (a shared router for outgoing traffic), and reach the bucket through Private Google Access. The project can run one 20-CPU cluster at a time, which sets the largest cluster in Steps 8 and 21.

### Step 3. Private storage bucket

All data the pipeline writes, public and WRDS alike, sits in one Cloud Storage bucket with public access blocked, so the licence rules apply to one place.

| Folder | Contents | Private? |
|---|---|---|
| `raw/` | SEC filings as Parquet, the SEC filing list, public BLS and exposure files | Public data |
| `wrds/` | Everything pulled from WRDS | Private |
| `derived/` | Passages, snippets, labels, the company panel, the AI-stage table | Private, since it mixes in WRDS data |
| `code/` | Code sent to Dataproc and Colab | Public code |
| `logs/`, `scratch/` | Dataproc run records and Spark event logs, test outputs | No data |

The result tables are not in the bucket. They are written to `results/` in the repository after the 5-company check.

**What ran.** Done on 23 Nov 2026.

### Step 4. Code repository

The code lives in a private GitHub repository, `ai-capex-payoff`, until the release (Step 31). The README's table "What is in this repository" lists the folders. Four rules apply to all code.

- Every script is a command-line program that reads from and writes to paths set in the config file. The only notebook is the Colab labelling notebook.
- A script that cannot get its data stops with an error. It never fills in made-up, cached or default values.
- Every number in the paper is written by a script to a table under `results/`, so it can be made again.
- Comments explain why a step is done, at a level a computer science undergraduate can follow.

**What ran.** Python 3.11, with packages pinned in `requirements.txt`. 357 `pytest` tests pass, all on made-up data.

### Step 5. WRDS connection

WRDS is a PostgreSQL database. `src/common/wrds.py` opens one connection per script run and sends every query through it. One connection, because every WRDS sign-in sends a Duo push that a person approves on their phone, and WRDS warns accounts that sign in too often. For the same reason there is no automatic retry, since a retry is another sign-in. If a connection fails, the run stops so a person can look first.

**What ran.** Every WRDS script uses this helper. The connection settings and the password file are described in [`SETUP.md`](../SETUP.md).

---

## Phase 2. Public data and the company list

### Step 6. Decide which companies are in the study

This comes first because every later step, the SEC download included, works on a fixed list of companies. `src/ingest/wrds_sample.py` keeps a company if all of these hold.

- It is a US company (Compustat's country code is USA) with an SEC filer number (CIK) and an industry code.
- It is not a bank or other financial firm (SIC codes 6000 to 6999) or a utility (4900 to 4999), because their margins cannot be compared with other companies'.
- It was worth at least $300M on 30 Dec 2022, the last trading day of 2022, adding up its US-dollar share classes (e.g. Alphabet's two listed classes). Smaller companies have patchy data.
- At least one stock analyst follows it, i.e. it has an IBES ticker, because Q2 uses analysts' forecast revisions.

The script also saves the S&P 500 members on the same date, for a robustness check in Step 24, and the trial's random sample of 100.

**What ran.** 1,764 study companies, finished 24 Nov 2026. The S&P 500 list has 434 companies, fewer than 500. The plan asked for the gap to be explained before the list was used, and that was not recorded. The S&P 500 check in Step 24 ran on the list as it is (99 high-AI and 112 low-AI companies for operating margin).

### Step 7. Download SEC filings

The SEC's public archive (EDGAR) holds every annual report (10-K) and quarterly report (10-Q). The project needs their text to find what companies say about AI.

1. `src/ingest/sec_index.py` reads the SEC's 32 quarterly index files, 2019 Q1 to 2026 Q4, and keeps the 10-K and 10-Q filings of the study companies, matched on CIK.
2. `src/ingest/sec_download.py` fetches each filing. A filing on EDGAR is the whole submission with every exhibit and image, often tens of megabytes. Only the main document is needed, and it always comes first, so the downloader streams the file and stops at the first `</DOCUMENT>` tag.
3. The SEC blocks clients faster than 10 requests a second and requires a User-Agent with a contact email. So 8 threads share one rate limiter, and a single main thread writes the files, so no two threads can write the same file.
4. The raw HTML is stored, not cleaned text. Cleaning runs in Spark (Step 8), in parallel, instead of on one machine.
5. Filings are saved as Parquet files of 500 filings each, under `raw/sec/year=YYYY/`. On start the script reads which filings the saved files already hold and skips them, so a stopped download carries on where it left off. A failed filing is retried, then written to `sec_failed.csv`.

The plan was to download every 10-K and 10-Q of every US company, about 187,000 filings, on a small cloud machine over 10 to 15 hours. That changed before the trial. Every later step uses only the study companies, so the list keeps only their filings, which cut the job to about a quarter of the size. It then ran from a laptop straight into the bucket.

**What ran.** 51,829 filings listed (12,921 annual, 38,908 quarterly). 3,075 were reused from the trial and 48,754 fetched in 1.7 hours (8.2 a second) on 24 Nov 2026. The 6 that failed worked on retry, so none are missing. The 118.3 GB of HTML is stored compressed as 7.63 GB.

### Step 8. Extract AI passages with Spark on Dataproc

This step turns the 51,829 HTML filings into two tables, one with every passage that mentions AI and one with a row per filing giving its number of AI passages, zero included. A filing with no AI passage is a result too, since Step 13 marks that company's quarter `none`.

`src/spark/extract_ai_passages.py` does the following for each filing.

1. It strips the HTML with regular expressions and splits the text into paragraphs, dropping pieces under 40 characters (page numbers, table cells, headings).
2. It marks paragraphs with an AI term. A case-sensitive pattern finds "AI", "A.I.", "GenAI", "LLM" and "GPT", so that words like "said" never match. A case-insensitive list finds phrases such as "artificial intelligence", "machine learning", "generative", "large language model", "chatbot" and "copilot".
3. It takes one paragraph of context on each side of each hit, merges windows that overlap so no text repeats, and packs each window into passages of at most 4,000 characters, splitting long windows at paragraph breaks so no text is lost.

Every filing is independent of every other, so Spark only hands filings out to CPU cores and collects the results. The per-filing function runs as a Python UDF (user-defined function) in Spark's Python workers, and the filings are repartitioned into 400 tasks so large and small filings spread evenly. The same code runs on a laptop and on Dataproc, Google's managed Spark service. `scripts/run_spark_on_dataproc.sh` creates the cluster, runs the job, saves the run's records to `logs/` in the bucket and deletes the cluster. `src/spark/check_passages.py` prints the share of filings with an AI passage by year and a sample of 30 passages for a person to read.

**What ran.** On 24 Nov 2026, on an `e2-standard-4` master and 8 `e2-standard-2` workers, 51,829 filings gave 61,888 AI passages (478 of them cut at 4,000 characters) in 14.7 minutes. Reading the input took 2.3 minutes, the repartition moved 15.7 GiB between machines, and cleaning and matching took 9.4 minutes. Dataproc's out-of-memory killer stopped 6 of 23 executors along the way. Spark re-ran their tasks, so the output is complete, but the time includes redone work and is not used as a timing.

Three problems were fixed on the way, and the fixes are now in the scripts.

- The cluster image ships NumPy 1.26, and the pyarrow version used needs NumPy 2, so the script installs NumPy 2.4.6 on the cluster.
- Spark will not start unless its event-log folder exists, and a Cloud Storage folder only exists once a file is in it. So the script writes an empty `.keep` file there first.
- The executor memory was split wrongly for this job. Dataproc reserves 3,277 MB per executor, as a 2,893 MB Java heap plus 384 MB for everything else. Measured on a laptop set up like one executor, the job needs about 1,030 MB outside the heap (about 610 MB of Java's own memory and about 420 MB for the Python worker). So two executors could outgrow an 8 GB worker. [`config/cloud.yaml`](../config/cloud.yaml) now keeps the same 3,277 MB but splits it as a 2,048 MB heap and 1,229 MB outside it. Rewriting the cleaning in Spark's built-in functions was rejected, since it would not shrink Java's own memory and Python's HTML and Unicode rules have no exact Java equivalent, so the output would change.

The memory fix was in place for the speed test (Step 21) and the Airflow run (Step 27). The plan's other checks, the yearly share of filings that mention AI and the reading of 30 passages, are printed by `check_passages.py`, but their outcome in the full run was not recorded.

### Step 9. Build the AI exposure score

Q2 compares companies whose workers do work AI can do with companies where AI can do little. For the comparison to be fair, the score must describe the industry, not what a company did afterwards, and must be measured before ChatGPT. `src/analysis/exposure.py` builds it from three public sources.

1. US job counts by industry and job, BLS (the Bureau of Labor Statistics) May 2022, at the 4-digit NAICS level (NAICS is the US industry code, e.g. 5132 is software publishers). The BLS site refuses scripts, so the file is downloaded in a browser and copied to the bucket by hand.
2. Each job's share of tasks a language model could do, from Eloundou, Manning, Mishkin and Rock (2023, "GPTs are GPTs"). The main score uses the ratings made by people, and the ratings made by GPT-4 are a robustness check.
3. A second, independent score from Felten, Raj and Seamans, built from the abilities each job needs, as another robustness check.

The industry score is the average job score weighted by how many people hold each job. A company gets the score of its 4-digit industry, after moving any company still filed under a retired 2017 code to its 2022 code with the Census Bureau's official concordance. A company with no match keeps an empty score and drops out of Q2; it is never given another industry's score. Companies are then cut into thirds by score.

**What ran.** Built on 24 Nov 2026. In the main Q2 test the high-AI group has 563 companies and the low-AI group 588, across 162 industries.

---

## Phase 3. WRDS data

Each pull runs on the WRDS server for the study companies only and saves one Parquet file under `wrds/` in the bucket. The scripts are `src/ingest/wrds_pull.py` (company data), `src/ingest/wrds_calls.py` (calls) and `src/ingest/wrds_lenders.py` (Q3).

### Step 10. Company results and analyst forecasts

The pulls are quarterly results from Compustat (sales, operating income before depreciation, the announcement date, assets, debt, cash, capital spending), yearly sales and employee counts, monthly analyst forecast revisions from IBES, the link from IBES tickers to Compustat company ids, and daily share prices. Capital spending is reported as a running total within the fiscal year, so the previous quarter's total is subtracted to get each quarter's own figure.

`src/analysis/panel.py` then builds one row per company per calendar quarter from 2019 Q1 with the three Q2 outcomes.

| Outcome | How it is measured | How often |
|---|---|---|
| Operating margin | Operating income before depreciation divided by sales | Quarterly |
| Revenue per employee | Yearly sales divided by yearly employees, in logs | Yearly, since staff counts are reported once a year |
| Forecast revisions | Analysts raising their earnings forecast minus those cutting it, per 100 analysts, averaged over the quarter's months | Quarterly |

Quarters with zero or negative sales are dropped. Revenue per employee and forecast revisions are clipped at their 1st and 99th percentiles so a handful of extreme values cannot drive the result. Operating margin is bounded to between -100% and +100% of sales instead (Step 24 explains why).

**What ran.** Pulled and built on 24 Nov 2026. Six empty Compustat rows with no fiscal year made the panel join stop on a duplicate that did not exist. They had no sales and no staff count, so they are now dropped first.

### Step 11. Earnings call passages

Managers often talk about AI more openly on calls with investors than in filings, so calls are a second source for the AI labels. The transcripts are S&P Capital IQ's, read through WRDS, and the most sensitive data in the project (see the rules above).

1. A call often has several transcript versions. Only the latest version of each call is kept, and only events of the type "Earnings Calls".
2. The AI word search runs inside the WRDS database, with the same two patterns as the Spark job written in PostgreSQL's regular-expression syntax, and only matching speaker turns are downloaded. The transcript table is 65 GB, so filtering where the data lives avoids hours of transfer. `tests/test_wrds_calls.py` runs both versions of the patterns over the same sentences and fails if they disagree.
3. The pull runs one month at a time and saves one file per month, so a failure costs one month.
4. A separate list of every earnings call, without text, records which companies held a call with no AI speaker turn, which makes that quarter `none` for calls.
5. Capital IQ's company ids are linked to Compustat's through WRDS's link table, requiring the call date to fall inside the link's date range.

**What ran.** Calls from January 2019 to October 2026, in 94 monthly files, pulled by 24 Nov 2026.

### Step 12. Lender data for Q3

Q3 asks how shareholders and lenders react to spending surprises, so it needs the surprises and three daily prices for each builder.

1. **Builders.** [`labeling/builders.csv`](../labeling/builders.csv) lists the AI builders by public ticker and name: the five, plus chip, server, network and data-centre firms such as Nvidia, Broadcom and Equinix. Q3 covers 23 builders.
2. **Capex surprises.** From IBES's quarterly forecasts of capital spending, take the last average forecast before each announcement and the reported figure. A forecast needs at least 3 analysts, and the surprise is clipped at its 5th and 95th percentiles, because a tiny forecast can turn a normal quarter into a surprise above 1,000%.
3. **CDS.** One 5-year senior unsecured US-dollar spread per builder per day from Markit, averaging the two rows Markit sometimes holds for a day. Markit uses its own tickers, so each builder's ticker was looked up in Markit's entity list and confirmed by a person.
4. **Bonds.** US-dollar, fixed-coupon, non-convertible bonds with more than a year to run, from Mergent FISD, and their trades since 2023 from TRACE, with cancelled and corrected trades removed, giving one volume-weighted price per bond per day.

**What ran.** Capex surprises, CDS spreads and bond prices from 2023 on, pulled by 24 Nov 2026. Step 26 gives the event counts.

---

## Phase 4. Label AI use with language models

This phase builds the project's new dataset, which says how far each company has got with AI in each quarter.

### Step 13. Cut AI text into snippets

The plan was to give the model one document per company, quarter and source, cut at 12,000 characters. The trial showed that the cut removed text from 474 of 879 call documents and 232 of 898 filing documents, and the text cut off was often the most concrete evidence. So the model now reads one snippet at a time, and Step 20 combines them.

`src/llm/build_units.py` makes one snippet from each SEC passage, and one from each AI speaker turn of a call, split at sentence ends if it is longer than 4,000 characters. A piece left by a split that has no AI term of its own is dropped, since it has nothing for the model to judge and would make the accuracy check look easier than it is. Dropping it never changes a stage, because the piece with the AI sentence is kept. The script also writes one row per company, quarter and source. A row with a filing or call but no AI text gets the stage `none` without asking the model.

**What ran.** On 24 Nov 2026, 109,419 snippets, 57,407 from SEC filings and 52,012 from calls, with a median of 1,904 characters and 226.6 million characters in all. 21,050 pieces with no AI term were dropped. Of the 97,367 rows per company, quarter and source, 26,036 need the model and the rest are `none`. The trial had 9,973 snippets, so the full run is about 11 times larger.

### Step 14. Write the labelling guide

[`labeling/labeling_guide.md`](../labeling/labeling_guide.md) is the one standard for people and for the model, and the prompt reads it from the file at run time so the two cannot drift apart.

| Stage | Meaning |
|---|---|
| `none` | The snippet has no text about AI, e.g. "generative" used in another sense |
| `talks` | AI as a trend, a risk, a plan or an intention, with nothing concrete the company itself is doing. Risk-factor wording goes here |
| `testing` | A pilot, trial, proof of concept, limited rollout, or an AI product in development and not yet on sale |
| `using` | AI in production, in the company's own operations or in a product customers can buy |

The rules are to pick the highest stage with explicit evidence in the text, and the lower one when unsure. Each label also records a use type (`internal`, `product`, `both`, or `na` for `none` and `talks`) and the one sentence it rests on. Two decisions from the trial shape the stages. Selling AI chips, servers or cloud capacity does not count as using AI, since such a company gains from AI demand whether or not it uses AI. And `using` needs a named task or tool, because since 2024 many filings add a one-line "we use AI" to their risk section.

**What ran.** Written in the trial, with 8 rules, 9 worked examples and hard cases with the decision taken, and reused unchanged in the full run. The plan's check, in which all three team members label the same 10 snippets alone and at least 8 must match, was not done. In the trial one team member reviewed draft labels made by a language model instead.

### Step 15. Development set

The development set is for tuning the prompt and is never used to report accuracy.

**What ran.** [`labeling/dev_set.csv`](../labeling/dev_set.csv) holds 60 SEC snippets, 50 drawn at random from 2022 to 2026 and 10 chosen because they contain words like "pilot" or "prototype", since the 50 random ones held no `testing` example. Their labels are 46 `talks`, 11 `using`, 2 `testing` and 1 `none`. As in Step 14, one team member reviewed draft labels instead of two people labelling alone, so the plan's agreement between people (kappa) was not measured. On the 47 snippets that are not worked examples in the prompt, Qwen3-8B got 89.4% of stages right (kappa 0.622) and `gpt-6-luna` 83.6% (kappa 0.586).

### Step 16. Label every snippet with a language model

Each request sends the guide's stages, use types and rules, a few worked examples from the development set, and one snippet, about 5,300 tokens in all. The reply must follow a fixed JSON format (stage, use type, evidence sentence), which the server enforces, so every reply can be read by code and the model cannot invent a stage. A reply that fails is retried and then saved as an error, never replaced by a default label. A script records whether the evidence sentence appears word for word in the snippet, as a quality measure.

The plan was to label everything with Qwen3-8B on vLLM in Colab. It changed in the trial, because SEC text is public and the licence rule applies only to WRDS text.

- **SEC snippets go to `gpt-6-luna` through the OpenAI API**, from a laptop (`src/llm/label_units.py`). The model rejects a temperature of 0, so it runs at its default, and its hidden reasoning is turned off so it cannot use up the reply length.
- **Call snippets go to Qwen3-8B**, an open-weights model, served with vLLM on one Colab L4 GPU at temperature 0 and with its thinking mode off ([`notebooks/label_calls_colab.ipynb`](../notebooks/label_calls_colab.ipynb)). The notebook fetches the code from the bucket and signs in to the bucket with `gcloud auth login`, since Colab's own sign-in only offers the account that owns the Colab session. vLLM serves 32 requests at once.

Three decisions changed how the SEC labelling ran.

1. The run started on OpenAI's Batch API, which charges half the live price. The account may have only 20 million tokens waiting at once, and a batch of about 7,600 snippets held about 40 million, so 7 of the first 8 batches failed. Batches small enough to fit ran one after another and took 4 to 10 hours each, so the rest would have taken more than a week and missed the 1 Dec draft.
2. On 25 Nov the remaining snippets switched to live requests, 7 at a time, which used about 75% of the account's limit of 2 million tokens a minute (8 at a time had hit the limit).
3. The last batch was cancelled after 2,808 of its 2,897 snippets were answered, and the other 89 were labelled live.

Qwen3-8B runs in 16-bit, the version that scored 89.4% in Step 15. An 8-bit version would leave more GPU memory for requests, but its speed gain was not measured and it would have needed the Step 15 check again.

**What ran.** All 57,407 SEC snippets were labelled by 25 Nov 2026 (51,583 live and 5,824 by batch), and all 52,012 call snippets by Qwen3-8B at 2.43 snippets a second. 39 of the 109,419 (0.04%) are saved as errors, under the plan's limit of 0.5%. The evidence sentence was found word for word in 99.2% of SEC labels and 92.6% of call labels. The whole project's OpenAI bill was $12.82, trial and blind test included, and the call labelling used $1.38 of Colab compute.

### Step 17. Keyword baseline

The language model has to beat something simple, or it is not worth its cost. `src/llm/keyword_baseline.py` labels a snippet `using` if it matches a deployment word ("deployed", "launched", "in production", "rolled out", "generally available", "now use", "have implemented"), else `testing` if it matches a trial word ("pilot", "trial", "testing", "proof of concept", "beta", "preview", "developing", "experiment"), else `talks`. The rules were written before the test set was drawn and were not changed afterwards.

**What ran.** All 109,419 snippets got a keyword stage on 25 Nov 2026, in 21 seconds on a laptop.

### Step 18. Blind accuracy check

The check measures how often the model's stage matches a careful reading of the same text, on snippets the prompt was never tuned on. `src/llm/draw_test_set.py` drew 250 SEC snippets at random, 50 from each year from 2022 to 2026, excluding every snippet used before. The pass rule is a kappa of at least 0.7 and a kappa above the keyword rule's.

The plan had the three team members label the 250 by hand, without seeing any other label. On 25 Nov 2026 the team decided instead to use reference labels from Claude Fable 5.2, which labelled the 250 blind, from the guide and the text only. The reason is that language models have been found to label text more consistently than trained annotators (Gilardi, Alizadeh and Kubli, PNAS 2023). That study still scored the model against human labels, so it does not show that a model can replace the human reference. The paper says the reference is itself a language model, which may share blind spots with the model it checks, and that no agreement figure between people exists. `src/llm/score_accuracy.py` scores against these labels.

**What ran.** Scored on 25 Nov 2026 ([`results/llm_accuracy.json`](../results/llm_accuracy.json), [`labeling/test_250.csv`](../labeling/test_250.csv)).

| | Accuracy | Cohen's kappa |
|---|---|---|
| `gpt-6-luna` | 81.2% (95% interval 75.9 to 85.6) | 0.605 (0.506 to 0.697) |
| Keyword rule | 58.4% (52.2 to 64.3) | 0.076 (-0.005 to 0.159) |

The model clearly beats the keyword rule, but even the top of its kappa interval falls short of 0.7, so the pass rule is not met. The plan's fallback for a failure was to improve the prompt on the development set and label a new test set, or else to merge `testing` and `using`. Neither was done, and the result is reported as it is. The errors have a direction. The model says `using` for 49 snippets against 66 in the reference, and 43 of its 49 are right, so it rarely claims use that is not there but misses about a third of real users, which makes the Q2 gaps between users and non-users smaller than they are. The plan also had a test of 100 call snippets, labelled by people on their own machines. It was not done, so call labels have no blind test.

### Step 19. Language-model speed and cost

The plan was to time vLLM against Ollama (another model server), each on an L4 and an A100 GPU in Colab, on 500 fixed snippets. On 26 Nov 2026 the team replaced it with a table of the full run's own labelling, because no A100 was available on Colab Pro and the real runs measure the setups at full scale. `src/analysis/llm_runs.py` reads the label files' token counts, request times and file write times, never the text, and prices them at list prices from [`data_public/llm_prices.csv`](../data_public/llm_prices.csv).

**What ran.** [`results/llm_runs.csv`](../results/llm_runs.csv).

| Setup | Snippets | Per hour | Hours | $ per 1,000 snippets |
|---|---|---|---|---|
| `gpt-6-luna`, live API, 7 at once | 51,583 | 17,496 | 2.9 | 0.56 |
| `gpt-6-luna`, Batch API | 5,824 | 231 | 25.2 | 0.28 |
| Qwen3-8B on vLLM, one Colab L4, 32 at once | 52,012 | 8,748 | 5.9 | 0.03 |

The rows use different models on different text, so they describe the setups as used and are not a ranking. What is lost is the controlled comparison, so the case for vLLM rests on how it works. It stores the attention cache in pages and lets requests that start with the same text share it, so the L4 ran 32 requests at once although its memory had room for only about 3 full requests. At list prices the live tokens cost $28.84 and the batches $1.63, but the real bill was $12.82, because 93% of input tokens came from OpenAI's cheaper prompt cache.

### Step 20. Build the AI-stage table

`src/llm/build_stage_table.py` turns the snippet labels into one stage per company per quarter in three moves. First, each company, quarter and source takes the highest stage among its snippets, which is the guide's rule of the highest stage with explicit evidence. Second, the SEC and call stages combine by taking the higher one. A quarter with no call keeps its SEC stage, since a missing document means unknown, not `none`. Third, each company gets the first quarter it is `using`. A snippet the model failed on makes its quarter's stage unknown, since the failed snippet might have been the only `using` evidence. The table itself is private. The public version, [`results/stage_by_industry_quarter.csv`](../results/stage_by_industry_quarter.csv), gives the share at each stage by 2-digit sector and quarter, leaving out any cell under 5 companies.

**What ran.** Built on 25 Nov 2026, 52,054 rows of 1,762 companies, of which 33,859 are `none`, 6,894 `talks`, 1,974 `testing`, 9,290 `using` and 37 unknown. The share at `using` rose every year, from 12.0% in 2022 to 17.3% in 2023, 22.9% in 2024 and 28.3% in 2025, so the plan's check that it rises after 2022 passes. The 2026 share, 35.1%, covers only part of the year. 1,141 companies reach `using` at least once.

---

## Phase 5. System experiments

### Step 21. Spark scaling test

The test reruns the Step 8 job on a fixed input, the 2024 filings (0.91 GB), on four cluster sizes, twice each, to see how run time and cost change with the number of CPUs. `scripts/run_spark_speed_test.sh` creates each cluster, runs the job, records the time and deletes the cluster. The plan expected less than linear speed-up, since reading from storage and starting the job do not get faster with more machines (Amdahl's law).

The one-machine size changed from the plan's `e2-standard-4` (4 CPUs, 16 GB) to an `e2-highmem-4` (4 CPUs, 32 GB). On one machine the Spark driver, Hadoop's services and four 3,277 MB executors share the memory, and the first run on 16 GB was killed after 100 seconds. The larger machine keeps the same 4 CPUs and executor size, so the comparison is still between numbers of CPUs doing the work, and the chart counts CPUs, not machines.

**What ran.** On 26 Nov 2026 ([`results/spark_scaling.csv`](../results/spark_scaling.csv)).

| Cluster | CPUs running tasks | Seconds, mean of 2 runs | Speed-up | $ per GB |
|---|---|---|---|---|
| One `e2-highmem-4` | 4 | 606 | 1.00 | 0.042 |
| 2 workers | 4 | 583 | 1.04 | 0.064 |
| 4 workers | 8 | 381 | 1.59 | 0.063 |
| 8 workers | 16 | 298 | 2.03 | 0.081 |

Four times the CPUs made the job 2.03 times as fast at almost twice the cost per GB, which puts about a third of the 4-CPU run time in the part that does not get faster. The two runs of each size were within 2.2% of each other. All 8 clusters were deleted.

---

## Phase 6. Analysis

### Step 22. Q1, the AI revenue the share prices require

`src/analysis/q1_reverse_dcf.py` works in three moves for the five builders, with a second version that adds Nvidia. Nvidia's AI revenue is largely the other five's spending, so adding it counts some money twice, and the paper reports the five.

**A. The value.** Enterprise value is market value plus debt minus cash, on 30 Dec 2022 and on the latest trading day, 23 Nov 2026. Market value uses each company's total common shares, not the sum of its listed share classes, because some classes (e.g. Alphabet's and Meta's class B) are not listed and would be left out.

**B. Remove the value that is not about AI.** The end-2022 value already priced in cloud, advertising and retail. A simple model values the group as ten years of free cash flow growing at a rate g, then 3% a year for ever, with the group's free cash flow margin over fiscal 2020 to 2022. The script solves for the g that explains the end-2022 value, keeps that sales path, and values its cash flows from 2027 on as of today. That baseline value is what the group would be worth now if expectations had not changed since 2022, and the AI value is today's value minus the baseline. Today's discount rate is set at 8%, 9% and 10% (assumed), and the 2022 rate adds the change in the 10-year Treasury yield, so a rise in value caused by cheaper money is not counted as AI.

**C. The required AI revenue.** AI revenue grows at a constant rate from its 2026 level to 2035, then 3% a year, with an AI free cash flow margin of 15%, 25% or 35% (assumed). SciPy's `brentq` solves for the growth whose cash flows from 2027 on equal the AI value. The plan started the path in 2023 from reported AI revenue, but no company reported a dollar figure for 2023, and only Microsoft and Amazon give one at all. So on 23 Nov 2026 the path moved to start in 2026 from two starting points that bracket the true figure, both built only from figures in [`data_public/ai_revenue_reported.csv`](../data_public/ai_revenue_reported.csv), where each figure has its date, basis, quote and source link.

- The low starting point is Microsoft's and AWS's reported AI run-rates, $62bn. It is too low, since Alphabet, Oracle and Meta give no AI figure.
- The high starting point is the whole cloud business of Microsoft, Amazon, Alphabet and Oracle, latest quarter times four, $469bn. It is too high, since most cloud revenue is not AI.

The required 2035 revenue barely depends on the starting point, while the growth rate does, so the headline is the 2035 revenue and the growth rate is given as a range. Because the path now starts from a reported figure, the plan's comparison of required against reported revenue for 2024 to 2026 no longer applies. `tests/test_q1.py` checks that plugging the solved growth back in reproduces the AI value within 0.1%, that a higher margin needs lower growth, and that a higher discount rate needs higher growth.

**From the builders' revenue to their customers' profits.** Added on 26 Nov 2026 by a team decision, so that Q1 and Q2 meet in numbers an investor can judge. The required revenue is somebody's cost, so `src/analysis/q1_customer_payoff.py` asks what US businesses must earn to pay it. It multiplies the 2035 revenue by the US customers' share of the builders' revenue (51%, 56%, 61%, the middle from their 10-K filings), the share that must be earned back with new value (60%, 75%, 90%, assumed) and the cash flow wanted back per $1 paid ($1, $1.50, $2, assumed). It then turns that into the real growth of US corporate profits needed to 2035 and compares it with every nine-year stretch since 1947. Output per hour worked is kept as a cross-check.

**What ran.** On 25 and 26 Nov 2026 ([`results/q1_required_path.csv`](../results/q1_required_path.csv), [`results/q1_customer_payoff.csv`](../results/q1_customer_payoff.csv)). The AI value is $7.6tn to $8.1tn across the three discount rates. The 18 required paths (3 rates, 3 margins, 2 starting points) need $1.7tn to $6.8tn of AI revenue in 2035, $3.2tn in the middle case. In the central customer case US businesses pay about $1.34tn for AI in 2035, so profits must grow 6.2% a year after inflation against the usual 3.3%, a pace reached in 2 of the 70 nine-year stretches since 1947. The mildest case needs 4.1% and the harshest 11.9%.

### Step 23. Q1, whether any company has grown that fast

`src/analysis/q1_base_rate.py` takes yearly sales of every US listed company from 1980 to 2025 in 2025 dollars (deflated with the consumer price index). For each company and start year with real sales of at least half a starting point (companies of comparable size), it measures real sales growth over the next nine years, matching the 2026 to 2035 path, and counts how often it reached the required rate. A company that disappears within the nine years counts as not reaching it.

**What ran.** On 25 Nov 2026 ([`results/q1_base_rate.csv`](../results/q1_base_rate.csv)). Of the 506 companies with at least $31bn of real sales in some year, 12 kept up 20% real growth a year for nine years, i.e. 0.5% of the 6,256 company and start-year cases. Of the 27 companies above $234bn, none kept up even 10%. In 2025 dollars the median required 2035 revenue, $2.4tn to $2.7tn, is close to the most the five largest US companies ever sold together in one year, $3.05tn in 2012.

### Step 24. Q2, whether high-AI companies pulled ahead after ChatGPT

`src/analysis/q2_event_study.py` compares high-AI with low-AI companies quarter by quarter around ChatGPT's release, with a company effect (each company's own normal level) and a quarter effect (anything that hit every company at once, e.g. COVID or interest rates). ChatGPT reached every company on the same date, so the ordinary two-way fixed-effects event study applies, and the newer estimators for staggered dates are not needed. Revenue per employee is fitted on fiscal years.

Several choices were made by a methods review on 23 Nov 2026, after the plan was written.

- **Sample.** A company counts for the quarters it reports, as long as it has at least 4 quarters before 2022 Q4 and 1 after. Keeping only companies present in every quarter would keep only survivors. The sample ends in 2026 Q2, since later quarters hold only early reporters.
- **Operating margin bounded to between -100% and +100%.** About a fifth of companies go below -100% at some point, so a 1st percentile clip does not tame them. A fixed bound for every quarter cannot create a before and after difference.
- **Re-centred estimates.** The model needs one quarter as its zero point (2022 Q3). For forecast revisions that quarter was the lowest before ChatGPT, which shifted every estimate up, so the published estimates are moved so that the pre-ChatGPT ones average zero.
- **p-values.** Errors are clustered by 4-digit industry, since exposure is set by industry. With 162 industries, p-values come from the wild cluster bootstrap (9,999 draws), which keeps its stated error rate with a moderate number of clusters.
- **Pre-trend check.** The plan's joint test that all 14 pre-ChatGPT estimates are zero rejects too often with this few clusters, so the check is a single linear trend before ChatGPT, over the whole pre-period and over its last two years.

Two numbers say how to read a result that is not significant. The smallest detectable effect is about 2.8 times the standard error of the summary estimate, the effect the data would find 80% of the time at the 5% level. The equivalence test (two one-sided tests) supports "too small to matter" only if the 90% interval lies inside a margin fixed in advance. The margins were fixed on 24 Nov 2026, before the full run but after the trial was seen, at 1 point of operating margin, 2% of revenue per employee and 0.2 pre-ChatGPT standard deviations of forecast revisions. The 1-point margin is assumed, so a 0.2 standard deviation version is reported for every outcome. A margin is never widened after the results are seen.

The robustness runs each change one choice. They use a continuous score, the GPT-4 ratings, the Felten score, S&P 500 companies only, no technology sector, a start in 2021 Q3 to drop COVID, companies present in every quarter, a 1st and 99th percentile clip on margin, no deep losses before ChatGPT, and a separate linear trend per group.

**What ran.** On 25 Nov 2026 ([`results/q2_main.csv`](../results/q2_main.csv), [`results/q2_robustness.csv`](../results/q2_robustness.csv)), 563 high-AI against 588 low-AI companies. No outcome moves significantly. Operating margin rose 2.1 points more for high-AI companies (p 0.16), revenue per employee 0.0% (p 0.99) and forecast revisions 2.7 points per 100 analysts (p 0.29). None passes the equivalence test, so the result is inconclusive and does not show that AI had no effect. The data could detect 3.5 points of margin or 6.6% of revenue per employee. Revenue per employee was already drifting before ChatGPT (p 0.003), so that measure is weak. Of the 28 robustness estimates, four have p below 0.10 and all four point up.

### Step 25. Q2, whether the gains come from companies that use AI

Exposure says which companies could use AI, and the labels say which did. `src/analysis/q2_usage.py` joins the AI-stage table to the panel and does three things.

1. The adoption curve, i.e. the share of high-AI and low-AI companies at each stage by quarter. If high-AI companies did not adopt faster, the exposure score would not be measuring what we think.
2. For each company, the change in each outcome (average after ChatGPT minus average before) is regressed on a use measure, with the exposure group as a control and errors clustered by industry. The plan compared companies `using` AI by 2024 Q4 with those that never passed `talks`. The analysis that ran uses two measures, being `using` by 2024 Q4, and the share of quarters from 2022 Q4 to 2024 Q4 at `using`, so heavier users count more.
3. The gap between talking and using, by sector and quarter.

This is descriptive, not causal, since companies that do well have more money to adopt AI and more good news to report. An outlier check added on 26 Nov 2026 ([`results/q2_usage_checks.csv`](../results/q2_usage_checks.csv)) asks whether a few companies drive the heavier-users result.

**What ran.** On 25 and 26 Nov 2026. The exposure score tracks real adoption. 23.7% of high-AI rows were at `using` in 2022 against 4.2% of low-AI rows, and 51.9% against 13.0% in 2025. Companies `using` AI by 2024 Q4 did not clearly do better (margin +0.5 points, p 0.59). Heavier users did. Revenue per employee grew 7.8% more (p 0.024) and forecast revisions were 6.7 points better (p 0.015). The link gets stronger without the 157 makers of computers, chips and electronics (+10.3%, p 0.004) and holds without each outcome's top and bottom 1% (+9.1%, p 0.012).

### Step 26. Q3, whether shareholders and lenders react

`src/analysis/q3_lenders.py` measures three reactions to each capex surprise, from the day before the announcement to the day after, since results often come out after the market closes.

- The share reaction is the builder's return minus the S&P 500's.
- The CDS reaction is the change in the builder's 5-year spread minus the other builders' average change.
- The bond reaction is the change in the builder's volume-weighted bond price minus the other builders' bond return, so that interest-rate moves cancel out. The plan measured raw price changes, which would have mixed in rate moves.

The CDS and bond controls need at least 5 other builders. Each reaction is regressed on the surprise with errors clustered by builder, for all events and separately for heavy and light borrowers, split at the median of debt over assets in the quarter before the announcement.

**What ran.** On 25 Nov 2026 ([`results/q3_reactions.csv`](../results/q3_reactions.csv)), 310 share events of 22 builders, 246 bond events of 18 and 195 CDS events of 16. None of the 40 estimates has a clustered p-value below 0.05, and the smallest is 0.25. So neither shareholders nor lenders react measurably, though with a few hundred events the intervals are wide, e.g. -3.6 to +3.3 percentage points of share return for a surprise of 100% of the forecast.

---

## Phase 7. Pipeline, charts, demo, paper

### Step 27. Wrap the pipeline in Airflow

Airflow runs the scripts in the right order from one trigger and shows the dependency graph for the paper and the demo. [`dags/capex_pipeline.py`](../dags/capex_pipeline.py) has one Bash task per script, in Airflow 2.10.5 installed in its own environment so its pinned packages never clash with the project's. It is triggered by hand only, since the WRDS tasks need a Duo approval. In the cloud run the Spark task runs `scripts/run_spark_on_dataproc.sh`. Airflow cannot start a Colab GPU session, so a task waits, checking every 30 minutes for up to 24 hours, until all call labels are in the bucket. A run setting, `refresh_ingest`, skips the 7 download tasks to rerun everything after them on the data already pulled.

The plan was a test run on one quarter of filings. The team ran the whole cloud pipeline instead, since that shows the real system working.

**What ran.** On 26 Nov 2026, with `refresh_ingest` off, 16 of the 23 tasks passed on the first try in 1 hour 22 minutes. The 7 download tasks were skipped on purpose, since downloading again could change the data under the frozen results, e.g. when WRDS revises past quarters. Two tasks took most of the time, the Spark job on Dataproc (19.3 minutes) and the Q2 event study (52.4 minutes, mostly the wild bootstrap). Every result table and PNG chart came out byte for byte the same as the committed version. The screenshot is [`screenshots/airflow_cloud_run.png`](screenshots/airflow_cloud_run.png), and the trial run's is [`screenshots/airflow_trial_run.jpg`](screenshots/airflow_trial_run.jpg).

### Step 28. Load results into BigQuery and make the charts

`src/charts/load_bigquery.py` loads the public result tables into a BigQuery dataset, `capex`, so they can be queried with SQL in the demo. It reads only a fixed list of result files and refuses any row under 5 companies. It uses Google's Python client instead of the plan's `bq` command, because the client uses the same sign-in as the bucket. `src/charts/make_charts.py` draws every figure from `results/` into `results/figures/`, as PNG and PDF, with one message per chart stated in its title, plain axis labels with units and no second axis.

**What ran.** 23 tables loaded by 27 Nov 2026, and 12 figures drawn, namely `q1_required_path`, `q1_base_rate`, `q1_level_check`, `q1_customer_payoff`, `q2_event_study`, `q2_robustness`, `q2_adoption`, `q2_talk_vs_use`, `q2_usage_effect`, `q3_reactions`, `sys_spark_scaling` and `sys_llm_runs`.

### Step 29. Interactive results explorer

The demo needs a page where a viewer can change the assumptions and see the results move. The plan was a page on GitHub Pages reading the CSVs. The repository is private, GitHub Pages on a private repository needs a paid plan, and the demo should not depend on the classroom's internet. So the explorer, [`explorer/index.html`](explorer/index.html), is a page that opens from a file with no server and no internet. `src/charts/build_explorer.py` bundles the public result tables into `docs/explorer/data.js` and stops if any row covers fewer than 5 companies or the trial settings are used. Charts are drawn with D3, the visualisation library taught in the course, from a local copy.

**What ran.** Built on 26 Nov 2026, with 10 sections covering the required AI revenue, the customers' profit bar, the base rate, productivity history, AI stage by sector, talking against using, the Q2 event study with its robustness runs, AI users against non-users, the Q3 reactions, and the Spark and labelling costs. The sector chart stops at 2026 Q2, the last quarter Q2 uses, because later quarters are still filling with late filings.

### Step 30. Paper

The paper is fewer than 10 pages in IEEE format, and its page budget follows the grading weights. It must define every term on first use, back every claim with a number and the table or figure it comes from, mark each number as measured or assumed, and never describe a result more strongly than its interval allows. The limits to state are that the study covers US listed companies only, that companies define AI revenue in different ways, that exposure is set by industry and not by company, that the usage comparison is not causal, that Q3 has few events, and that the label reference is itself a language model.

**What ran.** Drafted on 26 Nov 2026 in [`paper/main.tex`](../paper/main.tex), now 9 pages. It still needs the authors' UNIs, the public repository link and the video link.

### Step 31. Code release (18 Dec)

1. Check the repository's full history for secrets and data, i.e. no password files, no keys, no Parquet or CSV files with WRDS content, no transcript text.
2. Make sure the README says what the project does, how to set it up, how to run each stage, which stages need a WRDS account, the software versions, and the measured run times and costs.
3. Publish the code with an MIT licence.
4. A teammate on a clean machine runs Steps 7 and 8 on one quarter of filings using only the documentation.

**Status.** Not started. Two decisions are open. The first is a proposal to publish a new public repository holding one fresh commit with only the files meant for the public, and keep this repository private, because past commits hold internal notes that deleting files now would not remove. Rewriting this repository's history instead would break the teammates' copies. The second is to move the SEC contact email out of the two config files into an environment variable, since a personal email should not sit in public code.

### Step 32. Demo (11 Dec), video and cleanup (18 Dec)

1. **Demo, about 5 minutes.** The Airflow graph, a Dataproc job on a small slice, one SEC snippet going through the model with its JSON answer (never a call snippet), and the results explorer. A rehearsal with the Wi-Fi off, with recorded screen captures as backup for anything that needs the network.
2. **Video.** Record the presentation, upload it to YouTube, and put the link in the README and the paper.
3. **Cleanup after grades are final.** Check that no Dataproc cluster or virtual machine is left running, delete the `wrds/` and `derived/` folders of the bucket, and delete WRDS extracts from laptops and Colab storage. Keep the SEC filings, `results/` and the repository.

**Status.** Not started.

---

## Appendix A. WRDS tables measured before the run

These describe the size and coverage of the WRDS tables on Columbia's subscription, measured before the pulls.

| Table | Size and coverage | Measured |
|---|---|---|
| Capital IQ transcript speaker turns | 94 million rows, 65 GB, to 31 Oct 2026 | 9 Nov 2026 |
| One month of AI speaker turns | about 10,900 turns, 35 MB, 172 seconds to pull | 9 Nov 2026 |
| TRACE bond trades | 328 million trades, 73 GB, to 17 Sep 2026 | 9 Nov 2026 |
| Markit CDS, one table per year | about 55 million rows a year, to Nov 2026 | 9 Nov 2026 |
| Mergent FISD bond issues | 773,000 issues | 9 Nov 2026 |
| IBES quarterly capital spending forecasts | to 20 Aug 2026 | 20 Nov 2026 |
| Compustat daily prices | to 19 Nov 2026 | 20 Nov 2026 |
| Not available on the subscription | CRSP after 2024, IBES KPI, Capital IQ transactions, SDC, PitchBook, short interest. Revelio job postings are too large to aggregate (the query timed out) | 9 Nov 2026 |

## Appendix B. Estimates in the original plan and what was found

| Item in the 20 Nov plan | Step | What was found |
|---|---|---|
| About 1,750 study companies | 6 | 1,764 |
| S&P 500 list of 434 companies, not 500 | 6 | Not explained. The robustness check ran on the list as it is |
| SEC download of about 187,000 filings, 10 to 15 hours, 30 to 60 GB | 7 | Only the study companies' filings were needed, 51,829 filings, 1.7 hours for the 48,754 new ones, 7.63 GB stored |
| Free-trial CPU cap and quota | 2 | One 20-CPU cluster at a time |
| Dataproc image `2.2-debian12` | 8 | Ran, with NumPy upgraded on the cluster |
| Markit tickers of the builders | 12 | Looked up in Markit's entity list and confirmed by a person |
| vLLM's name for the JSON-format option | 16 | Settled in the trial and kept in `src/llm/` |
| Colab cost of $10 to $30 for the language model | 16 | $1.38 of Colab compute for the call labelling, plus a $12.82 OpenAI bill for the SEC labelling |
| pyfixest syntax | 24 | Settled in the code, with a wild cluster bootstrap added |
