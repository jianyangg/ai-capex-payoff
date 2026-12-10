"""The demo's "All together" view keeps its own copy of the Airflow arrows.

docs/demo/systems.html plays the pipeline phase by phase and checks, in the
browser, that each Airflow task comes after the tasks it needs. That check
uses a copy of the arrows (AIRFLOW_NEEDS), since a static page cannot read
dags/capex_pipeline.py. This test fails if the copy and the DAG drift apart,
for example after a task is added to the DAG but not to the demo.

The DAG is read as text, not imported, so the test runs without Airflow
installed (Airflow lives in its own environment, airflow_venv/).
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def dag_needs() -> dict[str, set[str]]:
    """Each task id in the DAG, with the task ids it waits for."""
    dag = (ROOT / "dags" / "capex_pipeline.py").read_text()
    # Each task is made as `name = ingest("id", ...)`, `name = task("id", ...)`
    # or `name = BashOperator(task_id="id", ...)`.
    var_to_id = dict(re.findall(r'^\s*(\w+) = (?:ingest|task)\(\s*"(\w+)"', dag, re.M))
    var_to_id.update(re.findall(r'^\s*(\w+) = BashOperator\(\s*task_id="(\w+)"', dag, re.M))
    needs = {task_id: set() for task_id in var_to_id.values()}
    # The arrows are the `a >> [b, c] >> d` lines after the "Order" comment.
    for line in dag.split("--- Order")[1].splitlines():
        if ">>" not in line:
            continue
        groups = [re.findall(r"\w+", part) for part in line.split(">>")]
        for before, after in zip(groups, groups[1:]):
            for later in after:
                needs[var_to_id[later]].update(var_to_id[earlier] for earlier in before)
    return needs


def page_needs() -> dict[str, set[str]]:
    """The AIRFLOW_NEEDS object in the demo page, as task id -> task ids."""
    page = (ROOT / "docs" / "demo" / "systems.html").read_text()
    start = page.index("const AIRFLOW_NEEDS")
    block = page[start:page.index("};", start)]
    return {
        task_id: set(re.findall(r'"(\w+)"', listed))
        for task_id, listed in re.findall(r"(\w+): \[([^\]]*)\]", block)
    }


def test_demo_copy_of_airflow_arrows_matches_the_dag():
    needs = dag_needs()
    assert len(needs) == 23
    assert page_needs() == needs
