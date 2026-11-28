// Live status of the full run of docs/execution-plan.md on Google Cloud.
// index.html?run=cloud re-loads this file every 15 seconds and redraws, so
// editing this file is the only thing needed to update the diagram. The
// laptop trial's status stays in status.js, unchanged.
//
// How to update:
//   updated  last edit, local time "YYYY-MM-DDTHH:MM"
//   now      one sentence on what is happening right now (a note for readers of this file; the page no longer shows it)
//   steps[i].activity  setup | pull | process | label-human | label-llm | label-rule | check | analyse | write
//   steps[i].doing    required while status is running: one sentence on what
//                     the step is doing at this moment
//   steps[i].status   done | running | next | needs-user | pending
//   steps[i].reason   optional; shown as "Note on the full run:"
//   steps[i].decisions  list of { what, why, tradeoff } (add open: true for an
//                     undecided issue); shown under the result as "Decisions made"
//   steps[i].result / finished   counts or timings, and the date "YYYY-MM-DD" it finished
//
// Licence rule: no WRDS data in this file (no company names, gvkeys or values).
// Counts of firms or files are fine.

window.CLOUD_STATUS = {
  "updated": "2026-11-26 18:00",
  "now": "Every cloud step and check is done, and the paper is drafted at 10 pages. Next: the authors' UNIs, the repository and video links, the slides and demo, and the teammates' laptop setup.",
  "phases": [
    {
      "id": "setup",
      "name": "Setup",
      "eli5": "You can't borrow books from a library without a library card. This first phase gets everyone their cards. It also gets a locked cupboard to keep the borrowed books in.",
      "plain": "This phase gets the accounts, storage and code base ready so that every later step can actually run.\n\nWhat goes in: nothing yet. This is the starting point.\n\nWhat comes out: working logins for Google Cloud, WRDS and GitHub for each team member. WRDS (Wharton Research Data Services) is the paid financial database that Columbia gives us access to. The phase also produces a private storage bucket (a locked folder in the cloud), a code repository with tests, and one tested way for our code to connect to WRDS.\n\nWhy it is needed: every later step either reads licensed data or runs code, and none of that works without logins. The licensed data also needs a private place to live. In the full run, that place is the private bucket `gs://eecs6893-final-project-515623-data`.",
      "technical": "The code has to move from the laptop to Google Cloud with only a settings file changing. So the repo `ai-capex-payoff/` has two settings files, `config/trial.yaml` and `config/cloud.yaml`. They have the same keys and different values. The code runs on Python 3.11 in a virtual environment, with `pytest` for tests. WRDS is a PostgreSQL database at `wrds-pgdata.wharton.upenn.edu:9737`. The password sits in `~/.pgpass`, never in the code."
    },
    {
      "id": "public",
      "name": "Public data",
      "eli5": "We want to compare companies that use AI with companies that don't. First we write the list of companies we will look at. Then we go through their reports with a highlighter and mark every paragraph about AI.",
      "plain": "This phase decides which companies the project studies and collects the free, public material about them.\n\nWhat goes in: the WRDS company list, plus public sources: SEC EDGAR (the US regulator's free archive of company reports), job counts from the BLS (the US Bureau of Labor Statistics) and published research scores of how much of each job AI can do.\n\nWhat comes out: three things. First, the list of companies the full project analyses (we call them the \"study firms\"). Second, the paragraphs from their SEC reports that mention AI, which an LLM (a large language model, like ChatGPT) will label later. Third, a score for each industry saying how much of its work AI could do.\n\nWhy it is needed: Q2, our second research question, asks whether companies whose work AI can do pulled ahead after ChatGPT came out, and whether the companies that really use AI did best. The industry score splits companies into a high-AI group and a low-AI group, and the AI paragraphs are what tell us who really uses AI.",
      "technical": "Phase 2 is Steps 6 to 9. Step 6 queries WRDS (the Compustat tables) for the study firms. The full run uses all of them. Steps 7 to 9 use only public sources. Those are SEC EDGAR, BLS job counts and the published AI exposure files. Spark cleans the HTML in Step 8, because it can use many cores at once. Outputs: `wrds/sample_firms.parquet`, `raw/sec/`, `derived/sec/passages` and `derived/exposure.parquet`."
    },
    {
      "id": "wrds",
      "name": "WRDS data",
      "eli5": "To tell whether AI paid off, we need each company's report cards over several years. It is like collecting pupils' grades from before and after a new teaching method arrived, so we can see whether the grades changed.",
      "plain": "This phase downloads the measured business results that every research question is judged on.\n\nWhat goes in: the list of study firms from Phase 2, and our WRDS login.\n\nWhat comes out: for Q2, each company's profit margin, revenue per employee and changes in stock analysts' forecasts, for every quarter (three-month period). For Q1, the stock market values of the Big Tech companies. For Q3, the price lenders charge to insure against each AI builder failing to repay its debt. The phase also pulls the parts of earnings calls (the calls where managers present results to investors) that mention AI, which give the LLM a second source of evidence.\n\nWhy it is needed: without these numbers there is nothing to measure a payoff against. Columbia's licence says WRDS data must stay on our own machines or in our private bucket, so none of it can be published or pasted anywhere else.",
      "technical": "Phase 3 is Steps 10 to 12. Each pull is one function in `src/ingest/wrds_pull.py`. Every query is limited to the study firms on the WRDS server. That matters because the raw tables are too big to download, e.g. the transcript table is 65 GB. The tables used are `comp.fundq`, `comp.funda`, `comp.secd`, `ibes.statsum_epsus`, `ciq_transcripts.*`, `ibes.statsum_xepsus`, `markit.cdsYYYY`, `fisd` and `trace_standard`. Each run signs in to WRDS once, which means one Duo push."
    },
    {
      "id": "llm",
      "name": "LLM labelling",
      "eli5": "Talking about AI is cheap, so we want to know who actually uses it. A reading assistant reads what each company says about AI and sorts it into four boxes: no mention, just talk, trying it out, or really using it. Then we check its sorting against our own.",
      "plain": "This phase works out, for each company and each quarter, how far along it is with AI.\n\nWhat goes in: the AI paragraphs from SEC reports (Phase 2) and from earnings calls (Phase 3).\n\nWhat comes out: an AI stage for each company in each quarter (three-month period). There are four stages: none, talks, testing and using. An LLM (large language model) reads the paragraphs and picks the stage. We also get a measure of how accurate those labels are.\n\nWhy it is needed: the second half of Q2 asks whether the gains came from companies that actually use AI. No existing dataset says which companies do, so we have to build one. To trust it, a separate language model, Claude Fable 5.2, labels a test set without seeing the LLM's answers, and a simple keyword rule sets a minimum bar the LLM has to beat. Together these let the paper state how accurate the labels are.",
      "technical": "Phase 4 is Steps 13 to 20. The cloud plan serves Qwen3-8B with vLLM on a Colab L4 GPU. Temperature is 0, so the same text always gets the same label. Replies must follow a JSON schema, so every reply can be read by code. Accuracy is measured with Cohen's kappa. Kappa is agreement after removing the agreement you'd expect by chance. A kappa of 0.7 or more counts as good."
    },
    {
      "id": "system",
      "name": "System experiments",
      "eli5": "Four cooks don't always make dinner four times faster, because they get in each other's way. This phase times the same job with more and more computers to see how much the extra computers really help.",
      "plain": "This phase measures how our data-processing job speeds up when we give it more computers.\n\nWhat goes in: the Spark job from Step 8 (Spark is software that splits a big job across many computers) and all the 2024 SEC filings.\n\nWhat comes out: the time and the cost of running that job on 1, 2, 4 and 8 machines.\n\nWhy it is needed: the systems section is 25% of the paper's grade, and it needs a measured result on how the system scales. The full run measures it on Dataproc clusters of 1, 2, 4 and 8 machines.",
      "technical": "Phase 5 is Step 21. It uses Dataproc clusters of four sizes: `--single-node`, then `--num-workers=2`, `4` and `8`. The input is all 2024 filings. Each size runs twice. The output is `results/spark_scaling.csv`, with 8 rows. Each row has the seconds taken, GB per minute, the speed-up and the cost per GB."
    },
    {
      "id": "analysis",
      "name": "Analysis",
      "eli5": "This is where the three questions get answered. Is Big Tech's stock price expecting too much from AI? Did companies that AI could help pull ahead? And are lenders getting nervous about all the AI spending?",
      "plain": "This phase answers the three research questions, using everything collected so far.\n\nWhat goes in: the company list, the business results, the AI industry score, the AI stages and the lender data from the earlier phases.\n\nWhat comes out: Q1 (Steps 22 and 23) works out how much AI revenue Big Tech would need to justify its stock market value, then checks how often any company has ever grown that fast. Q2 (Steps 24 and 25) compares high-AI and low-AI companies before and after ChatGPT, and checks whether the gains came from companies that actually use AI. Q3 (Step 26) checks whether lenders react badly when a company spends more on AI than expected.\n\nWhy it is needed: every earlier phase exists to feed this one. Q3 is an optional extra in the plan, included because you asked for it.",
      "technical": "Every number in the paper has to be reproducible. So each analysis is a script that writes its output to `results/`. The scripts are `src/analysis/q1_reverse_dcf.py`, `q1_base_rate.py`, `q2_event_study.py`, `q2_usage.py` and `q3_lenders.py`. The Q2 event study uses pyfixest. Its errors are clustered by 4-digit NAICS industry, because the AI score is assigned by industry."
    },
    {
      "id": "paper",
      "name": "Pipeline and paper",
      "eli5": "Results only count once other people can see them, rerun them and understand them. This phase writes down the recipe so anyone can cook it again, draws the charts and presents the work.",
      "plain": "This phase turns the scripts and results into the things that get graded.\n\nWhat goes in: all the scripts and result files from the earlier phases.\n\nWhat comes out: an Airflow pipeline (Airflow is a scheduler that runs each task as soon as the tasks it depends on have finished, and draws the order as a diagram), the public results loaded into BigQuery (Google's cloud database), the charts, an explorer web page, the paper, the public code release and the demo.\n\nWhy it is needed: the grade comes from the paper, the code release and the demo, and the systems part asks for a pipeline that runs from start to finish. All of them are final deliverables, and Step 27 also needs one complete Airflow run in cloud mode.",
      "technical": "Phase 7 is Steps 27 to 32. Airflow is version 2.10.5. The pipeline is `dags/capex_pipeline.py`, with one `BashOperator` per script and `schedule=None`. The BigQuery dataset is called `capex`. Charts come from `src/charts/make_charts.py` and go to `results/figures/`. The deadlines are a draft on 1 Dec, the demo on 11 Dec, and the paper and code on 18 Dec."
    }
  ],
  "steps": [
    {
      "n": 1,
      "activity": "setup",
      "phase": "setup",
      "title": "Accounts",
      "status": "done",
      "reason": "Vy's and William's laptops are not set up for the cloud run yet (SETUP.md, \"Once on each laptop\").",
      "depends_on": [],
      "eli5": "Almost every later step needs someone to sign in somewhere. So first, everyone gets their library card, locker key and workshop pass.",
      "plain": "This step makes sure each person can sign in to everything the project uses. A person did this by hand: signing up for each account, and installing Ollama (a program that runs an LLM on your own computer) on the laptop.\n\nWhat goes in: each team member's details.\n\nWhat comes out: a working Google Cloud account, WRDS account and GitHub account for each person, and a GPU (graphics card) for whoever runs the LLM. In the full run, the LLM that reads earnings calls runs on a rented Google Colab GPU.\n\nWhy it is needed: no later step can read data or run code without working logins.",
      "technical": "Step 5 needs the WRDS login, and Step 16 needs the GPU. The WRDS sign-in was tested with one Duo push. In the full run, Step 16 labels call snippets with vLLM on a rented Colab GPU instead of Ollama on the laptop.",
      "decisions": [],
      "result": "",
      "finished": ""
    },
    {
      "n": 2,
      "activity": "setup",
      "phase": "setup",
      "title": "Google Cloud project",
      "status": "done",
      "reason": "",
      "depends_on": [
        1
      ],
      "eli5": "The full run needs rented computers. So before renting any, we open the rental account and set an alarm that goes off if we start spending too much.",
      "plain": "This step opens the shared Google Cloud account that the full run will use. A person does this with Google's `gcloud` command-line tool.\n\nWhat goes in: the team's Google accounts and the $300 course credit.\n\nWhat comes out: a shared project called `capex-payoff` with billing linked to the $300 credit, a $50 budget alert so nobody overspends by accident, and the teammates added as members. It also asks Google to raise the CPU quota, which is the limit on how many virtual processors we may run at once.\n\nWhy it is needed: the full run uses Google Cloud for the download machine, the Spark clusters (groups of machines working together) and BigQuery. Step 21 needs 20 processors at the same time, and a quota request can take a day to be approved, so it has to be asked for early.",
      "technical": "Steps 3, 7, 8, 21 and 28 need this project in the cloud run. Set up with `gcloud init`, then `gcloud services enable dataproc compute storage bigquery`. The shell variables are `PROJECT_ID`, `REGION=us-east1`, `ZONE=us-east1-b` and `BUCKET=${PROJECT_ID}-data`. The quota needed is 24 CPUs in us-east1. The step is done when `gcloud dataproc clusters list --region=$REGION` runs without an error.",
      "decisions": [
        {
          "what": "Cluster machines get private addresses only, and reach the internet through a Cloud NAT gateway (`capex-nat`) with Private Google Access for the bucket.",
          "why": "Columbia's Google Cloud organisation forbids public addresses on machines; the first test cluster never started because it asked for one.",
          "tradeoff": "One extra router and gateway to set up once, at a few cents a day while in use."
        }
      ],
      "result": "Project `eecs6893-final-project-515623`, gcloud configuration `capex-payoff`, 200 CPUs allowed in us-east1.",
      "finished": "2026-11-23"
    },
    {
      "n": 3,
      "activity": "setup",
      "phase": "setup",
      "title": "Private storage bucket",
      "status": "done",
      "reason": "",
      "depends_on": [
        2
      ],
      "eli5": "Licensed data has to be kept under lock and key. So we get a locked cupboard that only the three of us can open, with a separate shelf for each kind of thing.",
      "plain": "This step creates a private cloud folder (a \"bucket\") for all the project's data. A person does this with Google's `gcloud` command-line tool.\n\nWhat goes in: the Google Cloud project from Step 2.\n\nWhat comes out: a bucket with public access blocked, split into folders that keep different kinds of file apart. `raw/` holds public data. `wrds/` and `derived/` hold licensed WRDS data and anything calculated from it. `results/` holds results that are safe to publish.\n\nWhy it is needed: Columbia's WRDS licence says the data may only live on our own machines or in private storage. Keeping licensed and publishable files in separate folders means nothing licensed gets published by mistake.",
      "technical": "Every later step reads and writes under this folder. It is created with `gcloud storage buckets create gs://$BUCKET --location=$REGION --uniform-bucket-level-access --public-access-prevention`. In the trial, `config/trial.yaml` sets `data_root: data/trial`. In the cloud, `config/cloud.yaml` points `data_root` at the bucket. Scripts use the same paths under `data_root` in both.",
      "decisions": [],
      "result": "Bucket `gs://eecs6893-final-project-515623-data` in us-east1, public access blocked. Folders: `raw/`, `wrds/`, `derived/`, `code/`, `logs/`, `scratch/`.",
      "finished": "2026-11-23"
    },
    {
      "n": 4,
      "activity": "setup",
      "phase": "setup",
      "title": "Code repository",
      "status": "done",
      "reason": "",
      "depends_on": [
        1
      ],
      "eli5": "Three people will write code that has to fit together and still run months later. So we set up one labelled toolbox, where every tool has its own drawer.",
      "plain": "This step creates the shared code repository (a version-tracked folder on GitHub) and its basic layout. A person set this up with Git and GitHub, and the tests run with pytest, a Python testing tool.\n\nWhat goes in: the GitHub accounts from Step 1.\n\nWhat comes out: a private repository called `ai-capex-payoff` with one folder per part of the pipeline, one settings file for the laptop and one for the cloud, and a set of automatic tests. Every script reads and writes files at clearly stated locations, and every script stops with an error if the data it needs is missing.\n\nWhy it is needed: the paper's numbers have to be reproducible, and the code has to move to the cloud without being rewritten. Stopping on missing data, rather than carrying on with placeholder values, means no result ever rests on made-up numbers.",
      "technical": "Every later script lives in this repo. The code folders are `src/ingest`, `spark`, `llm`, `analysis`, `charts` and `common`. `config/trial.yaml` and `config/cloud.yaml` have identical keys and are read by `src/common/config.py`. `src/common/paths.py` builds every file path under `data_root`. `.gitignore` keeps data files, `.env` and `.pgpass` out of git, apart from the labelling CSVs. `pytest` passes 6 tests.",
      "decisions": [],
      "result": "Private GitHub repository `ai-capex-payoff`; 357 tests pass.",
      "finished": ""
    },
    {
      "n": 5,
      "activity": "setup",
      "phase": "setup",
      "title": "WRDS connection helper",
      "status": "done",
      "reason": "",
      "depends_on": [
        1,
        4
      ],
      "eli5": "Every time we sign in to WRDS, a phone buzzes asking for approval. So all our scripts share one front-door key, and the doorbell rings only once per visit instead of once per question.",
      "plain": "This step writes one shared piece of code that every script uses to connect to WRDS. It is a Python function that uses psycopg2, a library for talking to PostgreSQL databases such as WRDS.\n\nWhat goes in: the WRDS login from Step 1.\n\nWhat comes out: a function that opens a single connection per run, which every query then goes through. It never retries by itself, and if the connection fails the run stops so a person can look first.\n\nWhy it is needed: Steps 6, 10, 11 and 12 all query WRDS. Each WRDS sign-in sends a Duo push, which is an approval request to someone's phone, and WRDS warns accounts that sign in too often. An automatic retry would be one more push, so the code avoids it.",
      "technical": "Every WRDS pull uses this helper. It lives in `src/common/wrds.py` as `wrds_connection(cfg)`. It wraps `psycopg2.connect(..., sslmode=\"require\")`. The password comes from `~/.pgpass`. The username comes from `WRDS_USER` or `~/.pgpass`. The module never prints WRDS rows. That's because the AI coding assistant that runs our scripts sees their terminal output, and WRDS data must never reach it.",
      "decisions": [],
      "result": "",
      "finished": ""
    },
    {
      "n": 6,
      "activity": "pull",
      "phase": "public",
      "title": "Pick the study firms",
      "status": "done",
      "reason": "",
      "depends_on": [
        5
      ],
      "eli5": "Before collecting anything, we need a guest list of the companies we will study. We also pick a small group from that list for the practice run on the laptop, like rehearsing a play with a few actors before the full cast arrives.",
      "plain": "This step decides which companies are in the project. A Python script (using pandas and NumPy, run on the laptop) sends SQL queries that run on the WRDS server, so only the results come back.\n\nWhat goes in: the full list of companies in WRDS, with their country, industry, share prices and whether stock analysts follow them.\n\nWhat comes out: three lists. The first is the 1,764 companies the full project studies (the \"study firms\"). To be on it, a company must pass four rules: it is based in the US; it is not a bank or a utility, because their profits work differently and comparing them with other companies would mislead; it was worth at least $300M at the end of 2022, because smaller companies have patchy data; and stock analysts follow it, because Q2 uses analysts' forecast changes. The second list is the 106 companies used in the laptop trial (the \"trial sample\"): the 6 Big Tech companies, because Q1 and Q3 are about them, plus 100 study firms picked at random. The 100 are spread across sectors in proportion to how many study firms each sector has. The third list is the 434 study firms that are in the S&P 500.\n\nWhy it is needed: every later step works on a fixed list of companies, so this has to come first. Step 24 uses the S&P 500 list to check that the results also hold among large, well-known companies.",
      "technical": "Step 7 downloads these firms' filings. Steps 9 and 10 limit every pull to them. The script is `src/ingest/wrds_sample.py`. It reads `comp.company`, keeping US firms and dropping banks (SIC codes 6000 to 6999) and utilities (4900 to 4999). It reads prices on 2022-12-30 from `comp.secd` and keeps firms worth at least $300M. It keeps firms with an analyst-database ticker (`ibtic`) in `comp.security`. The S&P 500 list comes from `comp.idxcst_his` with `gvkeyx='000003'`. The trial draw uses `n_random_firms: 100` and `random_seed: 6893`. In the full run the outputs go to `gs://$BUCKET/wrds/`. They are `study_firms.parquet`, `sp500_2022.parquet`, and `sample_firms.parquet`, which has an `is_big_tech` flag.",
      "decisions": [],
      "result": "1,764 study firms, 434 of them in the S&P 500.",
      "finished": "2026-11-24"
    },
    {
      "n": 7,
      "activity": "pull",
      "phase": "public",
      "title": "Download SEC filings",
      "status": "done",
      "reason": "",
      "depends_on": [
        6,
        3
      ],
      "eli5": "To know what each company says about AI, we need its reports. So we photocopy every annual and quarterly report since 2019. We copy just the main report and skip the attachments.",
      "plain": "This step downloads the companies' official reports from the SEC. A Python script on the laptop does the downloading, using the requests library with 8 download threads at once, and saves the files with pyarrow (a library for the compact Parquet file format). In the full run it still runs on the laptop but saves straight to the bucket. The SEC allows 10 requests a second, so a cloud machine would not download any faster.\n\nWhat goes in: the list of study firms from Step 6, and the public SEC EDGAR archive (the US regulator's free website of company reports).\n\nWhat comes out: every 10-K (annual report) and 10-Q (quarterly report) that each company filed since 2019, saved as raw web pages (HTML) without the attachments.\n\nWhy it is needed: the LLM in Phase 4 labels the AI paragraphs, and those paragraphs come from these reports. Cleaning the pages is left to Step 8, because Spark can clean many reports at once on many computers, while one machine would take days.",
      "technical": "Step 8 reads this output. `src/ingest/sec_index.py` reads the 32 quarterly index files, from 2019 Q1 to 2026 Q4. It keeps forms `10-K` and `10-Q` from study firms. `src/ingest/sec_download.py` streams each filing and stops at the first `</DOCUMENT>` tag, which skips the exhibits. It makes at most 10 requests a second over 8 threads, since the SEC blocks faster clients. Filings are saved as Parquet, 500 per file, under `raw/sec/year=YYYY/`. A manifest lets a restarted run carry on. A filing that fails 3 times goes to `failed.csv`.",
      "decisions": [],
      "result": "51,829 reports listed (12,921 annual, 38,908 quarterly); 3,075 reused from the trial, so 48,754 to fetch. 48,748 downloaded in 1.7 hours (8.2 a second); the 6 that failed worked on retry, so none are missing. 118.3 GB of web pages, stored compressed as 7.63 GB.",
      "finished": "2026-11-24"
    },
    {
      "n": 8,
      "activity": "process",
      "phase": "public",
      "title": "Extract AI passages with Spark",
      "status": "done",
      "reason": "Two starts failed before this run: the first stopped because Spark's event log folder did not exist yet (fixed by the `.keep` file), the second was refused because the deleted cluster still held the project's CPU quota.",
      "depends_on": [
        7
      ],
      "eli5": "Reports are long, and most of each one has nothing to do with AI. So we run a highlighter over them and keep only the paragraphs that mention AI. We also keep the paragraph just before and just after, so the highlighted bit still makes sense.",
      "plain": "This step pulls out the paragraphs that mention AI from every downloaded report. Spark does the work (local mode on 4 laptop cores in the trial; a Dataproc cluster with 8 workers in the cloud).\n\nWhat goes in: the raw report pages from Step 7.\n\nWhat comes out: two tables. The first holds every passage that mentions AI, each with one paragraph of context on either side; the LLM reads these in Phase 4. The second counts how many AI passages each report has, including reports with zero. A company whose reports have zero AI passages gets the stage `none` without ever going to the LLM.\n\nWhy it is needed: having the LLM read whole reports would be slow and expensive, and most of the text is irrelevant. This step also gives the paper's systems section a real Spark job to measure.",
      "technical": "Step 13 reads this output, and Step 21 times this job. The script is `src/spark/extract_ai_passages.py`. It strips HTML with regular expressions and keeps paragraphs of 40 or more characters. It looks for AI terms in two ways. A case-sensitive pattern finds AI, GenAI, LLM and GPT, so \"said\" never matches. A case-insensitive list finds phrases such as \"machine learning\". Each hit keeps one paragraph of context on each side. In the trial, Spark runs with `spark.master: local[4]`. In the cloud it runs on Dataproc with 8 workers.",
      "decisions": [
        {
          "what": "NumPy is pinned at 2.4.6 and installed on the cluster.",
          "why": "The cluster image ships NumPy 1.26, and pyarrow 26 needs NumPy 2; the second test cluster failed on that.",
          "tradeoff": "None found: the laptop already used NumPy 2."
        },
        {
          "what": "The script writes an empty `.keep` file into `logs/<cluster name>/spark-events/` before submitting the job.",
          "why": "Spark will not start unless its event log folder exists, and a Cloud Storage folder only exists once a file sits under it. The first full run failed on this.",
          "tradeoff": "One empty file per run."
        },
        {
          "what": "Each Dataproc run saves `cluster.yaml`, `job.yaml`, `job_output.txt` and Spark's event logs to `logs/<cluster name>/` in the bucket, and `PAUSE_BEFORE_DELETE=1` holds the cluster for screenshots.",
          "why": "The console forgets a cluster once it is deleted, and the report needs the worker count, timings and screenshots.",
          "tradeoff": "A forgotten pause costs at most about 30 minutes of cluster time, after which the cluster deletes itself."
        },
        {
          "what": "The full run uses 8 workers.",
          "why": "The quota allows one 20-CPU cluster at a time, and 8 workers is the top size of the Step 21 speed test."
        },
        {
          "what": "After a failed start, the old cluster is deleted and its deletion waited for before a new cluster is created.",
          "why": "The project may use 20 CPUs at once and an 8-worker cluster uses all 20. The second start was refused because the first cluster was still being deleted in the background.",
          "tradeoff": "About 2 minutes of waiting per restart. The speed-test script already waits, since its delete is not run in the background."
        },
        {
          "what": "The full run was left to finish after Dataproc's memory guard killed 6 executors, instead of being stopped and fixed first.",
          "why": "Spark replaces a killed executor and re-runs its tasks, and the job only fails if one task fails 4 times. The worst task failed twice, and stopping would have thrown away the work done so far.",
          "tradeoff": "The 14.7 minutes include redone work, so this run is not used as a timing for the speed test."
        },
        {
          "what": "Executors are sized by us in config/cloud.yaml: 2,048 MB Java heap + 1,229 MB overhead and 1 core each, the same 3,277 MB that Dataproc reserves per executor but split differently.",
          "why": "Measured by Fable on the trial filings, on a laptop set up like one executor: memory outside the Java heap peaks at about 1,030 MB (about 610 MB of Java's own non-heap memory plus about 420 MB for the Python worker), but Dataproc's default overhead was 384 MB. Two executors could therefore grow to about 7,846 MB on an 8,192 MB machine, and Dataproc's out-of-memory killer stepped in. Our Python function itself peaks at about 2.9 times a filing's size, 30 MB for the largest trial filing (10.3 MB), so it was not the cause. The overhead is 1,030 MB + 19% spare; the heap leaves 33% spare over the 1,536 MB the job finished with locally.",
          "tradeoff": "Rewriting the cleaning in Spark's built-in functions was rejected: it would not touch the Java non-heap part, and Python's HTML entity decoding and Unicode regex rules have no exact Java equivalent, so the output could not be made identical. Not yet tested on a cluster; expected: no out-of-memory kills and no failed tasks. If kills continue, send 1 filing per message to Python instead of 8 (cut the worker from 419 to 272 MB locally)."
        },
        {
          "what": "Report screenshots of the console and Spark UI are taken by a person in their own browser while the cluster is held up with PAUSE_BEFORE_DELETE=1.",
          "why": "The built-in browser pane caps captures at 800 pixels wide, which is too blurry to read in the paper. An 800-pixel backup is in Final Project/report_screenshots/, outside the repository.",
          "tradeoff": "Needs a person at the keyboard when a run ends; the cluster deletes itself after 30 idle minutes if forgotten."
        },
        {
          "what": "Spark's event log folder and the cluster's History Server folder are both set to `logs/<cluster name>/spark-events` when the cluster is created, not on the job.",
          "why": "In the full run only the job's setting pointed at our folder, so the History Server read Dataproc's default folder and showed \"No completed applications found\". For that run the log was copied into the default folder by hand so the screenshots could be taken.",
          "tradeoff": "None found. Not yet tested on a new cluster; the next run (the speed test) is the test."
        }
      ],
      "result": "Full run on 8 workers (e2-standard-2) on 24 Nov: 51,829 filings gave 61,888 AI passages, 478 of them cut at 4,000 characters. The job took 14.7 minutes (19:47 to 20:02 UTC). Dataproc killed 6 executors for lack of memory along the way; Spark re-ran their tasks, so the output is complete but the time includes redone work. Smoke test before it: 2024 reports gave 376 filings and 956 passages on one machine, the same as the laptop. From the Spark History Server: reading the 7.5 GiB of stored filings took 2.3 minutes, and repartition(400) shuffled 15.7 GiB between machines; the cleaning and matching stage took 9.4 of the 14.7 minutes (400 tasks, 6 failed and re-run). 6 of 23 executors died; all executors together used 3.6 hours of task time on 22 cores. Report screenshots (nodes, job, History Server, stages, executors) are in Final Project/report_screenshots/.",
      "finished": "2026-11-24"
    },
    {
      "n": 9,
      "activity": "process",
      "phase": "public",
      "title": "Build the AI exposure score",
      "status": "done",
      "reason": "The BLS jobs file was copied to the bucket by hand from the trial's download, because the BLS site refuses scripts.",
      "depends_on": [
        6
      ],
      "eli5": "Did AI help most where it could help most? To check, we give each industry a score for how much of its everyday work a chatbot could do. Law firms score high and roofers score low.",
      "plain": "This step gives each company a score for how much of its industry's work AI could do. A Python script using pandas on the laptop does the calculation. The BLS file has to be downloaded by a person in a web browser, because BLS blocks scripts.\n\nWhat goes in: BLS counts of how many people do each job in each industry, from May 2022, and published research scores saying how much of each job's tasks a language model can do.\n\nWhat comes out: a score for each industry, worked out as the average of its jobs' scores, weighted by how many people do each job. Each study firm takes its industry's score. The top third of companies form the high-AI group and the bottom third form the low-AI group.\n\nWhy it is needed: Q2 compares companies that AI could help a lot with companies it could help little. The score uses only data from before ChatGPT came out, so it cannot be influenced by what happened afterwards.",
      "technical": "Step 24 reads this output. The script is `src/analysis/exposure.py`. The BLS file is the May 2022 jobs data by 4-digit industry, `oesm22in4.zip`. It has to be downloaded in a browser, since BLS refuses scripts. The main job score is `human_rating_beta` from Eloundou et al. 2023. `dv_rating_beta` from the same file is a check. The Felten et al. score is a second, independent check. An industry's score is the average of its jobs' scores, weighted by how many people do each job. The output is `derived/exposure.parquet`.",
      "decisions": [],
      "result": "",
      "finished": "2026-11-24"
    },
    {
      "n": 10,
      "activity": "pull",
      "phase": "wrds",
      "title": "Company results and analyst forecasts",
      "status": "done",
      "reason": "",
      "depends_on": [
        6
      ],
      "eli5": "To see whether companies got better, we need their report cards every quarter. That means their sales, profit and number of staff, and whether the experts who follow them raised or lowered their predictions.",
      "plain": "This step downloads each company's business results and builds one table to measure them in. A Python script sends SQL queries that run on the WRDS server, and a second Python script using pandas on the laptop builds the table.\n\nWhat goes in: the list of companies from Step 6, and WRDS tables of quarterly results, yearly staff counts, analysts' forecasts and daily share prices.\n\nWhat comes out: a table with one row for each company in each quarter (three-month period) from 2019 onwards. Each row holds three outcomes. The first is operating margin (operating profit as a share of sales). The second is revenue per employee. The third is forecast revisions: the share of analysts who raised their profit forecast minus the share who lowered it.\n\nWhy it is needed: Q2 measures whether high-AI companies improved more than low-AI companies after ChatGPT, and these are the measures of improvement. Q1 also needs Big Tech's share prices to work out their stock market values.",
      "technical": "Steps 22, 24 and 26 read this output. Quarterly results come from `comp.fundq`, e.g. `saleq` (sales) and `oibdpq` (operating income). Yearly staff counts come from `comp.funda`. Analyst forecasts come from `ibes.statsum_epsus`, linked through `comp.security.ibtic`. Prices come from `comp.secd`. `src/analysis/panel.py` drops quarters with sales of zero or less. It clips each outcome at the 1st and 99th percentiles, so a few extreme values can't drive the result. The output is `derived/panel.parquet`.",
      "decisions": [
        {
          "what": "Compustat rows with no fiscal year are dropped before revenue per employee is spread over quarters.",
          "why": "The full pull had 6 empty placeholder rows with no fiscal year, which made the panel join stop on a duplicate that does not exist.",
          "tradeoff": "None: the rows had no sales and no employee count."
        }
      ],
      "result": "Financials, forecasts and prices pulled; the panel is built.",
      "finished": "2026-11-24"
    },
    {
      "n": 11,
      "activity": "pull",
      "phase": "wrds",
      "title": "Earnings call passages",
      "status": "done",
      "reason": "",
      "depends_on": [
        6
      ],
      "eli5": "Managers often talk about AI on their phone calls with investors before they write about it in their reports. So we write down the parts of those calls where AI comes up.",
      "plain": "This step collects the parts of earnings calls where AI is mentioned. A Python script sends SQL queries that run on the WRDS server. The AI word search also runs there, so only matching text is downloaded.\n\nWhat goes in: the list of companies from Step 6, and the WRDS table of earnings call transcripts. Earnings calls are calls where managers present their results to investors and answer questions.\n\nWhat comes out: every speaker's turn that mentions AI, from 2019 to today, plus a list of every call. The full list matters because a call with no AI mention should still count, as stage `none`.\n\nWhy it is needed: calls give the LLM a second source of what companies do with AI, and often an earlier one than the written reports. Calls are the second thing to drop if the team falls behind. Because of the licence, call text must never be pasted into a chat tool.",
      "technical": "Step 13 reads this output. The tables are `ciq_transcripts.wrds_transcript_detail` and `ciqtranscriptcomponent`. The second one holds the text and is 65 GB. Only calls of type `'Earnings Calls'` are kept. For each call, only the latest transcript version is kept. The AI pattern runs on the WRDS server, so only matching turns are downloaded. Calls are linked to firms through `ciq.wrds_gvkey`. The outputs are `wrds/call_passages/` and `call_list.parquet`.",
      "decisions": [
        {
          "what": "Calls are searched for AI terms inside the WRDS database during the pull, and only matching speaker turns are downloaded. SEC filings are downloaded whole and searched in Spark.",
          "why": "The transcript table on WRDS is 65 GB; filtering where the data lives avoids hours of transfer and keeps licensed text we never use out of our bucket. The SEC website cannot search inside filings, so filings have to come down whole.",
          "tradeoff": "The same two keyword patterns live in two languages (Python and PostgreSQL regex, where word boundaries are \\m and \\M instead of \\b). tests/test_wrds_calls.py runs both over the same sentences and fails if they disagree."
        }
      ],
      "result": "Calls from January 2019 to October 2026: 94 monthly files in `wrds/call_passages/`.",
      "finished": "2026-11-24"
    },
    {
      "n": 12,
      "activity": "pull",
      "phase": "wrds",
      "title": "Lender data for Q3",
      "status": "done",
      "reason": "",
      "depends_on": [
        6,
        10
      ],
      "eli5": "Do lenders get nervous about AI spending? To find out, we collect the price of insurance against each AI builder failing to repay its loans. We also note each time the company surprised everyone by spending more or less than expected.",
      "plain": "This step collects the data Q3 needs about AI builders and their lenders. A Python script sends SQL queries that run on the WRDS server and saves the results with pandas.\n\nWhat goes in: a list of about 30 AI builders (companies spending heavily to build AI, such as data centres), and WRDS tables of analysts' forecasts, CDS prices and bond trades.\n\nWhat comes out: for each builder, its capex surprises and its daily CDS prices. Capex is capital spending, money spent on things like buildings and equipment. A capex surprise is the actual capital spending minus what analysts forecast just before it was announced. A CDS (credit default swap) is insurance against a company not repaying its debt; its price rises when lenders get more worried. Bond prices are also collected, but they are optional.\n\nWhy it is needed: Q3 asks whether lenders worry when an AI builder spends more than expected. To test that, we need both the surprises and how lenders reacted to them.",
      "technical": "Step 26 reads this output. The builder list is `labeling/builders.csv`. Surprises come from `ibes.statsum_xepsus` with `measure='CPX'`. Each surprise is `(actual - meanest) / abs(meanest)`. CDS prices come from `markit.cds2023` to `cds2026`. They are the 5-year, senior, US-dollar contracts. Bonds come from `fisd.fisd_mergedissue` and `trace_standard.trace`, and are the first thing to cut. The outputs are `capex_surprises.parquet`, `cds_daily.parquet` and `bond_daily.parquet`.",
      "decisions": [],
      "result": "Lender data (capex surprises, CDS prices, bond trades) from 2023 on.",
      "finished": "2026-11-24"
    },
    {
      "n": 13,
      "activity": "process",
      "phase": "llm",
      "title": "Cut AI passages into snippets for the LLM",
      "status": "done",
      "reason": "",
      "depends_on": [
        8,
        11
      ],
      "eli5": "Before the LLM can read anything, the AI text has to be cut into bite-size pieces, like tearing an essay into index cards. Each card holds one bit of a report or call where a company mentions AI. The LLM then reads one card at a time.",
      "plain": "This step prepares the LLM's reading pile by cutting the AI text into short snippets. A Python script using pandas on the laptop does the cutting. This is not Spark: it reads the passages that Spark produced in Step 8.\n\nWhat goes in: every passage that mentions AI, from SEC reports (found in Step 8) and from earnings calls (collected in Step 11).\n\nWhat comes out: a list of snippets, each at most 4,000 characters (about one page). Each snippet is tagged with its company, its quarter (three-month period) and its source, report or call. Long answers from calls are split at the ends of sentences, and any piece left with no AI word in it is dropped, since there is nothing in it to judge.\n\nWhy it is needed: the LLM labels one snippet at a time. A short snippet means nothing gets cut off, and the LLM's answer points to one clear sentence. Later, Step 20 gives each company, for each quarter, the highest stage found among its snippets. A company with no AI snippets at all in a quarter gets `none` straight away, without the LLM.",
      "technical": "The script is `src/llm/build_units.py`. Filing passages and call turns share one packer, `src/common/chunking.py` `pack_pieces`, and one cap, `llm.unit_char_cap` = 4000. Outputs: `derived/units.parquet` (unit_id `{gvkey}_{quarter}_{source}_{n}`, text, n_chars, truncated, plus accession and para_id for filings, transcriptid, componentorder and piece for calls) and `derived/firm_quarters.parquet` (n_units, stage_prefilled). Spark output was checked unchanged on 173 real filings without a full rerun.",
      "decisions": [],
      "result": "Run on 24 Nov from the laptop, reading and writing the bucket: 109,419 snippets (57,407 from SEC filings, 52,012 from calls), at most 4,000 characters each, median 1,904; 226.6 million characters in all. 21,050 pieces were dropped because they had no AI term of their own. 2026 has the most snippets (33,652) and 2019 the fewest (3,267). 97,367 firm-quarters: 26,036 need the LLM, the rest are filled in without it (no AI passage, so stage none). The trial had 9,973 snippets, so the full run is about 11 times larger.",
      "finished": "2026-11-24"
    },
    {
      "n": 14,
      "activity": "label-human",
      "phase": "llm",
      "title": "Write the labelling guide",
      "status": "done",
      "reason": "The labelling guide written during the trial is reused unchanged.",
      "depends_on": [
        13
      ],
      "eli5": "Two teachers only give the same essay the same grade if they agree on the marking scheme first. So we write the marking scheme down before anyone starts marking.",
      "plain": "This step writes the rulebook that people and the LLM both follow when they label AI text. A person writes the guide by hand. A small Python labelling form (`src/llm/label_form.py`, using pandas) records the labels.\n\nWhat goes in: the snippets from Step 13, used to find realistic examples and tricky cases.\n\nWhat comes out: a guide that defines each stage with example wording. `talks` means AI is mentioned as a trend, a risk or a plan. `testing` means a pilot or a product that has not been released yet. `using` means AI is running in day-to-day work or is being sold to customers. The guide is copied into the LLM's instructions word for word.\n\nWhy it is needed: people and the LLM have to label to the same standard. Otherwise the accuracy check in Step 18 would be comparing two different things and would mean nothing.",
      "technical": "Steps 15, 16 and 18 use this guide. It lives in `labeling/labeling_guide.md`. The rule is to pick the highest stage with explicit evidence. When unsure, pick the lower stage. Each label also gets a `use_type`: `internal`, `product`, `both` or `na`. Hard cases are written down with the decision taken. The step is done when all three people label the same 10 documents and at least 8 match.",
      "decisions": [],
      "result": "",
      "finished": ""
    },
    {
      "n": 15,
      "activity": "label-human",
      "phase": "llm",
      "title": "Hand-label the practice set (60 snippets)",
      "status": "done",
      "reason": "The practice set labelled during the trial is reused.",
      "depends_on": [
        14
      ],
      "eli5": "To coach the reading assistant, we need practice questions with model answers. We use these for coaching only, never for the final exam.",
      "plain": "This step builds a small set of correctly labelled examples for tuning the LLM's instructions. A person labels the snippets by hand, using the Python labelling form. In the plan, the agreement score is calculated with scikit-learn, a Python statistics library.\n\nWhat goes in: snippets from SEC reports and the labelling guide from Step 14.\n\nWhat comes out: in the full plan, 50 report snippets, 10 from each year from 2022 to 2026, each labelled separately by two people. Their agreement has to reach a kappa of 0.7 (kappa measures agreement after removing the agreement you would get by chance). In the trial, the set has 60 snippets labelled by one person.\n\nWhy it is needed: tuning the LLM's instructions needs examples whose correct answers we trust. A model cannot match people who disagree with each other, which is why the plan asks two people to agree first. These examples are used only for tuning, never for reporting accuracy, so the accuracy check in Step 18 stays fair.",
      "technical": "Step 16 uses this set. Agreement is computed with `sklearn.metrics.cohen_kappa_score`. Disagreements are settled by discussion. The output is `labeling/dev_50.csv`, with `doc_id`, `text`, `stage` and `use_type`. SEC text is public, so this file can go in the repo.",
      "decisions": [],
      "result": "",
      "finished": ""
    },
    {
      "n": 16,
      "activity": "label-llm",
      "phase": "llm",
      "title": "LLM labels every snippet",
      "status": "done",
      "reason": "",
      "depends_on": [
        15
      ],
      "eli5": "There are far too many index cards to mark by hand. So the reading assistant marks each one, and writes down the sentence it based its mark on so we can check it.",
      "plain": "This step has the LLM label every snippet. A Python script sends each snippet to the LLM through the openai client library and collects the replies. Report snippets go to the hosted model gpt-6-luna. Call snippets go to the LLM Qwen3-8B, served by vLLM on a rented Colab GPU (the original trial plan used Ollama on the laptop). With `--dev`, the same script also scores agreement with the 60 hand-labelled development snippets.\n\nWhat goes in: the snippets from Step 13, the labelling guide from Step 14 and the tuning examples from Step 15.\n\nWhat comes out: for each snippet, an AI stage, a use type (internal, product, both or not applicable) and the sentence the LLM based its answer on.\n\nWhy it is needed: Q2's check on who actually uses AI needs an AI stage for every company in every quarter, and that means thousands of snippets, far too many to label by hand. In the plan, the LLM's instructions are first tuned on the 50 development examples, for at most about 5 rounds, and the cost is checked before the full run. If a reply can't be read, it is tried once more. If it fails again it is logged as an error; it is never given a default label.",
      "technical": "Steps 18, 19 and 20 read this output. In the trial, Ollama serves `qwen3:8b-q8_0` at `http://localhost:11434/v1`. It uses `context_length 16384`, `temperature 0` and 4 requests at a time. In the cloud, vLLM serves `Qwen/Qwen3-8B` on a Colab L4, with 32 requests at a time. Replies follow a JSON schema with `stage`, `use_type` and `evidence`. The code is in `src/llm/prompt.py` and `src/llm/label_units.py` (live requests), with `src/llm/label_units_batch.py` for the Batch API. Labels go to `derived/labels/`. The step is done when errors are under 0.5%.",
      "decisions": [
        {
          "what": "In the full run, the Colab notebook fetches `code.zip` from `gs://.../code/colab/` instead of Google Drive.",
          "why": "Drive tied Colab to one Google account; now Colab can run on a personal Colab Pro account while the bucket sign-in uses the Columbia account that can read the bucket.",
          "tradeoff": "The zip has to be re-uploaded after every code change the notebook needs."
        },
        {
          "what": "The remaining SEC snippets go through OpenAI's Batch API instead of live requests from the laptop.",
          "why": "The live run needs about 4 hours with the laptop awake and online. A batch job is submitted once, runs on OpenAI's side within 24 hours, and OpenAI normally prices it at about half the live rate.",
          "tradeoff": "Needs new code to submit the batch, fetch the results and save them in the same format; whether gpt-6-luna is offered through the Batch API is not yet checked. Results can take up to 24 hours."
        },
        {
          "what": "In Colab, sign in to the bucket with `gcloud auth login --no-launch-browser --update-adc`, not Colab's `auth.authenticate_user()` pop-up. The sign-in runs in the background of one cell, and the verification code is pasted into the next cell.",
          "why": "Tried on 24 Nov: the pop-up only offers the Google account that owns the Colab session (the personal Colab Pro account), which has no access to the bucket. gcloud's link lets you pick the Columbia account. The code goes into a code cell because, in the desktop app's browser pane, typing does not reach a cell's input box or Colab's Terminal, and the input box stops working if the page reloads.",
          "tradeoff": "One extra copy-and-paste step per new runtime. The sign-in lasts for the runtime only, so a reconnect means signing in again."
        },
        {
          "what": "Run Qwen3-8B in 16-bit (bf16) as checked, not in 8-bit (FP8), for the full call run.",
          "why": "vLLM's log shows the weights leave room for only 26,112 tokens of requests in the L4's 23 GB, about 3 full 8,192-token requests; it still runs 32 at a time because every request starts with the same guide and examples, which vLLM stores once. FP8 would halve the weights and free room for more requests, but the gain is not measured, the 16-bit model is the one that scored 89.4%, and the run's 7.9 hours fit easily in the Colab credits.",
          "tradeoff": "The run may take longer than an FP8 run would. Switching later would mean restarting vLLM and rerunning the 60-snippet check, since FP8 is a slightly different model.",
          "open": false
        },
        {
          "what": "For the full call run, try one larger Colab GPU (A100, or H100 if offered) before splitting the work across two GPUs.",
          "why": "The L4's limit is memory: room for about 26,000 tokens of requests and slow memory reads. An A100 has 40 to 80 GB and roughly 5 times the memory speed, so it may cut the 7.9 hours to about 2 (a guess, not measured) with no code change. Two GPUs at once would need a code change first: each run numbers its label files by counting the files already in the bucket, so two runs would write the same file names and overwrite each other's labels. Each run would need its own half of the snippets and its own file names.",
          "tradeoff": "Colab Pro often has no A100 free, and its hourly credit rate is unknown until connected. The plan is to connect, rerun the 60-snippet check for a measured speed and rate, and raise requests at a time from 32 to 64 if it helps. Build the two-GPU split only if no larger GPU is available and 7.9 hours is too long.",
          "open": true
        },
        {
          "what": "Label the 53,386 SEC snippets left after the queue-limit failures with small Batch API jobs sent one at a time, not live requests (chosen 24 Nov).",
          "why": "Measured 24 Nov: OpenAI failed 7 batches at once with token_limit_exceeded, because gpt-6-luna allows 20,000,000 tokens waiting in the queue per organisation. Each batch of about 7,600 snippets held about 40 million tokens (5,315 a snippet), twice the limit on its own; only the 2,921-snippet batch (about 15.5 million) fit. Batches would have to hold at most about 3,600 snippets and run one after another, and the one that ran took about 4 hours, so about 15 rounds would take days. Live requests take about 3.7 hours at 4 a second and cost about twice as much.",
          "tradeoff": "About $3.70 instead of about $7.30, which keeps a margin on the roughly $9 of OpenAI credit; but the work may take 2 to 3 days instead of one evening, and the laptop has to run a loop that sends the next batch when the last finishes. Needs a code change: each batch capped below the 20 million token limit with a margin, and a new batch started only when the running ones leave room.",
          "open": false
        },
        {
          "what": "Keep the SEC snippets on small Batch API batches after batches slowed to about 10 hours each.",
          "why": "Batches cost about $3.70 for the 53,386 left, half the live API's about $7.40, which would leave under $2 of the OpenAI credit to redo anything.",
          "tradeoff": "At 4 to 10 hours per batch of about 2,900, the 18 or so batches left may take 4 to 10 days, which risks the Dec 1 draft and Dec 7 freeze; the live API could finish in about a day.",
          "open": false
        },
        {
          "what": "Label the remaining SEC snippets (about 50,500) with live requests to gpt-6-luna instead of Batch API batches (a team decision on 25 Nov, about 11:30). The one batch still running at OpenAI (2,897 snippets, sent 00:49) is left to finish and is collected, not sent again.",
          "why": "Batches took 4 to 10 hours each, so the 18 or so left would take more than a week and miss the Dec 1 draft and Dec 7 freeze. Live requests ran at 4 snippets a second in the 24 Nov cost check, about 3.5 hours for what is left.",
          "tradeoff": "About twice the batch price: roughly $7 for the rest at about $0.14 per 1,000 (estimate), leaving little of the roughly $9 OpenAI credit to redo anything. Needed a code fix first: the live run must skip snippets still in a running batch (or they are paid for twice), and the live run and the batch collect must not write label files with the same names (or one overwrites the other).",
          "open": false
        },
        {
          "what": "Raise the live SEC run from 5 to 7 requests at a time (25 Nov, 11:58), restarting it just after a 500-label file was saved.",
          "why": "The account's limit, read from OpenAI's response headers, is 2,000,000 tokens and 5,000 requests a minute. At 5 slots the run used about 1.07 million tokens a minute; 7 slots should use about 1.5 million, 75% of the limit. 8 slots hit the limit on 24 Nov.",
          "tradeoff": "Same cost per snippet, about 30% faster (4.2 a second against 3.25). The restart asked for 73 labels again. Going higher would risk rate-limit errors.",
          "open": false
        },
        {
          "what": "Cancel the last Batch API batch (sent 00:49) on 25 Nov about 14:15 instead of waiting for it to end, save its answers, and label the rest live (the team's choice).",
          "why": "It had answered few requests in over 3 hours and could run until 00:49 on 26 Nov. A cancelled batch keeps the answers it gave (2,808 of 2,897); `collect` saved them.",
          "tradeoff": "The 89 requests without an answer (OpenAI server errors 503 and 500) were labelled live at the live price, a few cents; waiting would have cost nothing but up to 10 hours.",
          "open": false
        }
      ],
      "result": "All 57,407 SEC snippets are labelled by gpt-6-luna (finished 25 Nov about 14:20): 3 saved as errors (2 with no evidence sentence, 1 with a use type that does not fit its stage), 99.2% of quoted sentences found word for word in their snippet, one row per snippet (51,583 live, 5,824 from the Batch API). Stages: 39,510 talks, 11,297 using, 5,969 none, 628 testing. With the 52,012 call snippets (36 errors), 39 of 109,419 snippets are errors (0.04%), under the 0.5% the plan allows. The last batch was cancelled with 2,808 of 2,897 answered and the other 89 were labelled live.\n\nAll 52,012 call snippets are labelled by Qwen3-8B (finished 25 Nov about 10:40; 36 saved as errors, 92.6% of evidence quotes found word for word in their snippet, 2.43 snippets a second on an L4). Full call run under way on 24 Nov: 1,000 of 52,012 call snippets labelled by Qwen3-8B with 0 errors at 2.45 a second (one file of 500 every 204 seconds), about 5.8 hours left; in the check before it, Qwen got 89.4% of AI stages right on the 60 hand-labelled snippets against gpt-6-luna's 83.6%.\n\nFirst 1,000 call labels: 673 talks, 200 using, 107 testing, 20 none.\n\nSEC Batch API test, collected 24 Nov 18:55: 100 of 100 answered, 0 errors, 0 retries, quoted sentence found word for word in 99.0% (98.9% live), 5,315 input and 54 output tokens per snippet (5,327 and 54 live). So the batch gives the same labels' quality and token use as live requests, at OpenAI's batch price. The remaining 56,307 SEC snippets went in as 8 batches (7,663 to 2,921 requests each).\n\nCost check, 24 Nov, gpt-6-luna from the laptop: 1,000 SEC snippets in 251 seconds (4.0 a second), 0 errors, quoted sentence found word for word in 98.9%. 5.33 million input tokens (5,327 per snippet, mostly the guide and examples sent with every request) and 0.05 million output tokens. Projected for all 57,407: about 306 million input and 3.1 million output tokens, 4.0 hours at this speed. Stages in the 1,000: 679 talks, 171 none, 133 using, 17 testing.\n\nSEC Batch API test, 24 Nov: 100 snippets sent as one batch; still in progress with 0 of 100 answered at the end of the day, so no batch cost yet. The other 56,307 SEC snippets wait until it comes back clean.\n\nQwen3-8B check on a Colab L4, 24 Nov: on the 60 hand-labelled development snippets (SEC text, the only snippets with hand labels), counting the 47 that are not worked examples in the prompt: stage accuracy 89.4%, Cohen's kappa 0.622, use type 87.2%, quoted sentence found word for word 96.7%, 0 errors. gpt-6-luna on the same snippets: 83.6%, kappa 0.586. Speed 1.84 snippets a second (60 in 33 seconds, 32 at a time), so all 52,012 call snippets would take about 7.9 hours. Colab Pro charged about 2.33 compute units an hour for the L4, so about 18 units for the run (196 available). The full call run has not started.\n\nThe Colab runtime was deleted after the check on 24 Nov so it stops using credits; the next start needs the gcloud sign-in again and about 10 minutes of setup.",
      "finished": ""
    },
    {
      "n": 17,
      "activity": "label-rule",
      "phase": "llm",
      "title": "Keyword rule labels every snippet",
      "status": "done",
      "reason": "",
      "depends_on": [
        13
      ],
      "eli5": "The reading assistant is only worth the cost if it does better than a simple word-spotting rule. So we build that simple rule first, as the bar it has to clear.",
      "plain": "This step labels every snippet with a simple keyword rule, to compare against the LLM. A Python script on the laptop (`src/llm/keyword_baseline.py`) applies the word lists.\n\nWhat goes in: the snippets from Step 13.\n\nWhat comes out: a keyword label for every snippet. A snippet is `using` if it contains words like \"deployed\" or \"launched\". Otherwise it is `testing` if it contains words like \"pilot\" or \"trial\". Otherwise it is `talks`.\n\nWhy it is needed: an LLM costs time and money, so the paper has to show it does better than something simple. The rules are written before anyone sees the test set in Step 18, and never changed afterwards, so the comparison stays fair.",
      "technical": "Step 18 reads this output. The script is `src/llm/keyword_baseline.py`. The `using` words are `deployed|launched|in production|rolled out|generally available|now use|have implemented`. The `testing` words are `pilot|trial|testing|proof of concept|beta|preview|developing|experiment`. Every document gets a `baseline_stage`.",
      "decisions": [],
      "result": "All 109,419 snippets have a keyword-rule stage (25 Nov, 21 seconds on the laptop, written to derived/baseline_labels.parquet): 85,778 talks, 12,093 testing, 11,548 using. SEC: 45,056 talks, 8,009 testing, 4,342 using. Calls: 40,722 talks, 4,084 testing, 7,206 using.\n\nOn the 47 hand-labelled development snippets that are not worked examples in the LLM's prompt, the rule got 70.2% of stages right but a Cohen's kappa of only 0.025, about what guessing would give: most snippets are talks, so saying talks almost every time scores a high accuracy. It marked 7 talks snippets as testing and missed all 6 using snippets. On the same 47, gpt-6-luna scored 83.6% and kappa 0.586, and Qwen3-8B 89.4% and 0.622. The real comparison is the blind 250-snippet check in Step 18.",
      "finished": "2026-11-25"
    },
    {
      "n": 18,
      "activity": "check",
      "phase": "llm",
      "title": "Check the LLM against a blind test set (250 snippets)",
      "status": "done",
      "reason": "",
      "depends_on": [
        16,
        17
      ],
      "eli5": "Before trusting the assistant's marks, we give it a final exam. A second, separate assistant marks 250 cards without seeing the first one's answers, and we count how often the two agree.",
      "plain": "This step measures how accurate the LLM's labels are. A Python script (`src/llm/score_accuracy.py`) compares the LLM's stages and the keyword rule's stages with a set of reference labels.\n\nWhat goes in: 250 report snippets drawn at random, 50 from each year 2022 to 2026, none of them used in the prompt's worked examples, plus the LLM's labels from Step 16 and the keyword labels from Step 17.\n\nWhat comes out: an accuracy score and a Cohen's kappa (agreement after removing chance agreement) for the LLM and for the keyword rule. The plan had three people label the 250 snippets by hand. Instead, by a team decision on 25 Nov, the reference labels come from Claude Fable 5.2, which labelled the 250 snippets blind, from the labelling guide and the text only. The plan's bar was a kappa of at least 0.7 and above the keyword rule's.\n\nWhy it is needed: the paper can only use the AI stages if it can say how accurate they are.",
      "technical": "Step 20 reads the stages this check scores. The test set comes from `python -m src.llm.draw_test_set --source sec`, and the score from `python -m src.llm.score_accuracy --sources sec --answers labeling/test_250_answers_fable.csv`. The metrics are accuracy, Cohen's kappa and a confusion table of the four stages, for the LLM and for the keyword rule. The outputs are `labeling/test_250.csv` and `results/llm_accuracy.json`. The 95% intervals and McNemar's test in the paper come from `src/analysis/paper_stats.py`. Call labels have no blind test.",
      "decisions": [
        {
          "what": "Use Claude Fable 5.2's labels of the 250 test snippets as the reference labels, with no human labelling (team decision, 25 Nov).",
          "why": "Published studies find language models label text at least as consistently as human annotators: Gilardi, Alizadeh and Kubli (PNAS 2023) found ChatGPT's agreement between repeated labellings (91 to 97%) above trained annotators' (79%) and crowd workers' (56%); a review of 14 studies (arXiv 2609.22133) found LLM labels closer to human labels than crowd workers' in 11 of 14. Fable labelled blind, from the guide and the text only.",
          "tradeoff": "The paper must say the reference labels come from an AI model. The scored LLM and Fable are both language models and may share blind spots, and there is no person-to-person agreement figure.",
          "open": false
        }
      ],
      "result": "Scored 25 Nov on the 250 SEC test snippets: gpt-6-luna 81.2% of stages right, Cohen's kappa 0.605; keyword rule 58.4%, kappa 0.076. The plan's bar of 0.7 is not met; the LLM beats the rule by far. The LLM is cautious: it says `using` for 49 snippets against 66 in Fable's reference labels, and 43 of its 49 are right, so it misses about a third of users and rarely overstates. The 0.605 is reported as it is (results/llm_accuracy.json, labeling/test_250.csv).",
      "finished": "2026-11-25"
    },
    {
      "n": 19,
      "activity": "check",
      "phase": "llm",
      "title": "LLM speed and cost table",
      "status": "done",
      "reason": "",
      "depends_on": [
        16
      ],
      "eli5": "The course grades how well we ran the reading assistant. So we look back at the three ways the cards were actually marked and time each one, and count what each cost.",
      "plain": "This step measures how fast and how costly each way of running the LLM was. A Python script (`src/analysis/llm_runs.py`) reads the saved label files of the full run, i.e. only their token counts, request times and file write times, never the text.\n\nWhat goes in: the label files of the three setups the full run used. These are gpt-6-luna through OpenAI's live API, gpt-6-luna through OpenAI's Batch API, and Qwen3-8B on vLLM on one Colab L4 GPU.\n\nWhat comes out: for each setup, how many snippets it labelled an hour, how many hours it ran and what 1,000 snippets cost at list prices.\n\nWhy it is needed: the systems section needs measured LLM speed and cost. The plan was a test of vLLM against Ollama on an L4 and an A100 GPU, but no A100 was available on Colab Pro, so on 26 Nov the team used the real runs instead. The three rows use different models on different text, so they describe the setups as used and are not a ranking.",
      "technical": "The chart `sys_llm_runs` in Step 28 uses this output. Run with `CAPEX_CONFIG=config/cloud.yaml python -m src.analysis.llm_runs`. Prices come from `data_public/llm_prices.csv`. The output is `results/llm_runs.csv`, one row per setup, with units an hour, hours, tokens and cost per 1,000 units. API costs are list price times the tokens in the label files. The real OpenAI bill was lower because of the prompt cache.",
      "decisions": [
        {
          "what": "Step 19's vLLM against Ollama test on an L4 and an A100 is replaced by a speed and cost table from the full run's own labelling. Decided by Jian Yang on 26 Nov 2026, after Fable's review.",
          "why": "No A100 was available on Colab Pro. The plan's paper section only asks for an LLM speed and cost table and a reason for vLLM, which the real runs give at full scale (about 110,000 passages, not 500), and they also show the Batch API trade-off.",
          "tradeoff": "No controlled comparison: the three rows use different models on different text, so they describe setups as used, not a ranking. The case for vLLM rests on how it works rather than on a measurement against Ollama."
        }
      ],
      "result": "Built from the full run's label files (token counts, request times, file write times; no text), results/llm_runs.csv: gpt-6-luna live API 17,496 units an hour, 2.9 hours, $0.56 per 1,000 units; gpt-6-luna Batch API 231 units an hour (batches one at a time under the 20M waiting-token cap), 25.2 hours, $0.28 per 1,000; Qwen3-8B on vLLM on one Colab L4 8,748 units an hour (2.43 a second, two pauses left out), 5.9 hours, $0.03 per 1,000. API costs are list-price estimates (cached tokens were not recorded): $28.84 live and $1.63 batch. Chart sys_llm_runs; loaded into BigQuery. Real bill (OpenAI usage page, read 26 Nov 2026): $12.82 for every OpenAI request in the project, trial and blind test included, against the $28.84 + $1.63 list-price estimate. 93% of input tokens came from OpenAI's prompt cache, which is cheaper, since every request starts with the same labelling guide.",
      "finished": "2026-11-26"
    },
    {
      "n": 20,
      "activity": "process",
      "phase": "llm",
      "title": "Build the AI-stage dataset",
      "status": "done",
      "reason": "",
      "depends_on": [
        16,
        18
      ],
      "eli5": "To compare companies that use AI with companies that only talk about it, we fill in a chart for each company, one box per quarter. Each box says none, talks, testing or using.",
      "plain": "This step turns the snippet labels into one AI stage per company per quarter. A Python script on the laptop (`src/llm/build_stage_table.py`) does this.\n\nWhat goes in: the LLM labels from Step 16, scored by the accuracy check in Step 18.\n\nWhat comes out: a private table with one AI stage for each company in each quarter (three-month period). Where a company has labels from both its report and its call, it takes the higher stage. The table also records the first quarter each company reached `using`. There is also a public table showing the share of companies at each stage, by sector and quarter, with any box covering fewer than 5 companies left blank.\n\nWhy it is needed: Step 25 needs one stage per company per quarter. The public charts need a version where no single company can be identified, because the licence forbids showing one company's WRDS-based data.",
      "technical": "Steps 25 and 28 read this output. The script is `src/llm/build_stage_table.py`. The stage order is `none < talks < testing < using`. The private output is `derived/ai_stage.parquet`. The public output is `results/stage_by_industry_quarter.csv`, by 2-digit NAICS sector. The check is that the share at `using` rises after 2022.",
      "decisions": [],
      "result": "Built 25 Nov: 52,054 firm-quarters of 1,762 firms; stage none 33,859, talks 6,894, testing 1,974, using 9,290, unknown 37. Share at `using` rises from 12.0% in 2022 to 17.3% in 2023, 22.9% in 2024, 28.3% in 2025 (2026, at 35.1%, is only part of a year and not comparable); 1,141 firms are `using` at some point. Private table derived/ai_stage.parquet; public results/stage_by_industry_quarter.csv by 2-digit sector (cells under 5 firms left out).",
      "finished": "2026-11-25"
    },
    {
      "n": 21,
      "activity": "check",
      "phase": "system",
      "title": "Spark scaling test",
      "status": "done",
      "reason": "",
      "depends_on": [
        8
      ],
      "eli5": "The course grades how well the system copes with more work. So we run the highlighter job with 1, 2, 4 and 8 helpers and time each run.",
      "plain": "This step measures how Spark speeds up when it gets more machines. Spark runs on Dataproc clusters (groups of Google Cloud machines) of four sizes, started with the `gcloud` tool.\n\nWhat goes in: the Step 8 job and all the 2024 SEC reports.\n\nWhat comes out: for each of four group sizes, run twice each, the time taken, the amount of data handled per minute, the speed-up compared with one machine, and the cost.\n\nWhy it is needed: the systems section needs a measured answer to how the system scales. The plan expected 8 machines to be less than 8 times as fast, because reading from storage and starting the machines take the same time however many machines there are. This limit is known as Amdahl's law, and the paper reports it.",
      "technical": "The chart `sys_spark_scaling` in Step 28 uses this output. The clusters are Dataproc with `--single-node --master-machine-type=e2-highmem-4`, then `--num-workers=2`, `4` and `8`. The elapsed time comes from the Dataproc Jobs page. The output is `results/spark_scaling.csv`, with 8 rows. Every cluster is deleted afterwards.",
      "decisions": [
        {
          "what": "The speed test waits for the executor memory fix of Step 8.",
          "why": "At 8 workers the current settings lose executors to Dataproc's memory guard, and redone work would make the larger cluster sizes look slower than they are.",
          "tradeoff": "The speed test starts later; it needs about 8 cluster runs anyway."
        },
        {
          "what": "The one-machine cluster is an e2-highmem-4 (4 CPUs, 32 GB) instead of the plan's e2-standard-4 (4 CPUs, 16 GB). Decided by Jian Yang on 26 Nov 2026.",
          "why": "On 26 Nov the first run on an e2-standard-4 failed after 100 seconds. Dataproc's out-of-memory killer stopped the Spark driver (job exit code 247). On one machine the driver, Hadoop's services and four executors of 3,277 MB each (13.1 GB) share 16 GB, whereas on a cluster the driver sits on a separate master machine.",
          "tradeoff": "The one machine has more memory than the plan said, and costs a few cents more per run. It keeps the same 4 CPUs and the same executor size as the other cluster sizes, so the speed-up still compares the number of CPUs doing the work. The other fix, 3 executors on 16 GB, would leave a CPU idle and make the bigger clusters look faster than they are."
        },
        {
          "what": "The speed-up chart compares clusters by the CPUs that run Spark tasks, not by the number of machines.",
          "why": "The one machine has 4 CPUs and each worker 2, so the 2-worker cluster has the same 4 CPUs as one machine and 8 workers have 16. Counting machines drew an ideal of 8 times for 8 workers, when 4 times the CPUs can at best be 4 times as fast.",
          "tradeoff": "The x axis is no longer a plain count of workers, so each point is labelled with both its workers and its CPUs."
        }
      ],
      "result": "Run 26 Nov on the 2024 filings (0.91 GB), two runs per size, averages: one e2-highmem-4 machine (4 CPUs running tasks) 606 s; 2 workers (4 CPUs) 583 s; 4 workers (8 CPUs) 381 s; 8 workers (16 CPUs) 298 s. So 8 workers are 2.03 times as fast as one machine, against an ideal of 4 times (4 times the CPUs). Cost per GB rose from $0.042 to $0.081. The two runs of each size were within 0.5% to 2.2% of each other. Reading the files from the bucket and Spark's start-up do not speed up with more machines, and on a job this small they are a large share of the time. All 8 clusters deleted. results/spark_scaling.csv, chart sys_spark_scaling; loaded into BigQuery.",
      "finished": "2026-11-26"
    },
    {
      "n": 22,
      "activity": "analyse",
      "phase": "analysis",
      "title": "Q1: AI revenue that stock prices require",
      "status": "done",
      "reason": "",
      "depends_on": [
        10
      ],
      "eli5": "Q1 asks whether Big Tech's share price expects too much from AI. Picture a lemonade stand that is suddenly valued like a factory: how many extra cups would it need to sell each year to be worth that much?",
      "plain": "This step works out how much AI revenue Big Tech would need to justify its stock market value. It is the main answer to Q1. A Python script (`src/analysis/q1_reverse_dcf.py`) does it with SciPy's equation solver.\n\nWhat goes in: the market values of the five AI builders named in the README (a second run adds a sixth, the largest AI chip maker), and the AI revenue these companies have reported publicly.\n\nWhat comes out: the yearly AI revenue growth each company would need. The method is a reverse DCF (discounted cash flow): instead of predicting future profits to get a value, it starts from today's market value and works backwards to the growth that would justify it. First, it takes away the value the market already expected at the end of 2022; what is left is treated as the value of AI. Then it solves for the AI revenue growth that would pay for that value, and puts it next to the AI revenue the companies actually report.\n\nWhy it is needed: it turns \"are the prices too high?\" into a concrete number that can be checked against reality.",
      "technical": "Step 23 and the chart `q1_required_path` use this output. The script is `src/analysis/q1_reverse_dcf.py`. Enterprise value is market value plus debt minus cash, on 30 Dec 2022 and on the latest day. The discount rate takes the values 8%, 9% and 10%. It is adjusted for the change in the 10-year Treasury yield (FRED `DGS10`). The AI free-cash-flow margin takes the values 15%, 25% and 35%. The solver is `scipy.optimize.brentq`. Reported AI revenue comes from `data_public/ai_revenue_reported.csv`, where every number has a quote and a URL. The output is `results/q1_required_path.csv`.",
      "decisions": [
        {
          "what": "The answer to the big question is stated in company-finance terms. The builders' required AI revenue is turned into the extra profit US businesses must earn to pay for it, and checked against how often US corporate profits have grown that fast. Productivity (output per hour worked) is kept as a cross-check. Decided by Jian Yang on 26 Nov 2026, with the design drafted by Fable.",
          "why": "The three questions read as separate findings. Investors think in cash flow, profit and margin, so a profit bar links Q1 (what the builders need) to Q2 (whether customers gain) in numbers they can judge. Productivity was judged too indirect as the headline.",
          "tradeoff": "Three inputs are assumptions with ranges, not measurements: the US share of the builders' revenue (measured from 10-Ks, 56%, run from 51% to 61%), the share that needs new value (60% to 90%) and the return customers want ($1 to $2 per $1). They move the needed growth from 4.1% to 11.9% a year, so the paper shows the range. 2035 GDP uses CBO's potential GDP, since CBO's own GDP table could not be downloaded."
        }
      ],
      "result": "Run on the cloud data 25 Nov with share prices of 23 Nov 2026: the five builders' prices need $1.7tn to $6.8tn a year of AI revenue by 2035 across the discount-rate and margin cases (trial, prices of 20 Nov: $1.6tn to $6.5tn). Written to results/q1_required_path.csv. Customer payoff (26 Nov, src/analysis/q1_customer_payoff.py): in the central case US businesses would pay the five builders about $1.34tn for AI in 2035 ($1.92 of every $100 of sales). At $1.50 of extra cash flow per $1 paid, US corporate profits must be 28% higher in 2035 than without AI, i.e. 6.2% real growth a year against the normal 3.3%, reached in 2 of 70 nine-year stretches since 1947 (best 7.1%, 1958 to 1967). Low case 4.1% a year (31% of stretches), high case profits double (never). results/q1_customer_payoff.csv.",
      "finished": "2026-11-25"
    },
    {
      "n": 23,
      "activity": "analyse",
      "phase": "analysis",
      "title": "Q1: has any firm grown that fast?",
      "status": "done",
      "reason": "",
      "depends_on": [
        22
      ],
      "eli5": "A growth target only means something next to the record books. So we check how many big companies since 1980 ever grew as fast as Big Tech now needs to.",
      "plain": "This step checks how rare the growth rate from Step 22 is in history. A Python script (`src/analysis/q1_base_rate.py`) reads yearly sales from WRDS.\n\nWhat goes in: the required growth rate from Step 22, and yearly sales for companies from 1980 to 2025.\n\nWhat comes out: the share of cases in which a company of comparable size grew its sales that fast for 9 years in a row, with sales adjusted for inflation. Each company is checked from every possible starting year. Companies that disappear before the 10 years are up count as not reaching the target.\n\nWhy it is needed: a reader can't judge whether a growth rate is realistic without knowing how often it has ever happened.",
      "technical": "The charts `q1_base_rate` and `q1_level_check` use this output. The script is `src/analysis/q1_base_rate.py`. It reads yearly sales from `comp.funda`. Sales are converted to 2025 dollars with the price index FRED `CPIAUCSL`. Step 22's required growth includes inflation, so it is turned into real growth with the 10-year breakeven inflation rate (FRED `T10YIE`) on the valuation date. A firm counts as comparable if its real sales are at least half a 2026 starting point. The outputs are `results/q1_base_rate.csv` (share of cases at or above the required growth for all 36 Step 22 settings, firm counts and a 95% upper bound), `q1_base_rate_exceedance.csv` (how many firms reached 5, 10, 15 and 20% a year, down to $1bn firms) and `q1_base_rate_level.csv` (required 2035 AI revenue next to the five biggest firms' combined sales).",
      "decisions": [],
      "result": "Run on the cloud data 25 Nov: same base rates as the trial. Of 506 companies with at least $31bn in sales since 1980, 12 ever kept up 20% real growth a year; none above $234bn did 10%. In 2025 dollars the required 2035 AI revenue (median $2.4tn to $2.7tn for the five) is close to the most the five largest companies ever sold together in one year, $3.05tn in 2012.",
      "finished": "2026-11-25"
    },
    {
      "n": 24,
      "activity": "analyse",
      "phase": "analysis",
      "title": "Q2: did high-AI firms pull ahead after ChatGPT?",
      "status": "done",
      "reason": "",
      "depends_on": [
        9,
        10
      ],
      "eli5": "Q2 asks whether companies that AI could help pulled ahead. Picture two classes' test scores before and after a new tool arrived, when only one class's lessons suited the tool. If that class's scores jump and the other's don't, the tool probably helped.",
      "plain": "This step compares high-AI and low-AI companies before and after ChatGPT. It is the main answer to Q2. A Python script (`src/analysis/q2_event_study.py`) does it with pyfixest, a Python library for this kind of regression.\n\nWhat goes in: the AI exposure score from Step 9 and the quarterly results table from Step 10.\n\nWhat comes out: for each quarter before and after ChatGPT came out on 30 Nov 2022, the gap between the two groups in margin, revenue per employee and analysts' forecast revisions. It also checks that the two groups moved together before ChatGPT (a \"pre-trend\" check). And it reports the smallest effect the data could have detected.\n\nWhy it is needed: this is the core test of whether AI paid off. The comparison is only believable if the groups moved together beforehand. Reporting the smallest detectable effect means that if nothing is found, the reader knows how big an effect could have been missed.",
      "technical": "Step 25 and the charts `q2_event_study` and `q2_robustness` use this output. The script is `src/analysis/q2_event_study.py`. The model is pyfixest `feols(\"margin ~ i(rel_q, high_ai, ref=-1) | gvkey + quarter\", vcov={\"CRV1\": \"naics4\"})`. Quarters run from 15 before ChatGPT (2019 Q1), with 2022 Q3 as the reference. The smallest detectable effect is 2.8 times the standard error. The robustness runs swap the score, keep only S&P 500 firms, drop the tech sector, or start in 2021 Q3. The outputs are `results/q2_main.csv`, `q2_robustness.csv` and the plots.",
      "decisions": [
        {
          "what": "Equivalence margins were fixed on 24 Nov, before the full run: 1 percentage point of operating margin, 0.02 in log revenue per employee (about 2%), and 0.2 pre-ChatGPT standard deviations of forecast revisions. Every outcome also reports the 0.2 standard deviation version.",
          "why": "A non-significant result cannot show \"no gain\"; the 90% interval has to fall inside a margin chosen before the results exist.",
          "tradeoff": "The 106-firm trial had already been seen, and the report says so."
        },
        {
          "open": false,
          "what": "Which version leads: the fixed economic margins, or 0.2 pre-ChatGPT standard deviations for all three outcomes.",
          "tradeoff": "The 1-point margin is an assumed estimate (0.5 to 1.5 points), not measured; the 0.2 SD version is reported beside it.",
          "why": "Chosen 25 Nov by Jian Yang after a methods check: an equivalence margin should be the smallest effect a reader cares about, and the fixed margins say that in real units (1 point of operating margin, 2% revenue per employee); 0.2 SD is a convention that moves with the noise. Forecast revisions have no economic benchmark and keep 0.2 SD."
        }
      ],
      "result": "Run on the cloud data 25 Nov (563 high-AI against 588 low-AI firms, 162 industries): no outcome shows a clear gain or a clear absence of one. Operating margin: +2.1 points after ChatGPT, wild-bootstrap p 0.16, 90% interval 0.1 to 4.2 points. Revenue per employee: 0.0%, p 0.99, interval -3.9% to +3.9%, with a significant pre-ChatGPT drift (p 0.003), so treat it with caution. Forecast revisions (analysts raising minus cutting their forecast, per 100 analysts): +2.7 points, p 0.29. None passes the 'too small to matter' test, so the result is inconclusive: the data can only detect gains of about 3.5 points of margin or 6.6% revenue per employee.",
      "finished": "2026-11-25"
    },
    {
      "n": 25,
      "activity": "analyse",
      "phase": "analysis",
      "title": "Q2: do gains come from firms that use AI?",
      "status": "done",
      "reason": "",
      "depends_on": [
        20,
        24
      ],
      "eli5": "Say the class whose lessons suited the tool did improve. We still want to know who improved: the pupils who actually used the tool, or the ones who only talked about it.",
      "plain": "This step checks whether the gains came from companies that actually use AI. It answers the second half of Q2. A Python script (`src/analysis/q2_usage.py`) does it.\n\nWhat goes in: the AI stages from Step 20 and the quarterly results table from Step 10.\n\nWhat comes out: how quickly high-AI and low-AI companies adopt AI; a comparison of high-AI companies that reached `using` by 2024 Q4 with those that never got past `talks`; and the \"hype gap\" for each sector, meaning the share of companies talking about AI minus the share actually using it.\n\nWhy it is needed: Step 24 can show that a group pulled ahead, but not which companies within it did. The paper calls this comparison descriptive only, not proof of cause, because stronger companies may simply be more likely to adopt AI in the first place.",
      "technical": "The charts `q2_adoption`, `q2_talk_vs_use` and `q2_usage_effect` use this output. The script is `src/analysis/q2_usage.py`. It reads `derived/ai_stage.parquet` and `derived/panel.parquet`. Every published cell covers at least 5 firms. The outputs are `results/q2_usage.csv`, `q2_usage_association.csv`, `q2_usage_checks.csv`, `q2_adoption.csv` and `q2_hype_gap.csv`.",
      "decisions": [
        {
          "what": "The outlier check is written to its own file, results/q2_usage_checks.csv, instead of being added as rows to q2_usage_association.csv.",
          "why": "q2_usage_association.csv and the chart drawn from it are frozen results already cited in the README. A separate file adds the check without changing them, and the rerun on 26 Nov left the four existing Q2 usage files byte-for-byte the same.",
          "tradeoff": "One more table to keep in step. Its all-firms rows repeat the share-of-quarters rows of the association file, so it can be read on its own."
        }
      ],
      "result": "Run on the cloud data 25 Nov. Adoption: high-AI firms say they use AI far more often (51.9% of high-AI against 13.0% of low-AI firm-quarters at `using` in 2025; 23.7% against 4.2% in 2022), so the exposure score tracks real adoption. Firms `using` AI by 2024 Q4 did not clearly do better than the rest: margin +0.5 points (p 0.59), revenue per employee +1.4% (p 0.45), forecast revisions +1.4 points per 100 analysts (p 0.24). Measured by the share of quarters a firm was `using`, revenue per employee (+7.8%, p 0.024) and forecast revisions (+6.7 points, p 0.015) are higher for heavier users. Descriptive, not causal: stronger firms may adopt more. Outlier check (26 Nov, results/q2_usage_checks.csv): the heavier-users result gets stronger without the makers of computers, chips and electronics (NAICS 334; 157 firms in the revenue per employee comparison): revenue per employee +10.3% (p 0.004), forecast revisions +8.5 points (p 0.004), margin +4.9 points (p 0.017). With each outcome's top and bottom 1% of firm changes left out it holds: revenue per employee +9.1% (p 0.012), forecast revisions +5.8 points (p 0.025), margin +4.0 points (p 0.12). So a few firms do not drive it.",
      "finished": "2026-11-25"
    },
    {
      "n": 26,
      "activity": "analyse",
      "phase": "analysis",
      "title": "Q3: do lenders see more risk?",
      "status": "done",
      "reason": "",
      "depends_on": [
        10,
        12
      ],
      "eli5": "Q3 asks whether lenders get nervous about AI spending. When a company announces it will spend more than expected, do shareholders cheer while the bank quietly raises the price of insuring its loans?",
      "plain": "This step measures how shareholders and lenders react to surprise AI spending. It is the answer to Q3. A Python script (`src/analysis/q3_lenders.py`) does it.\n\nWhat goes in: the capex surprises, CDS prices and bond trades from Step 12, and share prices from Step 10.\n\nWhat comes out: for each surprise, three price moves from the day before the announcement to the day after. The first is the share price's move compared with the S&P 500. The second is the CDS price's move compared with other builders. The third is the bond price's move. Each move is related to the size of the surprise, and builders with a lot of debt are compared with builders with little debt.\n\nWhy it is needed: the pattern we are looking for is a share price that doesn't fall while the CDS price rises, meaning shareholders are relaxed but lenders are worried. There are at most a few hundred surprises, so the results are reported with their wide margins of error.",
      "technical": "The chart `q3_reactions` uses this output. The script is `src/analysis/q3_lenders.py`. The window runs from the day before to the day after each announcement. Bond prices use the volume-weighted price change. Errors are clustered by firm. Heavy and light borrowers are split at the median of debt divided by assets. The outputs are `results/q3_reactions.csv` and one chart.",
      "decisions": [],
      "result": "Rerun on the cloud data 25 Nov: the same as the trial. None of the 40 estimates (share, bond and CDS reactions to capex surprises, for all events and for heavy against light borrowers) has a clustered p-value under 0.05 (the smallest is 0.25), so neither shareholders nor lenders react measurably when these firms spend more than analysts expected. results/q3_reactions.csv.",
      "finished": "2026-11-25"
    },
    {
      "n": 27,
      "activity": "setup",
      "phase": "paper",
      "title": "Wrap the pipeline in Airflow",
      "status": "done",
      "reason": "",
      "depends_on": [
        8,
        20,
        22,
        25
      ],
      "eli5": "The whole project has to run in the right order every time. So we write the recipe as a flowchart that a kitchen timer follows, where each dish only starts once its ingredients are ready.",
      "plain": "This step joins all the scripts into one pipeline that runs in the right order by itself. Airflow (version 2.10.5) runs the scripts, with one task per script.\n\nWhat goes in: every script from the earlier steps.\n\nWhat comes out: one Airflow DAG. A DAG is a diagram of tasks with arrows showing which task must finish before the next can start. Airflow draws it as a picture, which goes into the paper and the demo. Because the earnings-call labelling runs by hand on Colab, one task waits until every call unit has a label before the tasks after it start.\n\nWhy it is needed: the systems section is graded on a pipeline that runs from start to finish, and reruns shouldn't depend on someone remembering the order.",
      "technical": "Steps 31 and 32 use this pipeline. Airflow is version 2.10.5, started with `airflow standalone`. Its web page is at `localhost:8080`. The pipeline is `dags/capex_pipeline.py`, with one `BashOperator` per script and `schedule=None`. The `wait_for_call_labels` task runs `src.llm.labels_ready` every 30 minutes, up to 48 times. A run setting `refresh_ingest` (default true) lets a run skip the 7 download tasks and reuse the data already pulled. The trial screenshot is `docs/screenshots/airflow_trial_run.jpg`; the cloud run's is `docs/screenshots/airflow_cloud_run.png`.",
      "decisions": [
        {
          "what": "The cloud run reused the data already in the bucket (refresh_ingest=false) instead of downloading from WRDS, SEC and FRED again.",
          "why": "The downloads were done and checked in Steps 6 to 12, and downloading again could change the data under the frozen results (e.g. WRDS revises past quarters). The point of Step 27 is to show the steps run in order from start to finish on the real data.",
          "tradeoff": "The run doesn't show the 7 download tasks working in cloud mode. They ran on their own earlier, and the trial run shows the same switch."
        },
        {
          "what": "The Airflow screenshots moved from results/figures and results/trial/figures to docs/screenshots.",
          "why": "The chart script deletes any PNG or PDF in results/figures that no chart writes, so every full chart run deleted the cloud-run screenshot. Screenshots are not generated output, so they belong outside the folders the scripts own.",
          "tradeoff": "Older links to the old paths broke; every link in the README, SETUP, TODO, walkthrough and dashboard was updated in the same commit."
        }
      ],
      "result": "Cloud run on 26 Nov 2026 (run manual__2026-11-26T15:56:40, config/cloud.yaml, refresh_ingest=false, 8 Dataproc workers) succeeded in 1 h 22 min. All 16 processing and analysis tasks passed on the first try, and the 7 download tasks were skipped on purpose, since the data was already in the bucket. Two tasks took most of the time: spark_extract on Dataproc 19.3 min and q2_event_study 52.4 min (its wild bootstrap p-values). Every other task took under 5 min. Every results CSV and PNG chart came out byte-for-byte the same as the committed version, so the pipeline reproduces the frozen results. The PDF charts differed only in bytes that matplotlib writes into each file (e.g. the creation time), so they were kept as committed. No Dataproc cluster was left running. Screenshot: docs/screenshots/airflow_cloud_run.png.",
      "finished": "2026-11-26"
    },
    {
      "n": 28,
      "activity": "write",
      "phase": "paper",
      "title": "BigQuery and charts",
      "status": "done",
      "reason": "",
      "depends_on": [
        19,
        21,
        22,
        23,
        24,
        25,
        26
      ],
      "eli5": "Results have to be shown to people. So we put the final answers in a searchable filing cabinet and draw the pictures for the paper.",
      "plain": "This step publishes the results as a searchable database and as charts. A Python script (`src/charts/load_bigquery.py`, using Google's BigQuery client library) loads the tables into BigQuery, and another Python script (`src/charts/make_charts.py`, using matplotlib) draws the charts.\n\nWhat goes in: the public result tables from Steps 19 to 26.\n\nWhat comes out: those tables loaded into BigQuery (Google's cloud database), and 12 charts, of which 4 are also drawn at print size for the paper.\n\nWhy it is needed: the demo needs results it can search live, and the paper needs charts. Every public table and chart is checked before release so that no box rests on fewer than 5 companies and no single company's WRDS figures appear. The licence requires both.",
      "technical": "Steps 29, 30 and 32 use this output. `python -m src.charts.load_bigquery --project eecs6893-final-project-515623` loads the 23 tables named in its `PUBLIC_TABLES` list into the dataset `capex` and replaces each table on every load. Charts come from `src/charts/make_charts.py` and are saved as PNG and PDF in `results/figures/`. With `--paper` it draws the paper's 4 figures into `paper/figures/` without titles, at print width and in the STIX font that matches the paper's text.",
      "decisions": [
        {
          "what": "Load BigQuery with the Python client (google-cloud-bigquery) instead of the plan's `bq` command.",
          "why": "The local gcloud login has expired, which `bq` needs; the Python client uses the same Application Default Credentials as the bucket.",
          "tradeoff": "One more package in requirements.txt. Loading is free and the 130 KB sits inside BigQuery's free tier.",
          "open": false
        },
        {
          "what": "The trial's result tables and charts are kept in results/trial/, and each run now writes to its own results folder (results_dir in the config). Decided by Jian Yang on 26 Nov 2026.",
          "why": "The cloud run had written its tables over the trial's in results/, so the trial numbers survived only in git history. Both runs write files of the same names, so a trial rerun would also have replaced the cloud results.",
          "tradeoff": "results/ now holds two sets of tables. The BigQuery loader reads only the cloud set and refuses to run with the trial settings."
        }
      ],
      "result": "First load, 25 Nov: 13 public result tables loaded into BigQuery dataset `capex` (us-east1) on 25 Nov with src/charts/load_bigquery.py, which loads only a fixed list of result files and refuses any row under 5 firms. Every chart redrawn from the cloud results on 25 Nov (results/figures/), except the Spark and LLM speed charts, whose tests (Steps 19 and 21) ran on 26 Nov and were drawn then. Two titles were rewritten because the full data changed the trial's finding: the Q2 robustness chart (the main comparison finds no clear effect; a few other exposure measures find small gains) and the AI-users chart (no clear gain for users; heavier users did somewhat better on some measures). 26 Nov: BigQuery reloaded with 18 tables (adds q1_customer_payoff, q1_profit_growth_history, q1_productivity_history, spark_scaling, spark_scaling_prices). 26 Nov, later: reloaded with 20 tables (adds llm_runs and q2_usage_checks).",
      "finished": "2026-11-25"
    },
    {
      "n": 29,
      "activity": "write",
      "phase": "paper",
      "title": "Interactive explorer",
      "status": "done",
      "reason": "",
      "depends_on": [
        28
      ],
      "eli5": "The audience can explore the results themselves on a small website. They pick an industry and watch how its use of AI changes over time.",
      "plain": "This step builds a web page where people can explore the results themselves. It is one HTML page that draws its charts with D3, the visualisation library taught in the course, and it opens by double-clicking, with no server and no internet.\n\nWhat goes in: 17 public result tables and the label accuracy file, copied into `docs/explorer/data.js` by `src/charts/build_explorer.py`.\n\nWhat comes out: a page of 10 sections, from the AI revenue the share prices require to what the labelling cost. The viewer changes the assumptions with buttons and the charts redraw.\n\nWhy it is needed: a demo is stronger if the audience can try the results themselves.",
      "technical": "Step 32 uses this page. Build its data with `CAPEX_CONFIG=config/cloud.yaml python -m src.charts.build_explorer`, which stops if any row covers fewer than 5 companies or if the trial settings are used. The page is `docs/explorer/index.html`, with `explorer.js` and a local copy of D3 v7.9.0 in `docs/explorer/vendor/`. Hosting on GitHub Pages waits for the public repository.",
      "decisions": [
        {
          "what": "The explorer bundles its data in a JavaScript file and a local copy of D3, instead of reading the CSVs from GitHub Pages as planned.",
          "why": "The repository is private, and GitHub Pages on a private repository needs a paid plan, and the demo should not depend on the classroom internet. A page that opens from a file works in the demo now and on any static host later.",
          "tradeoff": "data.js must be rebuilt with build_explorer whenever the result tables change. Hosting waits for the public release repository."
        },
        {
          "what": "Charts are drawn with D3, the charting library taught in the course (decided 26 Nov 2026).",
          "why": "D3 is the visualisation library taught in the course.",
          "tradeoff": "More code than a ready-made chart library, so the page carries 1 local D3 file (about 280 KB)."
        },
        {
          "what": "The sector chart stops at 2026 Q2, the last quarter the Q2 analysis uses.",
          "why": "Later quarters are still filling with late filings (162 Information companies in 2026 Q4 against up to 252 before), so their shares dipped for no real reason.",
          "tradeoff": "The two newest quarters are not shown."
        },
        {
          "what": "The explorer grew from 3 to 10 sections: base rate, productivity history, talk-vs-use heatmap, the Q2 event study with its robustness rows, AI users vs non-users, Q3 market reactions, Spark scaling and labelling cost. Each section's heading sits in the left column with its controls.",
          "why": "We wanted everything the results can show, not only the three Q1 and adoption panels. Putting the heading in the left column lines each title up with its headline number and chart.",
          "tradeoff": "Every click redraws all 10 sections (about 1,000 marks animate); frame rate was not measured. Raw usage means and medians are left out because the usage panel shows the same story with 95% ranges."
        },
        {
          "what": "The explorer opens on the paper's middle case ($3.2tn by 2035; 2 of 70 stretches at 6.2% a year; $1.3tn, $1.92 per $100 of sales, 28% higher profits). A 'Show' control switches between the middle case and one of the 18 combinations.",
          "why": "A reader who had read the paper saw different opening numbers ($3.4tn, 6.3%) on the page, which looked like an error.",
          "tradeoff": "To keep the customer controls usable on the middle case, the build works out 26 extra rows with the analysis step's own payoff function from public result tables. These rows appear in neither the paper nor the results folder; the build stops unless its central row equals the paper's."
        },
        {
          "what": "The explorer is framed around the main question: the question, the short answer and three figures at the top, the 10 sections under five questions with a sticky index, a line per section on what it adds, and a closing 'The answer so far'.",
          "why": "Every part should keep linking back to whether Big Tech's AI spending is paying off, so readers keep the big picture in mind.",
          "tradeoff": "The page shows about 10% more words on load (2,239 against 2,028). We kept it rather than hide the sources note or drop repeated controls."
        }
      ],
      "result": "docs/explorer/index.html, built with D3 v7 (as taught in the course), works offline by double-clicking. It first had three panels on 26 Nov and grew to 10 sections the same day: what the share prices require, how often companies grew that fast, what customers must earn, who is adopting AI, talking about AI against using it, whether exposed companies pulled ahead, whether companies that use AI did better, how markets reacted, what more Spark workers bought and what the labelling cost. Data comes from 17 public result tables and the label accuracy file, bundled by src/charts/build_explorer.py into docs/explorer/data.js; the script stops if any row covers fewer than 5 firms or the trial config is used. The page opens on one case, the low starting point with the middle discount rate and margin (56% a year to $3.4tn by 2035; 6.3% real profit growth a year, reached in 2 of 70 stretches). The README's and the paper's middle case is the median of all 18 cases, $3.2tn and 6.2%.",
      "finished": "2026-11-26"
    },
    {
      "n": 30,
      "activity": "write",
      "phase": "paper",
      "title": "Paper",
      "status": "running",
      "reason": "",
      "depends_on": [
        28
      ],
      "eli5": "Most of the grade comes from the write-up. So we write the work up as a 10-page report, where every claim points to the table it came from.",
      "plain": "This step writes the final paper, in IEEE two-column LaTeX in `paper/`.\n\nWhat goes in: the charts and result tables from Step 28.\n\nWhat comes out: a 10-page paper. The number of pages for each section follows the grading weights; the systems and methods sections together are half the grade.\n\nWhy it is needed: the paper is the main graded deliverable. It states its limits plainly: it covers only US companies listed on the stock market; each company defines its AI revenue differently; the AI exposure score is given by industry, not company by company; the comparison of AI users does not prove cause; and Q3 has few events to study.",
      "technical": "The page budget is: abstract and introduction 1, related work 0.5, data 1, methods 2.5, experiments 2, system 2.5, conclusion 0.5. The draft is due 1 Dec and the final on 18 Dec. Every number traces to a file in `results/`, and the intervals and tests come from `src/analysis/paper_stats.py`. The figures come from `make_charts --paper`. Build with `latexmk -pdf main.tex` in `paper/`; each missing item is a highlighted `\\todo` in the draft build.",
      "decisions": [
        {
          "what": "The paper was trimmed from 10 to 9 pages, references included, and Table V (parts of the system) was dropped.",
          "why": "Lecture 11 says 'less than 10 pages' and Lecture 1 says 'up to 10 pages', so 9 pages meets both. Cuts went mostly to related work, the introduction and the conclusion (5% of the grade each) and to repeated numbers. Table V repeated the architecture diagram.",
          "tradeoff": "Page 9 is full, so any added text pushes the paper back to 10 pages. Switching to the final build removes the draft banner and frees about 4 lines."
        }
      ],
      "result": "",
      "finished": "",
      "doing": "Drafted at 10 pages in paper/main.tex on 26 Nov. It still needs the three authors' UNIs, the public repository link and the video link."
    },
    {
      "n": 31,
      "activity": "write",
      "phase": "paper",
      "title": "Code release",
      "status": "pending",
      "reason": "",
      "depends_on": [
        27
      ],
      "eli5": "The code has to be published without leaking anything licensed. So we clean the kitchen thoroughly before inviting the public in.",
      "plain": "This step makes the code public safely. A person does this with Git and GitHub. The history search uses `git log` and `grep`.\n\nWhat goes in: the code repository from Step 4, with its full history.\n\nWhat comes out: a public repository with an MIT licence and a README (instructions file) that lets a stranger run each stage. Before release, the whole history is searched for passwords and data files. Then a teammate on a fresh computer must reproduce a one-quarter run of Steps 7 and 8 using only the README.\n\nWhy it is needed: the course requires open-source code, while the WRDS licence forbids publishing its data or our passwords.",
      "technical": "Step 32 follows this. The history check is `git log --all --stat | grep -iE \"parquet|pgpass|\\.env\"`, which should print nothing unexpected. The README lists which stages need a WRDS account. It also lists software versions, measured run times and costs. The release is due 18 Dec.",
      "decisions": [
        {
          "open": true,
          "what": "Release a clean copy: on release day, publish a new public repository with one fresh commit holding only the files meant for the public, and keep this repository private as the working copy.",
          "why": "Making this repository public would expose all past commits, including the execution plan (WRDS support ticket, AI-tool rules, internal deadlines), TODO.md, the dashboard and the LLM-drafted labels. Deleting files now does not remove them from history.",
          "tradeoff": "Proposed, waiting on Jian Yang. Rewriting this repository's history instead would break Vy's and William's clones."
        },
        {
          "what": "The SEC contact email in config/cloud.yaml and config/trial.yaml moves to an environment variable before release.",
          "why": "The SEC requires a contact in each request's User-Agent, but a personal school email should not sit in public code.",
          "tradeoff": "One more variable to set during setup, documented in SETUP.md. Not done yet."
        }
      ],
      "result": "",
      "finished": ""
    },
    {
      "n": 32,
      "activity": "write",
      "phase": "paper",
      "title": "Demo, video and cleanup",
      "status": "pending",
      "reason": "",
      "depends_on": [
        29,
        30,
        31
      ],
      "eli5": "The work is graded live and on video, and the borrowed data has to be given back. So we show the machine working, film it, then switch everything off and shred the borrowed papers.",
      "plain": "This step presents the project and then cleans up. The team presents live. Cleanup uses the `gcloud` and `gsutil` command-line tools to delete the cloud data.\n\nWhat goes in: the explorer page, the paper and the public code.\n\nWhat comes out: three things. First, a 5-minute live demo on 11 Dec, showing the Airflow diagram, a Spark job on a small slice of data, one SEC report snippet going through the LLM, and the charts. Second, a YouTube video. Third, after grades are in, all WRDS-based data is deleted and every cloud machine is stopped.\n\nWhy it is needed: the presentation and the video are graded, and the WRDS licence requires deleting its data at the end of term.",
      "technical": "The demo is rehearsed once with Wi-Fi off, with screen recordings as backup. Only an SEC document goes through the LLM on screen, never a call transcript. Cleanup checks that `gcloud dataproc clusters list` and `gcloud compute instances list` are empty. It then runs `gsutil -m rm -r gs://$BUCKET/wrds gs://$BUCKET/derived`. WRDS extracts on laptops and in Colab are deleted too.",
      "decisions": [
        {
          "what": "The live demo is a guided replay in docs/demo/ that follows one SEC paragraph through the 7 pipeline stages to the answer, with the main question on every beat. The results explorer stays as the backup for questions.",
          "why": "Four of the five workshop grading items are about data, methods, the system and the demo, and the explorer was mostly results with no order. A guided order with one focal point keeps an 8-minute slot from overwhelming the room.",
          "tradeoff": "The demo is a replay, not a live run (the pipeline takes 1 h 22 min), and says so on every beat. The two labelling boxes show the labelling runs' own hours, since the rerun only reused the labels in under a minute."
        }
      ],
      "result": "",
      "finished": ""
    }
  ]
};
