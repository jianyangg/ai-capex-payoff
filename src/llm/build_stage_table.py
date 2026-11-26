"""Turn the unit labels into one AI stage per firm and quarter (Step 20).

Run with:  python -m src.llm.build_stage_table
(after `python -m src.llm.label_units --source sec` and `--source call`)

The LLM labelled short units of text (Step 16). The analysis needs one
stage per firm-quarter, built in three moves:

1. Per firm, quarter and source, the highest stage among its units. This is
   the guide's rule "pick the highest stage with explicit evidence": one
   unit that shows the firm using AI is enough, however many other units
   only talk about it. A firm-quarter whose documents never mention AI was
   already given `none` by build_units.py (stage_prefilled).
2. Per firm and quarter, the higher of the SEC stage and the call stage. A
   firm-quarter with no call has only its SEC stage: a missing document
   means "we don't know", not `none` (see build_units.py).
3. Per firm, first_using_quarter: the first quarter it is `using`. Step 25
   compares outcomes before and after this quarter.

A unit the LLM could not label (an error after its retries) makes its
firm-quarter-source stage unknown (empty), and so the combined stage too.
Ignoring the unit instead could make the firm look lower than it is, e.g.
when the failed unit was its only `using` evidence.

It writes:
- <data_root>/derived/ai_stage.parquet: one row per firm-quarter with
  stage_sec, stage_call, stage and first_using_quarter. Private: it is built
  on WRDS call text and firm identifiers.
- results/stage_by_industry_quarter.csv: per 2-digit NAICS sector and
  quarter, the number of firms and the share at each stage. A share with
  fewer than MIN_FIRMS_PER_PUBLIC_CELL firms is left out (licence rule), so
  this file may be shared.

It prints counts and shares only, never a firm.
"""

import pandas as pd

from src.common.config import PROJECT_ROOT, load_config
from src.common.paths import data_path, read_parquet, results_path, write_parquet
from src.llm.build_units import FIRM_QUARTER, SOURCE_CALL, SOURCE_SEC
from src.llm.label_units import labels_folder, read_labels
from src.llm.labels import STAGES

SOURCES = [SOURCE_SEC, SOURCE_CALL]
FIRM_QUARTER_SOURCE = [*FIRM_QUARTER, "source"]
USING = "using"

# Stage order as numbers (none=0 < talks=1 < testing=2 < using=3), so "the
# highest stage" is a plain max(). labels.py keeps STAGES in this order.
STAGE_RANK = {stage: rank for rank, stage in enumerate(STAGES)}

# The licence rule for anything public: no figure may describe fewer than 5 firms.
MIN_FIRMS_PER_PUBLIC_CELL = 5
# The 2-digit NAICS sector is the first two digits of the 4-digit industry code.
SECTOR_DIGITS = 2

PUBLIC_TABLE_FILE = "stage_by_industry_quarter.csv"


def check_labels(units: pd.DataFrame, labels: pd.DataFrame) -> None:
    """Stop unless every unit has exactly one label, all from one prompt version.

    A unit without a label means the labelling run did not finish. Building
    the table anyway would quietly give its firm-quarter a lower stage.
    """
    assert labels["unit_id"].is_unique, "a unit has two labels"
    missing = set(units["unit_id"]) - set(labels["unit_id"])
    assert not missing, f"{len(missing):,} units have no label yet; finish label_units first"
    versions = labels["prompt_version"].dropna().unique()
    assert len(versions) == 1, f"labels come from several prompt versions: {sorted(versions)}"


def source_stages(units: pd.DataFrame, labels: pd.DataFrame) -> pd.DataFrame:
    """Return the highest stage per firm, quarter and source; empty if any unit failed.

    `rank` is NaN for a failed unit. max() skips NaN, so `failed` is counted
    separately and blanks the result: a failed unit's stage is unknown, not
    absent.
    """
    labelled = units.merge(labels[["unit_id", "stage", "error"]], on="unit_id", validate="one_to_one")
    labelled = labelled.assign(
        rank=labelled["stage"].map(STAGE_RANK), failed=labelled["error"].notna()
    )
    grouped = labelled.groupby(FIRM_QUARTER_SOURCE)
    best = grouped["rank"].max().where(~grouped["failed"].any())
    return best.map(dict(enumerate(STAGES))).rename("stage").reset_index()


def all_source_stages(firm_quarters: pd.DataFrame, from_units: pd.DataFrame) -> pd.DataFrame:
    """One row per firm, quarter and source the firm has a document for, with its stage.

    The firm-quarters with no AI text get the prefilled `none`; the others
    get their units' stage (empty when unknown). A source the firm-quarter
    has no document for has no row at all, which keeps "no call" apart from
    "a call whose stage is unknown".
    """
    prefilled = firm_quarters.loc[firm_quarters["n_units"] == 0, [*FIRM_QUARTER_SOURCE, "stage_prefilled"]]
    prefilled = prefilled.rename(columns={"stage_prefilled": "stage"})
    stages = pd.concat([prefilled, from_units], ignore_index=True)
    assert not stages.duplicated(FIRM_QUARTER_SOURCE).any(), "a firm-quarter-source got two stages"
    assert len(stages) == len(firm_quarters), "every firm-quarter-source needs exactly one stage"
    return stages


def combine_sources(stages: pd.DataFrame) -> pd.DataFrame:
    """Return one row per firm-quarter: stage_sec, stage_call, stage and first_using_quarter.

    `stage` is the higher of the sources' stages, and unknown when any of
    them is unknown, since the unknown one might have been higher.
    """
    ranked = stages.assign(rank=stages["stage"].map(STAGE_RANK))
    grouped = ranked.groupby(FIRM_QUARTER)
    best = grouped["rank"].max().where(~grouped["rank"].apply(lambda ranks: ranks.isna().any()))
    wide = stages.pivot(index=FIRM_QUARTER, columns="source", values="stage").reindex(columns=SOURCES)
    table = wide.add_prefix("stage_").assign(stage=best.map(dict(enumerate(STAGES)))).reset_index()
    table.columns.name = None
    # Quarters are text like "2024Q3", which sort in time order, so min() is the earliest.
    first_using = table[table["stage"] == USING].groupby("gvkey")["quarter"].min()
    return table.assign(first_using_quarter=table["gvkey"].map(first_using))


def industry_quarter_shares(stages: pd.DataFrame, exposure: pd.DataFrame) -> pd.DataFrame:
    """Return, per sector and quarter, the number of firms and the share at each stage.

    Firm-quarters with an unknown stage are left out of both. A sector-quarter
    with fewer than MIN_FIRMS_PER_PUBLIC_CELL firms is dropped whole, its firm
    count too: even a count of 1 or 2 points at specific firms. The file holds
    no totals, so a dropped row cannot be worked out from the others.
    """
    sectors = exposure[["gvkey", "naics4"]].assign(sector=exposure["naics4"].str[:SECTOR_DIGITS])
    known = stages.dropna(subset=["stage"]).merge(sectors[["gvkey", "sector"]], on="gvkey")
    counts = pd.crosstab([known["sector"], known["quarter"]], known["stage"]).reindex(
        columns=STAGES, fill_value=0
    )
    n_firms = counts.sum(axis="columns")
    shares = counts.div(n_firms, axis="index").add_prefix("share_")
    big_enough = n_firms >= MIN_FIRMS_PER_PUBLIC_CELL
    return shares.assign(n_firms=n_firms)[big_enough].reset_index()


def print_checks(stages: pd.DataFrame) -> None:
    """Print counts and shares over all firms only."""
    print(f"Firm-quarters: {len(stages):,}, firms: {stages['gvkey'].nunique():,}")
    # An empty stage_sec or stage_call means no document of that kind, or a
    # failed unit; an empty `stage` always means a failed unit.
    empty_names = {"stage_sec": "no filing or failed", "stage_call": "no call or failed", "stage": "unknown (failed unit)"}
    for column, empty_name in empty_names.items():
        counts = stages[column].fillna(empty_name).value_counts().reindex([*STAGES, empty_name], fill_value=0)
        print(f"{column}: " + ", ".join(f"{stage} {n:,}" for stage, n in counts.items()))
    year = stages["quarter"].str[:4]
    share_using = (stages["stage"] == USING).groupby(year).mean()
    print("Share of firm-quarters at `using`, by year:")
    print(share_using.map("{:.1%}".format).to_string())
    print(f"Firms ever `using`: {stages['first_using_quarter'].notna().groupby(stages['gvkey']).any().sum():,}")


def main() -> None:
    cfg = load_config()
    units = read_parquet(data_path(cfg, "derived", "units.parquet"), columns=["unit_id", *FIRM_QUARTER_SOURCE])
    firm_quarters = read_parquet(data_path(cfg, "derived", "firm_quarters.parquet"))
    labels = pd.concat([read_labels(labels_folder(cfg, source)) for source in SOURCES], ignore_index=True)
    check_labels(units, labels)

    stages = combine_sources(all_source_stages(firm_quarters, source_stages(units, labels)))
    output = data_path(cfg, "derived", "ai_stage.parquet")
    write_parquet(stages, output)

    exposure = read_parquet(data_path(cfg, "derived", "exposure.parquet"), columns=["gvkey", "naics4"])
    public = industry_quarter_shares(stages, exposure)
    # The results folder comes from the config, so the trial run writes to
    # results/trial/ and can never overwrite the cloud run's results/.
    public_table = results_path(cfg, PUBLIC_TABLE_FILE)
    public_table.parent.mkdir(parents=True, exist_ok=True)
    public.to_csv(public_table, index=False)

    print(f"Wrote {output} and {public_table.relative_to(PROJECT_ROOT)}")
    print_checks(stages)


if __name__ == "__main__":
    main()
