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
   inflation.
2. A "case" is a firm and a start year whose real sales were at least half
   the 2026 starting point (companies of comparable size). The case's growth
   is its real sales growth per year over the next 9 years, the length of
   the 2026-2035 path. Start years run to 2016, the last with 9 years after.
3. A firm that is gone 9 years later (acquired, bankrupt, delisted) did not
   achieve the growth. Counting only survivors would make fast growth look
   more common than it is. The paper states this choice.
4. For each Step 22 row (group, starting point, discount rate, margin): the
   number of cases and the share that grew at least the required g.

Two cautions for the paper. The required g is for AI revenue inside five
firms, while each case is one whole firm; and comparable size uses half
the 2026 starting point in 2025 dollars, treating 2026 and 2025 dollars as
equal (inflation was about 3% a year).

It writes results/q1_base_rate.csv and prints the growth distribution.
Licence rule: every printed or saved figure covers at least
MIN_FIRMS_PER_PUBLIC_CELL firms, and a percentile is shown only when at
least that many cases lie on each side of it, so no figure is one firm's.
"""

import numpy as np
import pandas as pd

from src.analysis.q1_reverse_dcf import AI_FIRST_YEAR, AI_LAST_EXPLICIT_YEAR, RESULTS_DIR
from src.common.config import load_config
from src.common.paths import data_path, read_parquet
from src.ingest.wrds_pull import SALES_HISTORY_LAST_YEAR, pull_path
from src.llm.build_stage_table import MIN_FIRMS_PER_PUBLIC_CELL

# The growth window matches the required path: 2026 to 2035 is 9 years of growth.
WINDOW_YEARS = AI_LAST_EXPLICIT_YEAR - AI_FIRST_YEAR
# Sales are expressed in dollars of this year.
PRICE_YEAR = SALES_HISTORY_LAST_YEAR
# A comparable company has real sales of at least this share of the starting point.
SIZE_SHARE_OF_ANCHOR = 0.5
PERCENTILES = [0.10, 0.50, 0.90, 0.99]


def real_sales(sales: pd.DataFrame, cpi: pd.DataFrame) -> pd.DataFrame:
    """Add sale_real: sales in PRICE_YEAR dollars, using the CPI's yearly average.

    Compustat files a firm's fiscal year under the calendar year it mostly
    falls in (fyear), so the CPI of that calendar year is used.
    """
    yearly_cpi = cpi.groupby(cpi["observation_date"].dt.year)["CPIAUCSL"].mean()
    to_price_year = yearly_cpi[PRICE_YEAR] / yearly_cpi
    return sales.assign(sale_real=sales["sale"] * sales["fyear"].map(to_price_year))


def growth_cases(sales: pd.DataFrame, min_sales: float) -> pd.DataFrame:
    """One row per firm and start year with real sales >= min_sales: its yearly growth over WINDOW_YEARS.

    `growth` is NaN when the firm has no sales WINDOW_YEARS later, i.e. it was
    gone; such a case counts as not having grown fast enough.
    """
    later = sales[["gvkey", "fyear", "sale_real"]].assign(fyear=sales["fyear"] - WINDOW_YEARS)
    starts = sales[(sales["sale_real"] >= min_sales) & (sales["fyear"] + WINDOW_YEARS <= SALES_HISTORY_LAST_YEAR)]
    cases = starts.merge(later, on=["gvkey", "fyear"], how="left", suffixes=("", "_end"), validate="one_to_one")
    ratio = cases["sale_real_end"] / cases["sale_real"]
    # A firm whose sales fell to zero or below has no growth rate; it did not grow.
    growth = np.where(ratio > 0, ratio ** (1 / WINDOW_YEARS) - 1, -1.0)
    return cases.assign(growth=np.where(cases["sale_real_end"].isna(), np.nan, growth))


def share_achieved(cases: pd.DataFrame, required_growth: float) -> float:
    """Share of all cases (the gone ones included) that grew at least required_growth a year."""
    return float((cases["growth"] >= required_growth).mean())


def shown_percentiles(growth: pd.Series) -> dict[float, float]:
    """The PERCENTILES of the survivors' growth, each only if MIN_FIRMS_PER_PUBLIC_CELL cases lie on either side."""
    n = growth.notna().sum()
    return {
        p: float(growth.quantile(p))
        for p in PERCENTILES
        if n * min(p, 1 - p) >= MIN_FIRMS_PER_PUBLIC_CELL
    }


def main() -> None:
    cfg = load_config()
    sales = read_parquet(pull_path(cfg, "sales_history"))
    cpi = pd.read_csv(data_path(cfg, "raw", "public", "CPIAUCSL.csv"), parse_dates=["observation_date"])
    required = pd.read_csv(RESULTS_DIR / "q1_required_path.csv")
    sales = real_sales(sales, cpi)

    rows = []
    for anchor_musd, by_anchor in required.groupby("anchor_musd"):
        cases = growth_cases(sales, SIZE_SHARE_OF_ANCHOR * anchor_musd)
        n_firms = cases["gvkey"].nunique()
        assert n_firms >= MIN_FIRMS_PER_PUBLIC_CELL, f"only {n_firms} firms reach the size cut-off"
        percentiles = shown_percentiles(cases["growth"])
        print(
            f"Size cut-off {SIZE_SHARE_OF_ANCHOR * anchor_musd / 1e3:,.0f}bn (2025 US$): {len(cases):,} cases, "
            f"{n_firms:,} firms, {cases['growth'].isna().mean():.0%} gone {WINDOW_YEARS} years later. "
            "Survivors' yearly growth: "
            + ", ".join(f"p{p * 100:g} {value:.1%}" for p, value in percentiles.items())
        )
        for _, row in by_anchor.iterrows():
            rows.append(
                {
                    "group": row["group"], "anchor": row["anchor"], "discount_rate": row["discount_rate"],
                    "ai_margin": row["ai_margin"], "required_growth": row["required_growth"],
                    "size_cutoff_musd": SIZE_SHARE_OF_ANCHOR * anchor_musd, "n_cases": len(cases),
                    "n_firms": n_firms, "share_achieved": share_achieved(cases, row["required_growth"]),
                }
            )

    table = pd.DataFrame(rows)
    table.to_csv(RESULTS_DIR / "q1_base_rate.csv", index=False)
    shown = table.drop(columns=["size_cutoff_musd"])
    print(shown.round(4).to_string(index=False))


if __name__ == "__main__":
    main()
