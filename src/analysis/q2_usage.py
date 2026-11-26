"""Q2: do the gains come from firms that actually use AI? (Step 25)

Run with:  python -m src.analysis.q2_usage
(after `python -m src.llm.build_stage_table` and `python -m src.analysis.panel`)

Step 24 groups firms by how exposed their INDUSTRY is to AI. This step uses
the AI stage each firm itself reached (none < talks < testing < using, from
its filings and calls, Step 20) in three ways:

1. Adoption curve: per quarter, the share of high-AI and of low-AI firms at
   each stage. If high-AI firms do not adopt faster, the industry exposure
   score is not measuring what we think.
2. Adopters against non-adopters: does a firm's change in each outcome
   (average after ChatGPT minus average before) go with having reached
   `using` by 2024 Q4? This is DESCRIPTIVE, not causal: firms doing well
   have more money to adopt AI and more good news to report, and firms that
   disclose more get labelled `using` more often.
3. Hype gap: per sector and quarter, the share of firms at `talks` or above
   minus the share at `using`, i.e. how many talk about AI without using it.

Two design choices (methods review, 23 Nov 2026):

- Comparison across all exposure groups. Within the high-AI group, 23 of the
  29 firms still reporting in 2024 Q4 had reached `using`, which leaves too
  few non-adopters to publish. So item 2 pools the high, middle and low
  thirds and compares adopters with non-adopters, with the exposure group as
  a control: change = a + b x adopter + exposure-group effect + error, one
  row per firm, errors clustered by industry. Most of the comparison
  therefore comes from the middle and low groups, where both kinds of firm
  are common. Two checks: adopters must be `using` in at least
  MIN_USING_QUARTERS_CHECK quarters (one annual-report mention is not
  enough), and the share of quarters at `using` replaces the 0/1 adopter.
- The seasonal jump. Annual reports (10-Ks, filed in Q1) describe AI more
  fully than quarterly filings, so the `using` share jumps every Q1 (in the
  trial: 35% of high-AI firms in Q1 against 11 to 17% in other quarters,
  from SEC filings; calls show no jump). Items 1 and 3 are written per
  quarter and the charts average each line over four quarters, which always
  hold one Q1. (A firm's highest stage over four quarters was tried and
  rejected: one stray `using` label then counts for a whole year, which
  turned the flat 21 to 25% of 2019-2022 into a false 48-52% hump in
  2019-2020.) The adopter definition needs no fix: adoption is a state a
  firm reaches once, and every trial adopter is labelled `using` again
  after 2024 Q4.

One more check, on outliers. The share-of-quarters result in item 2 could
rest on a few firms, so it is run again two ways: without the makers of
computers, chips and electronics (NAICS 334), and with each outcome's top
and bottom 1% of firm changes left out.

The outcomes are Step 24's: margin bounded to [-1, 1], log revenue per
employee and analyst forecast revisions, up to 2026 Q2.

It writes results/q2_usage.csv (item 2, means by group and adoption),
results/q2_usage_association.csv (item 2, the coefficient b),
results/q2_usage_checks.csv (the outlier check on item 2),
results/q2_adoption.csv (item 1) and results/q2_hype_gap.csv (item 3);
src/charts/make_charts.py draws items 1 and 3. Licence rule: every cell
covers at least MIN_FIRMS_PER_PUBLIC_CELL firms; smaller cells are dropped
whole, firm count included.
"""

import numpy as np
import pandas as pd
import pyfixest as pf
from scipy import stats

from src.analysis.q2_event_study import (
    EVENT_QUARTER, HIGH, LAST_QUARTER, LOW, MARGIN_BOUNDS, OUTCOMES, SIGNIFICANCE, wild_p,
)
from src.common.config import load_config
from src.common.paths import data_path, read_parquet, results_path
from src.llm.build_stage_table import MIN_FIRMS_PER_PUBLIC_CELL, SECTOR_DIGITS, STAGE_RANK, USING
from src.llm.labels import STAGES

ADOPTION_DEADLINE = pd.Period("2024Q4", freq="Q")
TALKS = "talks"
ADOPTERS, NON_ADOPTERS = "using by 2024 Q4", "not using by 2024 Q4"
MIN_USING_QUARTERS_CHECK = 2
USING_SHARE_VARIANT = "share of quarters using, 2022 Q4 to 2024 Q4"

# The outlier checks ask whether a few firms create the "heavier AI users do
# better" association on their own.
#
# NAICS codes starting with 334 are the makers of computers, chips and
# electronics. Firms like Nvidia both SELL the hardware AI runs on, so their
# revenue rose with the AI boom, and report heavy AI use of their own. Their
# gains would then come from selling AI, not from using it, and a handful of
# them could produce the whole association.
COMPUTER_AND_CHIP_MAKERS_NAICS_PREFIX = "334"
# The share of firms cut from EACH end of an outcome's changes. 1% is the
# usual choice: it removes the few extreme firms that can pull a regression
# line towards themselves, and keeps 98% of the sample.
TRIM_SHARE_PER_TAIL = 0.01
CHECK_ALL_FIRMS = "all firms"
CHECK_WITHOUT_CHIP_MAKERS = "without NAICS 334 (makers of computers, chips and electronics)"
CHECK_TRIMMED = "top and bottom 1% of each outcome's changes left out"


# ============================================================ stages


def known_stages(stages: pd.DataFrame) -> pd.DataFrame:
    """Firm-quarters with a known stage, up to LAST_QUARTER, with quarter as a Period."""
    known = stages.dropna(subset=["stage"])
    known = known.assign(quarter=pd.PeriodIndex(known["quarter"], freq="Q"))
    return known[known["quarter"] <= LAST_QUARTER]


def adoption_curve(stages: pd.DataFrame, groups: pd.Series) -> pd.DataFrame:
    """Per exposure group and quarter: number of firms and the share at each stage."""
    known = stages.assign(group=stages["gvkey"].map(groups))
    known = known[known["group"].isin([HIGH, LOW])]
    counts = pd.crosstab([known["group"], known["quarter"]], known["stage"]).reindex(columns=STAGES, fill_value=0)
    n_firms = counts.sum(axis="columns")
    shares = counts.div(n_firms, axis="index").add_prefix("share_").assign(n_firms=n_firms)
    return shares[n_firms >= MIN_FIRMS_PER_PUBLIC_CELL].reset_index()


def hype_gap(stages: pd.DataFrame, sectors: pd.Series) -> pd.DataFrame:
    """Per sector and quarter: share at talks or above, share at using, and the gap between them."""
    known = stages.assign(sector=stages["gvkey"].map(sectors)).dropna(subset=["sector"])
    rank = known["stage"].map(STAGE_RANK)
    grouped = known.assign(talks_or_above=rank >= STAGE_RANK[TALKS], using=known["stage"] == USING).groupby(
        ["sector", "quarter"]
    )
    table = grouped.agg(n_firms=("gvkey", "nunique"), share_talks_or_above=("talks_or_above", "mean"),
                        share_using=("using", "mean"))
    table = table.assign(hype_gap=table["share_talks_or_above"] - table["share_using"])
    return table[table["n_firms"] >= MIN_FIRMS_PER_PUBLIC_CELL].reset_index()


# ======================================================= adopters vs not


def adoption_class(stages: pd.DataFrame, min_using_quarters: int = 1) -> pd.Series:
    """Per firm labelled by the deadline: ADOPTERS or NON_ADOPTERS.

    An adopter is `using` in at least `min_using_quarters` quarters up to the
    deadline; a non-adopter in none. With a minimum above 1, a firm `using`
    in some quarters but fewer than the minimum is neither, and is left out.
    """
    by_deadline = stages[stages["quarter"] <= ADOPTION_DEADLINE]
    using_quarters = by_deadline.assign(using=by_deadline["stage"] == USING).groupby("gvkey")["using"].sum()
    classes = pd.Series(pd.NA, index=using_quarters.index, dtype="object")
    classes[using_quarters == 0] = NON_ADOPTERS
    classes[using_quarters >= min_using_quarters] = ADOPTERS
    return classes.dropna()


def using_intensity(stages: pd.DataFrame) -> pd.Series:
    """Per firm: the share of its labelled quarters from ChatGPT to the deadline that are at `using`."""
    window = stages[(stages["quarter"] >= EVENT_QUARTER) & (stages["quarter"] <= ADOPTION_DEADLINE)]
    return (window["stage"] == USING).groupby(window["gvkey"]).mean()


def outcome_changes(panel: pd.DataFrame) -> pd.DataFrame:
    """Per firm: each outcome's average after ChatGPT minus its average before."""
    after = panel["quarter"] >= EVENT_QUARTER
    means = panel.groupby(["gvkey", after.rename("after")])[[o.name for o in OUTCOMES]].mean().unstack("after")
    return pd.DataFrame({o.name: means[(o.name, True)] - means[(o.name, False)] for o in OUTCOMES})


def firm_table(panel: pd.DataFrame, stages: pd.DataFrame) -> pd.DataFrame:
    """One row per scored firm still reporting in the deadline quarter: outcome changes, group, industry, adoption.

    Only firms reporting in 2024 Q4 are compared, so a firm that simply
    stopped reporting is not mistaken for one that never adopted.
    """
    reporting = set(panel.loc[panel["quarter"] == ADOPTION_DEADLINE, "gvkey"])
    scored = panel[panel["gvkey"].isin(reporting) & panel["group"].notna()]
    facts = scored.drop_duplicates("gvkey").set_index("gvkey")[["group", "naics4"]]
    table = outcome_changes(scored).join(facts)
    return table.assign(
        adoption=table.index.map(adoption_class(stages)),
        adoption_check=table.index.map(adoption_class(stages, MIN_USING_QUARTERS_CHECK)),
        using_share=table.index.map(using_intensity(stages)),
    )


def means_by_group(firms: pd.DataFrame) -> pd.DataFrame:
    """Per outcome, exposure group and adoption class: firm count, mean and median change."""
    long = firms.dropna(subset=["adoption"]).melt(id_vars=["group", "adoption"], value_vars=[o.name for o in OUTCOMES],
                                                  var_name="outcome", value_name="change").dropna()
    table = long.groupby(["outcome", "group", "adoption"])["change"].agg(n_firms="count", mean="mean", median="median")
    return table[table["n_firms"] >= MIN_FIRMS_PER_PUBLIC_CELL].reset_index()


def association(firms: pd.DataFrame, outcome: str, regressor: str, variant: str) -> dict | None:
    """b from change = a + b x regressor + exposure-group effect, clustered by industry; None under the licence minimum.

    `regressor` is a 0/1 adopter column, or the share of quarters at `using`.
    The firm counts are of firms with any `using` (regressor above 0) and none.
    """
    rows = firms.dropna(subset=[outcome, regressor, "group", "naics4"])
    n_with, n_without = int((rows[regressor] > 0).sum()), int((rows[regressor] == 0).sum())
    if min(n_with, n_without) < MIN_FIRMS_PER_PUBLIC_CELL:
        return None
    # pyfixest's wild bootstrap needs number-coded fixed-effect and cluster columns.
    rows = rows.assign(group_id=pd.factorize(rows["group"])[0], cluster_id=pd.factorize(rows["naics4"])[0])
    fit = pf.feols(f"{outcome} ~ {regressor} | group_id", data=rows, vcov={"CRV1": "cluster_id"})
    b, se = float(fit.coef()[regressor]), float(fit.se()[regressor])
    n_clusters = rows["cluster_id"].nunique()
    critical = stats.t.ppf(1 - SIGNIFICANCE / 2, n_clusters - 1)
    return dict(outcome=outcome, variant=variant, b=b, se=se, ci_low=b - critical * se, ci_high=b + critical * se,
                p_cluster=float(fit.pvalue()[regressor]), p_wild=wild_p(fit, regressor),
                n_firms_using=n_with, n_firms_not_using=n_without, n_clusters=int(n_clusters))


def associations(firms: pd.DataFrame) -> pd.DataFrame:
    """b for every outcome: the main adopter split, the stricter split, and the share of quarters at `using`."""
    firms = firms.assign(adopter=(firms["adoption"] == ADOPTERS).astype(float).where(firms["adoption"].notna()),
                         adopter_check=(firms["adoption_check"] == ADOPTERS).astype(float).where(
                             firms["adoption_check"].notna()))
    specs = [("adopter", "using by 2024 Q4"),
             ("adopter_check", f"using in at least {MIN_USING_QUARTERS_CHECK} quarters by 2024 Q4"),
             ("using_share", USING_SHARE_VARIANT)]
    rows = [association(firms, outcome.name, regressor, variant) for outcome in OUTCOMES for regressor, variant in specs]
    return pd.DataFrame([row for row in rows if row is not None])


# ======================================================== outlier checks


def without_computer_and_chip_makers(firms: pd.DataFrame) -> pd.DataFrame:
    """The firm table without the firms whose industry code starts with 334."""
    is_maker = firms["naics4"].astype(str).str.startswith(COMPUTER_AND_CHIP_MAKERS_NAICS_PREFIX)
    return firms[~is_maker]


def trim_extreme_changes(firms: pd.DataFrame) -> pd.DataFrame:
    """The firm table with each outcome's top and bottom 1% of changes set to missing.

    Each outcome is trimmed on its own. A firm with an extreme margin change
    loses only its margin value and still counts for the other outcomes,
    because `association` drops a firm only when the outcome it is fitting
    is missing.
    """
    trimmed = firms.copy()
    for outcome in OUTCOMES:
        low, high = firms[outcome.name].quantile([TRIM_SHARE_PER_TAIL, 1 - TRIM_SHARE_PER_TAIL])
        trimmed[outcome.name] = firms[outcome.name].where(firms[outcome.name].between(low, high))
    return trimmed


def outlier_checks(firms: pd.DataFrame) -> pd.DataFrame:
    """b on the share of quarters at `using`, per outcome, for all firms and for each outlier check.

    The all-firms rows repeat the share-of-quarters rows of `associations`,
    so this table can be read without the other file. A check with under
    the licence minimum of firms on a side is left out, as in `associations`.
    """
    samples = [(CHECK_ALL_FIRMS, firms),
               (CHECK_WITHOUT_CHIP_MAKERS, without_computer_and_chip_makers(firms)),
               (CHECK_TRIMMED, trim_extreme_changes(firms))]
    rows = []
    for outcome in OUTCOMES:
        for check, sample in samples:
            row = association(sample, outcome.name, "using_share", USING_SHARE_VARIANT)
            if row is not None:
                rows.append(dict(outcome=row.pop("outcome"), check=check, **row))
    return pd.DataFrame(rows)


def main() -> None:
    cfg = load_config()
    stages = known_stages(read_parquet(data_path(cfg, "derived", "ai_stage.parquet")))
    panel = read_parquet(data_path(cfg, "derived", "panel.parquet"))
    panel = panel.assign(
        quarter=pd.PeriodIndex(panel["quarter"].astype(str), freq="Q"),
        operating_margin_bounded=panel["operating_margin_unclipped"].clip(*MARGIN_BOUNDS),
        log_revenue_per_employee=np.log(panel["revenue_per_employee"]),
    )
    panel = panel[panel["quarter"] <= LAST_QUARTER]
    firm_facts = panel.drop_duplicates("gvkey").set_index("gvkey")

    curve = adoption_curve(stages, firm_facts["group"])
    gap = hype_gap(stages, firm_facts["naics4"].str[:SECTOR_DIGITS])
    firms = firm_table(panel, stages)
    means = means_by_group(firms)
    linked = associations(firms)
    checks = outlier_checks(firms)

    # The results folder comes from the config, so the trial run writes to
    # results/trial/ and can never overwrite the cloud run's results/.
    results = results_path(cfg)
    results.mkdir(parents=True, exist_ok=True)
    means.to_csv(results / "q2_usage.csv", index=False)
    linked.to_csv(results / "q2_usage_association.csv", index=False)
    checks.to_csv(results / "q2_usage_checks.csv", index=False)
    curve.to_csv(results / "q2_adoption.csv", index=False)
    gap.to_csv(results / "q2_hype_gap.csv", index=False)

    year = curve["quarter"].dt.year
    print("Share at `using`, average over the year's quarters:")
    print(curve.groupby(["group", year])[f"share_{USING}"].mean().unstack("group").map("{:.1%}".format).to_string())
    print("Change after ChatGPT by exposure group and adoption (descriptive):")
    print(means.round(4).to_string(index=False))
    print("Adopters against non-adopters, exposure group held fixed (association, not effect):")
    print(linked.round(4).to_string(index=False))
    print("Heavier users, with possible outliers removed (association, not effect):")
    print(checks.round(4).to_string(index=False))
    latest = gap[gap["quarter"] == gap["quarter"].max()]
    print(f"Hype gap in {gap['quarter'].max()}, by sector:")
    print(latest[["sector", "n_firms", "share_talks_or_above", "share_using", "hype_gap"]].round(3).to_string(index=False))


if __name__ == "__main__":
    main()
