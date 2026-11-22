"""Score every study firm's industry by how exposed its jobs are to AI (Step 9).

Run with:  python -m src.analysis.exposure
(after `python -m src.ingest.public_download` has fetched the public files)

The question behind the score: of the work done by an industry's employees,
how much could a language model do? Research question 2 compares firms in
high-exposure industries with firms in low-exposure ones, before and after
ChatGPT. For that comparison to be fair the score must not depend on what the
firms did afterwards, so it is built from public data that describes the
industry, not the firm, and that was collected before ChatGPT (BLS, May 2022).

How the score is built:

1. Each job has a score: the share of its tasks a language model could speed
   up (Eloundou et al. 2023, "GPTs are GPTs").
2. BLS says how many people hold each job in each industry.
3. Industry score = the average job score, weighted by employment. A job
   held by 10,000 of an industry's workers counts ten times as much as a job
   held by 1,000.
4. A firm gets the score of the industry its NAICS code falls in. (NAICS is
   the US government's industry code. It reads left to right from broad to
   narrow: 51 = Information, 513 = Publishing, 5132 = Software Publishers.)
5. Firms are ranked by score and cut into thirds: low_ai, mid and high_ai.

It writes two Parquet files under <data_root>/derived/:

- exposure_by_industry.parquet  one row per BLS industry (public data);
- exposure.parquet              one row per study firm. A firm that could not
                                be matched keeps empty scores and an empty
                                group. It is never given another industry's
                                score, so it drops out of question 2.

Licence rule: the firm list is WRDS data. This script prints firm counts
only. The industry lists it prints come from the public BLS file.
"""

import re
import zipfile

import pandas as pd

from src.common.config import Config, load_config
from src.common.paths import data_path, open_file, read_parquet, write_parquet
from src.ingest.public_download import ELOUNDOU_FILE, FELTEN_FILE, public_path

# --- BLS Occupational Employment and Wage Statistics, May 2022 ---------------
BLS_ZIP_FILE = "oesm22in4.zip"
# The zip holds eight workbooks. This one has employment by job within each
# 4-digit NAICS industry, and this sheet of it has the data.
BLS_WORKBOOK = "oesm22in4/nat4d_M2022_dl.xlsx"
BLS_SHEET = "Nat4d_M2022_dl"
BLS_COLUMNS = ["NAICS", "NAICS_TITLE", "OCC_CODE", "O_GROUP", "TOT_EMP"]
# BLS lists each job at several levels of detail ("Management Occupations",
# then "Top Executives", then "Chief Executives"). Only the finest level is
# kept. Adding up several levels would count the same workers more than once.
DETAILED_JOB = "detailed"

# How BLS writes its industry codes. They are always 6 characters long:
#   "513200"  one 4-digit industry (5132), padded with two zeros;
#   "484000"  a whole 3-digit industry (484, Truck Transportation) that BLS
#             does not split further, padded with three zeros;
#   "3250A1"  several 4-digit industries reported as one. Its title names
#             them: "Chemical Manufacturing (3251, 3252, 3253, and 3259 only)".
THREE_DIGIT_PADDING = "000"
COMBINED_INDUSTRY_MARKER = "A"
FOUR_DIGIT_CODE = re.compile(r"\b\d{4}\b")
NAICS3_LENGTH = 3
NAICS4_LENGTH = 4

# --- Job scores (Eloundou et al.) --------------------------------------------
# Jobs are numbered by the SOC system. BLS uses the 6-digit form "11-1011";
# the O*NET database used by Eloundou et al. adds a 2-digit suffix for finer
# variants of the same job: "11-1011.00", "11-1011.03". Cutting the text to
# the length of the 6-digit form removes the suffix.
ONET_CODE_COLUMN = "O*NET-SOC Code"
SOC_CODE_LENGTH = len("11-1011")
# The main score is rated by people, the check score by GPT-4. "beta" is the
# paper's middle measure: tasks a language model speeds up directly count in
# full, and tasks that would also need extra software built around the model
# count half.
JOB_SCORE_COLUMNS = {"human_rating_beta": "score", "dv_rating_beta": "score_dv"}
SCORE_COLUMNS = list(JOB_SCORE_COLUMNS.values())
# The last digit of a SOC code says how fine it is. "31-1121" (Home Health
# Aides) and "31-1122" (Personal Care Aides) are detailed jobs; "31-1120" is
# the "broad" job that contains both. Replacing the last digit of a detailed
# code with this digit gives the code of its broad job.
BROAD_JOB_LAST_DIGIT = "0"

# --- Second, independent score (Felten, Raj and Seamans) ---------------------
# This sheet already has one score per industry, under the same 6-character
# industry codes that BLS uses.
FELTEN_SHEET = "LM AIIE"
FELTEN_COLUMNS = {"NAICS": "bls_naics", "Language Modeling AIIE": "score_felten"}
ALL_SCORE_COLUMNS = [*SCORE_COLUMNS, "score_felten"]

# --- Firm groups -------------------------------------------------------------
# From lowest score to highest, because pd.qcut names its bins in that order.
GROUP_LABELS = ["low_ai", "mid", "high_ai"]

N_INDUSTRIES_TO_PRINT = 10
EXPOSURE_COLUMNS = ["gvkey", "naics4", *ALL_SCORE_COLUMNS, "group"]


# --- Reading the inputs ------------------------------------------------------


def read_bls_jobs(cfg: Config) -> pd.DataFrame:
    """Return the BLS sheet: one row per (industry, job), every value as text.

    The workbook is read straight out of the zip, so nothing has to be
    unpacked first. Everything is read as text (dtype=str) so pandas cannot
    turn the industry code "113300" into the number 113300.
    """
    with (
        open_file(public_path(cfg, BLS_ZIP_FILE)) as zip_file,
        zipfile.ZipFile(zip_file) as archive,
        archive.open(BLS_WORKBOOK) as workbook,
    ):
        return pd.read_excel(workbook, sheet_name=BLS_SHEET, usecols=BLS_COLUMNS, dtype=str)


def read_eloundou(cfg: Config) -> pd.DataFrame:
    """Return the job-level scores of Eloundou et al., one row per O*NET job."""
    with open_file(public_path(cfg, ELOUNDOU_FILE)) as f:
        return pd.read_csv(f)


def read_felten(cfg: Config) -> pd.DataFrame:
    """Return Felten et al.'s industry score: columns bls_naics and score_felten."""
    with open_file(public_path(cfg, FELTEN_FILE)) as f:
        felten = pd.read_excel(f, sheet_name=FELTEN_SHEET, dtype={"NAICS": str})
    return felten.rename(columns=FELTEN_COLUMNS)[list(FELTEN_COLUMNS.values())]


# --- Jobs: from job scores to industry scores --------------------------------


def job_scores(eloundou: pd.DataFrame) -> pd.DataFrame:
    """Return one row per 6-digit job code with the columns score and score_dv.

    Several O*NET jobs can share one 6-digit code (11-1011.00 Chief
    Executives and 11-1011.03 Chief Sustainability Officers). BLS counts
    their workers together, so their scores are averaged. It is a plain
    average because nobody publishes how the workers split between them.
    """
    occ_code = eloundou[ONET_CODE_COLUMN].str[:SOC_CODE_LENGTH].rename("occ_code")
    scores = eloundou.rename(columns=JOB_SCORE_COLUMNS)[SCORE_COLUMNS]
    return scores.groupby(occ_code).mean().reset_index()


def broad_job_scores(detailed_scores: pd.DataFrame) -> pd.DataFrame:
    """Return one row per broad job code: the average score of its detailed jobs.

    Why this is needed: for some jobs BLS does not publish the detailed
    codes. It reports the broad job in their place, in the same rows and
    marked "detailed" like any other. The largest case is 31-1120, Home
    Health and Personal Care Aides, which stands for 31-1121 plus 31-1122.
    Eloundou et al. score the detailed codes, so an exact join finds nothing
    for 31-1120 and those workers would drop out of the industry's score.

    This is the same step as in job_scores, one level up: the workers are
    counted together, so the scores of the jobs they hold are averaged.
    """
    broad_code = (detailed_scores["occ_code"].str[:-1] + BROAD_JOB_LAST_DIGIT).rename("occ_code")
    return detailed_scores[SCORE_COLUMNS].groupby(broad_code).mean().reset_index()


def parse_employment(tot_emp: pd.Series) -> pd.Series:
    """Turn BLS employment text into numbers; non-numeric markers become missing.

    BLS writes "**" where it withholds a number. That means "not published",
    not "nobody works here", so it must become a missing value (NaN) and not
    0. errors="coerce" does exactly that for any text that is not a number.
    """
    return pd.to_numeric(tot_emp, errors="coerce")


def detailed_jobs(bls: pd.DataFrame) -> pd.DataFrame:
    """Keep the finest job level and tidy the names: bls_naics, occ_code, employment."""
    jobs = bls[bls["O_GROUP"] == DETAILED_JOB]
    return pd.DataFrame(
        {
            "bls_naics": jobs["NAICS"],
            "industry_title": jobs["NAICS_TITLE"],
            "occ_code": jobs["OCC_CODE"],
            "employment": parse_employment(jobs["TOT_EMP"]),
        }
    )


def unmatched_employment_share(jobs: pd.DataFrame, scored_occ_codes: set[str]) -> float:
    """Return the share of employment in jobs that have no score.

    Measured in workers, not in rows: an unscored job with 50 workers
    matters far less than one with 500,000. Rows with missing employment add
    nothing to either sum (pandas skips NaN when summing).
    """
    is_unmatched = ~jobs["occ_code"].isin(scored_occ_codes)
    return jobs.loc[is_unmatched, "employment"].sum() / jobs["employment"].sum()


def industry_scores(jobs: pd.DataFrame, scores: pd.DataFrame) -> pd.DataFrame:
    """Return one row per industry with its employment-weighted mean job scores.

    weighted mean = sum(score * employment) / sum(employment)

    A job counts only if it has both a score and an employment number: the
    inner join drops jobs without a score, and dropna drops jobs whose
    employment BLS withheld. The denominator is the employment of the jobs
    that count, so the weights of every industry add up to 1.
    """
    # validate: stop if a job code has two score rows, which would count its
    # workers twice.
    scored = jobs.dropna(subset="employment").merge(scores, on="occ_code", validate="many_to_one")
    weighted = scored[SCORE_COLUMNS].mul(scored["employment"], axis=0)
    by_industry = [scored["bls_naics"], scored["industry_title"]]
    employment = scored.groupby(by_industry)["employment"].sum()
    means = weighted.groupby(by_industry).sum().div(employment, axis=0)
    return means.assign(scored_employment=employment).reset_index()


# --- Firms: from a NAICS code to an industry score ---------------------------


def covered_naics_prefixes(bls_naics: str, industry_title: str) -> list[str]:
    """Return the NAICS codes (3 or 4 digits) that one BLS industry row covers.

    "513200" -> ["5132"], "484000" -> ["484"], and a combined row such as
    "3250A1" -> the 4-digit codes named in its title. See the comment on the
    BLS code formats at the top of this file.
    """
    if COMBINED_INDUSTRY_MARKER in bls_naics:
        return FOUR_DIGIT_CODE.findall(industry_title)
    if bls_naics.endswith(THREE_DIGIT_PADDING):
        return [bls_naics[:NAICS3_LENGTH]]
    return [bls_naics[:NAICS4_LENGTH]]


def naics_prefix_to_industry(industries: pd.DataFrame) -> pd.Series:
    """Return a lookup from a 3- or 4-digit NAICS code to its BLS industry code."""
    prefixes = pd.Series(
        [
            covered_naics_prefixes(code, title)
            for code, title in zip(industries["bls_naics"], industries["industry_title"])
        ],
        index=industries["bls_naics"],
    ).explode()  # explode: one row per (BLS industry, covered code)
    lookup = pd.Series(prefixes.index, index=prefixes.values)
    # If two BLS rows claimed the same code, a firm's industry would be
    # ambiguous. Stop instead of silently picking one.
    assert lookup.index.is_unique, "two BLS industries cover the same NAICS code"
    return lookup


def naics4(naics: pd.Series) -> pd.Series:
    """Return the first 4 digits of each NAICS code, or missing if it has fewer.

    Compustat stores codes of 2 to 6 digits. A shorter code names a broader
    group of industries (51 = all of Information), which has no single
    4-digit industry, so such a firm cannot be matched.
    """
    return naics.str[:NAICS4_LENGTH].where(naics.str.len() >= NAICS4_LENGTH)


def match_firms_to_industries(firm_naics4: pd.Series, lookup: pd.Series) -> pd.Series:
    """Return each firm's BLS industry code, or missing if BLS has no such industry.

    The 4-digit code is looked up first. Where BLS reports only the whole
    3-digit industry (trucking, telecommunications, ...), that row is the BLS
    record for the firm's own industry, so the first 3 digits are looked up
    next. A firm matching neither stays unmatched.
    """
    by_four_digits = firm_naics4.map(lookup)
    by_three_digits = firm_naics4.str[:NAICS3_LENGTH].map(lookup)
    return by_four_digits.fillna(by_three_digits)


def assign_groups(scores: pd.Series) -> pd.Series:
    """Cut firms into equal-sized groups by score; firms without a score get none.

    pd.qcut finds the scores that split the firms into len(GROUP_LABELS)
    equal parts and labels each firm by the part its score falls in. Firms
    in the same industry share one score and so always land in the same
    group. That is intended (exposure is a property of the industry), and it
    is why the groups are close to, but not exactly, one third each.
    """
    return pd.qcut(scores, q=len(GROUP_LABELS), labels=GROUP_LABELS).astype(object)


def score_firms(study_firms: pd.DataFrame, industries: pd.DataFrame) -> pd.DataFrame:
    """Return one row per study firm with its industry's scores and its group."""
    firms = pd.DataFrame({"gvkey": study_firms["gvkey"], "naics4": naics4(study_firms["naics"])})
    firms["bls_naics"] = match_firms_to_industries(
        firms["naics4"], naics_prefix_to_industry(industries)
    )
    # A left join keeps every firm. A firm with no BLS industry finds no
    # partner row, so its scores stay empty.
    firms = firms.merge(industries, on="bls_naics", how="left", validate="many_to_one")
    firms["group"] = assign_groups(firms["score"])
    return firms


# --- Reporting ---------------------------------------------------------------


def print_job_match(jobs: pd.DataFrame, detailed: pd.DataFrame, scores: pd.DataFrame) -> None:
    """Print how much of BLS employment found a job score.

    `detailed` holds the scores under detailed job codes only; `scores` also
    holds the broad job codes. Both shares are printed so the effect of the
    broad codes can be seen.
    """
    exact_share = unmatched_employment_share(jobs, set(detailed["occ_code"]))
    share = unmatched_employment_share(jobs, set(scores["occ_code"]))
    print(f"BLS detailed (industry, job) rows: {len(jobs)}")
    print(f"  rows with non-numeric employment, treated as missing: {jobs['employment'].isna().sum()}")
    print(f"Share of employment in jobs with no score: {share:.2%}")
    print(f"  (it is {exact_share:.2%} if broad job codes are not matched)")


def print_firm_counts(firms: pd.DataFrame) -> None:
    """Print firm counts only. No firm, name or value may reach the terminal."""
    too_short = firms["naics4"].isna()
    not_in_bls = firms["naics4"].notna() & firms["bls_naics"].isna()
    print(f"Study firms: {len(firms)}")
    print(f"  matched to a BLS industry: {firms['score'].notna().sum()}")
    print(f"  unmatched, NAICS code shorter than {NAICS4_LENGTH} digits: {too_short.sum()}")
    print(f"  unmatched, industry missing from BLS: {not_in_bls.sum()}")
    print(f"  matched firms that also have a Felten score: {firms['score_felten'].notna().sum()}")
    print("Firms per group:")
    for group in GROUP_LABELS:
        print(f"  {group}: {(firms['group'] == group).sum()}")


def print_correlations(firms: pd.DataFrame) -> None:
    """Print how closely the three scores agree across firms (1 = perfectly).

    Each pair is compared over the firms that have both scores.
    """
    print("Correlation between the scores across matched firms:")
    print(firms[ALL_SCORE_COLUMNS].corr().round(3).to_string())


def print_extreme_industries(industries: pd.DataFrame) -> None:
    """Print the most and least exposed industries, for a person to sanity-check."""
    ranked = industries.sort_values("score", ascending=False)
    columns = ["bls_naics", "industry_title", "score"]
    for title, rows in [
        (f"{N_INDUSTRIES_TO_PRINT} highest-scoring industries:", ranked.head(N_INDUSTRIES_TO_PRINT)),
        (f"{N_INDUSTRIES_TO_PRINT} lowest-scoring industries:", ranked.tail(N_INDUSTRIES_TO_PRINT)),
    ]:
        print(title)
        print(rows[columns].round(3).to_string(index=False, header=False))


def main() -> None:
    cfg = load_config()
    jobs = detailed_jobs(read_bls_jobs(cfg))
    detailed_scores = job_scores(read_eloundou(cfg))
    scores = pd.concat([detailed_scores, broad_job_scores(detailed_scores)], ignore_index=True)
    # Left join: an industry without a Felten score keeps an empty one.
    industries = industry_scores(jobs, scores).merge(
        read_felten(cfg), on="bls_naics", how="left", validate="one_to_one"
    )

    study_firms = read_parquet(
        data_path(cfg, "wrds", "study_firms.parquet"), columns=["gvkey", "naics"]
    )
    firms = score_firms(study_firms, industries)

    write_parquet(industries, data_path(cfg, "derived", "exposure_by_industry.parquet"))
    write_parquet(firms[EXPOSURE_COLUMNS], data_path(cfg, "derived", "exposure.parquet"))

    print_job_match(jobs, detailed_scores, scores)
    print_firm_counts(firms)
    print_correlations(firms)
    print_extreme_industries(industries)


if __name__ == "__main__":
    main()
