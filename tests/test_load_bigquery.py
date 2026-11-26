"""Checks that only the cloud run's public result tables can reach BigQuery."""

from pathlib import Path

import pytest

from src.charts.load_bigquery import PUBLIC_TABLES, cloud_results_folder, files_to_load
from src.common.config import PROJECT_ROOT, load_config

CONFIG_DIR = PROJECT_ROOT / "config"


def test_the_trial_config_is_refused() -> None:
    # The trial's tables have the same names as the cloud's, so loading them
    # would replace the demo's numbers with trial numbers without any error.
    with pytest.raises(ValueError, match="Only cloud results go to BigQuery"):
        cloud_results_folder(load_config(CONFIG_DIR / "trial.yaml"))


def test_the_cloud_config_loads_from_the_top_results_folder() -> None:
    assert cloud_results_folder(load_config(CONFIG_DIR / "cloud.yaml")) == PROJECT_ROOT / "results"


def write_listed_tables(folder: Path) -> None:
    for name in PUBLIC_TABLES:
        (folder / f"{name}.csv").write_text("n_firms\n10\n")


def test_the_trial_archive_inside_the_results_folder_is_not_searched(tmp_path: Path) -> None:
    write_listed_tables(tmp_path)
    # results/ holds the trial's archive in results/trial/. A file there that
    # is not on the list must neither stop the run nor be loaded.
    (tmp_path / "trial").mkdir()
    (tmp_path / "trial" / "not_listed.csv").write_text("x\n1\n")
    assert files_to_load(tmp_path) == [tmp_path / f"{name}.csv" for name in PUBLIC_TABLES]


def test_an_unlisted_csv_stops_the_run(tmp_path: Path) -> None:
    write_listed_tables(tmp_path)
    (tmp_path / "firm_level.csv").write_text("x\n1\n")
    with pytest.raises(ValueError, match="firm_level"):
        files_to_load(tmp_path)
