"""Checks the AI exposure score on made-up jobs, industries and firms.

No BLS file, no download and no WRDS data: every frame is written out here.
"""

import numpy as np
import pandas as pd
import pytest

from src.analysis.exposure import (
    MATCH_DIRECT,
    MATCH_VIA_CONCORDANCE,
    UNMATCHED_NOT_IN_BLS,
    UNMATCHED_SPLIT,
    UNMATCHED_TOO_SHORT,
    assign_groups,
    broad_job_scores,
    covered_naics_prefixes,
    detailed_jobs,
    industry_scores,
    job_scores,
    felten_scores_by_bls_industry,
    match_firms,
    match_naics_to_industries,
    naics4,
    naics_prefix_to_industry,
    parse_employment,
    score_firms,
    unmatched_employment_share,
)

SOFTWARE = ("513200", "Software Publishers")
TRUCKING = ("484000", "Truck Transportation")
CHEMICALS = ("3250A1", "Chemical Manufacturing (3251, 3252, 3253, and 3259 only)")


def made_up_industries() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "bls_naics": [SOFTWARE[0], TRUCKING[0], CHEMICALS[0]],
            "industry_title": [SOFTWARE[1], TRUCKING[1], CHEMICALS[1]],
            "score": [0.6, 0.1, 0.3],
            "score_dv": [0.7, 0.2, 0.3],
            "score_felten": [1.5, -1.0, np.nan],
        }
    )


def bls_lookup() -> pd.Series:
    industries = made_up_industries()
    return naics_prefix_to_industry(industries["bls_naics"], industries["industry_title"])


def made_up_concordance() -> pd.DataFrame:
    """2017 code -> 2022 code. 5112 was renumbered, 5191 was split, 4841 kept."""
    pairs = [
        ("511210", "513210"),  # old software publishers -> new software publishers
        ("519130", "513210"),  # internet publishing, split: part to software ...
        ("519130", "484110"),  # ... and (made up) part to trucking
        ("484110", "484110"),
        ("325110", "325110"),
        ("722511", "722511"),
    ]
    return pd.DataFrame(pairs, columns=["naics_2017", "naics_2022"])


def made_up_jobs() -> pd.DataFrame:
    """Two industries. Software has one unscored job and one withheld count."""
    rows = [
        (*SOFTWARE, "15-1252", 300.0),
        (*SOFTWARE, "11-1011", 100.0),
        (*SOFTWARE, "99-9999", 100.0),  # a job with no score
        (*SOFTWARE, "43-0000", np.nan),  # employment withheld by BLS
        (*TRUCKING, "53-3032", 50.0),
    ]
    return pd.DataFrame(rows, columns=["bls_naics", "industry_title", "occ_code", "employment"])


def made_up_job_scores() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "occ_code": ["15-1252", "11-1011", "43-0000", "53-3032"],
            "score": [0.8, 0.4, 0.9, 0.1],
            "score_dv": [1.0, 0.2, 0.9, 0.0],
        }
    )


def test_job_codes_are_cut_to_six_digits_and_averaged() -> None:
    eloundou = pd.DataFrame(
        {
            "O*NET-SOC Code": ["11-1011.00", "11-1011.03", "15-1252.00"],
            "Title": ["Chief Executives", "Chief Sustainability Officers", "Software Developers"],
            "human_rating_beta": [0.2, 0.4, 0.8],
            "dv_rating_beta": [0.5, 0.7, 1.0],
        }
    )
    scores = job_scores(eloundou).set_index("occ_code")

    assert list(scores.index) == ["11-1011", "15-1252"]
    assert scores.loc["11-1011", "score"] == pytest.approx(0.3)
    assert scores.loc["11-1011", "score_dv"] == pytest.approx(0.6)
    assert scores.loc["15-1252", "score"] == pytest.approx(0.8)


def test_broad_job_score_is_the_mean_of_its_detailed_jobs() -> None:
    detailed = pd.DataFrame(
        {
            "occ_code": ["31-1121", "31-1122", "15-1252"],
            "score": [0.1, 0.3, 0.8],
            "score_dv": [0.2, 0.2, 1.0],
        }
    )
    broad = broad_job_scores(detailed).set_index("occ_code")

    assert list(broad.index) == ["15-1250", "31-1120"]
    assert broad.loc["31-1120", "score"] == pytest.approx(0.2)
    assert broad.loc["15-1250", "score_dv"] == pytest.approx(1.0)


def test_non_numeric_employment_becomes_missing_not_zero() -> None:
    employment = parse_employment(pd.Series(["1200", "**", "30"]))

    assert employment[0] == 1200
    assert np.isnan(employment[1])
    assert employment.isna().sum() == 1


def test_only_detailed_job_rows_are_kept() -> None:
    bls = pd.DataFrame(
        {
            "NAICS": ["513200", "513200", "513200"],
            "NAICS_TITLE": ["Software Publishers"] * 3,
            "OCC_CODE": ["00-0000", "15-1252", "11-1011"],
            "O_GROUP": ["total", "detailed", "detailed"],
            "TOT_EMP": ["500", "300", "**"],
        }
    )
    jobs = detailed_jobs(bls)

    assert list(jobs["occ_code"]) == ["15-1252", "11-1011"]
    assert jobs["employment"].isna().sum() == 1


def test_unmatched_share_is_measured_in_workers() -> None:
    # 100 of the 550 workers with a known count are in the unscored job.
    scored = set(made_up_job_scores()["occ_code"])
    assert unmatched_employment_share(made_up_jobs(), scored) == pytest.approx(100 / 550)


def test_industry_score_is_the_employment_weighted_mean() -> None:
    industries = industry_scores(made_up_jobs(), made_up_job_scores()).set_index("bls_naics")

    # Software: 300 workers at 0.8 and 100 at 0.4. The unscored job and the
    # job with withheld employment take no part, in the sum or in the weights.
    assert industries.loc["513200", "score"] == pytest.approx((300 * 0.8 + 100 * 0.4) / 400)
    assert industries.loc["513200", "score_dv"] == pytest.approx((300 * 1.0 + 100 * 0.2) / 400)
    assert industries.loc["513200", "scored_employment"] == 400
    assert industries.loc["484000", "score"] == pytest.approx(0.1)
    assert industries.loc["484000", "industry_title"] == "Truck Transportation"


def test_naics4_from_codes_of_different_lengths() -> None:
    codes = naics4(pd.Series(["513210", "51321", "5132", "513", "51"]))

    assert list(codes[:3]) == ["5132", "5132", "5132"]
    assert codes[3:].isna().all()


def test_bls_industry_codes_name_the_naics_codes_they_cover() -> None:
    assert covered_naics_prefixes(*SOFTWARE) == ["5132"]
    assert covered_naics_prefixes(*TRUCKING) == ["484"]
    assert covered_naics_prefixes(*CHEMICALS) == ["3251", "3252", "3253", "3259"]


def test_codes_match_their_own_industry_or_none() -> None:
    naics = pd.Series(["513210", "4841", "3253", "3254", "7225", "51"])
    matched = match_naics_to_industries(naics, bls_lookup())

    assert list(matched[:3]) == ["513200", "484000", "3250A1"]
    # 3254 is chemicals too, but not one of the codes the combined row names.
    assert matched[3:].isna().all()


def test_three_digit_code_matches_only_a_three_digit_bls_row() -> None:
    # BLS publishes trucking (484) as one 3-digit row, but splits 513 into
    # 4-digit industries, so "513" alone does not say which one.
    matched = match_naics_to_industries(pd.Series(["484", "513", "48"]), bls_lookup())

    assert matched[0] == "484000"
    assert matched[1:].isna().all()


def test_two_industries_covering_one_code_stop_the_run() -> None:
    industries = pd.concat([made_up_industries(), made_up_industries().head(1)])
    with pytest.raises(AssertionError):
        naics_prefix_to_industry(industries["bls_naics"], industries["industry_title"])


def test_retired_2017_firm_code_is_moved_to_2022_or_left_unmatched() -> None:
    naics = pd.Series(["513210", "511210", "5112", "519130", "722511", "51"])
    matched = match_firms(naics, made_up_concordance(), bls_lookup())

    assert list(matched["match"]) == [
        MATCH_DIRECT,
        MATCH_VIA_CONCORDANCE,  # 511210 became 513210 and nothing else
        MATCH_VIA_CONCORDANCE,  # a 4-digit 2017 code works the same way
        UNMATCHED_SPLIT,  # 519130 went to two BLS industries: no guess
        UNMATCHED_NOT_IN_BLS,  # a valid 2022 code that the BLS table lacks
        UNMATCHED_TOO_SHORT,
    ]
    assert list(matched["bls_naics"][:3]) == ["513200"] * 3
    assert matched["bls_naics"][3:].isna().all()


def test_felten_scores_are_moved_from_2017_to_2022_codes() -> None:
    felten = pd.DataFrame(
        {
            "felten_naics": ["511200", "519100", "484000", "3250A1"],
            "industry_title": ["Software Publishers", "Other Information Services",
                               TRUCKING[1], CHEMICALS[1]],
            "score_felten": [2.0, 1.0, -1.0, 0.5],
        }
    )
    moved = felten_scores_by_bls_industry(felten, made_up_concordance(), bls_lookup())
    moved = moved.set_index("bls_naics")["score_felten"]

    # New code 5132 received businesses from 5112 and 5191: plain mean.
    assert moved["513200"] == pytest.approx((2.0 + 1.0) / 2)
    # Trucking and chemicals kept their codes, so Felten's own rows are used
    # as they are. The piece of 5191 that moved into trucking changes nothing.
    assert moved["484000"] == -1.0
    assert moved["3250A1"] == 0.5
    assert len(moved) == 3


def test_groups_are_thirds_and_missing_scores_get_no_group() -> None:
    scores = pd.Series([0.1, 0.2, 0.3, 0.4, 0.5, 0.6, np.nan])
    groups = assign_groups(scores)

    assert list(groups[:6]) == ["low_ai", "low_ai", "mid", "mid", "high_ai", "high_ai"]
    assert pd.isna(groups[6])


def test_firms_with_the_same_score_share_a_group() -> None:
    # Three firms in one industry sit right on the lower cut. They must stay
    # together, even though that makes the groups 5, 1 and 3 firms, not 3 each.
    groups = assign_groups(pd.Series([0.1, 0.2, 0.3, 0.3, 0.3, 0.7, 0.8, 0.9, 1.0]))

    assert list(groups[2:5]) == ["low_ai"] * 3
    assert groups.value_counts().to_dict() == {"low_ai": 5, "high_ai": 3, "mid": 1}


def test_unmatched_firms_keep_empty_scores() -> None:
    study_firms = pd.DataFrame(
        {
            "gvkey": ["F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8"],
            "naics": ["513210", "484110", "325199", "51", "722511", "484", "3251", "51321"],
        }
    )
    firms = score_firms(study_firms, made_up_industries(), made_up_concordance())
    firms = firms.set_index("gvkey")

    assert len(firms) == len(study_firms)
    assert firms.loc["F1", "score"] == 0.6
    assert firms.loc["F2", "score"] == 0.1
    assert firms.loc["F3", "score"] == 0.3
    assert pd.isna(firms.loc["F3", "score_felten"])
    # F4's code is too short and F5's industry is not in the table.
    assert firms.loc[["F4", "F5"], ["score", "score_dv", "score_felten", "group"]].isna().all(axis=None)
    assert pd.isna(firms.loc["F4", "naics4"]) and firms.loc["F5", "naics4"] == "7225"
    # F6 has a 3-digit code: it is scored, but has no 4-digit code to show.
    assert firms.loc["F6", "score"] == 0.1 and pd.isna(firms.loc["F6", "naics4"])
