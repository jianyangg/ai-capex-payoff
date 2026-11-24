"""Checks the Step 18 test-set draw and split on made-up units: no real data, no network."""

from collections import Counter
from dataclasses import replace
from itertools import combinations

import pandas as pd
import pytest

from src.common.config import PROJECT_ROOT, load_config
from src.common.paths import is_under_folder
from src.llm.build_units import SOURCE_CALL, SOURCE_SEC
from src.llm.draw_sheet import LABEL_COLUMNS, SHEET_YEARS
from src.llm.draw_test_set import (
    BLIND_SETS,
    LABELLERS,
    answers_path,
    assignment_table,
    blind_set_folder,
    call_sheet,
    draw_blind_units,
    labeller_sheet,
    labeller_sheet_path,
    split_between_labellers,
)

SEED = 1
# More units per year than any draw takes, and one year (2021) outside the sheets' years.
UNITS_PER_YEAR = 70
YEARS = range(2021, 2027)


def made_up_units() -> pd.DataFrame:
    rows = [
        {"unit_id": f"000001_{year}Q1_{source}_{n}", "source": source, "quarter": f"{year}Q1", "text": "AI text"}
        for source in (SOURCE_SEC, SOURCE_CALL)
        for year in YEARS
        for n in range(UNITS_PER_YEAR)
    ]
    return pd.DataFrame(rows)


UNITS = made_up_units()
ALL_IDS = set(UNITS.unit_id)


def test_sec_draw_is_250_llm_labelled_sec_units_spread_evenly_over_the_years() -> None:
    drawn = draw_blind_units(UNITS, ALL_IDS, set(), SOURCE_SEC, SEED)

    assert len(drawn) == 250 and drawn.unit_id.is_unique
    assert set(drawn.source) == {SOURCE_SEC}
    assert drawn.quarter.str[:4].astype(int).value_counts().to_dict() == dict.fromkeys(SHEET_YEARS, 50)


def test_call_draw_is_100_call_units_spread_evenly_over_the_years() -> None:
    drawn = draw_blind_units(UNITS, ALL_IDS, set(), SOURCE_CALL, SEED)

    assert set(drawn.source) == {SOURCE_CALL}
    assert drawn.quarter.str[:4].astype(int).value_counts().to_dict() == dict.fromkeys(SHEET_YEARS, 20)


def test_units_on_earlier_sheets_are_never_drawn() -> None:
    # 15 units of every year are already on a development sheet, leaving 55 a year for a draw of 50.
    sec = UNITS[UNITS.source == SOURCE_SEC]
    earlier = set(sec.groupby("quarter").head(15).unit_id)

    drawn = draw_blind_units(UNITS, ALL_IDS, earlier, SOURCE_SEC, SEED)

    assert not set(drawn.unit_id) & earlier


def test_only_units_the_llm_labelled_are_drawn() -> None:
    sec = UNITS[UNITS.source == SOURCE_SEC]
    labelled = set(sec.groupby("quarter").head(55).unit_id)

    drawn = draw_blind_units(UNITS, labelled, set(), SOURCE_SEC, SEED)

    assert set(drawn.unit_id) <= labelled


def test_the_same_seed_gives_the_same_draw_and_another_seed_a_different_one() -> None:
    first = draw_blind_units(UNITS, ALL_IDS, set(), SOURCE_SEC, SEED)
    again = draw_blind_units(UNITS, ALL_IDS, set(), SOURCE_SEC, SEED)
    other = draw_blind_units(UNITS, ALL_IDS, set(), SOURCE_SEC, SEED + 1)

    assert list(first.unit_id) == list(again.unit_id)
    assert list(first.unit_id) != list(other.unit_id)


def test_a_year_with_too_few_units_stops_the_draw() -> None:
    # Only 10 labelled units a year: a draw of 50 a year must fail, not come back short.
    few = set(UNITS[UNITS.source == SOURCE_SEC].groupby("quarter").head(10).unit_id)

    with pytest.raises(ValueError):
        draw_blind_units(UNITS, few, set(), SOURCE_SEC, SEED)


# ------------------------------------------------------------------- the split

SEC_IDS = [f"sec_{n}" for n in range(BLIND_SETS[SOURCE_SEC].n_units)]
SEC_SPLIT = split_between_labellers(SEC_IDS, LABELLERS, BLIND_SETS[SOURCE_SEC].n_shared, SEED)


def test_every_unit_is_labelled_and_exactly_50_are_labelled_by_two_people() -> None:
    times_labelled = Counter(unit_id for own_list in SEC_SPLIT.values() for unit_id in own_list)

    assert set(times_labelled) == set(SEC_IDS)
    assert Counter(times_labelled.values()) == {1: 200, 2: 50}


def test_nobody_gets_the_same_unit_twice_and_the_work_is_shared_evenly() -> None:
    for own_list in SEC_SPLIT.values():
        assert len(set(own_list)) == len(own_list)
    assert [len(SEC_SPLIT[name]) for name in LABELLERS] == [100, 100, 100]


def test_every_pair_of_labellers_shares_about_the_same_number_of_units() -> None:
    shared = [len(set(SEC_SPLIT[a]) & set(SEC_SPLIT[b])) for a, b in combinations(LABELLERS, 2)]

    assert sorted(shared) == [16, 17, 17]


def test_shared_units_are_scattered_through_a_sheet_not_bunched_at_the_start() -> None:
    # The split deals the shared units first; without the last shuffle they
    # would be each person's first 33 or 34 rows and easy to spot.
    for name, own_list in SEC_SPLIT.items():
        others = set().union(*(SEC_SPLIT[other] for other in LABELLERS if other != name))
        positions = [i for i, unit_id in enumerate(own_list) if unit_id in others]
        assert max(positions) > len(positions)


def test_the_split_depends_on_the_seed_and_not_on_the_order_of_the_units() -> None:
    reordered = split_between_labellers(SEC_IDS[::-1], LABELLERS, 50, SEED)
    other_seed = split_between_labellers(SEC_IDS, LABELLERS, 50, SEED + 1)

    assert reordered == SEC_SPLIT
    assert other_seed != SEC_SPLIT


def test_call_units_are_each_labelled_once() -> None:
    call_ids = [f"call_{n}" for n in range(BLIND_SETS[SOURCE_CALL].n_units)]
    split = split_between_labellers(call_ids, LABELLERS, BLIND_SETS[SOURCE_CALL].n_shared, SEED)

    assert sorted(unit_id for own_list in split.values() for unit_id in own_list) == sorted(call_ids)
    assert sorted(len(own_list) for own_list in split.values()) == [33, 33, 34]


def test_a_repeated_unit_is_refused() -> None:
    with pytest.raises(AssertionError, match="twice"):
        split_between_labellers(["u1", "u1"], LABELLERS, 0, SEED)


def test_the_assignment_lists_unit_ids_and_labellers_only_with_two_rows_per_shared_unit() -> None:
    assignment = assignment_table(SEC_SPLIT)

    assert list(assignment.columns) == ["unit_id", "labeller"]
    assert len(assignment) == 300
    assert (assignment.groupby("unit_id").size() == 2).sum() == 50


# ------------------------------------------------------------------ the sheets


def test_a_labellers_sheet_keeps_their_reading_order_and_has_no_marker_column() -> None:
    sheet = pd.DataFrame({"unit_id": ["a", "b", "c"], "text": ["A", "B", "C"]})

    own = labeller_sheet(sheet, ["c", "a"])

    assert own.to_dict(orient="list") == {"unit_id": ["c", "a"], "text": ["C", "A"]}


def test_a_call_sheet_holds_the_id_the_text_and_blank_label_columns_only() -> None:
    drawn = draw_blind_units(UNITS, ALL_IDS, set(), SOURCE_CALL, SEED)

    sheet = call_sheet(drawn)

    assert list(sheet.columns) == ["unit_id", "text", *LABEL_COLUMNS]
    assert (sheet[LABEL_COLUMNS] == "").all().all()


# ------------------------------------------------------------- where files go

TRIAL = load_config(PROJECT_ROOT / "config" / "trial.yaml")
CLOUD = replace(TRIAL, data_root="gs://made-up-private-bucket")


def test_sec_files_go_in_the_repo_folder_and_call_files_under_data_root() -> None:
    assert blind_set_folder(CLOUD, SOURCE_SEC) == "labeling"
    for path in (
        labeller_sheet_path(CLOUD, SOURCE_CALL, "jl"),
        answers_path(CLOUD, SOURCE_CALL, "jl"),
    ):
        assert is_under_folder(path, CLOUD.data_root)
    assert answers_path(CLOUD, SOURCE_SEC, "vd") == "labeling/test_250_sheet_vd_answers.csv"


def test_is_under_folder_is_not_fooled_by_a_folder_with_a_longer_name(tmp_path) -> None:
    assert is_under_folder("gs://bucket/labeling/x.html", "gs://bucket")
    assert not is_under_folder("gs://bucket-public/x.html", "gs://bucket")
    assert not is_under_folder("labeling/x.html", "gs://bucket")
    assert is_under_folder(str(tmp_path / "data" / "x.html"), str(tmp_path / "data"))
    assert not is_under_folder(str(tmp_path / "labeling" / "x.html"), str(tmp_path / "data"))
