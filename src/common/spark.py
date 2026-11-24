"""Start Spark the same way on a laptop and on a Dataproc cluster.

Why this exists: a Spark program has two parts. The "driver" is the Python
script plus a Java process that plans the work; the "executors" do the work.
Where the executors live is called the "master":

- On a laptop the script is started with plain `python`. Nothing has chosen
  a master, so the script must: `local[4]` means "run the executors inside
  the driver's own Java process, on 4 CPU cores". That one Java process then
  holds all the data in flight, so it also needs more than the default 1 GB.
- On Dataproc the script is started by `gcloud dataproc jobs submit pyspark`.
  That launcher starts the Java process itself, already pointed at the
  cluster and sized by the cluster's settings, before our code runs. A
  master or memory size set here would be at best ignored and at worst
  would override the cluster with laptop values.

So the rule is: a setting is passed to Spark only if the config file gives
it a value. `config/trial.yaml` gives both, `config/cloud.yaml` gives null
for both, and the script itself has no "am I on a cluster?" branch.

The executors are different. On Dataproc they are separate Java processes on
the worker machines, and they are only started when getOrCreate() below
runs, so their size CAN still be set from here. `config/cloud.yaml` sets it
(and explains why Dataproc's own sizes killed executors); the laptop has no
separate executors, so `config/trial.yaml` gives null for those settings.
"""

import os
import sys

from pyspark.sql import SparkSession

from src.common.config import Config

# Environment variable PySpark reads to choose the Python its workers run.
PYSPARK_PYTHON_VAR = "PYSPARK_PYTHON"


def spark_settings(cfg: Config) -> dict[str, str]:
    """Return the Spark settings the config asks for, as {Spark's name: value}.

    A setting whose config value is None is left out, so Spark (or the
    cluster) keeps its own value for it. This is a function of its own, apart
    from spark_session, so a test can check the settings without starting
    Spark.

    The master is not in the list: it is not an ordinary setting but the
    choice of where Spark runs, and spark_session handles it.
    """
    chosen = {
        # Number of pieces after a shuffle (a regrouping of rows, as in
        # groupBy). Spark's default of 200 is far too many for the trial data.
        "spark.sql.shuffle.partitions": cfg.spark.shuffle_partitions,
        # The console progress bar, one line per running stage. It is on by
        # default only in the interactive shell, so ask for it by name.
        "spark.ui.showConsoleProgress": "true",
        # Only takes effect because the driver's Java process has not started
        # yet: in a plain `python` run, getOrCreate() is what starts it.
        "spark.driver.memory": cfg.spark.driver_memory,
        # The size of each executor; see SparkConfig and config/cloud.yaml.
        "spark.executor.cores": cfg.spark.executor_cores,
        "spark.executor.memory": cfg.spark.executor_memory,
        "spark.executor.memoryOverhead": cfg.spark.executor_memory_overhead,
    }
    return {name: str(value) for name, value in chosen.items() if value is not None}


def spark_session(cfg: Config, app_name: str) -> SparkSession:
    """Return a Spark session set up from the `spark` section of the config."""
    builder = SparkSession.builder.appName(app_name)
    for name, value in spark_settings(cfg).items():
        builder = builder.config(name, value)
    if cfg.spark.master is not None:
        builder = builder.master(cfg.spark.master)
        # The executors' Python workers run on this same machine, so make them
        # use this script's own Python (the project's .venv). Without this,
        # PySpark starts whichever `python3` comes first on PATH: under Airflow
        # that is Airflow's own environment, which has no pandas, and every
        # pandas UDF fails. PySpark 3.5 reads only the PYSPARK_PYTHON
        # environment variable for this (the spark.pyspark.python setting is
        # not used by a plain `python` run), so the variable is set here,
        # before getOrCreate() starts Spark. On a cluster the workers are other
        # machines where this path does not exist, so there it is left alone.
        os.environ[PYSPARK_PYTHON_VAR] = sys.executable
    return builder.getOrCreate()
