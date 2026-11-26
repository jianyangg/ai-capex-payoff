"""The whole AI Capex Payoff pipeline as one Airflow DAG (Step 27).

Airflow's job here is to run the project's scripts in the right order and to
show the dependency graph; it adds no logic of its own. Each task is one
BashOperator that runs one script with the project's own Python, exactly as a
person would from the terminal. Airflow itself lives in a separate
environment (airflow_venv/), so its pinned packages never clash with the
project's.

Which run it is (trial on the laptop, or cloud) comes from the CAPEX_CONFIG
setting, as for every script; the DAG is the same for both. The one task that
differs is the Spark job: in the trial it runs on the laptop, and in the cloud
run (whose config leaves spark.master empty) `spark_extract` runs
scripts/run_spark_on_dataproc.sh, which creates a Dataproc cluster, runs the
job there and deletes the cluster. Run setting `dataproc_workers` (default
DATAPROC_WORKERS) sets the cluster's size.

What Airflow cannot do: start the Colab notebook that labels call units
(WRDS text may only reach our own Qwen server there). So `wait_for_call_labels`
checks every WAIT_RETRY_MINUTES whether the labels are all in, for up to
WAIT_HOURS, and the stage table waits for it.

Cloud run only: `llm_runs` (the labelling speed and cost table) describes how
the full run labelled its units, so in the trial it shows as "skipped".

Trigger by hand only (schedule=None): the WRDS tasks need a Duo approval on a
phone, so the pipeline must never start on its own.

Run setting `refresh_ingest` (default true). Set it to false when triggering
to rerun everything after the downloads on the data already pulled: the
download tasks then show as "skipped" in the graph instead of pulling again.
Pulling again can add newer filings and calls, whose call units would need a
fresh Colab labelling run before the pipeline could finish.
"""

from pathlib import Path

import pendulum
from airflow import DAG
from airflow.models.param import Param
from airflow.operators.bash import BashOperator
from airflow.utils.trigger_rule import TriggerRule

PROJECT_DIR = Path(__file__).resolve().parents[1]
PYTHON = PROJECT_DIR / ".venv" / "bin" / "python"
WAIT_RETRY_MINUTES = 30
WAIT_HOURS = 24
SPARK_RETRIES = 1
# Worker machines in the cloud run's Dataproc cluster, the size in the plan's Step 8.
DATAPROC_WORKERS = 8
SPARK_RETRY_MINUTES = 2
# A BashOperator task that exits with this code is marked "skipped", not failed.
SKIP_EXIT_CODE = 99
# Prefix of every download task: exit as skipped when the run says not to refresh.
SKIP_UNLESS_REFRESH = f"[ '{{{{ params.refresh_ingest }}}}' = 'True' ] || exit {SKIP_EXIT_CODE}; "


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


def spark_command() -> str:
    """The Spark job: on the laptop in the trial, on Dataproc in the cloud run.

    The choice is made when the task runs, from the config CAPEX_CONFIG names
    at that moment, so the DAG file itself never reads a config. An empty
    spark.master means "a cluster provides Spark", i.e. the cloud run.
    """
    # Prints "dataproc" or "laptop". The answer is printed rather than given
    # as an exit code so that a config that fails to load stops the task
    # (through the && below) instead of quietly counting as "laptop".
    where = (
        f"'{PYTHON}' -c 'from src.common.config import load_config; "
        "print(\"dataproc\" if load_config().spark.master is None else \"laptop\")'"
    )
    on_dataproc = "scripts/run_spark_on_dataproc.sh {{ params.dataproc_workers }}"
    on_laptop = f"'{PYTHON}' -m src.spark.extract_ai_passages"
    # Ends in a space for the same reason as script() above.
    return (
        f"cd '{PROJECT_DIR}' && WHERE=$({where}) && "
        f"if [ \"$WHERE\" = dataproc ]; then {on_dataproc}; else {on_laptop}; fi "
    )


def cloud_only_command(module: str) -> str:
    """Run one project module in the cloud run; exit as skipped in the trial.

    Like spark_command, the choice is made when the task runs, from the
    config CAPEX_CONFIG names at that moment. The run is the cloud run when
    its results folder is the one config/cloud.yaml names, the same test
    src/charts/load_bigquery.py uses.
    """
    # Prints "cloud" or "trial". Printed, not given as an exit code, so that
    # a config that fails to load stops the task (through the && below)
    # instead of quietly counting as "trial" and skipping.
    which = (
        f"'{PYTHON}' -c 'from src.common.config import CLOUD_CONFIG_PATH, load_config; "
        "print(\"cloud\" if load_config().results_dir == load_config(CLOUD_CONFIG_PATH).results_dir else \"trial\")'"
    )
    return (
        f"cd '{PROJECT_DIR}' && RUN=$({which}) && "
        f"if [ \"$RUN\" != cloud ]; then exit {SKIP_EXIT_CODE}; fi && " + script(module)
    )


def ingest(task_id: str, module: str, args: str = "") -> BashOperator:
    """A download task, skipped when the run's refresh_ingest setting is false."""
    return BashOperator(
        task_id=task_id, bash_command=SKIP_UNLESS_REFRESH + script(module, args), append_env=True,
        skip_on_exit_code=SKIP_EXIT_CODE,
    )


with DAG(
    "capex_pipeline",
    start_date=pendulum.datetime(2026, 11, 14, tz="UTC"),
    schedule=None,
    catchup=False,
    doc_md=__doc__,
    tags=["eecs6893"],
    params={
        "refresh_ingest": Param(True, type="boolean", description="Pull WRDS, SEC and public data again"),
        "dataproc_workers": Param(DATAPROC_WORKERS, type="integer", minimum=0,
                                  description="Cloud run only: Dataproc worker machines (0 = one machine)"),
    },
    # A task runs when nothing before it FAILED, so skipped downloads do not
    # stop the processing after them (Airflow's default needs all to succeed).
    default_args={"trigger_rule": TriggerRule.NONE_FAILED},
) as dag:
    # --- Ingest -------------------------------------------------------------
    public = ingest("public_download", "src.ingest.public_download")
    sample = ingest("wrds_sample", "src.ingest.wrds_sample")
    wrds = ingest("wrds_pull", "src.ingest.wrds_pull")
    calls = ingest("wrds_calls", "src.ingest.wrds_calls")
    lenders = ingest("wrds_lenders", "src.ingest.wrds_lenders")
    sec_index = ingest("sec_index", "src.ingest.sec_index")
    sec_download = ingest("sec_download", "src.ingest.sec_download")

    # --- Processing ---------------------------------------------------------
    # One retry: on the laptop, Spark's hand-off of data to its Python workers
    # once failed with "No buffer space available" (macOS briefly running out
    # of network buffers) and passed unchanged on the next try. The script
    # rewrites its output whole, so running it twice is safe. On Dataproc a
    # retry builds a fresh cluster, since the script deletes the cluster on
    # every exit, failed or not.
    spark = BashOperator(
        task_id="spark_extract", bash_command=spark_command(), append_env=True,
        retries=SPARK_RETRIES, retry_delay=pendulum.duration(minutes=SPARK_RETRY_MINUTES),
    )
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
    # How fast and how costly each labelling setup was, from the saved labels'
    # token counts and file times (it never loads the evidence text). It needs
    # every label saved, so it waits for both labelling tasks.
    llm_runs = BashOperator(
        task_id="llm_runs", bash_command=cloud_only_command("src.analysis.llm_runs"), append_env=True,
        skip_on_exit_code=SKIP_EXIT_CODE,
    )

    # --- Analysis and charts ------------------------------------------------
    q1 = task("q1_reverse_dcf", "src.analysis.q1_reverse_dcf")
    q1_base = task("q1_base_rate", "src.analysis.q1_base_rate")
    q2 = task("q2_event_study", "src.analysis.q2_event_study")
    q2_usage = task("q2_usage", "src.analysis.q2_usage")
    q3 = task("q3_lenders", "src.analysis.q3_lenders")
    # Reads Step 22's required revenue, Step 24's estimates and the public
    # FRED series, so it waits for all three. No WRDS data.
    q1_payoff = task("q1_customer_payoff", "src.analysis.q1_customer_payoff")
    # One task draws every figure, from the result tables the analysis tasks write.
    charts = task("charts", "src.charts.make_charts")

    # --- Order --------------------------------------------------------------
    sample >> [wrds, calls, sec_index]
    sample >> exposure
    public >> exposure
    sec_index >> sec_download >> spark
    [spark, calls] >> units
    units >> [label_sec, wait_calls, baseline]
    [label_sec, wait_calls] >> stage
    [label_sec, wait_calls] >> llm_runs
    [wrds, exposure] >> panel
    [wrds, lenders, public] >> q1 >> q1_base
    panel >> q2
    [panel, stage] >> q2_usage
    lenders >> q3
    [q1, q2, public] >> q1_payoff
    [q1, q1_base, q1_payoff, q2, q2_usage, q3, llm_runs] >> charts
