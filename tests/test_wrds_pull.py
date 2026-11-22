"""Checks the WRDS pulls without WRDS: a stand-in records each query instead of running it."""

import re
from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest

from src.common.config import PROJECT_ROOT, Config, load_config
from src.common.paths import write_parquet
from src.ingest import wrds_pull
from src.ingest.wrds_pull import PULLS, Pull, in_registry_order, pull_path, summary_line

# A named parameter in the SQL, e.g. %(gvkeys)s.
SQL_PARAMETER = re.compile(r"%\((\w+)\)s")

SAMPLE = pd.DataFrame({"gvkey": ["001", "002", "003"], "is_big_tech": [True, False, False]})
LINK = pd.DataFrame({"gvkey": ["001", "001", "002"], "ibtic": ["AAA", "AAB", "BBB"]})


@pytest.fixture
def cfg(tmp_path: Path) -> Config:
    """The trial settings, pointed at a temp folder that holds a made-up link file."""
    cfg = replace(load_config(PROJECT_ROOT / "config" / "trial.yaml"), data_root=str(tmp_path))
    write_parquet(LINK, pull_path(cfg, "ibes_link"))
    return cfg


@pytest.fixture
def recorded(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict]]:
    """Replace wrds_pull.query with a recorder, so no test can reach WRDS."""
    calls: list[tuple[str, dict]] = []

    def record(conn: object, sql: str, params: dict) -> pd.DataFrame:
        calls.append((sql, params))
        return pd.DataFrame()

    monkeypatch.setattr(wrds_pull, "query", record)
    return calls


@pytest.mark.parametrize("name", list(PULLS))
def test_every_sql_parameter_is_supplied(
    name: str, cfg: Config, recorded: list[tuple[str, dict]]
) -> None:
    # A parameter named in the SQL but missing from the dict only fails when
    # the query runs, and a failed run costs a Duo approval. Catch it here.
    PULLS[name].fetch(None, cfg, SAMPLE)
    [(sql, params)] = recorded
    assert set(SQL_PARAMETER.findall(sql)) == set(params)


@pytest.mark.parametrize("name", ["fundq", "funda", "ibes_link"])
def test_firm_level_pulls_ask_for_every_sample_firm(
    name: str, cfg: Config, recorded: list[tuple[str, dict]]
) -> None:
    PULLS[name].fetch(None, cfg, SAMPLE)
    assert recorded[0][1]["gvkeys"] == ["001", "002", "003"]


def test_prices_are_pulled_for_big_tech_only(cfg: Config, recorded: list[tuple[str, dict]]) -> None:
    PULLS["prices_q1"].fetch(None, cfg, SAMPLE)
    assert recorded[0][1]["gvkeys"] == ["001"]


def test_revisions_are_pulled_for_the_linked_tickers(
    cfg: Config, recorded: list[tuple[str, dict]]
) -> None:
    PULLS["ibes_revisions"].fetch(None, cfg, SAMPLE)
    assert recorded[0][1]["tickers"] == ["AAA", "AAB", "BBB"]


def test_pulls_run_in_registry_order_so_the_link_comes_before_revisions() -> None:
    assert in_registry_order(["ibes_revisions", "fundq", "ibes_link"]) == [
        "fundq",
        "ibes_link",
        "ibes_revisions",
    ]


def test_summary_line_reports_sizes_and_dates_only() -> None:
    frame = pd.DataFrame(
        {
            "gvkey": ["001", "001", "002"],
            "datadate": ["2019-03-31", "2019-06-30", "2019-03-31"],
            "saleq": [123456.0, 2.0, 3.0],
        }
    )
    pull = Pull(fetch=PULLS["fundq"].fetch, firm_column="gvkey", date_column="datadate")
    assert (
        summary_line("fundq", pull, frame)
        == "fundq: 3 rows, 2 gvkeys, datadate from 2019-03-31 to 2019-06-30"
    )


def test_summary_line_without_a_date_column() -> None:
    assert summary_line("ibes_link", PULLS["ibes_link"], LINK) == "ibes_link: 3 rows, 2 gvkeys"
