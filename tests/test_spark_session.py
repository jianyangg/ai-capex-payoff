"""Spark on the laptop must run its Python workers with the project's own Python."""

import os
import sys

import pytest
from pyspark.sql import SparkSession

from src.common.config import PROJECT_ROOT, load_config
from src.common.spark import PYSPARK_PYTHON_VAR, spark_session, spark_settings

EXECUTOR_SETTINGS = {"spark.executor.cores", "spark.executor.memory", "spark.executor.memoryOverhead"}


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


def test_cloud_run_sizes_the_executors_and_leaves_the_driver_to_the_cluster() -> None:
    cfg = load_config(PROJECT_ROOT / "config" / "cloud.yaml")
    settings = spark_settings(cfg)
    assert settings["spark.executor.cores"] == str(cfg.spark.executor_cores)
    assert settings["spark.executor.memory"] == cfg.spark.executor_memory
    assert settings["spark.executor.memoryOverhead"] == cfg.spark.executor_memory_overhead
    # null in the YAML: the setting must not reach Spark at all, not even as
    # the text "None", so the cluster's own driver size stays in force.
    assert "spark.driver.memory" not in settings


def test_laptop_run_sizes_the_driver_and_sets_no_executor_sizes() -> None:
    cfg = load_config(PROJECT_ROOT / "config" / "trial.yaml")
    settings = spark_settings(cfg)
    assert settings["spark.driver.memory"] == cfg.spark.driver_memory
    assert settings["spark.sql.shuffle.partitions"] == str(cfg.spark.shuffle_partitions)
    assert EXECUTOR_SETTINGS.isdisjoint(settings)


def test_every_chosen_setting_is_handed_to_spark(monkeypatch: pytest.MonkeyPatch) -> None:
    """spark_session must pass on exactly what spark_settings lists."""
    handed_over: dict[str, str] = {}

    def record(self: SparkSession.Builder, name: str, value: str) -> SparkSession.Builder:
        handed_over[name] = value
        return self

    monkeypatch.setattr(SparkSession.Builder, "config", record)
    monkeypatch.setattr(SparkSession.Builder, "getOrCreate", lambda self: None)
    cfg = load_config(PROJECT_ROOT / "config" / "cloud.yaml")
    spark_session(cfg, "test")
    # appName() stores the name through config() too; that one is not ours.
    del handed_over["spark.app.name"]
    assert handed_over == spark_settings(cfg)
