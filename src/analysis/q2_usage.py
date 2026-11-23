"""Q2: do the gains come from firms that actually use AI? (Step 25)

Run with:  python -m src.analysis.q2_usage
(after `python -m src.llm.build_stage_table` and `python -m src.analysis.panel`)

Step 24 groups firms by how exposed their INDUSTRY is to AI. This step uses
the AI stage each firm itself reached (none < talks < testing < using, from
its filings and calls, Step 20) in three ways:

1. Adoption curve: per quarter, the share of high-AI and of low-AI firms at
   each stage. If high-AI firms do not adopt faster, the industry exposure
   score is not measuring what we think.
2. Gains by adoption: within the high-AI group, the change in each outcome
   (average after ChatGPT minus average before) for firms that reached
   `using` by 2024 Q4, against firms that never passed `talks`. Only firms
   still reporting in 2024 Q4 are compared, so a firm that simply stopped
   reporting is not mistaken for one that never adopted. This is
   DESCRIPTIVE, not causal: firms doing well have more money to adopt AI and
   more good news to report, so adopters may have been stronger to begin with.
3. Hype gap: per sector and quarter, the share of firms at `talks` or above
   minus the share at `using`, i.e. how many talk about AI without using it.

The outcomes are Step 24's: margin bounded to [-1, 1], log revenue per
employee and analyst forecast revisions, up to 2026 Q2.

It writes results/q2_usage.csv (item 2), results/q2_adoption.csv (item 1),
results/q2_hype_gap.csv (item 3) and results/figures/q2_adoption.png/.pdf.
Licence rule: every cell covers at least MIN_FIRMS_PER_PUBLIC_CELL firms;
smaller cells are dropped whole, firm count included.
"""

import matplotlib

matplotlib.use("Agg")  # draw to files only; no window
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.analysis.q1_reverse_dcf import RESULTS_DIR
from src.analysis.q2_event_study import EVENT_QUARTER, HIGH, LAST_QUARTER, LOW, OUTCOMES, MARGIN_BOUNDS
from src.common.config import load_config
from src.common.paths import data_path, read_parquet
from src.llm.build_stage_table import MIN_FIRMS_PER_PUBLIC_CELL, SECTOR_DIGITS, STAGE_RANK, USING
from src.llm.labels import STAGES

ADOPTION_DEADLINE = pd.Period("2024Q4", freq="Q")
TALKS = "talks"
ADOPTERS, TALKERS = "using by 2024 Q4", "never past talks"
FIGURES_DIR = RESULTS_DIR / "figures"
# Okabe-Ito colours, distinct for colour-blind readers.
GROUP_COLOURS = {HIGH: "#0072B2", LOW: "#E69F00"}
GROUP_LABELS = {HIGH: "High-AI-exposure industries", LOW: "Low-AI-exposure industries"}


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


def adoption_class(stages: pd.DataFrame) -> pd.Series:
    """Per firm: ADOPTERS (using by the deadline), TALKERS (never above talks), or missing (neither)."""
    first_using = stages[stages["stage"] == USING].groupby("gvkey")["quarter"].min()
    highest = stages.assign(rank=stages["stage"].map(STAGE_RANK)).groupby("gvkey")["rank"].max()
    classes = pd.Series(pd.NA, index=highest.index, dtype="object")
    classes[highest <= STAGE_RANK[TALKS]] = TALKERS
    classes[first_using.index[first_using <= ADOPTION_DEADLINE]] = ADOPTERS
    return classes.dropna()


def outcome_changes(panel: pd.DataFrame) -> pd.DataFrame:
    """Per firm: each outcome's average after ChatGPT minus its average before."""
    after = panel["quarter"] >= EVENT_QUARTER
    means = panel.groupby(["gvkey", after.rename("after")])[[o.name for o in OUTCOMES]].mean().unstack("after")
    return pd.DataFrame({o.name: means[(o.name, True)] - means[(o.name, False)] for o in OUTCOMES})


def gains_by_adoption(panel: pd.DataFrame, classes: pd.Series) -> pd.DataFrame:
    """Within high-AI firms reporting in the deadline quarter: mean and median change per adoption class."""
    high = panel[panel["group"] == HIGH]
    reporting = set(high.loc[high["quarter"] == ADOPTION_DEADLINE, "gvkey"])
    changes = outcome_changes(high[high["gvkey"].isin(reporting)])
    changes = changes.assign(adoption=changes.index.map(classes)).dropna(subset=["adoption"])
    long = changes.melt(id_vars="adoption", var_name="outcome", value_name="change").dropna()
    table = long.groupby(["outcome", "adoption"])["change"].agg(n_firms="count", mean="mean", median="median")
    return table[table["n_firms"] >= MIN_FIRMS_PER_PUBLIC_CELL].reset_index()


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


def plot_adoption(curve: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(8, 4.5))
    for group in (HIGH, LOW):
        rows = curve[curve["group"] == group]
        ax.plot(rows["quarter"].dt.to_timestamp(), rows[f"share_{USING}"], color=GROUP_COLOURS[group],
                linewidth=2, label=GROUP_LABELS[group])
    ax.axvline(EVENT_QUARTER.to_timestamp(), color="#555555", linewidth=1, linestyle="--")
    ax.set_ylabel("Share of firms at the `using` stage")
    ax.set_xlabel("Quarter")
    ax.yaxis.set_major_formatter(lambda value, _: f"{value:.0%}")
    ax.set_title("Firms in AI-exposed industries report using AI more often", loc="left")
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False, loc="upper left")
    fig.text(0.01, 0.01, "Stage from each firm's SEC filings and earnings calls, labelled by an LLM. "
             "Dashed line: ChatGPT's release (2022 Q4).", fontsize=7.5, color="#555555")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    for suffix in ("png", "pdf"):
        fig.savefig(FIGURES_DIR / f"q2_adoption.{suffix}", dpi=200)
    plt.close(fig)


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
    gains = gains_by_adoption(panel, adoption_class(stages))
    gap = hype_gap(stages, firm_facts["naics4"].str[:SECTOR_DIGITS])

    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    plot_adoption(curve)
    gains.to_csv(RESULTS_DIR / "q2_usage.csv", index=False)
    curve.to_csv(RESULTS_DIR / "q2_adoption.csv", index=False)
    gap.to_csv(RESULTS_DIR / "q2_hype_gap.csv", index=False)

    year = curve["quarter"].dt.year
    print("Share at `using`, average over the year's quarters:")
    print(curve.groupby(["group", year])[f"share_{USING}"].mean().unstack("group").map("{:.1%}".format).to_string())
    print("Change after ChatGPT within high-AI firms (descriptive):")
    print(gains.round(4).to_string(index=False))
    latest = gap[gap["quarter"] == gap["quarter"].max()]
    print(f"Hype gap in {gap['quarter'].max()}, by sector:")
    print(latest[["sector", "n_firms", "share_talks_or_above", "share_using", "hype_gap"]].round(3).to_string(index=False))


if __name__ == "__main__":
    main()
