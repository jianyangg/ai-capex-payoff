"""Checks the trial-sample draw on made-up firms. No WRDS data, no database."""

import pandas as pd
import pytest

from src.ingest.wrds_sample import (
    NO_SECTOR,
    big_tech_gvkeys,
    build_sample,
    proportional_quotas,
    sector_labels,
)

# Made-up sector sizes for the firms that are NOT Big Tech. With 100 such
# firms and a draw of 20, the exact shares are 10, 6, 3 and 1, so the expected
# per-sector counts can be read off directly. None stands for a null gsector.
SECTOR_SIZES = {"10": 50, "20": 30, "30": 15, None: 5}
BIG_TECH = {"B0001", "B0002"}
BIG_TECH_SECTOR = "10"
N_RANDOM = 20
SEED = 1


def made_up_firms() -> pd.DataFrame:
    """Return 100 ordinary firms (F0000..F0099) plus the two Big Tech firms."""
    sectors = [sector for sector, size in SECTOR_SIZES.items() for _ in range(size)]
    ordinary = pd.DataFrame(
        {"gvkey": [f"F{i:04d}" for i in range(len(sectors))], "gsector": sectors}
    )
    big_tech = pd.DataFrame({"gvkey": sorted(BIG_TECH), "gsector": BIG_TECH_SECTOR})
    return pd.concat([ordinary, big_tech], ignore_index=True)


def random_part(sample: pd.DataFrame) -> pd.DataFrame:
    return sample[~sample["is_big_tech"]]


def test_sample_size_is_exact() -> None:
    sample = build_sample(made_up_firms(), BIG_TECH, N_RANDOM, SEED)
    assert len(random_part(sample)) == N_RANDOM
    assert len(sample) == N_RANDOM + len(BIG_TECH)
    assert sample["gvkey"].is_unique


def test_per_sector_counts_follow_the_proportions() -> None:
    # Big Tech is left out before the shares are worked out, so its two firms
    # in sector "10" must not pull an extra seat towards that sector.
    firms = made_up_firms()
    sample = build_sample(firms, BIG_TECH, N_RANDOM, SEED)

    drawn = firms[firms["gvkey"].isin(random_part(sample)["gvkey"])]
    counts = sector_labels(drawn).value_counts().to_dict()

    assert counts == {"10": 10, "20": 6, "30": 3, NO_SECTOR: 1}


def test_largest_remainder_quotas_add_up() -> None:
    # Exact shares of 10 seats: 3.33 each. Two groups get 3, and the one
    # spare seat goes to the first group in sorted order.
    quotas = proportional_quotas(pd.Series({"a": 1, "b": 1, "c": 1}), 10)
    assert quotas.to_dict() == {"a": 4, "b": 3, "c": 3}

    # Exact shares of 7 seats: 4.55, 1.75, 0.70. Rounded down they use 5
    # seats; the two spare seats go to the largest remainders (.75 and .70).
    quotas = proportional_quotas(pd.Series({"a": 13, "b": 5, "c": 2}), 7)
    assert quotas.to_dict() == {"a": 4, "b": 2, "c": 1}


def test_big_tech_is_never_in_the_random_draw() -> None:
    # Draw every non-Big-Tech firm, so a leak could not go unnoticed.
    firms = made_up_firms()
    sample = build_sample(firms, BIG_TECH, len(firms) - len(BIG_TECH), SEED)

    assert set(sample.loc[sample["is_big_tech"], "gvkey"]) == BIG_TECH
    assert not set(random_part(sample)["gvkey"]) & BIG_TECH
    assert len(sample) == len(firms)


def test_same_seed_gives_same_draw() -> None:
    firms = made_up_firms()
    first = build_sample(firms, BIG_TECH, N_RANDOM, SEED)
    # Row order must not matter either: the database returns rows in any order.
    shuffled = build_sample(firms.sample(frac=1, random_state=0), BIG_TECH, N_RANDOM, SEED)
    other_seed = build_sample(firms, BIG_TECH, N_RANDOM, SEED + 1)

    pd.testing.assert_frame_equal(first, shuffled)
    assert set(first["gvkey"]) != set(other_seed["gvkey"])


def test_null_means_every_firm() -> None:
    firms = made_up_firms()
    sample = build_sample(firms, BIG_TECH, None, SEED)

    assert set(sample["gvkey"]) == set(firms["gvkey"])
    assert sample["is_big_tech"].sum() == len(BIG_TECH)


def test_two_tickers_of_one_firm_give_one_gvkey() -> None:
    ticker_gvkeys = pd.DataFrame(
        {"tic": ["AAA", "AAB", "CCC"], "gvkey": ["F0000", "F0000", "F0001"]}
    )
    found = big_tech_gvkeys(ticker_gvkeys, ["AAA", "AAB", "CCC"], {"F0000", "F0001"})
    assert found == {"F0000", "F0001"}


@pytest.mark.parametrize(
    "ticker_rows, reason",
    [
        ([], "matches no firm"),
        ([("BAD", "F0000"), ("BAD", "F0001")], "matches two firms"),
        ([("BAD", "F9999")], "matches a firm outside the study"),
    ],
    ids=lambda value: value if isinstance(value, str) else "",
)
def test_bad_ticker_stops_with_its_name(ticker_rows: list, reason: str) -> None:
    ticker_gvkeys = pd.DataFrame(ticker_rows, columns=["tic", "gvkey"])
    with pytest.raises(ValueError, match="BAD"):
        big_tech_gvkeys(ticker_gvkeys, ["BAD"], {"F0000", "F0001"})
