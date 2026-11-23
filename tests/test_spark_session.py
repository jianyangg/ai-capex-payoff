"""Spark on the laptop must run its Python workers with the project's own Python."""

import os
import sys

import pytest
from pyspark.sql import SparkSession

from src.common.config import PROJECT_ROOT, load_config
from src.common.spark import PYSPARK_PYTHON_VAR, spark_session


@pytest.fixture
def no_spark_start(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stop getOrCreate from starting Java; these tests only check the settings made before it."""
    monkeypatch.setattr(SparkSession.Builder, "getOrCreate", lambda self: None)


def test_laptop_workers_use_this_python(monkeypatch: pytest.MonkeyPatch, no_spark_start: None) -> None:
    # As under Airflow: some other Python was chosen beforehand.
    monkeypatch.setenv(PYSPARK_PYTHON_VAR, "/some/other/python3")
    spark_session(load_config(PROJECT_ROOT / "config" / "trial.yaml"), "test")
    assert sys.executable == os.environ[PYSPARK_PYTHON_VAR]


def test_cluster_run_leaves_the_worker_python_alone(monkeypatch: pytest.MonkeyPatch, no_spark_start: None) -> None:
    monkeypatch.setenv(PYSPARK_PYTHON_VAR, "/cluster/python3")
    spark_session(load_config(PROJECT_ROOT / "config" / "cloud.yaml"), "test")
    assert os.environ[PYSPARK_PYTHON_VAR] == "/cluster/python3"
