"""Checks the lender pulls without WRDS, on made-up firms, forecasts, quotes and trades."""

import re
from dataclasses import replace
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from src.common.config import PROJECT_ROOT, Config, load_config
from src.common.paths import read_parquet, write_parquet
from src.ingest import wrds_lenders
from src.ingest.wrds_lenders import (
    BONDS_SQL,
    BUILDERS_SQL,
    CAPEX_ESTIMATES_SQL,
    CDS_SQL_TEMPLATE,
    ISSUER_CUSIPS_SQL,
    MARKIT_ENTITIES_SQL,
    STEPS,
    TRADES_SQL,
    average_duplicate_quotes,
    candidates_path,
    capex_events,
    capex_surprise,
    coverage_lines,
    date_range,
    drop_undone_trades,
    drop_zero_consensus,
    in_step_order,
    keep_long_dated,
    last_consensus_before_announcement,
    parse_volume,
    read_builder_list,
    volume_weighted_prices,
    with_gvkeys,
)
from src.ingest.wrds_pull import FUNDQ_SQL, IBES_LINK_SQL, PRICES_SQL, pull_path

# A named parameter in the SQL, e.g. %(gvkeys)s.
SQL_PARAMETER = re.compile(r"%\((\w+)\)s")

# Two made-up builders. Only AAA has a Markit ticker.
BUILDER_LIST = pd.DataFrame(
    {
        "ticker": ["AAA", "BBB"],
        "name": ["Alpha Works", "Beta Works"],
        "markit_ticker": pd.array(["ALPHAW", pd.NA], dtype="string"),
    }
)
BUILDERS = pd.DataFrame(
    {"ticker": ["AAA", "BBB"], "name": ["Alpha Works", "Beta Works"], "gvkey": ["001", "002"]}
)
LINK = pd.DataFrame({"gvkey": ["001", "002"], "ibtic": ["AAA1", "BBB1"]})

# Made-up monthly forecast summaries. AAA1's quarter ending 31 March was
# announced on 25 April, and has summaries before, on and after that day.
# BBB1's consensus is zero, so its surprise is undefined.
ESTIMATES = pd.DataFrame(
    {
        "ticker": ["AAA1", "AAA1", "AAA1", "AAA1", "BBB1"],
        "fpedats": [date(2024, 3, 31)] * 5,
        "statpers": [
            date(2024, 3, 14),
            date(2024, 4, 18),
            date(2024, 4, 25),
            date(2024, 5, 16),
            date(2024, 4, 18),
        ],
        "numest": [5, 6, 6, 6, 3],
        "meanest": [90.0, 100.0, 111.0, 112.0, 0.0],
        "actual": [110.0, 110.0, 110.0, 110.0, 7.0],
        "anndats_act": [date(2024, 4, 25)] * 4 + [date(2024, 4, 30)],
    }
)

# Made-up trade reports of one bond on one day, and one trade the day after:
#   1  an ordinary trade, untouched                        -> kept
#   2  a trade that cancellation 3 points at               -> both dropped
#   4  a trade that correction 5 replaces                  -> 4 dropped, 5 kept
#   6  a trade that correction 7 replaces, and then
#      cancellation 8 cancels that correction              -> all three dropped
#   1  (next day) reuses number 1; nothing points at it    -> kept
TRADES = pd.DataFrame(
    {
        "cusip_id": ["111111AA1"] * 9,
        "trd_exctn_dt": [date(2024, 5, 1)] * 8 + [date(2024, 5, 2)],
        "rptd_pr": [100.0, 50.0, 50.0, 60.0, 98.0, 70.0, 71.0, 71.0, 101.0],
        "ascii_rptd_vol_tx": [
            "1000",
            "1000",
            "1000",
            "1000",
            "3000",
            "1000",
            "1000",
            "1000",
            "5MM+",
        ],
        "trc_st": ["M", "M", "N", "M", "O", "M", "O", "N", "M"],
        "asof_cd": [None] * 9,
        "msg_seq_nb": ["1", "2", "3", "4", "5", "6", "7", "8", "1"],
        "orig_msg_seq_nb": [None, None, "2", None, "4", None, "6", "7", None],
    }
)
BONDS = pd.DataFrame(
    {
        "issuer_cusip": ["111111"],
        "cusip_id": ["111111AA1"],
        "maturity": [date(2030, 1, 1)],
    }
)
ISSUERS = pd.DataFrame({"gvkey": ["001"], "issuer_cusip": ["111111"]})
QUOTES = pd.DataFrame(
    {
        "date": [date(2024, 5, 1), date(2024, 5, 1), date(2024, 5, 2)],
        "markit_ticker": ["ALPHAW"] * 3,
        "parspread": [0.010, 0.012, 0.020],
    }
)
ENTITIES = pd.DataFrame(
    {"markit_ticker": ["BETAW"], "shortname": ["Beta Wks Inc"], "referenceentity": ["Beta Works"]}
)
PRICES = pd.DataFrame({"gvkey": ["001"], "iid": ["01"], "datadate": [date(2024, 5, 1)]})
FUNDQ = pd.DataFrame({"gvkey": ["001", "002"], "datadate": [date(2024, 3, 31)] * 2})


def query_result(sql: str) -> pd.DataFrame:
    """What the stand-in database returns for each query."""
    if sql.lstrip().startswith("select date, ticker as markit_ticker"):
        # Every year's CDS table answers with the same made-up quotes.
        return QUOTES
    return {
        BUILDERS_SQL: BUILDERS[["ticker", "gvkey"]],
        MARKIT_ENTITIES_SQL: ENTITIES,
        PRICES_SQL: PRICES,
        FUNDQ_SQL: FUNDQ,
        IBES_LINK_SQL: LINK,
        CAPEX_ESTIMATES_SQL: ESTIMATES,
        ISSUER_CUSIPS_SQL: ISSUERS,
        BONDS_SQL: BONDS,
        TRADES_SQL: TRADES,
    }[sql]


@pytest.fixture
def cfg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Config:
    """The trial settings, pointed at a temp folder and at the made-up builder list."""
    cfg = replace(load_config(PROJECT_ROOT / "config" / "trial.yaml"), data_root=str(tmp_path))
    write_parquet(BUILDERS, pull_path(cfg, "builders"))
    monkeypatch.setattr(wrds_lenders, "read_builder_list", lambda: BUILDER_LIST)
    return cfg


@pytest.fixture
def recorded(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict]]:
    """Replace wrds_lenders.query with a recorder, so no test can reach WRDS."""
    calls: list[tuple[str, dict]] = []

    def record(conn: object, sql: str, params: dict) -> pd.DataFrame:
        calls.append((sql, params))
        return query_result(sql)

    monkeypatch.setattr(wrds_lenders, "query", record)
    return calls


# ------------------------------------------------------------- the builder list


def test_builder_list_has_the_23_firms_of_the_plan_and_no_gvkeys() -> None:
    builder_list = read_builder_list()
    assert list(builder_list.columns) == ["ticker", "name", "markit_ticker"]
    assert len(builder_list) == builder_list["ticker"].nunique() == 23
    # 13 Markit tickers from the plan, plus 4 checked on WRDS on 22 Nov 2026 (AMD, CRM, AAPL, TSLA).
    assert builder_list["markit_ticker"].notna().sum() == 17
    assert builder_list["markit_ticker"].dropna().is_unique


def test_with_gvkeys_adds_the_gvkey_of_each_ticker() -> None:
    matches = pd.DataFrame({"ticker": ["BBB", "AAA"], "gvkey": ["002", "001"]})
    pd.testing.assert_frame_equal(with_gvkeys(BUILDER_LIST, matches), BUILDERS)


def test_a_ticker_with_no_gvkey_stops_the_run_and_is_named() -> None:
    matches = pd.DataFrame({"ticker": ["AAA"], "gvkey": ["001"]})
    with pytest.raises(ValueError, match="BBB has 0"):
        with_gvkeys(BUILDER_LIST, matches)


def test_a_ticker_with_two_gvkeys_stops_the_run_and_is_named() -> None:
    matches = pd.DataFrame({"ticker": ["AAA", "AAA", "BBB"], "gvkey": ["001", "009", "002"]})
    with pytest.raises(ValueError, match="AAA has 2"):
        with_gvkeys(BUILDER_LIST, matches)


# -------------------------------------------------------------- capex surprises


def test_the_last_consensus_strictly_before_the_announcement_is_picked() -> None:
    consensus = last_consensus_before_announcement(ESTIMATES)
    aaa = consensus[consensus["ticker"] == "AAA1"]
    # Not 14 March (an older summary), not 25 April (the announcement day
    # itself) and not 16 May (after it).
    assert aaa["statpers"].tolist() == [date(2024, 4, 18)]
    assert aaa["meanest"].tolist() == [100.0]


def test_a_zero_consensus_is_dropped() -> None:
    consensus = last_consensus_before_announcement(ESTIMATES)
    usable = drop_zero_consensus(consensus)
    assert len(consensus) - len(usable) == 1
    assert usable["ticker"].tolist() == ["AAA1"]


def test_surprise_is_the_gap_as_a_share_of_the_absolute_consensus() -> None:
    consensus = pd.DataFrame({"actual": [110.0, 90.0, -8.0], "meanest": [100.0, 100.0, -10.0]})
    # The third row: -8 is MORE than the expected -10, so the surprise is positive.
    assert capex_surprise(consensus).tolist() == pytest.approx([0.10, -0.10, 0.20])


def test_events_carry_the_gvkey_and_the_announcement_day() -> None:
    usable = drop_zero_consensus(last_consensus_before_announcement(ESTIMATES))
    [event] = capex_events(usable, LINK).to_dict("records")
    assert event == {
        "gvkey": "001",
        "ibes_ticker": "AAA1",
        "fpedats": date(2024, 3, 31),
        "event_date": date(2024, 4, 25),
        "consensus_date": date(2024, 4, 18),
        "numest": 6,
        "meanest": 100.0,
        "actual": 110.0,
        "surprise": pytest.approx(0.10),
    }


# -------------------------------------------------------------------------- CDS


def test_duplicate_cds_rows_are_averaged_per_ticker_and_day() -> None:
    daily = average_duplicate_quotes(QUOTES)
    assert daily["date"].tolist() == [date(2024, 5, 1), date(2024, 5, 2)]
    assert daily["parspread"].tolist() == pytest.approx([0.011, 0.020])


def test_cds_query_reads_one_table_per_year() -> None:
    assert "from markit.cds2024\n" in CDS_SQL_TEMPLATE.format(year=2024)
    # A year that is not a whole number must never reach the table name.
    with pytest.raises(ValueError):
        CDS_SQL_TEMPLATE.format(year="2024; drop table x")


# ------------------------------------------------------------------------ bonds


def test_volume_text_becomes_dollars_and_a_cap_becomes_the_cap() -> None:
    volume = parse_volume(pd.Series(["25000", "1MM+", "5MM+", "1500.5"]))
    assert volume.tolist() == [25_000, 1_000_000, 5_000_000, 1500.5]


def test_unreadable_volume_text_raises() -> None:
    with pytest.raises(ValueError):
        parse_volume(pd.Series(["a lot"]))


def test_trade_filter_drops_cancellations_and_every_report_pointed_at() -> None:
    kept = drop_undone_trades(TRADES)
    assert list(kept.columns) == list(TRADES.columns)
    assert list(zip(kept["trd_exctn_dt"], kept["msg_seq_nb"])) == [
        (date(2024, 5, 1), "1"),
        (date(2024, 5, 1), "5"),
        (date(2024, 5, 2), "1"),
    ]


def test_a_cancellation_without_a_number_removes_only_itself() -> None:
    trades = TRADES.iloc[[0, 2]].assign(msg_seq_nb=[None, "3"], orig_msg_seq_nb=[None, None])
    assert drop_undone_trades(trades)["trc_st"].tolist() == ["M"]


def test_daily_price_is_weighted_by_trade_size() -> None:
    trades = pd.DataFrame(
        {
            "cusip_id": ["111111AA1"] * 2 + ["222222BB2"],
            "trd_exctn_dt": [date(2024, 5, 1)] * 3,
            "rptd_pr": [100.0, 98.0, 50.0],
            "ascii_rptd_vol_tx": ["1000", "3000", "1MM+"],
        }
    )
    daily = volume_weighted_prices(trades)
    # (100 * 1000 + 98 * 3000) / 4000 = 98.5; a plain average would give 99.
    assert daily["vwap"].tolist() == pytest.approx([98.5, 50.0])
    assert daily["volume"].tolist() == [4_000, 1_000_000]
    assert daily["n_trades"].tolist() == [2, 1]


def test_bond_days_within_a_year_of_maturity_are_dropped() -> None:
    bond_days = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-05-01", "2024-05-01", "2024-05-01"]),
            "maturity": pd.to_datetime(["2025-05-02", "2025-05-01", "2024-12-31"]),
        }
    )
    assert keep_long_dated(bond_days)["maturity"].tolist() == [pd.Timestamp("2025-05-02")]


# ------------------------------------------------------------------------ steps


def test_date_range_covers_the_configured_years_in_full(cfg: Config) -> None:
    assert date_range(cfg) == {"start_date": date(2023, 1, 1), "end_date": date(2026, 12, 31)}


@pytest.mark.parametrize("name", list(STEPS))
def test_every_sql_parameter_is_supplied(
    name: str, cfg: Config, recorded: list[tuple[str, dict]]
) -> None:
    # A parameter named in the SQL but missing from the dict only fails when
    # the query runs, and a failed run costs a Duo approval. Catch it here.
    STEPS[name](None, cfg)
    assert recorded
    for sql, params in recorded:
        assert set(SQL_PARAMETER.findall(sql)) == set(params)


def test_steps_run_in_order_so_the_lookups_come_first() -> None:
    assert in_step_order(["bond_daily", "cds_daily", "markit_candidates", "builders"]) == [
        "builders",
        "markit_candidates",
        "cds_daily",
        "bond_daily",
    ]


def test_builders_step_saves_the_gvkeys(cfg: Config, recorded: list[tuple[str, dict]]) -> None:
    lines = STEPS["builders"](None, cfg)
    assert recorded[0][1]["tickers"] == ["AAA", "BBB"]
    pd.testing.assert_frame_equal(read_parquet(pull_path(cfg, "builders")), BUILDERS)
    assert lines == ["builders: 2 of 2 tickers matched to one gvkey each"]


def test_candidates_are_searched_only_for_builders_without_a_markit_ticker(
    cfg: Config, recorded: list[tuple[str, dict]]
) -> None:
    lines = STEPS["markit_candidates"](None, cfg)
    assert [params for _, params in recorded] == [{"pattern": "%Beta Works%"}]
    saved = pd.read_csv(candidates_path(cfg))
    assert saved.to_dict("records") == [
        {
            "ticker": "BBB",
            "name": "Beta Works",
            "markit_ticker": "BETAW",
            "shortname": "Beta Wks Inc",
            "referenceentity": "Beta Works",
        }
    ]
    assert "  BBB (Beta Works): BETAW = Beta Wks Inc / Beta Works" in lines


def test_prices_are_pulled_for_the_builders(cfg: Config, recorded: list[tuple[str, dict]]) -> None:
    STEPS["prices_builders"](None, cfg)
    assert recorded[0][1]["gvkeys"] == ["001", "002"]
    assert len(read_parquet(pull_path(cfg, "prices_builders"))) == len(PRICES)


def test_quarterly_results_are_pulled_for_the_builders_with_the_fundq_query(
    cfg: Config, recorded: list[tuple[str, dict]]
) -> None:
    lines = STEPS["fundq_builders"](None, cfg)
    [(sql, params)] = recorded
    assert sql == FUNDQ_SQL
    assert params["gvkeys"] == ["001", "002"]
    assert len(read_parquet(pull_path(cfg, "fundq_builders"))) == len(FUNDQ)
    assert lines == [
        "fundq_builders: 2 rows, 2 of 2 builders, datadate from 2024-03-31 to 2024-03-31"
    ]


def test_capex_step_reports_events_per_year_and_the_zero_consensus_drop(
    cfg: Config, recorded: list[tuple[str, dict]]
) -> None:
    lines = STEPS["capex_surprises"](None, cfg)
    assert recorded[1][1]["tickers"] == ["AAA1", "BBB1"]
    assert len(read_parquet(pull_path(cfg, "capex_surprises"))) == 1
    assert lines == [
        "capex_surprises: 1 events for 1 of 2 builders",
        "  dropped because the consensus was zero (surprise undefined): 1",
        "  2024: 1 events",
    ]


def test_cds_step_uses_only_confirmed_tickers_and_reports_days_per_builder(
    cfg: Config, recorded: list[tuple[str, dict]]
) -> None:
    lines = STEPS["cds_daily"](None, cfg)
    # One query per configured year, each for the one confirmed ticker.
    assert [sql for sql, _ in recorded] == [
        CDS_SQL_TEMPLATE.format(year=year) for year in (2023, 2024, 2025, 2026)
    ]
    assert all(params["markit_tickers"] == ["ALPHAW"] for _, params in recorded)
    cds = read_parquet(pull_path(cfg, "cds_daily"))
    assert list(cds.columns) == ["gvkey", "markit_ticker", "date", "parspread"]
    assert cds["gvkey"].tolist() == ["001", "001"]
    assert lines == [
        "cds_daily: 2 firm-days for 1 of 1 builders with a confirmed Markit ticker",
        "  AAA (Alpha Works): yes, 2 days",
    ]


def test_bond_step_filters_by_cusip_and_reports_counts(
    cfg: Config, recorded: list[tuple[str, dict]]
) -> None:
    lines = STEPS["bond_daily"](None, cfg)
    trades_params = recorded[-1][1]
    assert trades_params["cusips"] == ["111111AA1"]
    # A bond must mature more than a year after the first day pulled.
    assert recorded[1][1]["earliest_maturity"] == date(2024, 1, 1)

    bond_daily = read_parquet(pull_path(cfg, "bond_daily"))
    assert list(bond_daily.columns) == [
        "gvkey",
        "cusip_id",
        "trade_date",
        "maturity",
        "vwap",
        "volume",
        "n_trades",
    ]
    # 1 May: reports 1 and 5 survive, (100 * 1000 + 98 * 3000) / 4000.
    assert bond_daily["vwap"].tolist() == pytest.approx([98.5, 101.0])
    assert lines == [
        "bond_daily: 1 bonds with trades (of 1 found in FISD), 2 bond-days, 1 of 2 builders",
        "  trade reports pulled: 9; left after removing cancelled and corrected ones: 3",
        "  AAA (Alpha Works): yes, 2 bond-days",
        "  BBB (Beta Works): no, 0 bond-days",
    ]


def test_coverage_lines_list_builders_with_no_rows_too() -> None:
    frame = pd.DataFrame({"gvkey": ["002", "002", "002"]})
    assert coverage_lines(BUILDERS, frame, "days") == [
        "  AAA (Alpha Works): no, 0 days",
        "  BBB (Beta Works): yes, 3 days",
    ]
