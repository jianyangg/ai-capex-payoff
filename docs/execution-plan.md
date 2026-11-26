# AI Capex Payoff: execution plan

EECS E6893 Big Data Analytics, Columbia, Fall 2026. Team: Jian Yang Lim, Vy Dang, William Deng.
Written 20 Nov 2026. Follow the steps in order. Each step ends with a "Done when" check; do not move on until it passes.

---

## ⚠ WRDS data and AI coding agents (read before using Claude Code, Codex or any chat tool)

**The rule:** rows of WRDS data must never appear on the screen of an AI agent or chat tool. Whatever an agent sees is sent to the company that runs it (Anthropic, OpenAI, Google). The WRDS AI policy forbids loading WRDS data into such services unless it is a protected, institution-licensed one. Our personal Claude Code and Codex accounts are not.

**What WRDS told us** (support ticket 160387, reply of 10 Nov 2026):
- S&P data (the call transcripts) may be used with AI tools if the work stays in "a secure and private environment, preferably licensed through your institution".
- Google Colab and Google Cloud are acceptable. Colab's built-in AI assistant can collect prompts and code for training, so it stays off.
- WRDS said twice that it is "concerned" about an open-source model not protecting the data from model training. It did not say yes or no to ours. We decided on 10 Nov to go ahead without asking again.

**What an agent may and may not do**

| Allowed | Not allowed |
|---|---|
| Write and edit every script, including the ones that query WRDS | Print, `head()`, `cat` or open any file under `gs://BUCKET/wrds/` or `gs://BUCKET/derived/` |
| Run a WRDS script whose output goes to a file and whose terminal output is only row counts, column names and timings | Run an ad-hoc `select` that returns rows to the terminal |
| Read table and column names (the database's structure is not licensed content) | Read call transcript text, in any amount, for any reason |
| Read anything from SEC filings, BLS and the exposure-score files (all public) | Debug by pasting a failing WRDS row or an LLM mistake on a call passage into the chat |
| Read group-level results under `results/` after the 5-firm check | Read firm-level panels, labels or Compustat/IBES/Markit/TRACE values |

**Steps by risk**

| Risk | Steps | How to work |
|---|---|---|
| **Free**: public data only | 1–4, 7, 8, 9, 14, 15, 17, 19, 21, 27, 29, 31, 32, and the SEC-text parts of 13, 16, 18 | Agents can run these and read all output |
| **Code only**: touches WRDS | 5, 6, 10, 12, 20, 22, 23, 24, 25, 26, 28, 30 | The agent writes the script. A person runs it, or the agent runs it with output limited to counts. Only group-level results (regression tables, shares, charts) go back to the agent |
| **People only**: call transcript text | 11 (checking the pull), the call parts of 13, 16 and 18 | A person reads and labels. No agent or chat tool sees this text. Prompt mistakes on calls are diagnosed by a person |

**Guardrails to set up before any agent session**
1. Give the agent a rules file (`CLAUDE.md` / `AGENTS.md`) containing the "Not allowed" column above.
2. Every script that reads WRDS data logs only shapes and counts. No `print(df)`, no `df.head()`, no sample rows in error messages.
3. Keep the WRDS password out of the agent's reach where possible: a person runs the WRDS pulls (Steps 6, 10, 11, 12) in their own terminal. They are short to run and need a Duo approval on a phone anyway.
4. Error traces can contain data. If a WRDS script fails, read the trace yourself and pass on only the error type and line number.
5. Tune the LLM prompt on SEC text only (Step 15 already does). The prompt is then applied to calls unseen.

---

## 0. Read this first

### 0.1 What the project asks

Big Tech will spend close to $600 billion on AI in 2026. The project asks whether that spending is paying off. It has three questions.

| # | Question | What answers it |
|---|---|---|
| Q1 | How much AI revenue, year by year, does Big Tech need to justify the rise in its stock market value since the end of 2022? Has any company ever grown that fast? | A reverse DCF (work backwards from the stock value to the revenue it needs) and a count of how often real companies grew that fast |
| Q2 | Since ChatGPT came out (30 Nov 2022), did companies whose staff do work AI can do improve more than companies where AI can do little? And did the gains show up at the companies that actually use AI? | A before/after comparison of two groups of companies, plus a new dataset of which companies use AI |
| Q3 (stretch) | When an AI builder announces more spending than analysts expected, do its lenders get more worried even if its stock goes up? | Stock, bond and CDS moves around each announcement |

Q3 is a stretch goal: do it only if Q1 and Q2 are on schedule.

### 0.2 Terms used in this plan

| Term | Meaning |
|---|---|
| High-AI firm | A firm in an industry whose jobs are mostly work that AI can do (writing, coding, analysis, customer support). Top third of the AI exposure score in Step 9. |
| Low-AI firm | A firm in an industry where AI can do little of the work (construction, trucking, restaurants). Bottom third of the score. |
| AI exposure score | A number per industry: the share of its jobs' tasks that a language model can do. Built from public data measured before ChatGPT (Step 9). |
| AI stage | How far a firm has gone with AI in a given quarter: `none`, `talks`, `testing`, `using`. Assigned by the LLM (Phase 4). |
| Firm-quarter | One company in one calendar quarter, e.g. Microsoft in 2024 Q3. |
| Passage | A paragraph from a filing or earnings call that mentions AI, plus the paragraph before and after it. |
| Reverse DCF | A normal DCF takes forecasts and outputs a value. A reverse DCF takes the value from the stock market and solves for the growth that would justify it. |
| Base rate | How often something has happened historically, e.g. "3% of companies this size grew sales 25% a year for 10 years". |
| CDS | Credit default swap: insurance against a company not repaying its debt. Its price (the "spread") rises when lenders think default is more likely. |
| Capex surprise | Actual capital spending in a quarter minus what analysts forecast just before it was announced. |
| WRDS | Wharton Research Data Services: the licensed database we reach through Columbia. Holds Compustat, IBES, Capital IQ transcripts, TRACE, FISD and Markit. |
| κ (kappa) | Cohen's kappa: agreement between two labelers after removing agreement expected by chance. 0.7 or more counts as good. |

### 0.3 Deadlines and what is graded

| Date | Deliverable |
|---|---|
| 1 Dec | Internal: full paper draft |
| 7 Dec | Internal: results frozen (no new analysis after this) |
| 11 Dec | Oral presentation and working demo |
| 18 Dec | Paper (10 pages maximum), open-source code, YouTube video |

The paper is graded on: introduction 5%, related work 5%, data and preparation 10%, methods 25%, experiments 20%, system overview 25%, conclusion 5%, writing 5%. System and methods together are half the grade, so the Spark, Airflow, GPU and LLM measurements in this plan are not optional extras.

### 0.4 Data rules (these apply to every step)

WRDS data is licensed through Columbia. Breaking these rules puts the university's access at risk.

1. Each person logs in to WRDS with their own account. Never share a login.
2. WRDS data lives only in the private Cloud Storage bucket (Step 3) and on our own machines. Delete it at the end of the term.
3. Never paste WRDS text (especially call transcripts) into any chat tool: ChatGPT, Claude, Gemini, Copilot or Colab's built-in AI assistant. Turn the Colab assistant off (Step 16).
4. The LLM runs only from weights we download, on a GPU we control. No fine-tuning on WRDS text.
5. Anything public (paper, charts, demo, GitHub) shows only group totals with at least 5 firms per group. No firm-level WRDS numbers, no transcript text. Quotes come from SEC filings only.
6. The GitHub repo never contains data files, WRDS passwords or API keys.

What WRDS confirmed in writing (support ticket 160387, 10 Nov 2026): S&P data may be used with AI tools, and Colab and Google Cloud are acceptable. WRDS voiced a concern about open-source models and did not explicitly approve ours. Do not write "WRDS approved the LLM" anywhere.

### 0.5 Work packages and order

Tasks that share data and code are grouped into packages. Whoever starts a package should finish it.

| Package | Steps | Suggested owner |
|---|---|---|
| A. Filing pipeline | 6, 7, 8, 21 | Person 1 |
| B. LLM labeling | 13–19 | Person 2 |
| C. Company data and Q2 | 9, 10, 24, 25 | Person 3 |
| D. Q1 valuation | 22, 23 | Person 3 |
| E. Q3 lenders (stretch) | 12, 26 | Person 1 |
| F. Write-up and demo | 27–32 | Everyone |

The chain that sets the schedule is: Step 6 → 7 → 8 → 13–19 → 25. It has no spare days. Q1 (Steps 22–23) and Q3 (Steps 12, 26) do not depend on it and can run in parallel. The Gantt chart in this folder shows the dates.

### 0.6 If we fall behind, cut in this order

1. Bond trades in Q3 (keep CDS, which is one clean daily number per firm).
2. The LLM on earnings calls (keep SEC filings).
3. The interactive explorer (keep static charts).
4. All of Q3.

Never cut: the blind accuracy check (Step 18), the pre-trend check (Step 24), the Spark and LLM speed tests (Steps 19, 21).

---

## Phase 1. Setup (half a day)

### Step 1. Accounts

Each team member needs:

- A Google account with Google Cloud. New accounts get $300 of credit: https://cloud.google.com/free
- A WRDS account through Columbia: https://wrds-www.wharton.upenn.edu (register with the Columbia email; approval can take a day).
- A GitHub account.
- For whoever runs the LLM: Colab pay-as-you-go compute units (about $10 per 100 units), bought at https://colab.research.google.com/signup

**Done when:** each person can log in to the Google Cloud console and to WRDS.

### Step 2. Google Cloud project (as in HW0)

One person creates the project and adds the others.

1. Console → project picker → **New project**. Name it `capex-payoff`. Note the project ID (it may get a numeric suffix).
2. **Billing** → confirm the project is linked to the account holding the $300 credit.
3. **Billing → Budgets & alerts → Create budget**: amount $50, alerts at 50% and 90%. Do this before running anything.
4. **IAM & Admin → IAM → Grant access**: add the two teammates' Google emails with role **Editor**.
5. Install the Cloud SDK on your laptop (https://cloud.google.com/sdk/docs/install), then:

```bash
gcloud init                      # pick your account and the capex-payoff project
gcloud info                      # check it prints the right account and project
gcloud services enable dataproc.googleapis.com compute.googleapis.com \
    storage.googleapis.com bigquery.googleapis.com
```

6. Set these shell variables. Every later command uses them. Add them to `~/.zshrc` or re-run them in each new terminal.

```bash
export PROJECT_ID=$(gcloud config get-value project)
export REGION=us-east1
export ZONE=us-east1-b
export BUCKET=${PROJECT_ID}-data
```

7. **Quota check.** The Spark speed test (Step 21) needs 20 virtual CPUs at once. Console → **IAM & Admin → Quotas** → filter "CPUs" and region `us-east1`. If the limit is below 24, or the account is still on the free trial (which caps running CPUs), click **Activate full account** on the Billing page (the $300 credit stays) and request an increase to 24. Approval can take a day, so do this now.

**Done when:** `gcloud dataproc clusters list --region=$REGION` runs without an error (it prints an empty list).

### Step 3. Private storage bucket (as in HW0)

```bash
gcloud storage buckets create gs://$BUCKET --location=$REGION \
    --uniform-bucket-level-access --public-access-prevention
gsutil ls gs://$BUCKET            # prints nothing, no error
```

Folder layout inside the bucket (folders appear when the first file is written):

| Path | Contents | Public? |
|---|---|---|
| `raw/sec/` | SEC filings as Parquet | Public data |
| `raw/public/` | BLS and AI-exposure files | Public data |
| `wrds/` | Everything pulled from WRDS | **Private** |
| `derived/` | Passages, firm-quarter documents, LLM labels, panels | **Private** (mixes WRDS data) |
| `results/` | Group-level tables and chart data | Safe to publish after the 5-firm check |
| `code/` | Scripts submitted to Dataproc | Public code |

**Done when:** all three team members can run `gsutil ls gs://$BUCKET`.

### Step 4. Code repository

1. Create a **private** GitHub repo `ai-capex-payoff` (make it public on 18 Dec, after Step 31's check).
2. Layout:

```
ai-capex-payoff/
  README.md
  requirements.txt
  .gitignore              # must contain: data/  *.parquet  *.csv  .env  .pgpass
  src/
    ingest/               # sec_index.py, sec_download.py, wrds_pull.py
    spark/                # extract_ai_passages.py
    llm/                  # prompt.py, label_client.py, keyword_baseline.py
    analysis/             # exposure.py, panel.py, q1_reverse_dcf.py, q1_base_rate.py,
                          # q2_event_study.py, q2_usage.py, q3_lenders.py
    charts/               # make_charts.py
  dags/                   # capex_pipeline.py  (Airflow)
  notebooks/              # colab_label.ipynb
  labeling/               # labeling_guide.md, dev_50.csv, test_250.csv (SEC text only)
  tests/
```

3. Python 3.11 and a virtual environment:

```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install pandas pyarrow requests psycopg2-binary gcsfs scipy statsmodels \
    pyfixest scikit-learn matplotlib duckdb openpyxl pytest
pip freeze > requirements.txt
```

4. Coding rules for the whole project:
   - Every script is a command-line program that reads from and writes to explicit paths. No notebooks in the pipeline except the Colab labeling notebook.
   - A script that cannot get its data stops with an error. It never substitutes made-up, cached-from-elsewhere or default values.
   - Every number that goes in the paper is produced by a script and saved under `results/`, so it can be regenerated.
   - Write comments that explain why a step is done, at a level a CS undergraduate can follow.

**Done when:** all three members have cloned the repo and `pytest` runs (zero tests is fine).

### Step 5. WRDS connection

WRDS exposes a PostgreSQL database. Each person, on their own laptop:

1. Create `~/.pgpass` with one line, then lock it down:

```bash
echo "wrds-pgdata.wharton.upenn.edu:9737:wrds:YOUR_WRDS_USERNAME:YOUR_WRDS_PASSWORD" >> ~/.pgpass
chmod 600 ~/.pgpass
```

2. Test:

```python
import psycopg2
conn = psycopg2.connect(host="wrds-pgdata.wharton.upenn.edu", port=9737,
                        dbname="wrds", user="YOUR_WRDS_USERNAME", sslmode="require")
cur = conn.cursor(); cur.execute("select count(*) from comp.company"); print(cur.fetchone())
```

The first connection triggers a Duo push on your phone. If the connection times out, approve the push and retry once.

Rule for all WRDS queries: filter on the server (dates, firm lists, keywords in the `WHERE` clause) and download only the result. The raw tables are far too big to download: the transcript text table is 65 GB and the bond trade table is 73 GB.

**Done when:** the test prints a row count.

---

## Phase 2. Public data

### Step 6. Decide which companies are in the study (30 minutes)

This comes first because the SEC download in Step 7 fetches these companies' filings before anyone else's.

Run on WRDS and save the result to `gs://$BUCKET/wrds/sample_firms.parquet`:

```sql
-- US companies, not financial firms or utilities, worth at least $300M at the end of 2022.
-- Financial firms and utilities are dropped because their margins are not comparable.
select c.gvkey, c.conm, c.cik, c.naics, c.sic, c.gsector,
       sum(s.prccd * s.cshoc) / 1e6 as mktcap_musd_2022   -- add up share classes (e.g. GOOGL + GOOG)
from comp.company c
join comp.secd s on s.gvkey = c.gvkey
where s.datadate = '2022-12-30'
  and c.fic = 'USA'
  and c.cik is not null
  and c.sic is not null
  and not (c.sic::int between 6000 and 6999)
  and not (c.sic::int between 4900 and 4999)
group by 1, 2, 3, 4, 5, 6
having sum(s.prccd * s.cshoc) >= 300e6;
```

Then keep only firms with analyst coverage: join to `comp.security` on `gvkey` and require a non-null `ibtic` (the IBES ticker).

Measured on 20 Nov 2026 with a slightly looser version of this query (any single share class above $300M): 2,044 firms, of which 1,764 have an IBES ticker. Expect about 1,750 study firms, so about 580 in each third in Step 9. Record the exact count from your run.

Also save the S&P 500 list as of end-2022 for the robustness check in Step 24:

```sql
select gvkey from comp.idxcst_his
where gvkeyx = '000003' and "from" <= '2022-12-31' and (thru is null or thru >= '2022-12-31');
```

`gvkeyx = '000003'` is "S&P 500 Comp-Ltd" in `comp.idx_index`. On 20 Nov 2026 this query returned 434 companies, fewer than 500. Before using the list, find out why (for example members later deleted from the table, or firms listed under a different index code such as `'000283'`) and note the answer in the README. If it cannot be explained, name the check "large-cap firms in the S&P 500 list available to us (434 firms)" in the paper.

**Done when:** `sample_firms.parquet` exists, has one row per `gvkey`, and the firm count is written in the repo's `README.md`.

### Step 7. Download SEC filings (start it and leave it running; 10+ hours)

**What:** every 10-K (annual report) and 10-Q (quarterly report) filed from 1 Jan 2019 to today. About 187,000 filings, estimated from the 2025 count (6,690 10-Ks and 17,289 10-Qs).

**How it works:**

1. EDGAR publishes one index file per quarter listing every filing:
   `https://www.sec.gov/Archives/edgar/full-index/{YEAR}/QTR{1-4}/master.idx`
   After a short header, each line is `CIK|Company Name|Form Type|Date Filed|Filename`, for example
   `1000045|OLD MARKET CAPITAL Corp|10-Q|2025-02-14|edgar/data/1000045/0000950170-25-021128.txt`
2. `src/ingest/sec_index.py` downloads the 32 index files (2019 Q1 to 2026 Q4), keeps rows whose form type is exactly `10-K` or `10-Q`, and writes `filing_list.parquet`. It sorts filings so that companies in `sample_firms.parquet` (matched on CIK) come first. If the download has to be stopped early, the study firms are already done.
3. `src/ingest/sec_download.py` fetches each filing from `https://www.sec.gov/Archives/` + `Filename`. That file is the whole submission, including exhibits and images, and can be tens of megabytes. We only need the main document, which is always first. So the script streams the file and stops reading at the first `</DOCUMENT>` tag:

```python
import requests

SESSION = requests.Session()
# The SEC requires a User-Agent that names you and gives a contact email. Without it you get 403.
SESSION.headers["User-Agent"] = "Columbia EECS6893 project YOUR_UNI@columbia.edu"

def fetch_primary_document(url: str) -> bytes:
    """Return the main document of a filing (bytes up to the first </DOCUMENT>)."""
    buf = bytearray()
    with SESSION.get(url, stream=True, timeout=60) as resp:
        resp.raise_for_status()
        for chunk in resp.iter_content(chunk_size=1 << 16):
            buf += chunk
            end = buf.find(b"</DOCUMENT>")
            if end != -1:
                return bytes(buf[:end])     # closing the connection skips the exhibits
    raise ValueError(f"no </DOCUMENT> tag in {url}")
```

4. Rules for the downloader:
   - **At most 10 requests per second in total** (the SEC blocks faster clients). Use 8 worker threads with a shared rate limiter.
   - Store the raw HTML, not cleaned text. Cleaning is done later in Spark, in parallel (Step 8). Doing it here on one machine would take days.
   - Write Parquet files of 500 filings each, compression `zstd`, `row_group_size=50` (large strings need small row groups or Spark runs out of memory). Columns: `cik`, `accession`, `form`, `filed_date`, `company_name`, `html`. Write to `gs://$BUCKET/raw/sec/year=YYYY/part-NNNNN.parquet`.
   - Keep a manifest of finished accession numbers so a restart continues where it stopped.
   - On an HTTP error: retry 3 times with a pause, then write the filing to `failed.csv` with the error and move on. At the end, print the failure count. More than 1% failed means something is wrong; investigate before continuing.
5. Run it on a small cloud machine so it survives your laptop sleeping:

```bash
gcloud compute instances create sec-dl --zone=$ZONE --machine-type=e2-standard-2 \
    --boot-disk-size=50GB --scopes=storage-rw
gcloud compute ssh sec-dl --zone=$ZONE
# on the VM:
sudo apt-get update && sudo apt-get install -y python3-pip tmux git
git clone <your repo> && cd ai-capex-payoff && pip install requests pyarrow gcsfs pandas
tmux new -s dl
python3 src/ingest/sec_index.py --out gs://$BUCKET/raw/filing_list.parquet
python3 src/ingest/sec_download.py --list gs://$BUCKET/raw/filing_list.parquet \
    --out gs://$BUCKET/raw/sec/ --limit 1000        # timing test first
```

6. **Timing test.** After the first 1,000 filings, note the elapsed time and total bytes, and extrapolate to 187,000. My estimate is 10 to 15 hours and 30 to 60 GB stored; neither is measured. If the extrapolation is over 30 hours, restrict to filings of the study firms plus all filings from 2021 onward, and write that decision in the README.
7. Remove `--limit` and let it run (detach from tmux with `Ctrl-b d`). When it finishes:

```bash
gcloud compute instances delete sec-dl --zone=$ZONE     # stop paying for the VM
```

**Done when:** `gsutil du -sh gs://$BUCKET/raw/sec/` shows the data, the manifest count is within 1% of the filing list, and the README records the number of filings, total size and failure count.

### Step 8. Extract AI passages with Spark on Dataproc (as in HW0 and HW1)

**What:** turn 187,000 HTML filings into (a) a table of passages that mention AI, and (b) a table with one row per filing saying how many AI passages it has, including zero.

1. Write `src/spark/extract_ai_passages.py`:

```python
import html, re, sys
from pyspark.sql import SparkSession, functions as F, types as T

# Case-sensitive: "AI" must be capitalized so we do not match words like "said".
AI_CASED = re.compile(r"\b(AI|A\.I\.|GenAI|LLMs?|GPT[-\w]*)\b")
AI_ANYCASE = re.compile(
    r"artificial intelligence|machine learning|generative|large language model|"
    r"deep learning|neural network|chatbot|copilot", re.IGNORECASE)

BLOCK_TAGS = re.compile(r"</?(p|div|tr|br|li|h[1-6]|table)[^>]*>", re.IGNORECASE)
DROP_BLOCKS = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
ANY_TAG = re.compile(r"<[^>]+>")

def html_to_paragraphs(doc):
    """Strip HTML and return a list of paragraphs (regex-based: fast enough for 187k filings)."""
    doc = DROP_BLOCKS.sub(" ", doc)
    doc = BLOCK_TAGS.sub("\n", doc)          # block-level tags become paragraph breaks
    doc = html.unescape(ANY_TAG.sub(" ", doc))
    paras = [re.sub(r"\s+", " ", p).strip() for p in doc.split("\n")]
    return [p for p in paras if len(p) >= 40]  # drop page numbers, table cells, headings

def ai_passages(doc):
    paras = html_to_paragraphs(doc)
    hits = [i for i, p in enumerate(paras) if AI_CASED.search(p) or AI_ANYCASE.search(p)]
    out, last_end = [], -1
    for i in hits:                            # each hit plus one paragraph of context each side
        start, end = max(i - 1, last_end + 1), min(i + 1, len(paras) - 1)
        if start <= end:
            out.append((i, " ".join(paras[start:end + 1])[:4000]))
            last_end = end
    return out

schema = T.ArrayType(T.StructType([T.StructField("para_id", T.IntegerType()),
                                   T.StructField("text", T.StringType())]))

if __name__ == "__main__":
    src, dst = sys.argv[1], sys.argv[2]
    spark = SparkSession.builder.appName("extract_ai_passages").getOrCreate()
    filings = spark.read.parquet(src).repartition(400)       # spread work evenly over executors
    with_passages = filings.withColumn("passages", F.udf(ai_passages, schema)("html")).drop("html")
    with_passages.cache()
    (with_passages.select("cik", "accession", "form", "filed_date", F.explode("passages").alias("p"))
        .select("cik", "accession", "form", "filed_date", "p.para_id", "p.text")
        .write.mode("overwrite").parquet(dst + "/passages"))
    (with_passages.select("cik", "accession", "form", "filed_date",
                          F.size("passages").alias("n_ai_passages"))
        .write.mode("overwrite").parquet(dst + "/filing_counts"))
```

2. Unit-test `html_to_paragraphs` and `ai_passages` locally on 5 real filings before using the cluster (`tests/test_extract.py`). Check by eye that "AI" matches and "said" does not.
3. Create the cluster. `--max-idle` deletes it automatically if you forget:

```bash
gcloud dataproc clusters create capex-spark --region=$REGION \
    --image-version=2.2-debian12 \
    --master-machine-type=e2-standard-4 --master-boot-disk-size=100 \
    --worker-machine-type=e2-standard-2 --worker-boot-disk-size=50 --num-workers=8 \
    --optional-components=JUPYTER --enable-component-gateway \
    --max-idle=30m
```

4. Submit the job:

```bash
gsutil cp src/spark/extract_ai_passages.py gs://$BUCKET/code/
gcloud dataproc jobs submit pyspark gs://$BUCKET/code/extract_ai_passages.py \
    --cluster=capex-spark --region=$REGION \
    -- gs://$BUCKET/raw/sec/ gs://$BUCKET/derived/sec
```

Watch progress in the console under **Dataproc → Jobs**. If executors run out of memory, recreate the cluster with `--worker-machine-type=e2-highmem-2`.

5. Delete the cluster when the job finishes (Step 21 recreates clusters for the speed test):

```bash
gcloud dataproc clusters delete capex-spark --region=$REGION
```

6. Checks:
   - `filing_counts` has one row per downloaded filing.
   - Share of filings with at least one AI passage, by year. It should rise sharply from 2023. If 2019 already shows most filings mentioning AI, the keyword list is too loose; inspect 30 random 2019 passages.
   - Read 30 random passages. At least 27 should really be about AI.

**Done when:** both output tables exist, the three checks pass, and the README records the job's run time and the yearly share of filings mentioning AI.

### Step 9. Build the AI exposure score (public data, half a day)

**What:** a score per industry saying how much of its workforce's work a language model can do, measured before ChatGPT.

Inputs:

1. **Jobs in each industry.** BLS Occupational Employment and Wage Statistics, May 2022, industry-specific file at 4-digit NAICS: https://www.bls.gov/oes/tables.htm → May 2022 → "National industry-specific" → download the 4-digit NAICS file (`oesm22in4.zip`). The BLS site returns error 403 to scripts, so download it in a browser and upload it to `gs://$BUCKET/raw/public/`. Columns needed: `NAICS`, `OCC_CODE` (6-digit job code), `TOT_EMP` (employment), `O_GROUP` (keep rows where it equals `detailed`).
2. **How much of each job AI can do.** Eloundou, Manning, Mishkin and Rock (2023), "GPTs are GPTs". File `data/occ_level.csv` at https://github.com/openai/GPTs-are-GPTs . Columns: `O*NET-SOC Code` (8-digit, e.g. `11-1011.00`), `Title`, `dv_rating_beta` (GPT-4-rated share of tasks exposed) and `human_rating_beta` (human-rated). Use `human_rating_beta` as the main score and `dv_rating_beta` as a robustness check.
3. **Second, independent score for robustness.** Felten, Raj and Seamans, file `Language Modeling AIOE and AIIE.xlsx` at https://github.com/AIOE-Data/AIOE . It already contains an industry-level score by 4-digit NAICS.

`src/analysis/exposure.py`:

1. Cut the 8-digit job code to 6 digits (`11-1011.00` → `11-1011`) and average the score within each 6-digit code.
2. Join to the BLS file on the job code. Report the share of employment that fails to match; it should be under 5%.
3. Industry score = employment-weighted average of the job scores within each 4-digit NAICS industry.
4. Give each study firm the score of the first 4 digits of its `naics` code from Step 6. Count the firms with no match and list their industries in the README. Do not assign them a score from a different industry; they drop out of Q2.
5. Rank the matched firms by score. Top third = `high_ai`, bottom third = `low_ai`, middle third = `mid`.
6. Sanity check: print the 10 highest and 10 lowest industries. Software, insurance, legal and financial services should be near the top; construction, trucking, food service near the bottom. If not, there is a join bug.

**Done when:** `gs://$BUCKET/derived/exposure.parquet` has `gvkey`, `naics4`, `score`, `score_dv`, `score_felten`, `group`, and the sanity check passes.

---

## Phase 3. WRDS data

Write one function per pull in `src/ingest/wrds_pull.py`. Each saves a Parquet file under `gs://$BUCKET/wrds/`. Restrict every query to the firms in `sample_firms.parquet` by uploading the gvkey list as a temporary table or passing it as an array parameter.

### Step 10. Company results and analyst forecasts

1. **Quarterly results** from `comp.fundq`, fiscal quarters ending 2018-01-01 to today:

```sql
select gvkey, datadate, fyearq, fqtr, rdq, saleq, oibdpq, niq, atq, cogsq, xsgaq,
       cheq, dlttq, dlcq, capxy
from comp.fundq
where indfmt = 'INDL' and datafmt = 'STD' and popsrc = 'D' and consol = 'C'
  and datadate between '2018-01-01' and current_date   -- the table contains a few stray future dates
  and gvkey = any(%(gvkeys)s);
```

   `saleq` = sales, `oibdpq` = operating income before depreciation, `rdq` = the date the results were announced, `capxy` = capital spending, cumulative within the fiscal year (subtract the previous quarter to get the quarter's own figure).
2. **Annual employees** from `comp.funda`: `gvkey, datadate, fyear, emp, sale` with the same four filters. Employee counts are only reported once a year.
3. **Analyst forecast revisions** from `ibes.statsum_epsus`: `ticker, statpers, measure, fiscalp, fpi, numest, numup, numdown, meanest` where `measure = 'EPS'`, `fiscalp = 'ANN'`, `fpi = '1'` (the current fiscal year) and `statpers >= '2018-01-01'`. `numup` and `numdown` are how many analysts raised or lowered their forecast that month.
4. **Link** IBES `ticker` to `gvkey` through `comp.security` (`ibtic` = IBES ticker).
5. **Daily stock prices** for the Q1 and Q3 firms only (Steps 12 and 22) from `comp.secd`: `gvkey, datadate, prccd, cshoc, ajexdi, trfd`. Market value = `prccd * cshoc`. Daily return uses the adjusted price `prccd / ajexdi * trfd`. S&P 500 index level: `comp.idx_daily` where `gvkeyx = '000003'`.

`src/analysis/panel.py` then builds one row per firm per calendar quarter (2019 Q1 onward) with:

| Outcome | Formula | Frequency |
|---|---|---|
| Operating margin | `oibdpq / saleq` | Quarterly |
| Revenue per employee | `sale / emp` | Annual |
| Forecast revisions | `(numup - numdown) / numest`, averaged over the months in the quarter | Quarterly |

Drop firm-quarters with `saleq <= 0`. Clip each outcome at its 1st and 99th percentile (this stops a handful of extreme values from driving the result). Join `exposure.parquet`.

**Done when:** `gs://$BUCKET/derived/panel.parquet` exists; print firms per quarter (should be roughly flat) and the mean of each outcome by group and year.

### Step 11. Earnings call passages (skip if cutting calls; see 0.6)

**What:** the parts of earnings calls where AI comes up, 2019 to today. These are S&P Capital IQ transcripts. Rule 3 in section 0.4 applies: this text never goes into a chat tool.

1. Tables in schema `ciq_transcripts`:
   - `wrds_transcript_detail`: one row per transcript version. Columns used: `companyid`, `keydevid` (the call), `transcriptid`, `mostimportantdateutc` (call date), `keydeveventtypename`, `transcriptcreationdate_utc`.
   - `ciqtranscriptcomponent`: one row per speaker turn. Columns used: `transcriptid`, `componentorder`, `componenttext`. This is the 65 GB table.
2. A call often has several transcript versions. Keep one: for each `keydevid`, the row with the latest `transcriptcreationdate_utc`.
3. Keep only `keydeveventtypename = 'Earnings Calls'`. This spelling was confirmed on 20 Nov 2026: July 2026 had 7,447 transcript rows of this type.
4. Pull one month at a time, filtering the text on the server:

```sql
select d.companyid, d.keydevid, d.transcriptid, d.mostimportantdateutc as call_date,
       c.componentorder, c.componenttext
from ciq_transcripts.wrds_transcript_detail d
join ciq_transcripts.ciqtranscriptcomponent c using (transcriptid)
where d.mostimportantdateutc >= %(month_start)s and d.mostimportantdateutc < %(month_end)s
  and d.keydeveventtypename = 'Earnings Calls'
  and (c.componenttext ~ '\m(AI|GenAI|LLMs?|GPT)\M'
       or c.componenttext ~* 'artificial intelligence|machine learning|generative|large language model|chatbot|copilot');
```

   A test month took about 3 minutes and returned about 11,000 speaker turns (35 MB). Expect about 5 hours for 95 months. Save one Parquet file per month so a failure only costs one month.
5. Also pull, without text, the list of all earnings calls per company per quarter. A firm that held a call with no AI turn is stage `none` for that source.
6. Link `companyid` to `gvkey` with `ciq.wrds_gvkey` (`companyid`, `gvkey`, `startdate`, `enddate`; require the call date to fall inside the date range).

**Done when:** `gs://$BUCKET/wrds/call_passages/` has one file per month and `call_list.parquet` exists.

### Step 12. Lender data for Q3 (stretch; start only if Steps 6–11 are on schedule)

1. **Builder list.** Save `labeling/builders.csv` with `gvkey`, `ticker`, `name`. Start from: Microsoft, Alphabet, Amazon, Meta, Oracle, Nvidia, Broadcom, AMD, Micron, Intel, Dell, HP Enterprise, Super Micro, IBM, Cisco, Arista, Equinix, Digital Realty, CoreWeave, Vertiv, Salesforce, Apple, Tesla. Extend to about 30 with any US-listed firm whose fiscal 2025 capital spending exceeded $1 billion and whose filings tie that spending to AI or data centers.
2. **Capex surprises** from `ibes.statsum_xepsus` with `measure = 'CPX'`, `fiscalp = 'QTR'` (confirmed present: about 2,200 firms have a quarterly capex consensus each month). For each firm and fiscal quarter (`fpedats`), take the last consensus (`meanest`, at the latest `statpers` before `anndats_act`) and the reported value (`actual`). Surprise = `(actual - meanest) / abs(meanest)`. Event date = `anndats_act`. IBES capex coverage runs to August 2026.
3. **CDS** from `markit.cds2023` … `markit.cds2026` (one table per year). Filter: `tenor = '5Y'`, `tier = 'SNRFOR'` (senior unsecured), `currency = 'USD'`, `docclause = 'XR14'`. Keep `date`, `ticker`, `parspread`. The table can hold two rows per firm per day; average them. Markit uses its own tickers, not stock tickers. These were confirmed to have quotes on 3 Nov 2026:

   | Firm | Markit `ticker` | Firm | Markit `ticker` |
   |---|---|---|---|
   | Microsoft | `MSFT` | Oracle | `ORCLE` |
   | Alphabet | `ALPHINC` | Meta | `METAPL` |
   | Amazon | `AMZN` | Nvidia | `NVIDIA` |
   | Broadcom | `BROINC` | CoreWeave | `COREWEI` |
   | Dell | `DELLN` | IBM | `IBM` |
   | Intel | `INTC` | Cisco | `CISCOSY` |
   | Equinix | `EQIX` | | |

   For the other builders, look up the name in `markit.redent` (`shortname`, `ticker`). A builder with no CDS quotes drops out of the CDS part; list which ones in the README.
4. **Bonds** (first thing to cut):
   - `fisd.fisd_mergedissue`: bonds per issuer. The 9-character bond id is `issuer_cusip || issue_cusip`. Keep US-dollar, fixed-coupon, non-convertible bonds with more than one year to `maturity`.
   - `trace_standard.trace`: trades for those bond ids since 2023-01-01 (`cusip_id`, `trans_dt`, `rptd_pr`, `ascii_rptd_vol_tx`, `trc_st`, `asof_cd`). The table runs to mid-September 2026. Remove cancelled and corrected trades using the `trc_st` status codes as described in the WRDS TRACE documentation ("Dick-Nielsen filter"), then compute one volume-weighted average price per bond per day.

**Done when:** `capex_surprises.parquet` (expect a few hundred events), `cds_daily.parquet` and, if kept, `bond_daily.parquet` are under `gs://$BUCKET/wrds/`.

---

## Phase 4. Label AI use with the LLM

This phase sits on the critical path. One owner; everyone shares the hand-labeling.

### Step 13. Build firm-quarter documents

The LLM labels one document per firm, per calendar quarter, per source (SEC filings or calls).

`src/llm/build_docs.py`:

1. SEC: join `passages` to the study firms on CIK. Quarter = calendar quarter of `filed_date`. Concatenate that firm-quarter's passages in order, separated by a blank line, and stop at 12,000 characters (about 3,000 tokens).
2. Calls (if kept): same, using the speaker turns from Step 11 and the call date.
3. Firm-quarters that had a filing (or a call) with zero AI passages get the label `none` directly. The LLM is not run on them.
4. Output `gs://$BUCKET/derived/docs.parquet`: `doc_id`, `gvkey`, `quarter`, `source`, `text`, `n_passages`.

**Done when:** the file exists; print the document count by year and source. That count is the LLM workload.

### Step 14. Write the labeling guide (2 hours, all three together)

Create `labeling/labeling_guide.md`. The stages:

| Stage | Definition | Example wording |
|---|---|---|
| `talks` | Mentions AI as a trend, a risk, a plan or an intention. Nothing concrete the firm itself is doing. Risk-factor boilerplate goes here. | "AI may disrupt our industry." "We intend to explore AI." |
| `testing` | Describes a pilot, trial, proof of concept, limited rollout, or an AI product in development and not yet generally available. | "We are piloting an AI assistant with select customers." |
| `using` | AI is in production: used in the firm's own operations, or sold in a product available to customers. | "Our AI claims tool processed 40% of claims this quarter." |

Rules: pick the highest stage that has explicit evidence in the text. When unsure between two stages, pick the lower one. Also record `use_type`: `internal` (used in the firm's own operations), `product` (sold to customers), `both`, or `na` (for `talks`).

Write down every hard case you meet with the decision taken. The guide is the single standard for humans and for the prompt.

**Done when:** all three have read the guide and independently labeled the same 10 documents with at least 8 matching. If fewer match, sharpen the definitions and repeat with 10 new documents.

### Step 15. Development set: 50 documents

1. Draw 50 random SEC-source documents, 10 from each of 2022, 2023, 2024, 2025 and 2026.
2. Two people label all 50 independently following the guide. Compute κ between them (`sklearn.metrics.cohen_kappa_score`). It should be at least 0.7; if not, fix the guide first. A model cannot agree with labelers who disagree with each other.
3. Resolve disagreements by discussion. Save `labeling/dev_50.csv` (`doc_id`, `text`, `stage`, `use_type`). SEC text is public, so this file can go in the repo.

This set is for tuning the prompt. It is never used to report accuracy.

**Done when:** `dev_50.csv` exists and human-to-human κ is recorded.

### Step 16. Run the LLM on Colab (as in HW4)

**Model:** `Qwen/Qwen3-8B` (Apache 2.0 license, thinking mode off; changed from Qwen2.5-7B on 22 Nov 2026 to match the laptop trial, which runs the same model at 8 bits per weight), served with vLLM. vLLM processes many prompts at once on the GPU, which is what bulk labeling needs.

1. Open a new Colab notebook `notebooks/colab_label.ipynb`. **Runtime → Change runtime type → L4 GPU.**
2. **Turn off Colab's AI assistant** before any WRDS-derived text is loaded: **Tools → Settings → AI Assistance** → untick every option (or tick "Hide generative AI features"). Do not paste document text into any assistant panel.
3. Setup cells:

```python
!nvidia-smi                                   # confirm the GPU
!pip install -q vllm openai gcsfs pandas pyarrow
import vllm; print(vllm.__version__)          # record this version in the README

# Colab's auth.authenticate_user() pop-up only signs in the account that owns the
# Colab session, so use gcloud's link instead and pick the account with bucket access.
!gcloud auth login --no-launch-browser --update-adc   # lets this notebook read our private bucket
```

4. Start the server in the background and wait until it is ready (the first start downloads about 15 GB of weights and takes several minutes):

```python
import subprocess, time, requests
server = subprocess.Popen(
    "python -m vllm.entrypoints.openai.api_server --model Qwen/Qwen3-8B "
    "--max-model-len 8192 --gpu-memory-utilization 0.90 --port 8000 > vllm.log 2>&1", shell=True)
while True:
    try:
        if requests.get("http://localhost:8000/health").status_code == 200: break
    except requests.ConnectionError:
        pass
    time.sleep(10)
```

5. The prompt (`src/llm/prompt.py`). The system message contains the stage definitions copied from the labeling guide, then 3 to 5 worked examples taken from `dev_50.csv` (few-shot prompting, as in HW4), then: "Return JSON only." The user message is the document text.
6. Force the answer into a fixed format so every reply can be parsed:

```python
from openai import AsyncOpenAI
client = AsyncOpenAI(base_url="http://localhost:8000/v1", api_key="unused")

SCHEMA = {"type": "object",
          "properties": {
              "stage": {"type": "string", "enum": ["talks", "testing", "using"]},
              "use_type": {"type": "string", "enum": ["internal", "product", "both", "na"]},
              "evidence": {"type": "string", "maxLength": 300}},   # the sentence the label rests on
          "required": ["stage", "use_type", "evidence"]}

async def label(text: str) -> str:
    resp = await client.chat.completions.create(
        model="Qwen/Qwen3-8B",
        messages=[{"role": "system", "content": SYSTEM_PROMPT},
                  {"role": "user", "content": text}],
        temperature=0,                         # same input gives the same label every time
        max_tokens=200,
        response_format={"type": "json_schema",
                         "json_schema": {"name": "ai_stage", "schema": SCHEMA}})
    return resp.choices[0].message.content
```

   If this vLLM version rejects `response_format`, use `extra_body={"guided_json": SCHEMA}` instead; the option was renamed between versions.
7. Send requests concurrently (an `asyncio.Semaphore(32)`), and write results to `gs://$BUCKET/derived/labels/part-NNNN.parquet` every 2,000 documents. On restart, skip `doc_id`s already written. A reply that fails to parse is logged and retried once; if it fails again it is recorded as an error, never replaced by a default label.
8. **Tune on the development set first.** Run only the 50 dev documents, compare with `dev_50.csv`, read the mistakes, adjust the definitions or examples in the prompt, and repeat until dev agreement stops improving. Do not exceed about 5 rounds; past that you are memorizing 50 documents.
9. **Cost check before the full run.** From the dev run, compute documents per second. Read the compute-unit burn rate for the L4 in Colab's **Resources** panel (do not rely on remembered rates). Estimated cost = documents ÷ (documents per second × 3,600) × units per hour × $0.10. The earlier estimate was $10 to $30 in total; if the calculation exceeds $40, stop and tell the team.
10. Run all documents: SEC first, then calls.

**Done when:** every `doc_id` in `docs.parquet` has a label or a logged error, and errors are under 0.5%.

### Step 17. Keyword baseline

The LLM has to beat something simple, or it is not worth its cost. `src/llm/keyword_baseline.py` labels each document with rules:

- `using` if the text matches `deployed|launched|in production|rolled out|generally available|now use|have implemented`
- else `testing` if it matches `pilot|trial|testing|proof of concept|beta|preview|developing|experiment`
- else `talks`.

Write these rules before looking at the test set in Step 18, and do not change them afterwards.

**Done when:** every document also has a `baseline_stage`.

### Step 18. Blind accuracy check: 250 documents

**Team decision, 25 Nov 2026: the reference labels come from Claude Fable 5.2, not from people.** Fable labels the 250 test documents blind, from the labelling guide and the text only, without seeing the LLM's or the keyword rule's labels, and its labels are treated as the truth. No human labelling is done. Why: published studies find that large language models label text at least as consistently as human annotators. Gilardi, Alizadeh and Kubli (PNAS 2023) found ChatGPT's agreement between repeated labellings (91 to 97%) above trained annotators' (79%) and crowd workers' (56%), and its accuracy above crowd workers' on most tasks; a review of 14 studies (arXiv 2609.22133) found LLM labels closer to human labels than crowd workers' labels in 11 of 14. Fable is a newer and stronger model than the ones in those studies. The paper states that the reference labels come from an AI model, and that the LLM and Fable may share blind spots, since both are language models. The steps below are the original human-labelling plan, kept for reference; `src.llm.score_accuracy --sources sec --answers labeling/test_250_answers_fable.csv` scores against Fable's labels.

1. Draw 250 documents at random from the SEC-source documents the LLM labeled. Exclude the 50 development documents. Export only `doc_id` and `text`: the labelers must not see the LLM's answer, because seeing it pulls people toward agreeing.
2. Split the 250 across the three team members, with 50 documents labeled by two people to measure human agreement again.
3. If calls are kept: also draw 100 call-source documents, label them the same way on your own machines, and keep that file in the private bucket only.
4. Compute, for the LLM and for the keyword baseline, against the human labels: accuracy, Cohen's κ, and a 3×3 confusion table.
5. **Pass rule:** LLM κ ≥ 0.7 and LLM κ greater than baseline κ.
6. If it fails: improve the prompt using the development set only, rerun the full labeling, then draw a **new** 250 and label them. Never tune on a test set and then report its score. If it still fails, merge `testing` and `using` into one stage "doing something", report the two-stage result, and say plainly in the paper that the model could not separate the two.
7. Save `labeling/test_250.csv` (SEC text only) in the repo with human and LLM labels.

**Done when:** `results/llm_accuracy.json` holds κ, accuracy and confusion tables for LLM and baseline, and the pass rule is met or the fallback is documented.

### Step 19. LLM speed and cost test (system experiment)

**Changed on 26 Nov 2026 (team decision).** The planned test (vLLM and Ollama, each on an L4 and an A100 in Colab, on 500 fixed documents) was replaced by a table of the full run's own measurements, because no A100 was available on Colab Pro and the real runs measure the setups at full scale. `src/analysis/llm_runs.py` reads the label files' token counts, request timings and file write times (never the text) and writes `results/llm_runs.csv`, one row per setup: `gpt-6-luna` on OpenAI's live API, `gpt-6-luna` on the Batch API, and Qwen3-8B on vLLM on one Colab L4. Each row has units an hour, output tokens a second, hours, and dollars per 1,000 units at list prices (`data_public/llm_prices.csv`). What is lost is a controlled comparison: the rows use different models on different text, so the write-up calls them setups as used, not a ranking, and the case for vLLM rests on how it works (it serves 32 requests at once on one GPU) rather than on a vLLM against Ollama measurement.

**Done when:** `results/llm_runs.csv` has the three rows.

### Step 20. Build the AI-stage dataset

`src/llm/build_stage_table.py`:

1. One row per `gvkey` × `quarter`: stage from SEC, stage from calls, and `stage` = the higher of the two (order: none < talks < testing < using).
2. Add `first_using_quarter` per firm: the first quarter in which it is labeled `using`.
3. Save `gs://$BUCKET/derived/ai_stage.parquet` (private, firm-level).
4. Save the public version `results/stage_by_industry_quarter.csv`: for each 2-digit NAICS sector and quarter, the share of firms at each stage. Blank out any cell with fewer than 5 firms.

**Done when:** both files exist and a line chart of "share of firms at `using`" by quarter rises after 2022.

---

## Phase 5. System experiments

### Step 21. Spark scaling test (system experiment)

Rerun the Step 8 job on a fixed input (all filings from 2024) on four cluster sizes and time each.

| Configuration | Command difference |
|---|---|
| One machine | `--single-node --master-machine-type=e2-highmem-4` (omit worker flags; 4 CPUs and 32 GB, because a 16 GB e2-standard-4 ran out of memory on 26 Nov 2026, see `scripts/run_spark_on_dataproc.sh`) |
| 2 workers | `--num-workers=2` |
| 4 workers | `--num-workers=4` |
| 8 workers | `--num-workers=8` |

For each: create the cluster (Step 8 command with the change above), submit the job with the 2024 folder as input and a scratch output path, read the elapsed time from **Dataproc → Jobs**, delete the cluster. Run each configuration twice and keep both times.

Record: input size in GB, seconds, GB processed per minute, speedup against one machine, and cost per GB (cluster price per hour from the Dataproc pricing page × hours ÷ GB). Expect less than linear speedup: reading from storage and the fixed startup time do not parallelize (Amdahl's law). Say so in the paper rather than hiding it.

**Done when:** `results/spark_scaling.csv` has 8 rows (4 sizes × 2 runs) and all clusters are deleted: `gcloud dataproc clusters list --region=$REGION` prints nothing.

---

## Phase 6. Analysis

### Step 22. Q1: how much AI revenue do stock prices require?

`src/analysis/q1_reverse_dcf.py`. Main group: the five big spenders, Microsoft, Alphabet, Amazon, Meta and Oracle. Run a second version that adds Nvidia, and report both. Nvidia's AI revenue is largely the other five's spending, so adding it counts some money twice.

**A. Measure the value.** For each firm at two dates, 30 Dec 2022 and the latest trading day:
enterprise value = market value (`prccd × cshoc` from `comp.secd`) + debt (`dlttq + dlcq`) − cash (`cheq`), using the latest quarter at or before each date. Sum across firms.

**B. Remove the value that is not about AI.** The value at end-2022 already contained expectations for cloud, ads and retail. We find what those expectations would be worth today.

1. Model: for year t = 1…10, revenue grows at rate g; free cash flow = revenue × f, where f is the group's average free-cash-flow margin over the last three fiscal years ((operating cash flow − capex) ÷ sales). After year 10, growth is 3% forever. Discount rate w.
2. At end-2022, solve for the growth rate g₀ that makes the model's value equal the end-2022 enterprise value, using w₂₀₂₂.
3. Re-value that same path as of today. Keep the revenue path fixed (end-2022 revenue growing at g₀). Take the cash flows it implies for 2027 onward, including the value after year 10, and discount them back to today at w₍today₎. Call the result the baseline value. It answers: "if expectations had not changed since 2022, what would these firms be worth now?"
4. **AI value = today's enterprise value − baseline value.**
5. Discount rates: w₍today₎ takes the values 8%, 9% and 10%. w₂₀₂₂ = w₍today₎ + (10-year Treasury yield on 30 Dec 2022 − 10-year Treasury yield today). Yields: series `DGS10` at https://fred.stlouisfed.org . This is the interest-rate adjustment: if rates fell, part of the rise in value is due to cheaper money, not AI.

**C. Solve for the required AI revenue.** (Revised 23 Nov 2026: no firm reported a dollar AI revenue figure for 2023, and only Microsoft and Amazon give one at all, so the path starts in 2026 from two sourced starting points that bracket the true figure. An independent review found that the required 2035 revenue barely depends on the starting point, while the growth rate does.)

1. Hand-build `data_public/ai_revenue_reported.csv` from SEC filings and the companies' own investor-relations pages only: each figure with its date, its basis (run-rate or quarter), the exact quote and the URL. A number with no source does not go in the file. Each row is tagged with the starting point it belongs to, or "not comparable" (older figures, sub-products, Meta's ad revenue through AI tools, Nvidia's earlier Data Center figures).
2. Two 2026 starting points:
   - low: Microsoft's AI business run-rate + AWS's AI run-rate ($62bn). Too low, since Alphabet, Oracle and Meta give no AI figure;
   - high: the whole cloud business of Microsoft (Azure), Amazon (AWS), Alphabet (Google Cloud) and Oracle (cloud infrastructure), latest quarter x 4 ($469bn). Too high, since most cloud revenue is not AI. The Nvidia group adds Nvidia's Data Center revenue, latest quarter x 4.
3. Required path: Aₜ = A₂₀₂₆ × (1 + g)^(t − 2026) for 2027 to 2035, then 3% growth forever. AI free-cash-flow margin f_AI takes the values 15%, 25% and 35%.
4. Only future cash flows are in today's price. Solve, with `scipy.optimize.brentq`, for the g that makes the present value of the cash flows from 2027 onward equal the AI value.
5. Output `results/q1_required_path.csv`: for each group, starting point and (w, f_AI) combination, the required growth rate g and the required revenue for each year 2026–2035. Headline: required revenue in 2035. Secondary: 2030 as a range. The growth rate is reported as a range across the two starting points.

**D. Compare.** The 2024–2026 comparison of required against reported revenue is no longer possible, since the path starts from the reported figure, and AI-only analyst forecasts for 2027–2028 are not published. Instead: chart the required path for both starting points with a band across the nine combinations, and list in the paper what each firm disclosed and when.

Market value is price × total common shares (`cshoq`), not `prccd × cshoc` summed over listed classes: Alphabet's and Meta's class B shares are not listed, so the sum would leave them out.

Unit tests (`tests/test_q1.py`): (1) plugging the solved g back in reproduces the AI value to within 0.1%; (2) a higher margin gives a lower required g; (3) a higher discount rate gives a higher required g.

The paper discloses: no firm reports AI revenue for 2023; only two of five give dollar figures; a run-rate is not a year's revenue and annualised quarters overstate calendar-2026 revenue; "more than" figures are floors; Meta's AI payoff sits inside its ad revenue, outside both starting points; Microsoft's AI figure includes Copilot, outside Azure; the AI value counts every change in expectations since 2022 as AI; the constant-growth shape is an assumption; the Nvidia group has no AI-only figure.

**Done when:** the CSV and chart exist and the three tests pass.

### Step 23. Q1: has any company ever grown that fast?

`src/analysis/q1_base_rate.py`:

1. Pull `gvkey, fyear, sale` from `comp.funda` for 1980 to 2025 with the four standard filters from Step 10. Convert sales to 2025 dollars using the US consumer price index (FRED series `CPIAUCSL`).
2. For every firm and start year with real sales of at least A₂₀₂₆ ÷ 2 for each starting point (companies of comparable size), compute real sales growth per year over the next 9 years, matching the 2026–2035 path. Firms that disappear before 10 years count as not having achieved it; state this choice in the paper.
3. Report the share of those firm-start-year cases whose 10-year growth was at least the required g, for each of the nine (w, f_AI) combinations. Also print the full distribution (10th, 50th, 90th, 99th percentile of 10-year growth) so the reader sees where the required g sits.

**Done when:** `results/q1_base_rate.csv` exists with the number of cases and the share for each combination.

### Step 24. Q2: do high-AI firms pull ahead after ChatGPT?

`src/analysis/q2_event_study.py`, on `panel.parquet`, high-AI and low-AI groups only (middle third dropped in the main run).

**Model.** For each outcome y (operating margin, forecast revisions; revenue per employee on annual data):

y(firm i, quarter t) = firm effect + quarter effect + Σₖ βₖ × [i is high-AI] × [t is k quarters from 2022 Q4] + error

- The firm effect removes each firm's own normal level. The quarter effect removes whatever hit all firms that quarter (COVID, interest rates).
- k runs from −15 (2019 Q1) to the latest quarter. k = −1 (2022 Q3) is left out as the reference.
- βₖ for k ≥ 0 is the extra improvement of high-AI firms, k quarters after ChatGPT.
- ChatGPT's release date is the same for every firm, so a standard two-way fixed-effects event study is the correct estimator here; the newer staggered-treatment estimators are for cases where firms are treated at different dates.
- Standard errors are clustered by 4-digit NAICS industry, because the exposure score is assigned by industry.

```python
import pyfixest as pf
fit = pf.feols("margin ~ i(rel_q, high_ai, ref=-1) | gvkey + quarter",
               data=panel, vcov={"CRV1": "naics4"})
```

(Check the `i()` syntax against the current pyfixest documentation; the same model can be built in statsmodels with explicit dummy columns.)

**Required outputs:**

1. An event-study plot per outcome: βₖ with 95% intervals against k, a vertical line at k = 0.
2. **Pre-trend check:** a joint test that all βₖ for k < −1 are zero. The comparison is only believable if the two groups moved together before ChatGPT. If the test rejects (p < 0.05), report it honestly and treat the after-ChatGPT estimates as suggestive only.
3. One summary number: the average of βₖ over k ≥ 0, from a model with a single "after" term.
4. **Smallest detectable effect:** about 2.8 × the standard error of the summary number (2.8 is the large-sample value; the code uses t critical values with industries − 1 degrees of freedom, which give a slightly larger number). This is the effect size the data would detect 80% of the time at the 5% level. If we find nothing, this number tells the reader how big an effect we could have missed.
5. **Equivalence test ("too small to matter"):** two one-sided tests on the summary number. The claim "no meaningful gain" holds only if its 90% interval lies inside [−δ, +δ]. δ was fixed on 24 Nov 2026, before the full run (the 106-firm trial had been seen; the report says so): 1 percentage point of operating margin, 0.02 in log revenue per employee (about 2%), and 0.2 pre-ChatGPT standard deviations of forecast revisions, the spread taken after removing firm and quarter averages. Every outcome also reports the 0.2 standard deviation version. The reasons for each δ are in `src/analysis/q2_event_study.py`. If the interval crosses δ, the result is "inconclusive", and δ is never widened afterwards.

**Robustness** (each is one extra run; put them in one table):

- Continuous score instead of top-versus-bottom third.
- `score_dv` and `score_felten` instead of the main score.
- S&P 500 firms only (list from Step 6).
- Excluding the technology sector (`gsector = '45'`), to check the result is not just "tech had a good few years".
- Starting the sample in 2021 Q3, to drop the COVID period.

**Done when:** plots, `results/q2_main.csv` and `results/q2_robustness.csv` exist, and the pre-trend p-values are in the main table.

### Step 25. Q2: do the gains come from firms that actually use AI?

`src/analysis/q2_usage.py`, joining `ai_stage.parquet` to the panel.

1. **Adoption curve:** share of high-AI and of low-AI firms at each stage, by quarter. If high-AI firms do not adopt faster than low-AI firms, the exposure score is not measuring what we think.
2. **Gains by adoption:** within high-AI firms, compare the change in each outcome (average after ChatGPT minus average before) for firms that reached `using` by 2024 Q4 against firms that never passed `talks`.
3. **Hype gap:** by sector and quarter, share of firms at `talks` or above minus share at `using`.
4. State in the paper that item 2 is descriptive, not causal: firms that are doing well have more money to adopt AI and more good news to report, so adopters may have been stronger firms to begin with.

**Done when:** `results/q2_usage.csv` and the adoption chart exist, with every cell covering at least 5 firms.

### Step 26. Q3 (stretch): do lenders see more risk?

`src/analysis/q3_lenders.py`, using Step 12's files. For each capex-surprise event (firm, announcement date d):

1. **Stock reaction:** the firm's return from the close of day d−1 to the close of day d+1, minus the S&P 500's return over the same days. Results are often announced after the market closes, which is why the window includes d+1.
2. **CDS reaction:** change in the 5-year spread from d−1 to d+1, minus the average change across the other builders with no announcement in that window.
3. **Bond reaction** (if kept): change in the volume-weighted price from the last trade day before d to the first trade day after d+1, averaged across the firm's bonds.
4. Regress each reaction on the capex surprise, with standard errors clustered by firm. Then split events into heavy and light borrowers at the median of debt ÷ assets (`(dlttq + dlcq) / atq`) and estimate separately.
5. The pattern of interest: after a positive surprise, the stock does not fall but the CDS spread rises, and more so for heavy borrowers.
6. With a few hundred events at most, the estimates will be imprecise. Report the event count and the confidence intervals, and do not oversell.

**Done when:** `results/q3_reactions.csv` and one chart (stock vs CDS reaction, heavy vs light borrowers) exist.

---

## Phase 7. Pipeline, charts, demo, paper

### Step 27. Wrap the pipeline in Airflow (as in HW2)

Do this after the scripts work on their own. Airflow's job is to run them in the right order and show the dependency graph in the paper and demo.

1. Install locally, as in HW2:

```bash
export AIRFLOW_HOME=$PWD/airflow_home
pip install "apache-airflow==2.10.5" \
  --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-2.10.5/constraints-3.11.txt"
airflow standalone            # prints an admin password; UI at http://localhost:8080
```

   Set `dags_folder` in `airflow_home/airflow.cfg` to the repo's `dags/` folder.
2. `dags/capex_pipeline.py`: one `BashOperator` per script, manual trigger only (`schedule=None`). Remember the trailing space when a `bash_command` ends in a script name (the Jinja rule from the HW2 tutorial).

```python
from airflow import DAG
from airflow.operators.bash import BashOperator
import pendulum

with DAG("capex_pipeline", start_date=pendulum.datetime(2026, 11, 14, tz="UTC"),
         schedule=None, catchup=False) as dag:
    sec_index   = BashOperator(task_id="sec_index",   bash_command="python src/ingest/sec_index.py ... ")
    sec_dl      = BashOperator(task_id="sec_download", bash_command="python src/ingest/sec_download.py ... ")
    spark       = BashOperator(task_id="spark_extract",
                               bash_command="gcloud dataproc jobs submit pyspark ... ")
    wrds        = BashOperator(task_id="wrds_pull",   bash_command="python src/ingest/wrds_pull.py ... ")
    exposure    = BashOperator(task_id="exposure",    bash_command="python src/analysis/exposure.py ... ")
    panel       = BashOperator(task_id="panel",       bash_command="python src/analysis/panel.py ... ")
    docs        = BashOperator(task_id="build_docs",  bash_command="python src/llm/build_docs.py ... ")
    # The LLM runs by hand on Colab, which Airflow cannot start. This task waits for its output.
    wait_labels = BashOperator(task_id="wait_for_labels",
                               bash_command="gsutil -q stat gs://$BUCKET/derived/labels/_DONE ",
                               retries=48, retry_delay=pendulum.duration(minutes=30))
    stage       = BashOperator(task_id="stage_table", bash_command="python src/llm/build_stage_table.py ... ")
    q1          = BashOperator(task_id="q1",          bash_command="python src/analysis/q1_reverse_dcf.py ... ")
    q2          = BashOperator(task_id="q2",          bash_command="python src/analysis/q2_event_study.py ... ")
    q2_usage    = BashOperator(task_id="q2_usage",    bash_command="python src/analysis/q2_usage.py ... ")
    charts      = BashOperator(task_id="charts",      bash_command="python src/charts/make_charts.py ... ")

    sec_index >> sec_dl >> spark >> docs >> wait_labels >> stage >> q2_usage
    wrds >> [exposure, q1]
    exposure >> panel >> q2 >> q2_usage
    [q1, q2_usage] >> charts
```

   The Colab notebook writes an empty file `derived/labels/_DONE` when labeling finishes.
3. Trigger the DAG once on a small slice (one quarter of filings) and screenshot the graph view with all tasks green. That screenshot goes in the paper's system section.

**Done when:** the small-slice run completes end to end from the Airflow UI.

### Step 28. Load results into BigQuery and make the charts (as in HW0)

1. Load the public result tables so they can be queried in the demo:

```bash
bq --location=$REGION mk -d capex
bq load --autodetect --source_format=CSV capex.stage_by_industry_quarter \
    gs://$BUCKET/results/stage_by_industry_quarter.csv
```

   Only files under `results/` go into BigQuery tables used for the demo.
2. `src/charts/make_charts.py` produces these figures from `results/`:

| # | Chart | Source |
|---|---|---|
| 1 | Required AI revenue path vs reported, with band | Step 22 |
| 2 | Where the required growth sits in the historical distribution | Step 23 |
| 3 | Event-study plot, one per outcome | Step 24 |
| 4 | Share of firms at each AI stage by quarter, by sector | Step 20 |
| 5 | Adoption and gains: users vs talkers | Step 25 |
| 6 | Stock vs CDS reaction to capex surprises (if Q3 done) | Step 26 |
| 7 | Spark speedup vs workers; LLM speed and cost | Steps 19, 21 |

   Chart rules: one message per chart, stated in its title; axis labels in plain words with units; no dual axes; label lines directly.
3. **Privacy check on every public table and chart:** no cell or point is based on fewer than 5 firms, and no WRDS firm-level value appears. The six named Big Tech firms in Q1 use market values and reported figures that are public; cite the public source (the firm's own filings) for those.

**Done when:** all figures are saved as PNG and PDF under `results/figures/`.

### Step 29. Interactive explorer for the demo (third thing to cut)

A single static web page that reads `results/stage_by_industry_quarter.csv` and lets the viewer pick a sector and see the stage shares over time, plus the Q1 chart with a margin and discount-rate selector. Build it with plain HTML and a charting library, host it with GitHub Pages from the repo's `docs/` folder. It contains only the public result tables.

If cut: show the static charts and a live BigQuery query in the demo instead.

**Done when:** the page loads from the GitHub Pages URL on a phone and a laptop.

### Step 30. Paper (draft by 1 Dec, final 18 Dec)

10 pages maximum including title, authors and abstract. Suggested page budget follows the grading weights:

| Section | Pages | Must contain |
|---|---|---|
| Abstract and introduction | 1 | The question, the three sub-questions, the headline finding for each |
| Related work | 0.5 | Mauboussin and Rappaport (reverse DCF), Mauboussin and Callahan 2026 (base rates), Sequoia and Goldman Sachs 2024 (top-down spending gap), Eisfeldt, Schubert and Zhang 2023 (stock reaction of exposed firms), Eloundou et al. 2023 and Felten et al. (exposure scores). For each: what it showed, what it left open |
| Data and preparation | 1 | Table of sources with measured sizes; the 3 Vs; sample rules; the new AI-stage dataset |
| Methods | 2.5 | Q1 model with the equations; Q2 model, pre-trend logic, smallest detectable effect; labeling guide, prompt design, blind test design |
| Experiments | 2 | Results for Q1, Q2, usage check, Q3 if done; LLM accuracy against humans and baseline; robustness table |
| System | 2.5 | Architecture diagram; Airflow graph screenshot; Spark scaling table and chart; LLM speed and cost table; design choices and trade-offs (why raw HTML is cleaned in Spark, why vLLM, why the LLM step is manual) |
| Conclusion | 0.5 | What we can and cannot say; limits |

Limits to state plainly: the gains measure covers US listed firms only, so it misses consumers, private firms and foreign buyers; AI revenue definitions differ across firms; exposure is assigned by industry, not by firm; the usage comparison is not causal; Q3 has few events.

Writing rules: define every term on first use; every claim has a number and the table or figure it comes from; mark each number as measured or assumed; no result is described more strongly than its confidence interval allows.

**Done when:** the PDF is 10 pages or fewer and a teammate who did not write a section can explain its main result after one read.

### Step 31. Code release (18 Dec)

1. Search the repo's full history for secrets and data: no `.pgpass`, no passwords, no Parquet or CSV with WRDS content, no transcript text. `git log --all --stat | grep -iE "parquet|pgpass|\.env"` should print nothing unexpected.
2. `README.md` has: what the project does; setup (Phase 1); how to run each stage; which stages run on public SEC data alone and which need a WRDS account; software versions; measured run times and costs.
3. Make the repository public. Add an open-source license file (MIT).
4. Confirm a fresh clone can run Steps 7–8 on one quarter of filings using only the README.

**Done when:** a teammate on a clean machine reproduces the one-quarter run.

### Step 32. Demo (11 Dec), video and cleanup (18 Dec)

1. **Demo, about 5 minutes:** the Airflow graph; a Dataproc job running on a small slice; one document going through the LLM with its JSON answer (an SEC document, never a call transcript); the explorer or the charts. Rehearse once with the Wi-Fi off, using recorded screen captures as backup for anything that needs the network.
2. **Video:** record the presentation, upload to YouTube, put the link in the README and the paper.
3. **Cleanup after grades are final:**

```bash
gcloud dataproc clusters list --region=$REGION          # must be empty
gcloud compute instances list                            # must be empty
gsutil -m rm -r gs://$BUCKET/wrds gs://$BUCKET/derived   # delete all WRDS-derived data
```

   Also delete WRDS extracts from laptops and from Colab storage. Keep `raw/sec`, `results/` and the repo.

**Done when:** the three commands confirm nothing is running and the WRDS folders are gone.

---

## Appendix A. Facts already measured on our WRDS subscription

| Item | Value | Measured |
|---|---|---|
| `ciq_transcripts.ciqtranscriptcomponent` | 94 million rows, 65 GB, through 31 Oct 2026 | 9 Nov 2026 |
| One month of AI speaker turns | about 10,900 turns, 35 MB, 172 seconds to pull | 9 Nov 2026 |
| `trace_standard.trace` | 328 million trades, 73 GB, through 17 Sep 2026 | 9 Nov 2026 |
| `markit.cdsYYYY` | about 55 million rows a year, through Nov 2026 | 9 Nov 2026 |
| `fisd.fisd_mergedissue` | 773,000 bond issues | 9 Nov 2026 |
| `ibes.statsum_xepsus` capex (`CPX`) | through 20 Aug 2026 | 20 Nov 2026 |
| `comp.secd` daily prices | through 19 Nov 2026 | 20 Nov 2026 |
| EDGAR 2025 | 6,690 10-Ks, 17,289 10-Qs | 9 Nov 2026 |
| Not available to us | CRSP after 2024, IBES KPI, Capital IQ transactions, SDC, PitchBook, short interest; Revelio job postings are too large to aggregate (query timed out) | 9 Nov 2026 |

## Appendix B. Things in this plan that are estimates or unverified

Check each when you reach its step, and replace it with the measured value in the README.

| Item | Step | Status |
|---|---|---|
| Number of study firms (about 1,750) | 6 | Measured with a near-identical query; record the exact count |
| S&P 500 list has 434 firms, not 500 | 6 | Unexplained; investigate before use |
| SEC download time (10–15 hours) and size (30–60 GB) | 7 | Estimate; measure on the first 1,000 filings |
| Free-trial CPU cap and the quota needed | 2 | Check the Quotas page |
| Dataproc image version `2.2-debian12` | 8 | Current when written; use the latest 2.x if rejected |
| Markit tickers for builders outside the confirmed table | 12 | Look up in `markit.redent` |
| TRACE cancel/correction cleaning rules | 12 | Follow the WRDS TRACE documentation |
| vLLM `response_format` vs `guided_json` option name | 16 | Depends on the installed version |
| Colab compute-unit rates and total LLM cost ($10–30) | 16 | Read from the Resources panel; compute before the full run |
| pyfixest `i()` syntax | 24 | Check current documentation |
