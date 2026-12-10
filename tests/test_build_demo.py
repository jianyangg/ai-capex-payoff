"""Checks of the demo page's data file on small made-up inputs (no result or label files are read).

The last test is the one exception: it builds from the committed public
files, so a hand edit that breaks one of them is caught here and not in
front of an audience.
"""

import copy
import json
import re

import pandas as pd
import pytest

from src.charts.build_demo import (
    AIRFLOW_FILE, EXAMPLES_FILE, JS_VARIABLE, LAST_COMPLETE_YEAR, PIPELINE_FILE, PUBLIC_FOLDER, adoption, airflow_run,
    ai_terms_found, all_sectors, as_javascript, build_data, customer_payoff, example_passages, filing_paragraphs,
    javascript_pattern, keyword_words_found, margin_gap, pipeline_rules, pipeline_stages, read_airflow_tasks,
    read_yaml, refuse_private_ids, result_tables,
)
from src.charts.load_bigquery import PUBLIC_TABLES
from src.common.config import PROJECT_ROOT
from src.llm.build_stage_table import MIN_FIRMS_PER_PUBLIC_CELL
from src.llm.keyword_baseline import USING_WORDS
from src.spark.extract_ai_passages import AI_CASED


# ------------------------------------------------------------ made-up inputs
def tasks_table() -> pd.DataFrame:
    """Six Airflow tasks: one skipped download, then five that ran (60, 120, 5, 30 and 6 seconds)."""
    return pd.DataFrame({
        "task_id": ["fetch", "cut", "label_a", "label_b", "join", "answer"],
        "state": ["skipped", "success", "success", "success", "success", "success"],
        "start_date": ["2026-11-26 10:00:00", "2026-11-26 10:00:02", "2026-11-26 10:01:03", "2026-11-26 10:03:04",
                       "2026-11-26 10:03:10", "2026-11-26 10:03:41"],
        "end_date": ["2026-11-26 10:00:01", "2026-11-26 10:01:02", "2026-11-26 10:03:03", "2026-11-26 10:03:09",
                     "2026-11-26 10:03:40", "2026-11-26 10:03:47"],
        "duration": [1.0, 60.0, 120.0, 5.0, 30.0, 6.0],
    })


def stage(stage_id: str, rows_in: int, rows_out: int, minutes: float, tasks: list[str]) -> dict:
    return {"id": stage_id, "name": stage_id, "tool": "a tool", "rows_in": rows_in, "rows_in_unit": "things",
            "rows_out": rows_out, "rows_out_unit": "things", "minutes": minutes, "minutes_what": "a run",
            "source": "made up", "airflow_tasks": tasks}


def stages_list() -> list[dict]:
    """The real stage ids build_demo checks by name, on made-up numbers that agree with tasks_table and llm_runs."""
    return [
        stage("download", 10, 10, 5.0, ["fetch"]),
        stage("snippets", 12, 9, 1.0, ["cut"]),          # the task `cut` ran 60 seconds
        stage("label_sec", 6, 6, 90.0, ["label_a"]),      # 1.5 hours in llm_runs
        stage("label_calls", 3, 3, 30.0, ["label_b"]),    # 0.5 hours in llm_runs
        stage("stage_table", 9, 4, 0.5, ["join"]),        # the task `join` ran 30 seconds
        stage("analysis", 4, 2, 0.1, ["answer"]),         # the task `answer` ran 6 seconds
    ]


LLM_RUNS = pd.DataFrame({"config": ["live", "batch", "gpu"], "source": ["sec", "sec", "call"],
                         "n_units": [5, 1, 3], "wall_hours": [1.5, 20.0, 0.5]})


def example(**changes: object) -> dict:
    """One made-up SEC example the checks accept; `changes` replaces single fields."""
    passage = "We launched a new store. We are testing AI in our warehouses."
    record = {"id": "main", "role": "the example", "company": "Example Co", "form": "10-K", "filed": "2024-02-01",
              "edgar_url": "https://www.sec.gov/Archives/edgar/data/1/0000000001-24-000001.txt", "passage": passage,
              "model": "a-model", "model_stage": "testing", "model_use_type": "internal",
              "evidence": "We are testing AI in our warehouses.", "keyword_stage": "using", "guide_stage": "testing",
              "why_chosen": "made up"}
    return {**record, **changes}


def sector_rows(sector: int, n_firms: list[int], share_using: float = 0.1) -> pd.DataFrame:
    """One row per firm count for one sector, for the quarters from 2025 Q3 on."""
    quarters = [str(quarter) for quarter in pd.period_range("2025Q3", periods=len(n_firms), freq="Q")]
    return pd.DataFrame({"sector": sector, "quarter": quarters, "share_none": 0.9 - share_using - 0.2,
                         "share_talks": 0.2, "share_testing": 0.1, "share_using": share_using, "n_firms": n_firms})


def coefficient_rows(n_firms_low: int = 60) -> pd.DataFrame:
    return pd.DataFrame({"outcome": "operating_margin_bounded", "k": [-1, 0, 1], "beta": [0.0, 0.01, 0.02],
                         "ci_low": [-0.01, 0.0, 0.01], "ci_high": [0.01, 0.02, 0.03], "n_firms_high": 50,
                         "n_firms_low": n_firms_low})


MAIN_EFFECT = pd.DataFrame({"outcome": ["operating_margin_bounded"], "variant": ["main"], "effect": [0.02],
                            "se": [0.01], "p_wild": [0.2], "n_clusters": [30], "n_firms_high": [50],
                            "n_firms_low": [60], "mde": [0.03]})
HISTORY = pd.DataFrame({"start_year": [1947, 1948, 1949], "end_year": [1956, 1957, 1958],
                        "real_growth": [0.02, 0.07, 0.04]})
# The central case needs 6% a year, which one of the three made-up stretches reached.
# Nominal profits from 1946, the year before the first made-up stretch starts.
LEVELS = pd.DataFrame({"year": [1946, 1947, 1948, 1949], "profits_busd": [10.0, 9.0, 11.0, 12.0]})
PAYOFF = pd.DataFrame({"case": ["central"], "needed_real_profit_growth": [0.06], "profit_trend_real": [0.03],
                       "share_of_windows_reaching": [1 / 3]})


# ------------------------------------------------------------ the Airflow run
def test_airflow_run_counts_states_and_times_the_run_from_first_start_to_last_end():
    run = airflow_run(tasks_table())
    assert (run["n_tasks"], run["n_done"], run["n_skipped"]) == (6, 5, 1)
    assert run["wall_seconds"] == 227.0  # 10:00:00 to 10:03:47
    assert run["tasks"][0] == {"task_id": "fetch", "state": "skipped", "seconds": 1.0}


def test_airflow_run_refuses_a_run_that_did_not_finish_cleanly():
    tasks = tasks_table()
    tasks.loc[1, "state"] = "failed"
    with pytest.raises(ValueError, match="failed"):
        airflow_run(tasks)


# ---------------------------------------------------------------- the stages
def test_pipeline_stages_give_each_stage_its_airflow_state_and_drop_the_source_notes():
    stages = pipeline_stages(stages_list(), tasks_table(), LLM_RUNS)
    by_id = {record["id"]: record for record in stages}
    assert by_id["download"]["airflow"] == {"state": "skipped", "seconds": 1.0, "n_tasks": 1}
    assert by_id["snippets"]["airflow"]["state"] == "done"
    assert "source" not in by_id["download"] and "airflow_tasks" not in by_id["download"]


def test_pipeline_stages_stop_when_copied_minutes_disagree_with_the_airflow_export():
    stages = stages_list()
    stages[1]["minutes"] = 2.0  # the task ran 60 seconds, i.e. 1 minute
    with pytest.raises(ValueError, match="snippets says 2.0 minutes"):
        pipeline_stages(stages, tasks_table(), LLM_RUNS)


def test_pipeline_stages_stop_when_a_labelling_count_disagrees_with_llm_runs():
    stages = stages_list()
    stages[2]["rows_in"] = stages[2]["rows_out"] = 7  # llm_runs has 5 + 1 SEC snippets
    with pytest.raises(ValueError, match="label_sec does not say 6 snippets"):
        pipeline_stages(stages, tasks_table(), LLM_RUNS)


def test_pipeline_stages_stop_when_a_task_belongs_to_no_stage():
    stages = stages_list()
    stages[4]["airflow_tasks"] = []
    with pytest.raises(ValueError, match="under no stage \\['join'\\]"):
        pipeline_stages(stages, tasks_table(), LLM_RUNS)


# ----------------------------------------------------- the rules run in the page
def test_javascript_pattern_passes_the_pipeline_patterns_on_unchanged():
    assert javascript_pattern(AI_CASED) == {"source": AI_CASED.pattern, "flags": ""}
    assert javascript_pattern(USING_WORDS) == {"source": USING_WORDS.pattern, "flags": "i"}
    rules = pipeline_rules()
    assert [rule["stage"] for rule in rules["keyword_rule"]] == ["using", "testing"]
    assert rules["default_stage"] == "talks"


def test_javascript_pattern_refuses_what_a_browser_reads_differently():
    with pytest.raises(ValueError, match="browser does not read"):
        javascript_pattern(re.compile(r"(?P<term>AI)"))
    with pytest.raises(ValueError, match="flag"):
        javascript_pattern(re.compile(r"AI", re.DOTALL))


def test_rules_report_what_they_find_in_reading_order():
    text = "We launched a pilot of machine learning and AI."
    assert [term["text"] for term in ai_terms_found(text)] == ["machine learning", "AI"]
    assert [(word["text"], word["stage"]) for word in keyword_words_found(text)] == [("launched", "using"),
                                                                                  ("pilot", "testing")]
    first = ai_terms_found(text)[0]
    assert text[first["start"]:first["end"]] == "machine learning"


# -------------------------------------------------------------- the examples
def test_example_passages_add_what_the_rules_find_and_where_the_evidence_starts():
    record = example_passages([example()])[0]
    assert [term["text"] for term in record["ai_terms"]] == ["AI"]
    assert [word["text"] for word in record["keyword_words"]] == ["launched", "testing"]
    assert record["passage"][record["evidence_start"]:].startswith("We are testing AI")


def test_example_passages_refuse_text_that_is_not_an_sec_report():
    with pytest.raises(ValueError, match="only SEC text may be shown"):
        example_passages([example(form="earnings call")])
    with pytest.raises(ValueError, match="only SEC text may be shown"):
        example_passages([example(edgar_url="https://example.com/transcript")])


def test_example_passages_refuse_evidence_that_is_not_in_the_passage():
    with pytest.raises(ValueError, match="not in the passage word for word"):
        example_passages([example(evidence="We test AI in warehouses.")])


def test_example_passages_refuse_a_keyword_stage_the_shortened_passage_does_not_give():
    with pytest.raises(ValueError, match="keyword rule gives the shortened passage 'using'"):
        example_passages([example(keyword_stage="talks")])


def test_example_passages_refuse_a_model_label_the_guide_disagrees_with():
    with pytest.raises(ValueError, match="labelling guide says 'using'"):
        example_passages([example(guide_stage="using")])


def test_example_passages_refuse_a_passage_the_spark_job_could_not_have_kept():
    passage = "We launched a new store."
    with pytest.raises(ValueError, match="no AI term"):
        example_passages([example(passage=passage, evidence=passage)])


def test_filing_paragraphs_need_the_ai_paragraph_with_a_neighbour_on_each_side():
    filing = {"example": "main", "n_paragraphs_in_report": 100, "n_ai_paragraphs_in_report": 1, "first_shown": 10,
              "ai_paragraph": 12, "chars": [50, 60, 70, 80]}
    assert filing_paragraphs(filing, ["main"])["ai_position"] == 2
    with pytest.raises(ValueError, match="neighbour"):
        filing_paragraphs({**filing, "ai_paragraph": 13}, ["main"])  # the last one shown: no neighbour after it


# ------------------------------------------------------------------ adoption
def test_all_sectors_weighs_each_sector_by_its_companies():
    stages = pd.concat([sector_rows(21, [10], share_using=0.1), sector_rows(51, [30], share_using=0.5)])
    together = all_sectors(stages)
    assert together[0]["n_firms"] == 40
    assert together[0]["share_using"] == pytest.approx((10 * 0.1 + 30 * 0.5) / 40)


def test_adoption_puts_all_sectors_first_and_leaves_out_the_incomplete_year():
    stages = pd.concat([sector_rows(21, [10, 10, 10]), sector_rows(51, [30, 30, 30])])  # 2025 Q3, Q4 and 2026 Q1
    result = adoption(stages)
    assert [series["code"] for series in result["series"]] == ["all", "21", "51"]
    for series in result["series"]:
        assert [quarter["quarter"] for quarter in series["quarters"]] == ["2025Q3", "2025Q4"]
    assert result["last_year"] == LAST_COMPLETE_YEAR


def test_adoption_refuses_a_sector_with_too_few_companies():
    stages = pd.concat([sector_rows(21, [10]), sector_rows(51, [MIN_FIRMS_PER_PUBLIC_CELL - 1])])
    with pytest.raises(ValueError, match="fewer than"):
        adoption(stages)


# ------------------------------------------------------------ the two results
def test_margin_gap_names_each_quarter_and_adds_the_interval():
    gap = margin_gap(coefficient_rows(), MAIN_EFFECT)
    assert [point["quarter"] for point in gap["points"]] == ["2022Q3", "2022Q4", "2023Q1"]
    assert gap["main"]["ci_low"] < gap["main"]["effect"] < gap["main"]["ci_high"]


def test_margin_gap_refuses_a_group_with_too_few_companies():
    with pytest.raises(ValueError, match="fewer than"):
        margin_gap(coefficient_rows(n_firms_low=MIN_FIRMS_PER_PUBLIC_CELL - 1), MAIN_EFFECT)


def test_customer_payoff_counts_the_stretches_that_grew_fast_enough():
    result = customer_payoff(PAYOFF, HISTORY, LEVELS)
    assert (result["n_reaching"], result["n_stretches"]) == (1, 3)
    assert [row["year"] for row in result["levels"]] == [1946, 1947, 1948, 1949]
    assert result["best"] == {"growth": 0.07, "start_year": 1948, "end_year": 1957}


def test_customer_payoff_stops_when_the_two_files_disagree():
    with pytest.raises(ValueError, match="disagree"):
        customer_payoff(PAYOFF.assign(share_of_windows_reaching=2 / 3), HISTORY, LEVELS)


def test_customer_payoff_stops_when_a_year_before_a_stretch_is_missing():
    with pytest.raises(ValueError, match="no profits for \\[1946\\]"):
        customer_payoff(PAYOFF, HISTORY, LEVELS[LEVELS["year"] != 1946])


# ------------------------------------------------------------ ids are refused
@pytest.mark.parametrize("bad", [
    {"examples": [{"note": "see 006136_2024Q1_sec_3"}]},      # a snippet id inside a text
    {"examples": [{"id": "012141_2024Q3_call_0"}]},
    {"company": {"gvkey": 1}},                                 # a field named like the id column
    {"examples": [{"unit_id": "x"}]},
    {"firm": "012141"},                                        # a bare WRDS company id
])
def test_refuse_private_ids_stops_on_a_unit_id_or_gvkey(bad):
    with pytest.raises(ValueError, match="nothing was written"):
        refuse_private_ids(bad)


def test_refuse_private_ids_lets_counts_dates_and_sec_links_through():
    refuse_private_ids({"snippets": 109419, "filed": "2021-02-25", "quarter": "2024Q1",
                        "url": "https://www.sec.gov/Archives/edgar/data/1701605/0001701605-21-000026.txt"})


# --------------------------------------------------------- the committed files
def committed_inputs() -> dict:
    """Everything build_data needs: the three committed public files, and made-up result tables."""
    return {
        "pipeline": read_yaml(PUBLIC_FOLDER / PIPELINE_FILE),
        "tasks": read_airflow_tasks(PUBLIC_FOLDER / AIRFLOW_FILE),
        "examples": read_yaml(PUBLIC_FOLDER / EXAMPLES_FILE),
    }


def real_llm_runs() -> pd.DataFrame:
    """The labelling rows the committed pipeline file was copied from (results/llm_runs.csv, a public table)."""
    return pd.read_csv(PROJECT_ROOT / "results" / "llm_runs.csv")[["config", "source", "n_units", "wall_hours"]]


# The tables picture only passes the groups through, so a one-table stand-in is enough here.
TABLES = [{"name": "Question 2, use and margins", "tables": [{"file": "q2_main", "name": "The main margin result", "rows": 3, "in_demo": True}]}]


def build_from_committed(**changes: object) -> dict:
    inputs = {**committed_inputs(), **changes}
    accuracy = {"sec": {"n_units": 250, "passes": False, "llm_vs_human": {"accuracy": 0.8, "kappa": 0.6},
                        "baseline_vs_human": {"accuracy": 0.6, "kappa": 0.1}}}
    return build_data(inputs["pipeline"], inputs["tasks"], inputs["examples"],
                      stages=pd.concat([sector_rows(21, [10, 10]), sector_rows(51, [30, 30])]),
                      coefficients=coefficient_rows(), main_effects=MAIN_EFFECT, payoff=PAYOFF, history=HISTORY, levels=LEVELS,
                      llm_runs=real_llm_runs(), accuracy=accuracy, tables=TABLES)


def test_the_committed_public_files_build_and_hold_no_private_id():
    data = build_from_committed()
    assert len(data["stages"]) == 7
    assert (data["run"]["n_done"], data["run"]["n_skipped"]) == (16, 7)
    assert {passage["form"] for passage in data["examples"]} <= {"10-K", "10-Q"}
    assert set(data["notes"]) == {str(step) for step in range(8)}
    text = as_javascript(data)
    assert text.splitlines()[2].startswith(f"{JS_VARIABLE} = ")
    assert "gvkey" not in text and "unit_id" not in text
    json.loads(text.split(" = ", 1)[1].rstrip().rstrip(";"))  # the page can read it


def test_build_data_refuses_an_example_that_carries_a_unit_id():
    examples = copy.deepcopy(read_yaml(PUBLIC_FOLDER / EXAMPLES_FILE))
    examples["examples"][0]["note"] = "This is unit 006136_2024Q1_sec_3."
    with pytest.raises(ValueError, match="snippet id or a WRDS company id"):
        build_from_committed(examples=examples)


def test_result_tables_name_every_bigquery_table_once(tmp_path):
    """The picture of the tables must show exactly the tables loaded into BigQuery, with their row counts."""
    for position, name in enumerate(PUBLIC_TABLES):
        pd.DataFrame({"x": range(position + 1)}).to_csv(tmp_path / f"{name}.csv", index=False)
    groups = result_tables(tmp_path)
    shown = [table for group in groups for table in group["tables"]]
    assert sorted(table["file"] for table in shown) == sorted(PUBLIC_TABLES)
    assert all(table["rows"] == PUBLIC_TABLES.index(table["file"]) + 1 for table in shown)
    # The page draws from these 7 files, and only from these, so only they are marked.
    assert sum(table["in_demo"] for table in shown) == 7
