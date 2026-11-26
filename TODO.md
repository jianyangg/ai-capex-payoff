# What is left to do

Everything left between the laptop trial (finished 23 Nov 2026) and the end of the project, apart from writing the paper. Step numbers are those of [`docs/execution-plan.md`](docs/execution-plan.md), which has the details of each step. Tick a box when the work is done and committed.

## Before the full run (this week)

- [x] **Reference labels for the 250 test units (Step 18).** Team decision, 25 Nov 2026: Claude Fable 5.2 labels the 250 units following the labelling guide, and its labels are the reference the LLM is scored against. No human labelling. `labeling/test_250_answers_fable.csv`; the paper says the reference labels come from an AI model.
- [x] **Fix the "too small to matter" threshold for Q2 before seeing the full results.** The trial found no gain for AI-exposed firms, but "no gain" needs an equivalence test: a stated margin, e.g. 2 points of operating margin, that the confidence interval must fall inside. Choosing the margin after seeing the results would let us pick one that suits them.
- [ ] **Set up Vy's and William's laptops.** Follow "Each teammate's laptop" under "Running on Google Cloud" in the README.
- [x] **Let the Spark job read only the 2024 reports.** The speed test (Step 21) runs on 2024 only, and the job currently reads every year.
- [x] **Test the Dataproc script on a small cluster.** Run `scripts/run_spark_on_dataproc.sh 0` (one machine) on a small slice of reports first, since the cloud setup has never run.
- [ ] **Approve the cost of the full run** (Jian Yang). Estimate: about $3 to $10 of the $300 Google Cloud credit, plus the OpenAI bill for labelling SEC passages and about $5 of Colab.

## The full run (results frozen by 7 Dec)

- [ ] Pull the WRDS data into the bucket: 4 scripts, each asking for one Duo approval (Steps 6, 10 to 12).
- [ ] Download the SEC reports (about 51,000, 7.8 GB, about 1.7 hours at the SEC limit of 10 requests a second; trial: 8.2 filings a second) and the public files into the bucket (Steps 7 and 9).
- [ ] Run the Spark job on Dataproc with 8 workers (Step 8).
- [ ] Run the Spark speed test: 1, 2, 4 and 8 workers, twice each, on the 2024 reports (Step 21).
- [ ] Run the LLM speed and cost test: vLLM and Ollama, each on an L4 and an A100 GPU in Colab (Step 19).
- [ ] Label the SEC passages with gpt-6-luna. Check the cost on the first 1,000 passages before the rest (Step 16).
- [ ] Label the call passages with Qwen3-8B in Colab, with `RUN = "cloud"` in the notebook (Step 16).
  - [x] First, make the notebook fetch `code.zip` from the bucket instead of Google Drive, so Drive is not needed. Colab can then run on Jian Yang's personal Gmail (Colab Pro) while the bucket sign-in pop-up uses the Columbia account, which has access to the bucket.
- [ ] Label every unit with the keyword rules, score both the model and the rules against the 250 hand labels, and build the table of each firm's AI stage per quarter (Steps 17, 18 and 20).
- [ ] Run Q1 to Q3 and draw every chart, including Spark speed-up, LLM cost and label accuracy (Steps 22 to 26 and 28).
- [ ] Do one complete Airflow run in cloud mode and save a screenshot of the finished graph (Step 27).
- [ ] Check that every published number covers at least 5 firms, then freeze the results.

## Demo (11 Dec)

- [ ] Load the result tables into BigQuery (Step 28).
- [ ] Build the interactive results explorer (Step 29).
- [ ] Draw the system diagram: each pipeline step and where it runs (laptop, Dataproc, Colab, bucket).
- [ ] Prepare and rehearse the demo and slides.

## Release (18 Dec)

- [ ] Record the YouTube video.
- [ ] Rewrite the WRDS section of the execution plan for a public reader, and check the git history for data files and secrets.
- [ ] Make the repository public, and rename the branch `master` to `main` if we want to.
- [ ] Delete the WRDS data from the bucket and from every laptop at the end of term, as the WRDS licence asks.
