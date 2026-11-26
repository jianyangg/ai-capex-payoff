"""Q1: has any company ever grown as fast as the stock prices require? (Step 23)

Run with:  python -m src.analysis.q1_base_rate
(after `python -m src.analysis.q1_reverse_dcf`,
`python -m src.ingest.wrds_pull --only sales_history` and
`python -m src.ingest.public_download`)

Step 22 found the yearly AI revenue growth g that today's Big Tech prices
need from 2026 to 2035. This step asks how often that has happened before.
It is a "base rate": out of all the times a company of similar size set out
on a 9-year stretch, how often did its sales grow at least g a year?

1. Every Compustat firm's yearly sales, 1980-2025, turned into 2025 dollars
   with the consumer price index (CPI), so growth is real growth, not
   inflation. The sample is every firm reporting in US dollars, banks and
   foreign firms filing in dollars included.
2. Step 22's g is NOMINAL (its cash flows and discount rates include
   inflation), so it is turned into real growth with the 10-year breakeven
   inflation rate on Step 22's valuation date: real = (1 + g) / (1 + pi) - 1.
   Comparing the nominal g with real history would set the bar a few points
   too high. Both versions are saved.
3. A "case" is a firm and a start year whose real sales were at least half
   the 2026 starting point (companies of comparable size). The case's growth
   is its real sales growth per year over the next 9 years, the length of
   the 2026-2035 path. Start years run to 2016, the last with 9 years after.
4. What happened 9 years later, per case:
   - grew: sales are there, so the growth is known;
   - gone: the firm has no sales that year or later (acquired, bankrupt,
     delisted). It did not achieve the growth: counting only survivors would
     make fast growth look more common than it is;
   - gap: the firm still reports later but that one year is missing. Its
     growth is unknown, so the case is left out of the shares.
5. For each Step 22 row (group, starting point, discount rate, margin): the
   share of cases that grew at least the required real g, the number of
   firms with at least one such case, and a 95% upper bound on the share of
   FIRMS that could do it, since one firm's overlapping 9-year windows are
   not independent tries.

Because the shares come out at or near zero, three more tables say how far
off history is:
- exceedance: per size cut-off, the share of cases and number of firms whose
  real growth reached 5, 10, 15 and 20% a year, with smaller cut-offs
  ($1B, $5B, $10B) to show at what size such growth has happened;
- non-overlapping: the main shares again using only start years 9 years
  apart (1980, 1989, ..., 2016), so no two windows of a firm overlap;
- level: the required 2035 AI revenue in 2025 dollars next to the largest
  combined real sales any five firms ever had in one year.

Cautions for the paper: the required g is for AI revenue inside five firms,
while each case is one whole firm; and comparable size uses half the 2026
starting point in 2025 dollars, treating 2026 and 2025 dollars as equal.

It writes results/q1_base_rate.csv (main), q1_base_rate_exceedance.csv and
q1_base_rate_level.csv. Licence rule: every printed or saved figure covers
at least MIN_FIRMS_PER_PUBLIC_CELL firms. A count of 1 to 4 firms reaching a
growth rate is a small cell, so that cell is dropped whole; a count of zero
describes no firm and is kept. A percentile is shown only when at least that
many distinct firms lie on each side of it.
"""

from datetime import date

import numpy as np
import pandas as pd
from scipy import stats

from src.analysis.q1_reverse_dcf import AI_FIRST_YEAR, AI_LAST_EXPLICIT_YEAR, fred_rate_on
from src.common.config import load_config
from src.common.paths import data_path, read_parquet, results_path
from src.ingest.public_download import BREAKEVEN_FILE, CPI_FILE
from src.ingest.wrds_pull import SALES_HISTORY_FIRST_YEAR, SALES_HISTORY_LAST_YEAR, pull_path
from src.llm.build_stage_table import MIN_FIRMS_PER_PUBLIC_CELL

# The growth window matches the required path: 2026 to 2035 is 9 years of growth.
WINDOW_YEARS = AI_LAST_EXPLICIT_YEAR - AI_FIRST_YEAR
# Sales are expressed in dollars of this year.
PRICE_YEAR = SALES_HISTORY_LAST_YEAR
# A comparable company has real sales of at least this share of the starting point.
SIZE_SHARE_OF_ANCHOR = 0.5
PERCENTILES = [0.10, 0.50, 0.90, 0.99]
# Extra, smaller size cut-offs (million 2025 US$) for the exceedance table.
SIZE_LADDER_MUSD = [1_000, 5_000, 10_000]
# Real yearly growth rates the exceedance table counts.
EXCEEDANCE_GROWTH = [0.05, 0.10, 0.15, 0.20]
# Start years 9 years apart, so a firm's windows never overlap.
NON_OVERLAPPING_STARTS = list(range(SALES_HISTORY_FIRST_YEAR, SALES_HISTORY_LAST_YEAR - WINDOW_YEARS + 1, WINDOW_YEARS))
# How many firms make up the "five largest" in the level check.
LEVEL_FIRMS = 5
# Confidence of the one-sided upper bound on the share of firms.
CONFIDENCE = 0.95
# Outcome of a case 9 years after its start year.
GREW, GONE, GAP = "grew", "gone", "gap"


def real_sales(sales: pd.DataFrame, cpi: pd.DataFrame) -> pd.DataFrame:
    """Add sale_real: sales in PRICE_YEAR dollars, using the CPI's yearly average.

    Compustat files a firm's fiscal year under the calendar year it mostly
    falls in (fyear), so the CPI of that calendar year is used.
    """
    yearly_cpi = cpi.groupby(cpi["observation_date"].dt.year)["CPIAUCSL"].mean()
    to_price_year = yearly_cpi[PRICE_YEAR] / yearly_cpi
    return sales.assign(sale_real=sales["sale"] * sales["fyear"].map(to_price_year))


def real_growth(nominal: pd.Series | float, inflation: float) -> pd.Series | float:
    """Turn nominal yearly growth into real yearly growth: (1 + g) / (1 + pi) - 1."""
    return (1 + nominal) / (1 + inflation) - 1


def growth_cases(sales: pd.DataFrame, min_sales: float) -> pd.DataFrame:
    """One row per firm and start year with real sales >= min_sales: its outcome and yearly growth.

    `outcome` is GREW, GONE or GAP (see the module docstring); `growth` is
    NaN unless the outcome is GREW.
    """
    later = sales[["gvkey", "fyear", "sale_real"]].assign(fyear=sales["fyear"] - WINDOW_YEARS)
    starts = sales[(sales["sale_real"] >= min_sales) & (sales["fyear"] + WINDOW_YEARS <= SALES_HISTORY_LAST_YEAR)]
    cases = starts.merge(later, on=["gvkey", "fyear"], how="left", suffixes=("", "_end"), validate="one_to_one")
    last_year = cases["gvkey"].map(sales.groupby("gvkey")["fyear"].max())
    ended = cases["sale_real_end"].notna()
    outcome = np.select([ended, last_year >= cases["fyear"] + WINDOW_YEARS], [GREW, GAP], default=GONE)
    ratio = cases["sale_real_end"] / cases["sale_real"]
    # A firm whose sales fell to zero or below has no growth rate; it did not grow.
    growth = np.where(ratio > 0, ratio ** (1 / WINDOW_YEARS) - 1, -1.0)
    return cases.assign(outcome=outcome, growth=np.where(ended, growth, np.nan))


def known_cases(cases: pd.DataFrame) -> pd.DataFrame:
    """Cases whose outcome is known: GAP cases (growth unknown) left out."""
    return cases[cases["outcome"] != GAP]


def share_achieved(cases: pd.DataFrame, required_growth: float) -> float:
    """Share of known cases (the gone ones included) that grew at least required_growth a year."""
    known = known_cases(cases)
    return float((known["growth"] >= required_growth).mean())


def firms_achieving(cases: pd.DataFrame, required_growth: float) -> int:
    """Number of firms with at least one case that grew at least required_growth a year."""
    return int(cases.loc[cases["growth"] >= required_growth, "gvkey"].nunique())


def firm_share_upper_bound(n_achieving: int, n_firms: int) -> float:
    """One-sided CONFIDENCE upper bound on the share of firms that achieve it (exact binomial).

    With 0 of n firms this is 1 - (1 - CONFIDENCE)^(1/n): e.g. about 10% for 27
    firms, so "none did" still allows a real chance of up to 1 in 10.
    """
    if n_achieving == n_firms:
        return 1.0
    return float(stats.beta.ppf(CONFIDENCE, n_achieving + 1, n_firms - n_achieving))


def is_small_cell(n_firms: int) -> bool:
    """True for 1 to 4 firms: too few to publish. Zero firms describes no one and is allowed."""
    return 0 < n_firms < MIN_FIRMS_PER_PUBLIC_CELL


def public_share(cases: pd.DataFrame, required_growth: float) -> float:
    """share_achieved, or NaN when 1 to 4 firms achieve it (a small cell, not published)."""
    if is_small_cell(firms_achieving(cases, required_growth)):
        return np.nan
    return share_achieved(cases, required_growth)


def shown_percentiles(cases: pd.DataFrame) -> dict[float, float]:
    """The PERCENTILES of the survivors' growth, each only if enough distinct FIRMS lie on either side.

    Counting firms rather than cases matters: one firm's consecutive start
    years are many cases, so 5 cases above a percentile could all be one firm.
    """
    grew = cases.dropna(subset=["growth"])
    shown = {}
    for p in PERCENTILES:
        value = float(grew["growth"].quantile(p))
        firms_below = grew.loc[grew["growth"] <= value, "gvkey"].nunique()
        firms_above = grew.loc[grew["growth"] >= value, "gvkey"].nunique()
        if min(firms_below, firms_above) >= MIN_FIRMS_PER_PUBLIC_CELL:
            shown[p] = value
    return shown


def exceedance(cases: pd.DataFrame, size_cutoff_musd: float) -> list[dict]:
    """Per EXCEEDANCE_GROWTH rate: share of known cases and number of firms that reached it.

    Small cells (1 to 4 firms reaching a rate) are dropped whole.
    """
    rows = []
    for rate in EXCEEDANCE_GROWTH:
        n_reaching = firms_achieving(cases, rate)
        if is_small_cell(n_reaching):
            continue
        rows.append({"size_cutoff_musd": size_cutoff_musd, "real_growth_at_least": rate,
                     "share_of_cases": share_achieved(cases, rate), "n_firms_reaching": n_reaching,
                     "n_cases": len(known_cases(cases)), "n_firms": cases["gvkey"].nunique()})
    return rows


def largest_five_firm_sales(sales: pd.DataFrame) -> tuple[int, float]:
    """The year with the largest combined real sales of its LEVEL_FIRMS biggest firms, and that sum."""
    top = sales.sort_values("sale_real", ascending=False).groupby("fyear").head(LEVEL_FIRMS)
    by_year = top.groupby("fyear")["sale_real"].sum()
    return int(by_year.idxmax()), float(by_year.max())


def main() -> None:
    cfg = load_config()
    sales = read_parquet(pull_path(cfg, "sales_history"))
    cpi = pd.read_csv(data_path(cfg, "raw", "public", CPI_FILE), parse_dates=["observation_date"])
    breakeven = pd.read_csv(data_path(cfg, "raw", "public", BREAKEVEN_FILE), parse_dates=["observation_date"])
    # The same run's folder that Step 22 wrote to (results_dir in the config),
    # so a trial run reads the trial's required path, never the cloud's.
    results = results_path(cfg)
    required = pd.read_csv(results / "q1_required_path.csv")
    sales = real_sales(sales, cpi)

    valuation_day = date.fromisoformat(required["valuation_date"].iloc[0])
    inflation_day, inflation = fred_rate_on(breakeven, "T10YIE", valuation_day)
    required = required.assign(required_growth_real=real_growth(required["required_growth"], inflation))
    print(f"Expected inflation (10-year breakeven) {inflation:.2%} on {inflation_day}, "
          f"for Step 22's valuation date {valuation_day}")

    rows, exceed_rows = [], []
    for anchor_musd, by_anchor in required.groupby("anchor_musd"):
        cutoff = SIZE_SHARE_OF_ANCHOR * anchor_musd
        cases = growth_cases(sales, cutoff)
        n_firms = cases["gvkey"].nunique()
        assert n_firms >= MIN_FIRMS_PER_PUBLIC_CELL, f"only {n_firms} firms reach the size cut-off"
        apart = cases[cases["fyear"].isin(NON_OVERLAPPING_STARTS)]
        outcome_share = cases["outcome"].value_counts(normalize=True)
        percentiles = shown_percentiles(cases)
        print(
            f"Size cut-off {cutoff / 1e3:,.0f}bn (2025 US$): {len(cases):,} cases, {n_firms:,} firms; "
            f"9 years later {outcome_share.get(GONE, 0):.0%} gone, {outcome_share.get(GAP, 0):.0%} with a "
            "missing year. Survivors' real yearly growth: "
            + ", ".join(f"p{p * 100:g} {value:.1%}" for p, value in percentiles.items())
        )
        exceed_rows += exceedance(cases, cutoff)
        for _, row in by_anchor.iterrows():
            n_achieving = firms_achieving(cases, row["required_growth_real"])
            small = is_small_cell(n_achieving)
            # Every share goes through public_share, so no published share rests on 1 to 4 firms.
            rows.append(
                {
                    "group": row["group"], "anchor": row["anchor"], "discount_rate": row["discount_rate"],
                    "ai_margin": row["ai_margin"], "required_growth_nominal": row["required_growth"],
                    "required_growth_real": row["required_growth_real"], "size_cutoff_musd": cutoff,
                    "n_cases": len(known_cases(cases)), "n_firms": n_firms,
                    "share_achieved": public_share(cases, row["required_growth_real"]),
                    "share_achieved_vs_nominal": public_share(cases, row["required_growth"]),
                    "n_firms_achieving": np.nan if small else n_achieving,
                    "firm_share_upper_95": np.nan if small else firm_share_upper_bound(n_achieving, n_firms),
                    "n_cases_non_overlapping": len(known_cases(apart)),
                    "share_achieved_non_overlapping": public_share(apart, row["required_growth_real"]),
                }
            )

    for cutoff in SIZE_LADDER_MUSD:
        exceed_rows += exceedance(growth_cases(sales, cutoff), cutoff)

    # Level check: the required 2035 AI revenue is in 2035 dollars, so it is
    # put in 2025 dollars with the same expected inflation.
    level_year, level_sales = largest_five_firm_sales(sales)
    to_price_year = (1 + inflation) ** (AI_LAST_EXPLICIT_YEAR - PRICE_YEAR)
    level = required.assign(required_2035_real_musd=required[f"required_{AI_LAST_EXPLICIT_YEAR}"] / to_price_year)
    level = level.groupby(["group", "anchor"])["required_2035_real_musd"].agg(["min", "median", "max"]).reset_index()
    level = level.assign(largest_five_firm_sales_musd=level_sales, largest_five_firm_year=level_year)

    table = pd.DataFrame(rows)
    exceed = pd.DataFrame(exceed_rows)
    table.to_csv(results / "q1_base_rate.csv", index=False)
    exceed.to_csv(results / "q1_base_rate_exceedance.csv", index=False)
    level.to_csv(results / "q1_base_rate_level.csv", index=False)

    print(table.drop(columns=["size_cutoff_musd"]).round(4).to_string(index=False))
    print("How many comparable firms ever reached each real growth rate over 9 years:")
    print(exceed.round(4).to_string(index=False))
    print(f"Largest combined real sales of {LEVEL_FIRMS} firms in one year: "
          f"{level_sales / 1e3:,.0f}bn (2025 US$), in {level_year}. Required {AI_LAST_EXPLICIT_YEAR} "
          "AI revenue in 2025 US$ (bn), across the discount-rate and margin cases:")
    print((level.set_index(["group", "anchor"])[["min", "median", "max"]] / 1e3).round(0).to_string())


if __name__ == "__main__":
    main()
