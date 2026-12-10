# What is left to do

Everything left until the end of the project. Step numbers are those of [`docs/execution-plan.md`](docs/execution-plan.md), which has the details of each step, and the [progress dashboard](docs/progress-dashboard/index.html) (add `?run=cloud` for the full run) shows each step's result. [SETUP.md](SETUP.md) has the commands. Tick a box when the work is done and committed.

## Done

- [x] The laptop trial of every step (14 to 23 Nov 2026). Its results are kept in [`results/trial/`](results/trial/).
- [x] Reference labels for the 250 SEC test passages (Step 18). Team decision, 25 Nov 2026. Claude Fable 5.2 labelled the 250 passages blind, following the labelling guide, and its labels are the reference the model is scored against, with no labelling by hand (`labeling/test_250_answers_fable.csv`).
- [x] The margin for "too small to matter" in Q2, fixed before seeing the full results (Step 24, 1 point of operating margin).
- [x] Data for all 1,764 firms in the bucket, and the Spark job on 8 Dataproc workers (Steps 6 to 12).
- [x] Every SEC and call passage labelled, the keyword baseline, the accuracy scores and the AI-stage table (Steps 16 to 20).
- [x] Q1 to Q3 on the full data, every chart redrawn, and the public tables loaded into BigQuery (Steps 22 to 26 and 28).
- [x] The Spark speed test on 1, 2, 4 and 8 machines, twice each (Step 21, 26 Nov 2026). 8 workers ran 2.0 times as fast as one machine.
- [x] The LLM speed and cost table from the real labelling runs (Step 19, 26 Nov 2026), in place of the planned vLLM against Ollama test, since no A100 was available.
- [x] One complete Airflow run in cloud mode, 1 h 22 min, with every result unchanged (Step 27, 26 Nov 2026, [screenshot](docs/screenshots/airflow_cloud_run.png)).
- [x] The outlier check on "heavier users" in `src/analysis/q2_usage.py`, written to `results/q2_usage_checks.csv` (26 Nov 2026).
- [x] The interactive results explorer, built with D3, in [`docs/explorer/`](docs/explorer/index.html), with 10 sections from Q1 to the labelling cost (Step 29, 26 Nov 2026). It opens offline by double-clicking. Hosting it on the web waits for the public repository.
- [x] The customer payoff step that links Q1 to Q2, and the answer to the big question at the top of the README (26 Nov 2026).
- [x] The paper drafted, now 9 pages, in [`paper/`](paper/main.tex), with the system diagram (Fig. 4, each pipeline step and where it runs), the paper's figures in the STIX font from `make_charts --paper`, and its intervals and tests from `src/analysis/paper_stats.py` (Step 30, 26 Nov 2026).
- [x] Paper gaps against the grading sheet filled, still 9 pages (27 Nov 2026): a table of alternatives weighed and what failed, the software list with versions, how to use the system, an improvement for each bottleneck, the Q1 and Q3 results in the Introduction, how this work differs from related work (with two Q3 references), comparison with published estimates, and what was learnt in the Conclusion. Q3 now says "no measurable reaction" in the paper, README, walkthrough and explorer, and the paper explains 23 builders against 22 with share-price events.
- [x] SETUP.md now says what a reader without WRDS can run (27 Nov 2026).

## Before the results are frozen (7 Dec)

- [ ] Set up Vy's and William's laptops, following [SETUP.md](SETUP.md).

## Paper and demo

The course's own dates come from 2026 Lecture 11, slides 2 to 4, checked against the course page and CourseWorks on 30 Nov. The talk is on Fri 11 Dec in Mudd 833, in one of two sessions (4:10 to 6:40 pm or 7 to 9:30 pm, still marked TBD). Each group gets about 8 minutes including the demo and questions, with at most 10 slides, and must stay for its whole session. The professor's attendance policy (CourseWorks, 15 Sep) expects every team member onsite for the final presentation. The slides and project information go to the course website before the talk. The paper (IEEE double column, fewer than 10 pages), the code and a YouTube video of at most 10 minutes are due Fri 18 Dec at 23:59 EST.

The professor's submission instructions (email of 10 Dec 2026) set three dates:

- **Tue 8 Dec, 23:59 EST.** Sign up on the course's Final Project sign-up sheet with the project title, the team members and one member's GitHub ID. The TA then sends GitHub invitations to the course's Sapphirine organisation, where the code must be uploaded.
- **Fri 11 Dec, 4 pm.** Put a link to the slides in the sign-up sheet.
- **Fri 18 Dec, 23:59 EST.** Two web forms. The [project info form](https://www.ee.columbia.edu/~cylin/course/bigdata/submitfinalprojectinfo.html) takes the basic information and the slides, with a group id between 202612-1 and 202612-37. The [final report form](https://www.ee.columbia.edu/~cylin/course/bigdata/submitfinalreports.html) takes the paper, the URL of our repository in Sapphirine and the YouTube link. Both forms accept repeat submissions and keep only the last, so submit early versions well before the deadline.

Whatever is submitted appears at once on the [course projects page](https://www.ee.columbia.edu/~cylin/course/bigdata/projects/), and grading uses only what is on that page, so anything missing there costs marks.

- [x] Fill in the authors' UNIs and make the repository at the paper's link public (1 Dec 2026).
- [ ] Check that the sign-up sheet has the project title, the three team members and a GitHub ID (was due Tue 8 Dec, 23:59 EST), and find our group id there.
- [x] Put a link to the slides we present (`slides/v3/ai-capex-payoff-slides-v3.pdf`, if v3 is the final deck) in the sign-up sheet before **Fri 11 Dec, 4 pm** (done 10 Dec 2026).
- [ ] Accept the TA's GitHub invitation and upload the code to our repository in the Sapphirine organisation. The paper and the README still link to `github.com/jianyangg/ai-capex-payoff`, so decide whether they keep that link or point to the Sapphirine copy.
- [ ] Add a Contributions section to the paper, after the Conclusion. It must say precisely what each member did and, since we used AI, how AI was used for the report and for the project work (the README's AI assistance section is a starting point). Check the paper still has fewer than 10 pages.
- [ ] Fill in the paper's last placeholder, the YouTube link.
- [ ] Then set `\finaltrue` in `paper/main.tex`, so the red "Draft build" box goes and the build refuses any placeholder left.
- [ ] Submit the paper, the Sapphirine repository URL and the YouTube link through the [final report form](https://www.ee.columbia.edu/~cylin/course/bigdata/submitfinalreports.html) by **Fri 18 Dec, 23:59 EST** (Step 30). Submit a first version early; only the last one counts.
- [x] Slides for 11 Dec, in `slides/v1/ai-capex-payoff-slides.pdf` (10 slides), with the talk script in `slides/speaker-notes.md`, kept out of the repository. The brief was at most 10, one for each point the talk is graded on: goal and novelty, data and the three Vs (say what velocity means here: new filings and calls each quarter, and the Airflow re-run), what was hard, methods, the system (reuse paper Fig. 6 and the Dataproc and Spark screenshots), and the demo. For data, also say that the AI-stage table is a new dataset, since the rubric asks whether the data is new or existing.
- [ ] Fill in the [project info form](https://www.ee.columbia.edu/~cylin/course/bigdata/submitfinalprojectinfo.html) with the basic information and the slides, using our group id (202612-1 to 202612-37), by **Fri 18 Dec, 23:59 EST**. Submit a first version early; only the last one counts.
- [ ] After both forms are in, open the [course projects page](https://www.ee.columbia.edu/~cylin/course/bigdata/projects/) and check that the slides, paper, repository link and video all show, since grading uses only that page.
- [ ] Fit the demo into the 8-minute slot. The offline replay in `docs/demo/` has 17 steps for its 3-minute clock (`docs/demo/demo.js`), so cut it to 10 to 12, rewrite Step 32 of the execution plan around the replay instead of a live Dataproc job, rehearse with a timer, and record a backup screen capture.
- [ ] The YouTube video, at most 10 minutes, due 18 Dec. The parts, recording steps and upload checklist are in the team's video plan, kept out of the repository.
- [ ] The Airflow task graph (paper Fig. 7) is at column width, so its task names print small. A wider figure did not fit in 9 pages; recheck if space frees up.

## Open-source the code (before 18 Dec)

The code is due on 18 Dec and the paper links to the repository, so these come before the final paper. Do them in this order.

- [x] Check the git history for data files and secrets (1 Dec 2026). No call text, call ids or WRDS files were found.
- [ ] Rewrite the WRDS section of the execution plan for a public reader.
- [x] Move the SEC contact email in `config/cloud.yaml` and `config/trial.yaml` to the environment variable `SEC_CONTACT_EMAIL`, documented in SETUP.md (Step 31, 1 Dec 2026). Earlier commits still hold the old address, by the team's choice.
- [x] Add an MIT LICENSE file that says the WRDS data is not covered, so the code counts as open source (1 Dec 2026).
- [ ] The clean-machine check of SETUP.md (Step 31 item 4).
- [x] Make the repository public, with the HTML pages served by GitHub Pages (1 Dec 2026).

## Later, not now

- [ ] Update the test count in the README's AI assistance section to the current 637 (that section is kept word for word, so only with the team's OK).
- [ ] Pin the vLLM version in `notebooks/label_calls_colab.ipynb`, the one package without a pinned version.
- [ ] Delete the WRDS data from the bucket and from every laptop at the end of term, as the WRDS licence asks. The trial's public results in `results/trial/` are not WRDS data and stay.
