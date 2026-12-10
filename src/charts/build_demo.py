"""Bundle the public figures the live demo page shows into one data file.

Run with:  CAPEX_CONFIG=config/cloud.yaml python -m src.charts.build_demo

The demo page is docs/demo/index.html, a guided replay of the recorded full
run that follows one paragraph of one SEC report through the pipeline to one
answer. Like the results explorer it must open by double-clicking the file,
with no web server and no internet, so it cannot download a CSV. This script
copies everything the page needs into docs/demo/data.js, a script that only
sets one variable, window.DEMO_DATA, and the page reads that variable.

What goes in: a fixed list of public files, and nothing else.
- data_public/demo_pipeline.yaml: what went into and came out of each of
  the 7 pipeline stages and how long it took, the headline figures that are
  in the paper's text but in no result table, and the notes of the page's
  detail drawer. Each value has its source written beside it.
- data_public/airflow_cloud_run_tasks.csv: the start, end and state of the
  23 Airflow tasks of the cloud run of 26 Nov 2026, exported from Airflow's
  own database.
- data_public/demo_examples.yaml: 4 real passages from SEC reports with the
  label the language model gave each.
- results/stage_by_industry_quarter.csv: per sector and quarter, the share
  of companies at each AI stage.
- results/q2_event_coefficients.csv and q2_main.csv: the gap in operating
  margin between companies in the most and the least AI-exposed industries,
  quarter by quarter and on average after ChatGPT.
- results/q1_customer_payoff.csv and q1_profit_growth_history.csv: the
  profit growth US companies would need to pay for AI, and how fast profits
  grew in every nine-year stretch since 1947.
- results/llm_runs.csv and llm_accuracy.json: how long the labelling took,
  and how often the model and the keyword rule agreed with the reference.
- the 23 public result tables that load_bigquery.py loads into BigQuery:
  only their number of rows, for the picture of the tables on step 6.

What comes out: docs/demo/data.js. Numbers are copied as they are, with no
rounding. The page formats them and never works out a result of its own.

Two rules of the real pipeline are passed to the page as they are, so the
page can run them live in the browser on the passages it shows:
- the two patterns the Spark job uses to find AI text
  (src/spark/extract_ai_passages.py);
- the word lists of the keyword rule (src/llm/keyword_baseline.py).
This script also runs both in Python on each passage and writes what they
found next to the passage. The page compares its own result with that and
shows an error if the two differ, so a browser that reads a pattern
differently from Python cannot go unnoticed.

Checks that stop the build, with nothing written:
- any row of a table built from WRDS data covers fewer than
  MIN_FIRMS_PER_PUBLIC_CELL companies (check_group_sizes, shared with the
  explorer build);
- the output holds a WRDS company id (gvkey) or one of the pipeline's
  internal snippet ids, which start with that id (refuse_private_ids);
- a figure copied by hand into demo_pipeline.yaml disagrees with the result
  table or the Airflow export it names as its source;
- an example's quoted sentence is not in its passage word for word, or the
  keyword rule gives the shortened passage a different stage than the file
  says.
Only the full run's results are published: the script stops if CAPEX_CONFIG
names the trial config.
"""

import json
import re
from pathlib import Path

import pandas as pd
import yaml

from src.analysis.q2_event_study import EVENT_QUARTER, FIRM_COUNT_COLUMNS
from src.charts.load_bigquery import PUBLIC_TABLES
from src.charts.build_explorer import (
    ACCURACY_SCORERS, ACCURACY_SOURCE, EFFECT_COLUMNS, EVENT_COEFFICIENTS_FILE, EVENT_POINT_COLUMNS,
    FIRM_COUNT_COLUMN, LLM_ACCURACY_FILE, LLM_RUNS_FILE, MAIN_EFFECT_FILE, PAYOFF_FILE, PROFIT_HISTORY_COLUMNS,
    PROFIT_HISTORY_FILE, PROFIT_LEVELS_COLUMNS, PROFIT_LEVELS_FILE, SECTOR_STAGES_FILE, SHARE_COLUMNS,
    STAGE_COLUMNS, STAGES, check_group_sizes, check_history_matches_payoff, check_levels_cover_history, one_headline_row, public_results_folder, read_columns, read_json, rows_of,
    sector_name, with_interval,
)
from src.common.config import PROJECT_ROOT, load_config
from src.llm.build_stage_table import MIN_FIRMS_PER_PUBLIC_CELL
from src.llm.keyword_baseline import DEFAULT_STAGE, STAGE_RULES, baseline_stage
from src.llm.score_accuracy import PASS_MIN_KAPPA
from src.spark.extract_ai_passages import AI_ANYCASE, AI_CASED, CONTEXT_PARAGRAPHS

OUTPUT_PATH = PROJECT_ROOT / "docs" / "demo" / "data.js"
# The name of the variable the page reads. demo.js uses the same name.
JS_VARIABLE = "window.DEMO_DATA"

# ----------------------------------------------------------- the public inputs
PUBLIC_FOLDER = PROJECT_ROOT / "data_public"
PIPELINE_FILE = "demo_pipeline.yaml"
AIRFLOW_FILE = "airflow_cloud_run_tasks.csv"
EXAMPLES_FILE = "demo_examples.yaml"

# ---- the pipeline's stages
# What each stage record of demo_pipeline.yaml must hold. `source` and
# `airflow_tasks` are read here and not passed on as they are.
STAGE_FIELDS = ["id", "name", "tool", "rows_in", "rows_in_unit", "rows_out", "rows_out_unit", "minutes",
                "minutes_what", "source", "airflow_tasks"]
# The stages whose `minutes` are copied from another committed file. This
# script works the figure out again from that file and stops if the two
# differ by more than the rounding of one decimal place.
MINUTES_ROUNDING = 0.05
SECONDS_PER_MINUTE = 60.0
MINUTES_PER_HOUR = 60.0
# The stages timed by the Airflow run itself: their minutes are the sum of
# their tasks' durations in the Airflow export.
STAGES_TIMED_BY_AIRFLOW = ["snippets", "stage_table", "analysis"]
# The two labelling stages, and the value of the `source` column of
# llm_runs.csv that marks their rows.
LABEL_STAGE_SOURCES = {"label_sec": "sec", "label_calls": "call"}
SNIPPET_STAGE, STAGE_TABLE_STAGE = "snippets", "stage_table"

# ---- the Airflow run
AIRFLOW_COLUMNS = ["task_id", "state", "start_date", "end_date", "duration"]
# Airflow's own words for a task's end state, and the two the page shows.
AIRFLOW_STATES = {"success": "done", "skipped": "skipped"}

# ---- the examples
EXAMPLE_FIELDS = ["id", "role", "company", "form", "filed", "edgar_url", "passage", "model", "model_stage",
                  "model_use_type", "evidence", "keyword_stage", "guide_stage", "why_chosen"]
# Fields only some examples have: the neighbouring paragraphs, and a note.
EXAMPLE_OPTIONAL_FIELDS = ["paragraph_before", "paragraph_after", "note"]
# Every example must be a public SEC annual or quarterly report on EDGAR.
SEC_FORMS = {"10-K", "10-Q"}
EDGAR_PREFIX = "https://www.sec.gov/Archives/edgar/"
# The one example the page follows from the report to the label.
MAIN_EXAMPLE = "main"
FILING_FIELDS = ["example", "n_paragraphs_in_report", "n_ai_paragraphs_in_report", "first_shown", "ai_paragraph",
                 "chars"]

# ---- the adoption chart
# The last year the chart shows. 2026 is left out, as in the paper: only
# part of the year is reported, and first quarters weigh more because annual
# reports describe AI more fully, so its shares are not comparable.
LAST_COMPLETE_YEAR = 2025
ALL_SECTORS_CODE = "all"
ALL_SECTORS_NAME = "All sectors"

# ---- the two results
MARGIN_OUTCOME = "operating_margin_bounded"
CENTRAL_CASE = "central"
PAYOFF_COLUMNS = ["case", "needed_real_profit_growth", "profit_trend_real", "share_of_windows_reaching"]

# ---- ids that must never be published
# A snippet id such as 012345_2024Q1_sec_3: a 6-digit WRDS company id
# (gvkey), a quarter, the source and a counter.
UNIT_ID = re.compile(r"\b\d{6}_\d{4}Q[1-4]_(?:sec|call)_\d+\b")
# A gvkey on its own is a text of exactly 6 digits, zeros in front included.
# (A count such as 109419 is a number, not a text, so it is not caught.)
BARE_GVKEY = re.compile(r"\d{6}")
PRIVATE_KEYS = {"gvkey", "unit_id", "transcriptid", "componentorder"}


# ------------------------------------------------------------------- reading
def read_yaml(path: Path) -> dict:
    """Read one of the hand-written public files. Comments in the file are for people and are skipped."""
    return yaml.safe_load(path.read_text())


def read_airflow_tasks(path: Path) -> pd.DataFrame:
    """Read the Airflow export: one row per task with its state, start, end and seconds.

    The file starts with comment lines that say where it came from; `comment`
    tells pandas to skip them.
    """
    tasks = pd.read_csv(path, comment="#", float_precision="round_trip")
    missing = [column for column in AIRFLOW_COLUMNS if column not in tasks.columns]
    if missing:
        raise KeyError(f"{path.name} has no column {missing}; export it again from Airflow's database")
    return tasks[AIRFLOW_COLUMNS]


def require_fields(record: dict, fields: list[str], where: str) -> None:
    """Stop if a hand-written record lacks one of the fields the page needs."""
    missing = [field for field in fields if field not in record]
    if missing:
        raise KeyError(f"{where} has no {missing}")


# ------------------------------------------------------------ the Airflow run
def airflow_run(tasks: pd.DataFrame) -> dict:
    """Return the run as the page shows it: how many tasks ran or were skipped, how long it took, and each task.

    wall_seconds is the time from the first task's start to the last task's
    end, i.e. what a person waiting for the run sat through. It is not the
    sum of the tasks, since Airflow leaves a second or two between tasks.
    """
    unknown = set(tasks["state"]) - set(AIRFLOW_STATES)
    if unknown:
        raise ValueError(f"{AIRFLOW_FILE} has task state(s) {sorted(unknown)}; the demo shows a finished run only, "
                         f"where every task is one of {sorted(AIRFLOW_STATES)}")
    if tasks["task_id"].duplicated().any():
        raise ValueError(f"{AIRFLOW_FILE} lists a task twice; export one run only")
    started, ended = pd.to_datetime(tasks["start_date"]), pd.to_datetime(tasks["end_date"])
    states = tasks["state"].map(AIRFLOW_STATES)
    records = [{"task_id": task_id, "state": state, "seconds": float(seconds)}
               for task_id, state, seconds in zip(tasks["task_id"], states, tasks["duration"])]
    return {
        "n_tasks": len(tasks),
        "n_done": int((states == "done").sum()),
        "n_skipped": int((states == "skipped").sum()),
        "wall_seconds": float((ended.max() - started.min()).total_seconds()),
        "tasks": records,
    }


def stage_in_airflow(stage: dict, tasks: pd.DataFrame) -> dict:
    """Return what the Airflow run did with one stage: done or skipped, and its tasks' seconds added up.

    A stage is "skipped" when every one of its tasks was skipped and "done"
    when every one succeeded. A mix would mean the stage half ran, which the
    page has no honest way to draw, so it stops the build.
    """
    own = tasks[tasks["task_id"].isin(stage["airflow_tasks"])]
    states = set(own["state"].map(AIRFLOW_STATES))
    if len(states) != 1:
        raise ValueError(f"{PIPELINE_FILE}: the tasks of stage {stage['id']} ended in different states "
                         f"({sorted(states)}), so the stage is neither done nor skipped")
    return {"state": states.pop(), "seconds": float(own["duration"].sum()), "n_tasks": len(own)}


def check_every_task_has_one_stage(stages: list[dict], tasks: pd.DataFrame) -> None:
    """Stop unless each Airflow task is listed under exactly one stage, and no stage lists a task that never ran."""
    listed = [task for stage in stages for task in stage["airflow_tasks"]]
    twice = sorted({task for task in listed if listed.count(task) > 1})
    unlisted = sorted(set(tasks["task_id"]) - set(listed))
    unknown = sorted(set(listed) - set(tasks["task_id"]))
    if twice or unlisted or unknown:
        raise ValueError(f"{PIPELINE_FILE} and {AIRFLOW_FILE} disagree on the tasks: listed under two stages "
                         f"{twice}, under no stage {unlisted}, not in the Airflow run {unknown}")


def check_minutes(stage_id: str, written: float, worked_out: float, source: str) -> None:
    """Stop if the minutes copied by hand differ from the same figure worked out from its source file."""
    if abs(written - worked_out) > MINUTES_ROUNDING:
        raise ValueError(f"{PIPELINE_FILE}: stage {stage_id} says {written} minutes, but {source} gives "
                         f"{worked_out:.2f}; correct the file")


def pipeline_stages(stages: list[dict], tasks: pd.DataFrame, llm_runs: pd.DataFrame) -> list[dict]:
    """Return the 7 stage records for the page, after comparing each copied figure with its source file.

    Each record holds the stage's name and tool, what went in and came out,
    the minutes it took when the data was first made, and what the Airflow
    run of 26 Nov 2026 did with it (see stage_in_airflow).

    The checks:
    - every Airflow task belongs to exactly one stage;
    - the minutes of the stages timed by Airflow equal their tasks' seconds
      added up;
    - the snippets and minutes of the two labelling stages equal the rows of
      llm_runs.csv. The model that reads SEC reports ran in two ways (live
      requests, then the cheaper Batch API), so its snippets are the two
      rows added up and its minutes are those of the larger, live run;
    - the snippets the two labelling stages read add up to the snippets the
      stage before them wrote, and to the snippets the stage after them read.
    """
    for stage in stages:
        require_fields(stage, STAGE_FIELDS, f"{PIPELINE_FILE}: a stage")
    check_every_task_has_one_stage(stages, tasks)
    by_id = {stage["id"]: stage for stage in stages}
    in_airflow = {stage["id"]: stage_in_airflow(stage, tasks) for stage in stages}

    for stage_id in STAGES_TIMED_BY_AIRFLOW:
        check_minutes(stage_id, by_id[stage_id]["minutes"], in_airflow[stage_id]["seconds"] / SECONDS_PER_MINUTE,
                      AIRFLOW_FILE)
    for stage_id, source in LABEL_STAGE_SOURCES.items():
        runs = rows_of(llm_runs, "source", source, LLM_RUNS_FILE)
        n_snippets = int(runs["n_units"].sum())
        if by_id[stage_id]["rows_in"] != n_snippets or by_id[stage_id]["rows_out"] != n_snippets:
            raise ValueError(f"{PIPELINE_FILE}: stage {stage_id} does not say {n_snippets:,} snippets in and out, "
                             f"the total of its rows in {LLM_RUNS_FILE}")
        largest_run = runs.loc[runs["n_units"].idxmax()]
        check_minutes(stage_id, by_id[stage_id]["minutes"], largest_run["wall_hours"] * MINUTES_PER_HOUR, LLM_RUNS_FILE)
    n_labelled = sum(by_id[stage_id]["rows_out"] for stage_id in LABEL_STAGE_SOURCES)
    if not by_id[SNIPPET_STAGE]["rows_out"] == n_labelled == by_id[STAGE_TABLE_STAGE]["rows_in"]:
        raise ValueError(f"{PIPELINE_FILE}: the snippets cut ({by_id[SNIPPET_STAGE]['rows_out']:,}), the snippets "
                         f"labelled ({n_labelled:,}) and the snippets joined ({by_id[STAGE_TABLE_STAGE]['rows_in']:,}) "
                         "should be one number")

    shown = [field for field in STAGE_FIELDS if field not in ("source", "airflow_tasks")]
    return [{**{field: stage[field] for field in shown}, "airflow": in_airflow[stage["id"]]} for stage in stages]


# ------------------------------------------------- the two rules the page runs
def javascript_pattern(pattern: re.Pattern) -> dict:
    """Return a Python pattern as the text and flags the browser's own pattern engine takes.

    The patterns the pipeline uses are written in the part of the pattern
    language that Python and JavaScript share, so the text is passed on as it
    is and nothing is rewritten by hand. Two things would break that, and
    either stops the build: a flag other than "ignore case", and a piece of
    syntax only Python has (a named group, \\A, \\Z, or a flag set inside the
    pattern).

    One difference remains. In Python \\b and \\w count accented letters as
    letters, and in the browser they count the plain letters a to z only.
    That is why this script also writes what Python found in each passage:
    the page compares, and shows an error if the browser found something else.
    """
    extra_flags = pattern.flags & ~(re.IGNORECASE | re.UNICODE)
    if extra_flags:
        raise ValueError(f"the pattern {pattern.pattern!r} uses a flag the page cannot copy ({re.RegexFlag(extra_flags)!r})")
    python_only = re.search(r"\(\?P|\\A|\\Z|\(\?[aiLmsux]+[):-]|\(\?#", pattern.pattern)
    if python_only:
        raise ValueError(f"the pattern {pattern.pattern!r} uses {python_only.group()!r}, which a browser does not read")
    return {"source": pattern.pattern, "flags": "i" if pattern.flags & re.IGNORECASE else ""}


def pipeline_rules() -> dict:
    """Return the Spark job's AI patterns and the keyword rule's word lists, ready for the browser.

    ai_terms: a paragraph "mentions AI" when either pattern is found in it.
    keyword_rule: the rules in the order they are tried. The first whose
    words are found gives the stage, and default_stage is given when none is.
    """
    return {
        "ai_terms": [javascript_pattern(AI_CASED), javascript_pattern(AI_ANYCASE)],
        "context_paragraphs": CONTEXT_PARAGRAPHS,
        "keyword_rule": [{"stage": stage, **javascript_pattern(words)} for stage, words in STAGE_RULES],
        "default_stage": DEFAULT_STAGE,
    }


def ai_terms_found(text: str) -> list[dict]:
    """Return every AI term the Spark job's two patterns find in the text, in reading order.

    Each term is its start, its end (the position after its last character)
    and the matched words. Positions count characters from 0.
    """
    found = [{"start": match.start(), "end": match.end(), "text": match.group()}
             for pattern in (AI_CASED, AI_ANYCASE) for match in pattern.finditer(text)]
    return sorted(found, key=lambda term: term["start"])


def keyword_words_found(text: str) -> list[dict]:
    """Return every word of the keyword rule found in the text, with the stage its rule gives, in reading order."""
    found = [{"start": match.start(), "end": match.end(), "text": match.group(), "stage": stage}
             for stage, words in STAGE_RULES for match in words.finditer(text)]
    return sorted(found, key=lambda word: word["start"])


# -------------------------------------------------------------- the examples
def example_passages(examples: list[dict]) -> list[dict]:
    """Return the hand-picked SEC passages for the page, each checked and with what the two rules find in it.

    Per example the page gets the company, the form, the filing date, the
    EDGAR link, the shortened passage, the model's stage, type of use and
    evidence sentence, the keyword rule's stage, the labelling guide's stage, and:
    - ai_terms: what the Spark patterns find in the passage (ai_terms_found);
    - keyword_words: what the keyword rule finds (keyword_words_found);
    - evidence_start: where the evidence sentence starts in the passage, or
      None when the model quoted none (the stage `none` has no evidence).

    Checks that stop the build:
    - the example is not an SEC annual or quarterly report on EDGAR. Only SEC
      text is public; earnings-call text is licensed and never shown;
    - the Spark patterns find no AI term in the shortened passage, so the
      page would show a passage the pipeline could not have kept;
    - the evidence sentence is not in the passage word for word;
    - the model's stage is not the stage the labelling guide gives the
      passage, since the page presents the model's label as the right one;
    - the keyword rule, run here on the shortened passage, gives a different
      stage than the file records for the whole passage.
    """
    ids = [example.get("id") for example in examples]
    if len(set(ids)) != len(ids) or MAIN_EXAMPLE not in ids:
        raise ValueError(f"{EXAMPLES_FILE}: each example needs its own id, and one must be {MAIN_EXAMPLE!r}; found {ids}")
    records = []
    for example in examples:
        where = f"{EXAMPLES_FILE}: example {example.get('id')}"
        require_fields(example, EXAMPLE_FIELDS, where)
        if example["form"] not in SEC_FORMS or not example["edgar_url"].startswith(EDGAR_PREFIX):
            raise ValueError(f"{where} is not an SEC {sorted(SEC_FORMS)} report with a link under {EDGAR_PREFIX}; "
                             "only SEC text may be shown")
        if example["model_stage"] not in STAGES or example["keyword_stage"] not in STAGES:
            raise ValueError(f"{where} has a stage that is not one of {STAGES}")
        if example["model_stage"] != example["guide_stage"]:
            raise ValueError(f"{where}: the model says {example['model_stage']!r} but the labelling guide says "
                             f"{example['guide_stage']!r}; the page presents the model's label as the right one, "
                             "so pick another passage")
        passage, evidence = example["passage"], example["evidence"]
        terms = ai_terms_found(passage)
        if not terms:
            raise ValueError(f"{where}: the Spark patterns find no AI term in the shortened passage")
        if evidence and evidence not in passage:
            raise ValueError(f"{where}: the evidence sentence is not in the passage word for word")
        if baseline_stage(passage) != example["keyword_stage"]:
            raise ValueError(f"{where}: the keyword rule gives the shortened passage {baseline_stage(passage)!r}, "
                             f"but the file records {example['keyword_stage']!r} for the whole passage; "
                             "shorten it so the word that decided stays in")
        records.append({
            **{field: example[field] for field in EXAMPLE_FIELDS},
            **{field: example[field] for field in EXAMPLE_OPTIONAL_FIELDS if field in example},
            "ai_terms": terms,
            "keyword_words": keyword_words_found(passage),
            "evidence_start": passage.index(evidence) if evidence else None,
        })
    return records


def filing_paragraphs(filing: dict, example_ids: list[str]) -> dict:
    """Return the paragraph lengths of the main example's report around its AI paragraph, for the page to draw.

    ai_position is where the AI paragraph sits in `chars`, counting from 0.
    """
    require_fields(filing, FILING_FIELDS, f"{EXAMPLES_FILE}: filing_paragraphs")
    if filing["example"] not in example_ids:
        raise ValueError(f"{EXAMPLES_FILE}: filing_paragraphs is for example {filing['example']!r}, which is not listed")
    ai_position = filing["ai_paragraph"] - filing["first_shown"]
    if not CONTEXT_PARAGRAPHS <= ai_position < len(filing["chars"]) - CONTEXT_PARAGRAPHS:
        raise ValueError(f"{EXAMPLES_FILE}: filing_paragraphs does not show the AI paragraph with its "
                         f"{CONTEXT_PARAGRAPHS} neighbour(s) on each side")
    return {**{field: filing[field] for field in FILING_FIELDS}, "ai_position": ai_position}


# --------------------------------------------------------- the adoption chart
def complete_years(quarters: list[dict]) -> list[dict]:
    """Keep the quarters up to the end of LAST_COMPLETE_YEAR (see the note at that constant)."""
    return [quarter for quarter in quarters if int(str(quarter["quarter"])[:4]) <= LAST_COMPLETE_YEAR]


def all_sectors(stages: pd.DataFrame) -> list[dict]:
    """Return the quarterly stage shares of every published sector taken together, oldest quarter first.

    The sector table holds shares, so each share is turned back into a
    number of companies (share x companies), the numbers are added up over
    the sectors, and the total is divided by all the companies. A sector with
    fewer than 5 companies in a quarter is not in the table, so these totals
    cover slightly fewer companies than the private table the paper's yearly
    shares come from.
    """
    counts = stages[SHARE_COLUMNS].multiply(stages[FIRM_COUNT_COLUMN], axis="index")
    totals = counts.assign(quarter=stages["quarter"], n_firms=stages[FIRM_COUNT_COLUMN]).groupby("quarter").sum()
    shares = totals[SHARE_COLUMNS].divide(totals[FIRM_COUNT_COLUMN], axis="index")
    table = shares.assign(n_firms=totals[FIRM_COUNT_COLUMN].astype(int)).reset_index().sort_values("quarter")
    return table[STAGE_COLUMNS].to_dict("records")


def adoption(stages: pd.DataFrame) -> dict:
    """Return what the adoption chart draws: all sectors together first, then each sector in code order.

    Each entry has a code, a plain name and its quarters up to the end of
    LAST_COMPLETE_YEAR. The sector picker on the page lists these entries.
    """
    check_group_sizes(stages, SECTOR_STAGES_FILE)
    by_code = stages.assign(sector=stages["sector"].astype(str)).groupby("sector")
    sectors = [{"code": code, "name": sector_name(code),
                "quarters": complete_years(rows.sort_values("quarter")[STAGE_COLUMNS].to_dict("records"))}
               for code, rows in by_code]
    everyone = {"code": ALL_SECTORS_CODE, "name": ALL_SECTORS_NAME, "quarters": complete_years(all_sectors(stages))}
    return {"stages": STAGES, "last_year": LAST_COMPLETE_YEAR, "event_quarter": str(EVENT_QUARTER),
            "series": [everyone, *sectors]}


# ------------------------------------------------------------ the two results
def margin_gap(coefficients: pd.DataFrame, main: pd.DataFrame) -> dict:
    """Return the operating-margin gap between the most and the least AI-exposed companies.

    points: the gap in each quarter around ChatGPT with its 95% interval.
    Quarter k = 0 is the quarter ChatGPT came out, and each point also gets
    its calendar quarter in words ("2023Q1") so the page need not count.
    main: the average gap after ChatGPT against before, with its 95%
    interval (worked out as the explorer and the paper's charts do, see
    with_interval), its wild cluster bootstrap p-value and the smallest
    effect the data could detect.
    """
    check_group_sizes(coefficients, EVENT_COEFFICIENTS_FILE, tuple(FIRM_COUNT_COLUMNS))
    check_group_sizes(main, MAIN_EFFECT_FILE, tuple(FIRM_COUNT_COLUMNS))
    points = rows_of(coefficients, "outcome", MARGIN_OUTCOME, EVENT_COEFFICIENTS_FILE).sort_values("k")
    points = points.assign(quarter=[str(EVENT_QUARTER + int(k)) for k in points["k"]])
    main_rows = with_interval(rows_of(main, "outcome", MARGIN_OUTCOME, MAIN_EFFECT_FILE))
    if len(main_rows) != 1:
        raise ValueError(f"{MAIN_EFFECT_FILE} has {len(main_rows)} rows for {MARGIN_OUTCOME}, expected one")
    return {
        "event_quarter": str(EVENT_QUARTER),
        "points": points[["quarter", *EVENT_POINT_COLUMNS]].to_dict("records"),
        "main": main_rows[["effect", "ci_low", "ci_high", "p_wild", "mde", *FIRM_COUNT_COLUMNS]].iloc[0].to_dict(),
    }


def customer_payoff(payoff: pd.DataFrame, history: pd.DataFrame, levels: pd.DataFrame) -> dict:
    """Return the paper's central case of what US companies must earn, next to what they have earned before.

    needed: the real profit growth a year the central case needs to 2035.
    usual: the real profit growth a year from 1995 to 2025.
    n_stretches and n_reaching: how many nine-year stretches since 1947 the
    history file holds, and in how many of them profits grew at least as fast
    as needed. The count is made here from the history file, and
    check_history_matches_payoff stops the build if the payoff file's own
    share disagrees with it.
    levels: yearly US corporate profits, so the slide can say that the fast
    stretches started from a dip and whether the latest year is a record.
    """
    check_history_matches_payoff(payoff, history)
    check_levels_cover_history(levels, history)
    central = one_headline_row(payoff, CENTRAL_CASE)
    reaching = history["real_growth"] >= central["needed_real_profit_growth"]
    best = history.loc[history["real_growth"].idxmax()]
    return {
        "needed": float(central["needed_real_profit_growth"]),
        "usual": float(central["profit_trend_real"]),
        "n_stretches": len(history),
        "n_reaching": int(reaching.sum()),
        "best": {"growth": float(best["real_growth"]), "start_year": int(best["start_year"]),
                 "end_year": int(best["end_year"])},
        "stretches": history.sort_values("start_year").to_dict("records"),
        "levels": levels.sort_values("year").to_dict("records"),
    }


def label_accuracy(accuracy: dict) -> dict:
    """Return how often the model and the keyword rule agreed with the reference labels on the blind test.

    kappa is Cohen's kappa, agreement beyond what chance would give.
    kappa_bar is the level the project's plan asked the model to reach, and
    passes says whether it did.
    """
    if ACCURACY_SOURCE not in accuracy:
        raise KeyError(f"{LLM_ACCURACY_FILE} has no scores for {ACCURACY_SOURCE}; rerun the label accuracy check")
    scores = accuracy[ACCURACY_SOURCE]
    return {
        "n_snippets": scores["n_units"],
        "kappa_bar": PASS_MIN_KAPPA,
        "passes": scores["passes"],
        **{name: {"accuracy": scores[key]["accuracy"], "kappa": scores[key]["kappa"]}
           for name, key in ACCURACY_SCORERS.items()},
    }


# --------------------------------------------------------- the result tables
# The page shows the 23 public result tables as a picture (step 6): one tile
# per table, grouped by what the table answers, with a plain name and its
# number of rows. The list of tables is load_bigquery.PUBLIC_TABLES, the
# same list that is loaded into BigQuery, so the picture can never show a
# table BigQuery does not hold, or miss one.
#
# File names such as q2_event_coefficients mean nothing to the room, so each
# table gets a plain name here. A group is a list of (file name, plain name).
RESULT_TABLE_GROUPS = [
    ("Question 1, the payoff", [
        ("q1_customer_payoff", "AI revenue each case needs"),
        ("q1_required_path", "Revenue path to 2035"),
        ("q1_profit_growth_history", "Profit growth, nine-year stretches"),
        ("q1_profit_levels", "US profits each year"),
        ("q1_profits_and_prices", "Profits against share prices"),
        ("q1_productivity_history", "Past productivity growth"),
        ("q1_base_rate", "How often firms grew that fast"),
        ("q1_base_rate_exceedance", "Firms reaching each growth rate"),
        ("q1_base_rate_level", "Sales of the largest firms"),
    ]),
    ("Question 2, use and margins", [
        ("stage_by_industry_quarter", "AI stages by sector and quarter"),
        ("q2_adoption", "AI stages, exposed against not"),
        ("q2_hype_gap", "Talk against use, by sector"),
        ("q2_event_coefficients", "Margin gap by quarter"),
        ("q2_main", "The main margin result"),
        ("q2_robustness", "Margin result, other versions"),
        ("q2_usage", "Users against non-users"),
        ("q2_usage_association", "Use and revenue per employee"),
        ("q2_usage_checks", "Checks on that link"),
    ]),
    ("Question 3, lenders", [
        ("q3_reactions", "Price reactions to capex"),
    ]),
    ("The run itself", [
        ("spark_scaling", "Spark speed test"),
        ("spark_scaling_prices", "Google's prices for the test"),
        ("llm_runs", "Labelling speed and cost"),
    ]),
    ("The paper", [
        ("paper_stats", "Every test in the paper"),
    ]),
]


# The result files this page draws from (read in main below). Their tiles are
# marked `in_demo`, so the picture can say which tables the coming charts use.
DEMO_RESULT_FILES = {SECTOR_STAGES_FILE, EVENT_COEFFICIENTS_FILE, MAIN_EFFECT_FILE, PAYOFF_FILE,
                     PROFIT_HISTORY_FILE, PROFIT_LEVELS_FILE, LLM_RUNS_FILE}


def result_tables(folder: Path) -> list[dict]:
    """Return the public result tables in their groups, each with its plain name and row count.

    Stops if the groups above and PUBLIC_TABLES disagree, so a table added to
    BigQuery later cannot be left off the picture without anyone noticing.
    """
    named = [file_name for _, tables in RESULT_TABLE_GROUPS for file_name, _ in tables]
    if sorted(named) != sorted(PUBLIC_TABLES) or len(named) != len(set(named)):
        raise ValueError("RESULT_TABLE_GROUPS must name every table of load_bigquery.PUBLIC_TABLES exactly once")
    groups = []
    for group_name, tables in RESULT_TABLE_GROUPS:
        # len() of the read table counts data rows only, not the header line.
        rows = [{"file": file_name, "name": plain, "rows": len(pd.read_csv(folder / f"{file_name}.csv")),
                 "in_demo": f"{file_name}.csv" in DEMO_RESULT_FILES}
                for file_name, plain in tables]
        groups.append({"name": group_name, "tables": rows})
    return groups


# ------------------------------------------------------------- the last check
def refuse_private_ids(value: object, where: str = "the demo data") -> None:
    """Stop if the data holds a WRDS company id or one of the pipeline's snippet ids.

    The WRDS company id (gvkey) is licensed data, and a snippet id starts
    with it, so neither may be published. The function walks through every
    dictionary, list and text of the data and stops at:
    - a key named like an id column (gvkey, unit_id and the call ids);
    - a text that contains a snippet id;
    - a text that is exactly 6 digits, which is how a gvkey is written.
    Every example of the page is found by its SEC accession number instead,
    which is public.
    """
    if isinstance(value, dict):
        for key, item in value.items():
            if str(key).lower() in PRIVATE_KEYS:
                raise ValueError(f"{where} has a field named {key!r}, an internal id; nothing was written")
            refuse_private_ids(item, f"{where}.{key}")
    elif isinstance(value, (list, tuple)):
        for position, item in enumerate(value):
            refuse_private_ids(item, f"{where}[{position}]")
    elif isinstance(value, str):
        if UNIT_ID.search(value) or BARE_GVKEY.fullmatch(value.strip()):
            raise ValueError(f"{where} holds a snippet id or a WRDS company id; nothing was written")


# ------------------------------------------------------------------- writing
def build_data(pipeline: dict, tasks: pd.DataFrame, examples: dict, *, stages: pd.DataFrame,
               coefficients: pd.DataFrame, main_effects: pd.DataFrame, payoff: pd.DataFrame, history: pd.DataFrame,
               levels: pd.DataFrame, llm_runs: pd.DataFrame, accuracy: dict, tables: list[dict]) -> dict:
    """Check every input and return everything the page needs as one plain dictionary."""
    passages = example_passages(examples["examples"])
    data = {
        "min_firms": MIN_FIRMS_PER_PUBLIC_CELL,
        "facts": {name: fact["value"] for name, fact in pipeline["facts"].items()},
        "notes": {str(step): [note["text"] for note in notes] for step, notes in pipeline["notes"].items()},
        "stages": pipeline_stages(pipeline["stages"], tasks, llm_runs),
        "run": airflow_run(tasks),
        "rules": pipeline_rules(),
        "examples": passages,
        "filing": filing_paragraphs(examples["filing_paragraphs"], [passage["id"] for passage in passages]),
        "accuracy": label_accuracy(accuracy),
        "adoption": adoption(stages),
        "margin": margin_gap(coefficients, main_effects),
        "payoff": customer_payoff(payoff, history, levels),
        "result_tables": tables,
    }
    refuse_private_ids(data)
    return data


def as_javascript(data: dict) -> str:
    """Return the text of data.js: one statement that sets the page's variable to the data.

    JSON is also valid JavaScript. allow_nan=False makes an empty cell (NaN)
    stop the build, since the page would show it as a blank or a zero.
    ensure_ascii=False keeps the passages' own quotation marks readable in
    the file; the page declares UTF-8, so the browser reads them correctly.
    """
    header = ("// Written by `python -m src.charts.build_demo` from the public files in data_public/ and results/.\n"
              "// Do not edit by hand: rerun the script instead.\n")
    return f"{header}{JS_VARIABLE} = {json.dumps(data, indent=1, allow_nan=False, ensure_ascii=False)};\n"


def main() -> None:
    folder = public_results_folder(load_config())
    data = build_data(
        read_yaml(PUBLIC_FOLDER / PIPELINE_FILE),
        read_airflow_tasks(PUBLIC_FOLDER / AIRFLOW_FILE),
        read_yaml(PUBLIC_FOLDER / EXAMPLES_FILE),
        stages=read_columns(folder, SECTOR_STAGES_FILE, ["sector", *STAGE_COLUMNS]),
        coefficients=read_columns(folder, EVENT_COEFFICIENTS_FILE, ["outcome", *EVENT_POINT_COLUMNS]),
        main_effects=read_columns(folder, MAIN_EFFECT_FILE, [*EFFECT_COLUMNS, "mde"]),
        payoff=read_columns(folder, PAYOFF_FILE, PAYOFF_COLUMNS),
        history=read_columns(folder, PROFIT_HISTORY_FILE, PROFIT_HISTORY_COLUMNS),
        levels=read_columns(folder, PROFIT_LEVELS_FILE, PROFIT_LEVELS_COLUMNS),
        llm_runs=read_columns(folder, LLM_RUNS_FILE, ["config", "source", "n_units", "wall_hours"]),
        accuracy=read_json(folder, LLM_ACCURACY_FILE),
        tables=result_tables(folder),
    )
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(as_javascript(data), encoding="utf-8")
    run = data["run"]
    print(f"wrote {OUTPUT_PATH.relative_to(PROJECT_ROOT)}: {len(data['stages'])} stages, {run['n_tasks']} Airflow tasks "
          f"({run['n_done']} done, {run['n_skipped']} skipped, {run['wall_seconds'] / SECONDS_PER_MINUTE:.0f} minutes), "
          f"{len(data['examples'])} SEC passages, {len(data['adoption']['series'])} adoption series, "
          f"{len(data['margin']['points'])} quarters of the margin gap, {data['payoff']['n_stretches']} past stretches")


if __name__ == "__main__":
    main()
