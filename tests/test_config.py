"""Checks that the two config files stay in step and that file I/O works."""

from dataclasses import replace
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
import pytest
import yaml

from src.common.config import (
    PROJECT_ROOT,
    WRDS_USER_ENV_VAR,
    load_config,
    wrds_username,
)
from src.common.paths import data_path, list_files, read_parquet, results_path, write_parquet

CONFIG_DIR = PROJECT_ROOT / "config"
CONFIG_FILES = [CONFIG_DIR / "trial.yaml", CONFIG_DIR / "cloud.yaml"]


# Settings whose value is itself a mapping. A labeller's request_extras holds
# the request fields that servers spell differently, so what is inside it
# differs between the two files by design. Only its own name must match.
MAPPING_VALUED_KEYS = {"llm.labellers.sec.request_extras", "llm.labellers.call.request_extras"}


def nested_keys(node: object, prefix: str = "") -> set[str]:
    """Flatten a nested dict into dotted key names, e.g. {"sec.max_rps", ...}."""
    if not isinstance(node, dict) or prefix in MAPPING_VALUED_KEYS:
        return {prefix}
    return {
        key
        for name, child in node.items()
        for key in nested_keys(child, f"{prefix}.{name}" if prefix else name)
    }


@pytest.mark.parametrize("config_file", CONFIG_FILES, ids=lambda p: p.name)
def test_config_file_loads(config_file: Path) -> None:
    cfg = load_config(config_file)
    assert cfg.sec.max_rps > 0
    assert cfg.sec.first_year <= cfg.sec.last_year
    assert len(cfg.big_tech_tickers) > 0


def test_trial_draws_a_sample_and_cloud_covers_every_firm() -> None:
    trial, cloud = (load_config(path) for path in CONFIG_FILES)
    assert trial.sample.n_random_firms == 100
    # null in the YAML means "no random draw": the cloud run uses every study firm.
    assert cloud.sample.n_random_firms is None
    # Both runs must pick study firms on the same day, or the two would disagree
    # about which firms exist.
    assert trial.sample.market_cap_date == cloud.sample.market_cap_date == "2022-12-30"


def test_trial_and_cloud_write_results_to_different_folders() -> None:
    trial, cloud = (load_config(path) for path in CONFIG_FILES)
    # Both runs write files of the same names (q2_main.csv and so on). With
    # one shared folder, rerunning the trial would overwrite the cloud results.
    assert results_path(trial) == PROJECT_ROOT / "results" / "trial"
    # The paper, the BigQuery loader and the dashboard read the final numbers here.
    assert results_path(cloud) == PROJECT_ROOT / "results"
    assert results_path(trial, "q2_main.csv") != results_path(cloud, "q2_main.csv")


def test_a_config_without_a_results_folder_is_rejected(tmp_path: Path) -> None:
    # No default: a run must never guess "results" and overwrite the cloud run's files.
    raw = yaml.safe_load(CONFIG_FILES[0].read_text())
    del raw["results_dir"]
    bad_file = tmp_path / "bad.yaml"
    bad_file.write_text(yaml.safe_dump(raw))
    with pytest.raises(KeyError, match="results_dir"):
        load_config(bad_file)


def test_trial_sets_up_local_spark_and_cloud_leaves_it_to_the_cluster() -> None:
    trial, cloud = (load_config(path).spark for path in CONFIG_FILES)
    assert trial.master == "local[4]"
    assert trial.driver_memory == "6g"
    # null in the YAML: on Dataproc the cluster supplies both settings.
    assert cloud.master is None
    assert cloud.driver_memory is None
    assert 0 < trial.shuffle_partitions < cloud.shuffle_partitions


def megabytes(spark_memory: str) -> int:
    """Turn a Spark memory size written in megabytes, such as "2048m", into 2048."""
    assert spark_memory.endswith("m"), f"{spark_memory!r} is not written in megabytes"
    return int(spark_memory.removesuffix("m"))


def test_cloud_executors_fit_the_worker_machine_and_trial_has_none() -> None:
    trial, cloud = (load_config(path).spark for path in CONFIG_FILES)
    # A laptop run has no separate executors to size.
    assert (trial.executor_cores, trial.executor_memory, trial.executor_memory_overhead) == (None, None, None)

    # What YARN sets aside for one executor is heap + overhead. Dataproc's own
    # sizes on an e2-standard-2 worker add up to 2,893 + 384 = 3,277 MB, and
    # two such executors fit on one machine. Ours must add up to the same, so
    # that raising one part without lowering the other fails here and not as
    # killed executors on a paid cluster.
    dataproc_reservation_mb = 2893 + 384
    heap_mb = megabytes(cloud.executor_memory)
    overhead_mb = megabytes(cloud.executor_memory_overhead)
    assert heap_mb + overhead_mb == dataproc_reservation_mb
    # Measured on the trial filings (config/cloud.yaml): about 610 MB of Java
    # non-heap memory plus about 420 MB for one Python worker.
    assert overhead_mb >= 610 + 420
    # That 420 MB is one Python worker, which means one task at a time.
    assert cloud.executor_cores == 1


def test_both_runs_pull_wrds_data_from_the_same_start_date() -> None:
    trial, cloud = (load_config(path).wrds for path in CONFIG_FILES)
    # The panel starts in 2019 Q1; the pulls start one year earlier.
    assert trial.start_date == cloud.start_date == "2018-01-01"


def test_both_runs_pull_earnings_calls_for_the_same_months() -> None:
    trial, cloud = (load_config(path) for path in CONFIG_FILES)
    assert trial.wrds.calls_first_month == cloud.wrds.calls_first_month == "2019-01"
    assert trial.wrds.calls_last_month == cloud.wrds.calls_last_month == "2026-10"
    # Calls and SEC filings are compared side by side, so they start together.
    assert trial.wrds.calls_first_month == f"{trial.sec.first_year}-01"


def test_both_runs_pull_lender_data_for_the_same_years() -> None:
    trial, cloud = (load_config(path).wrds for path in CONFIG_FILES)
    assert trial.lenders_first_year == cloud.lenders_first_year == 2023
    assert trial.lenders_last_year == cloud.lenders_last_year == 2026


def test_both_runs_give_the_llm_units_of_the_same_size() -> None:
    trial, cloud = (load_config(path).llm for path in CONFIG_FILES)
    # A different cap would make trial labels and cloud labels incomparable.
    assert trial.unit_char_cap == cloud.unit_char_cap == 4000


def test_both_runs_ask_for_labels_the_same_way() -> None:
    trial, cloud = (load_config(path).llm for path in CONFIG_FILES)
    # A different window or reply limit would make trial labels and cloud
    # labels incomparable.
    assert trial.context_length == cloud.context_length == 8192
    assert trial.max_completion_tokens == cloud.max_completion_tokens
    # The SEC labeller is the same hosted model in both runs.
    assert trial.labeller("sec") == cloud.labeller("sec")
    assert trial.labeller("sec").model == "gpt-6-luna"
    # The call labeller is Qwen3-8B on vLLM in Colab in both runs, at
    # temperature 0 so labels are repeatable, with thinking mode turned off.
    assert trial.labeller("call") == cloud.labeller("call")
    assert cloud.labeller("call").model == "Qwen/Qwen3-8B"
    assert cloud.labeller("call").temperature == 0
    assert cloud.labeller("call").request_extras == {"chat_template_kwargs": {"enable_thinking": False}}


@pytest.mark.parametrize("config_file", CONFIG_FILES, ids=lambda p: p.name)
def test_only_a_self_hosted_labeller_may_receive_wrds_text(config_file: Path) -> None:
    """The WRDS licence: call text never goes to a hosted model."""
    llm = load_config(config_file).llm
    call, sec = llm.labeller("call"), llm.labeller("sec")
    assert call.may_receive_wrds and not sec.may_receive_wrds
    # The call labeller is a server on this machine that needs no key.
    assert urlparse(call.base_url).hostname == "localhost"
    assert call.api_key_env is None
    # Only the self-hosted server has a context window setting to check.
    assert call.check_context_window and not sec.check_context_window


def test_config_names_the_api_key_variable_never_the_key() -> None:
    sec = load_config(CONFIG_FILES[0]).llm.labeller("sec")
    assert sec.api_key_env == "OPENAI_API_KEY_2"


def test_config_files_have_identical_keys() -> None:
    trial_keys, cloud_keys = (
        nested_keys(yaml.safe_load(path.read_text())) for path in CONFIG_FILES
    )
    assert trial_keys == cloud_keys


def test_unknown_key_is_rejected(tmp_path: Path) -> None:
    raw = yaml.safe_load(CONFIG_FILES[0].read_text())
    raw["not_a_real_setting"] = 1
    bad_file = tmp_path / "bad.yaml"
    bad_file.write_text(yaml.safe_dump(raw))
    with pytest.raises(TypeError):
        load_config(bad_file)


def test_parquet_round_trip(tmp_path: Path) -> None:
    # Point data_root at a temp folder so the test never touches real data.
    cfg = replace(load_config(CONFIG_FILES[0]), data_root=str(tmp_path))
    path = data_path(cfg, "raw", "sec", "sample.parquet")
    df = pd.DataFrame({"ticker": ["MSFT", "NVDA"], "capex_usd_millions": [1.5, 2.5]})

    write_parquet(df, path)

    pd.testing.assert_frame_equal(read_parquet(path), df)
    listed = list_files(data_path(cfg, "raw", "sec", "*.parquet"))
    assert [name.endswith("sample.parquet") for name in listed] == [True]


def test_wrds_username_sources(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    wrds = load_config(CONFIG_FILES[0]).wrds
    pgpass = tmp_path / ".pgpass"
    pgpass.write_text(f"{wrds.host}:{wrds.port}:{wrds.dbname}:file_user:not_a_real_password\n")

    monkeypatch.delenv(WRDS_USER_ENV_VAR, raising=False)
    assert wrds_username(wrds, pgpass) == "file_user"

    monkeypatch.setenv(WRDS_USER_ENV_VAR, "env_user")
    assert wrds_username(wrds, pgpass) == "env_user"
