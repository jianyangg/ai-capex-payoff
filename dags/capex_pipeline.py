"""The whole AI Capex Payoff pipeline as one Airflow DAG (Step 27).

Airflow's job here is to run the project's scripts in the right order and to
show the dependency graph; it adds no logic of its own. Each task is one
BashOperator that runs one script with the project's own Python, exactly as a
person would from the terminal. Airflow itself lives in a separate
environment (airflow_venv/), so its pinned packages never clash with the
project's.

Which run it is (trial on the laptop, or cloud) comes from the CAPEX_CONFIG
setting, as for every script; the DAG is the same for both.

What Airflow cannot do: start the Colab notebook that labels call units
(WRDS text may only reach our own Qwen server there). So `wait_for_call_labels`
checks every WAIT_RETRY_MINUTES whether the labels are all in, for up to
WAIT_HOURS, and the stage table waits for it.

Trigger by hand only (schedule=None): the WRDS tasks need a Duo approval on a
phone, so the pipeline must never start on its own.
"""

from pathlib import Path

import pendulum
from airflow import DAG
from airflow.operators.bash import BashOperator

PROJECT_DIR = Path(__file__).resolve().parents[1]
PYTHON = PROJECT_DIR / ".venv" / "bin" / "python"
WAIT_RETRY_MINUTES = 30
WAIT_HOURS = 24


def script(module: str, args: str = "") -> str:
    """The shell command that runs one project module from the project folder.

    It ends in a space on purpose: Airflow treats a bash_command ending in
    ".sh" or similar as a template file name, and the trailing space stops
    that (the Jinja rule from the HW2 tutorial).
    """
    return f"cd '{PROJECT_DIR}' && '{PYTHON}' -m {module} {args} "


def task(task_id: str, module: str, args: str = "", **kwargs) -> BashOperator:
    # append_env keeps the scheduler's environment (CAPEX_CONFIG, the API key's
    # variable) visible to the script.
    return BashOperator(task_id=task_id, bash_command=script(module, args), append_env=True, **kwargs)


with DAG(
    "capex_pipeline",
    start_date=pendulum.datetime(2026, 11, 14, tz="UTC"),
    schedule=None,
    catchup=False,
    doc_md=__doc__,
    tags=["eecs6893"],
) as dag:
    # --- Ingest -------------------------------------------------------------
    public = task("public_download", "src.ingest.public_download")
    sample = task("wrds_sample", "src.ingest.wrds_sample")
    wrds = task("wrds_pull", "src.ingest.wrds_pull")
    calls = task("wrds_calls", "src.ingest.wrds_calls")
    lenders = task("wrds_lenders", "src.ingest.wrds_lenders")
    sec_index = task("sec_index", "src.ingest.sec_index")
    sec_download = task("sec_download", "src.ingest.sec_download")

    # --- Processing ---------------------------------------------------------
    spark = task("spark_extract", "src.spark.extract_ai_passages")
    exposure = task("exposure", "src.analysis.exposure")
    panel = task("panel", "src.analysis.panel")
    units = task("build_units", "src.llm.build_units")

    # --- Labelling ----------------------------------------------------------
    # SEC units go to the hosted model; already-labelled units are skipped, so
    # a rerun costs nothing once every unit has a label.
    label_sec = task("label_sec", "src.llm.label_units", "--source sec")
    wait_calls = task(
        "wait_for_call_labels", "src.llm.labels_ready", "--source call",
        retries=WAIT_HOURS * 60 // WAIT_RETRY_MINUTES,
        retry_delay=pendulum.duration(minutes=WAIT_RETRY_MINUTES),
    )
    baseline = task("keyword_baseline", "src.llm.keyword_baseline")
    stage = task("stage_table", "src.llm.build_stage_table")

    # --- Analysis and charts ------------------------------------------------
    q1 = task("q1_reverse_dcf", "src.analysis.q1_reverse_dcf")
    q1_chart = task("q1_chart", "src.charts.q1_required_path")
    q1_base = task("q1_base_rate", "src.analysis.q1_base_rate")
    q2 = task("q2_event_study", "src.analysis.q2_event_study")
    q2_usage = task("q2_usage", "src.analysis.q2_usage")
    q3 = task("q3_lenders", "src.analysis.q3_lenders")

    # --- Order --------------------------------------------------------------
    sample >> [wrds, calls, sec_index]
    sample >> exposure
    public >> exposure
    sec_index >> sec_download >> spark
    [spark, calls] >> units
    units >> [label_sec, wait_calls, baseline]
    [label_sec, wait_calls] >> stage
    [wrds, exposure] >> panel
    [wrds, lenders, public] >> q1 >> [q1_chart, q1_base]
    panel >> q2
    [panel, stage] >> q2_usage
    lenders >> q3
