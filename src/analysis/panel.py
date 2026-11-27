"""Build the firm-by-quarter panel that the analysis runs on (Step 10).

Run with:  python -m src.analysis.panel
(after `python -m src.ingest.wrds_pull` and `python -m src.analysis.exposure`)

A "panel" is a table with one row per firm per time period. Here the period
is the calendar quarter, from 2019 Q1 onward. Each row carries three
outcomes, which question 2 compares between firms in high-AI-exposure and
low-AI-exposure industries:

- operating_margin      operating income / sales of that quarter;
- revenue_per_employee  the fiscal year's sales / employees;
- forecast_revision     of the analysts covering the firm, the share who
                        raised their earnings forecast minus the share who
                        lowered it, averaged over the quarter's months.

It also carries capex_q, the quarter's own capital spending, for later steps.

It reads four WRDS pulls and the exposure file, and writes
<data_root>/derived/panel.parquet.

Licence rule: this script prints counts and group averages only. No row, firm
or single firm's value may reach the terminal, because the AI coding assistant
that runs our scripts sees their terminal output, and WRDS data must never
reach it.
"""

import pandas as pd

from src.common.config import load_config
from src.common.paths import data_path, read_parquet, write_parquet

# Four full years before ChatGPT's release (November 2022) to compare against.
PANEL_FIRST_QUARTER = pd.Period("2019Q1", freq="Q")

FIRST_FISCAL_QUARTER = 1

# Each outcome is clipped to the range between these two percentiles.
LOWER_CLIP_QUANTILE = 0.01
UPPER_CLIP_QUANTILE = 0.99

OUTCOMES = ["operating_margin", "revenue_per_employee", "forecast_revision"]

# A printed average must describe a group, never one firm (licence rule). A
# group-year with fewer firms than this is printed with its averages blank.
MIN_FIRMS_PER_PRINTED_AVERAGE = 5

FIRM_QUARTER = ["gvkey", "quarter"]


def calendar_quarter(dates: pd.Series) -> pd.Series:
    """Return the calendar quarter each date falls in, e.g. 2023-06-30 -> 2023Q2.

    Firms choose their own fiscal year: Microsoft's ends in June, so its
    "fiscal Q4 2023" is April to June 2023. Fiscal labels therefore do not
    line up across firms, but calendar time does. Mapping each fiscal quarter
    by its last day (datadate) puts every firm's April-to-June results in the
    same row group, 2023Q2, whatever the firm calls that quarter.

    A fiscal quarter that ends mid-quarter (say 31 January) lands in the
    calendar quarter that contains its last day, so it can be up to two
    months out of step with the other firms. That is the price of a simple,
    transparent rule.
    """
    return pd.to_datetime(dates).dt.to_period("Q")


def one_row_per_fiscal_quarter(fundq: pd.DataFrame) -> pd.DataFrame:
    """Keep one row per (gvkey, fyearq, fqtr): the one with the latest datadate.

    When a firm moves its fiscal year end, Compustat can label two different
    quarters with the same fiscal year and quarter number, e.g. both the old
    and the new "2023 Q2", with different end dates (measured in the trial:
    6 such pairs across 3 of 106 firms). The later one belongs to the new
    fiscal calendar that all following quarters use, so it is the one whose
    cumulative capxy lines up with the next quarter's.
    """
    newest_last = fundq.sort_values("datadate")
    return newest_last.drop_duplicates(["gvkey", "fyearq", "fqtr"], keep="last")


def with_quarterly_capex(fundq: pd.DataFrame) -> pd.DataFrame:
    """Add capex_q, the capital spending of each quarter on its own.

    Compustat's capxy is cumulative within the fiscal year: the Q3 figure is
    the spending of Q1 + Q2 + Q3. A quarter's own spending is therefore its
    capxy minus the previous quarter's. Q1 has no previous quarter in its
    year, so its capxy already is the quarter's own figure.

    The previous quarter is found with a join rather than by "the row
    above", because a row can be missing. If Q2 is absent, Q3 minus the row
    above would be Q3 minus Q1, two quarters of spending presented as one.
    With the join, Q3 finds no Q2 partner and its capex_q stays empty, which
    is the honest answer.
    """
    fiscal_quarter = ["gvkey", "fyearq", "fqtr"]
    # Relabel every quarter as "the quarter after it", so that joining on
    # fqtr hands each row the capxy of the quarter before.
    previous = fundq[[*fiscal_quarter, "capxy"]].rename(columns={"capxy": "capxy_previous"})
    previous["fqtr"] += 1
    joined = fundq.merge(previous, on=fiscal_quarter, how="left", validate="one_to_one")

    own_spending = joined["capxy"] - joined["capxy_previous"]
    is_first_quarter = joined["fqtr"] == FIRST_FISCAL_QUARTER
    joined["capex_q"] = own_spending.where(~is_first_quarter, joined["capxy"])
    return joined.drop(columns="capxy_previous")


def drop_non_positive_sales(fundq: pd.DataFrame) -> pd.DataFrame:
    """Drop firm-quarters with zero or negative sales.

    Operating margin divides by sales. Zero sales makes it infinite and
    negative sales (an accounting reversal) flips its sign, so neither gives
    a margin that means anything. A quarter whose sales are simply missing
    is kept: its margin is empty, but its other outcomes may not be.
    """
    return fundq[~(fundq["saleq"] <= 0)]


def one_row_per_firm_quarter(quarters: pd.DataFrame) -> pd.DataFrame:
    """Keep the latest fiscal quarter when two end in the same calendar quarter.

    This happens only when a firm moves its fiscal year end: for example a
    quarter ending in January followed by a short one ending in March. The
    panel needs exactly one row per firm and calendar quarter, and the later
    fiscal quarter is the firm's newer reporting calendar.
    """
    newest_last = quarters.sort_values(["gvkey", "datadate", "fyearq", "fqtr"])
    return newest_last.drop_duplicates(FIRM_QUARTER, keep="last")


def revenue_per_employee(funda: pd.DataFrame) -> pd.DataFrame:
    """Return each firm's sales per employee for each fiscal year.

    Compustat stores sales in USD millions and employees in thousands, so
    the ratio is in USD thousands per employee. A firm reporting zero
    employees gets no value rather than an infinite one.

    Rows with no fiscal year are dropped. Compustat has a few placeholder
    rows like that (the full run's funda had 6, none with sales or
    employees). A row with no fiscal year cannot be placed in any quarter,
    and pandas joins two missing keys to each other, so two such rows for
    one firm would make spread_over_fiscal_year stop on a "duplicate"
    firm-year that does not exist.
    """
    funda = funda[funda["fyear"].notna()]
    employees = funda["emp"].where(funda["emp"] > 0)
    return pd.DataFrame(
        {
            "gvkey": funda["gvkey"],
            "fyear": funda["fyear"],
            "revenue_per_employee": funda["sale"] / employees,
        }
    )


def spread_over_fiscal_year(quarters: pd.DataFrame, annual: pd.DataFrame) -> pd.DataFrame:
    """Give every quarter of a fiscal year that year's annual value.

    Employees are counted once a year, so revenue per employee exists once
    per firm and fiscal year. The quarterly panel repeats that one number in
    each quarter of the same fiscal year (fundq's fyearq and funda's fyear
    are the same label).

    Why repeat instead of interpolating between years: interpolation would
    invent quarter-to-quarter movement that nobody measured. Repeating is
    honest about what is known, but it means the four quarters are one
    observation, not four. Step 24 must run this outcome on one row per firm
    and year.
    """
    return quarters.merge(
        annual.rename(columns={"fyear": "fyearq"}),
        on=["gvkey", "fyearq"],
        how="left",
        validate="many_to_one",
    )


def quarterly_revisions(revisions: pd.DataFrame, link: pd.DataFrame) -> pd.DataFrame:
    """Return each firm's average forecast revision per calendar quarter.

    One month's revision = (analysts who raised their forecast - analysts
    who lowered it) / analysts with a forecast. It runs from -1 (all
    lowered) to +1 (all raised). Dividing by the number of analysts makes a
    firm followed by 40 analysts comparable with one followed by 4.

    IBES summarises forecasts once a month, so a quarter has about three
    values, and the quarter's figure is their plain average. The link table
    translates IBES tickers to gvkeys; if a firm has two IBES tickers, all
    of their months go into the same average.
    """
    monthly = pd.DataFrame(
        {
            "ibtic": revisions["ticker"],
            "quarter": calendar_quarter(revisions["statpers"]),
            "forecast_revision": (revisions["numup"] - revisions["numdown"])
            / revisions["numest"],
        }
    )
    by_firm = monthly.merge(link[["gvkey", "ibtic"]].drop_duplicates(), on="ibtic")
    return by_firm.groupby(FIRM_QUARTER, as_index=False)["forecast_revision"].mean()


def clip_outcomes(panel: pd.DataFrame) -> pd.DataFrame:
    """Pull each outcome's most extreme values in to its 1st and 99th percentile.

    A firm with almost no sales can have a margin of -5,000%. A handful of
    such values would decide every average and regression. Clipping (also
    called winsorising) keeps those rows but replaces the extreme value with
    the percentile value, so the firm still counts as "very low" without
    drowning out the rest.

    The percentiles are taken once over the whole panel: all firms and all
    quarters together, not quarter by quarter. One fixed pair of limits per
    outcome means a value is treated the same whenever it occurs, so
    clipping cannot itself create a difference between before and after
    ChatGPT.

    The unclipped operating margin is kept as operating_margin_unclipped,
    because Step 24's main run bounds it to fixed limits instead (see
    q2_event_study.py); the 1st percentile can itself lie far below -100%.
    """
    clipped = panel.assign(operating_margin_unclipped=panel["operating_margin"])
    for outcome in OUTCOMES:
        low, high = panel[outcome].quantile([LOWER_CLIP_QUANTILE, UPPER_CLIP_QUANTILE])
        clipped[outcome] = panel[outcome].clip(low, high)
    return clipped


def build_panel(
    fundq: pd.DataFrame,
    funda: pd.DataFrame,
    link: pd.DataFrame,
    revisions: pd.DataFrame,
    exposure: pd.DataFrame,
) -> pd.DataFrame:
    """Return one row per firm and calendar quarter, with outcomes and exposure.

    This function needs no files, so the tests call it with made-up frames.
    The base of the panel is the quarterly results: a firm-quarter exists in
    the panel if the firm reported results for it.
    """
    # Capex first, on the untouched table: a quarter that is dropped below
    # is still needed as "the previous quarter" of the one after it.
    quarters = with_quarterly_capex(one_row_per_fiscal_quarter(fundq))
    quarters["quarter"] = calendar_quarter(quarters["datadate"])
    quarters = one_row_per_firm_quarter(drop_non_positive_sales(quarters))
    quarters = quarters[quarters["quarter"] >= PANEL_FIRST_QUARTER]
    quarters = quarters.assign(operating_margin=quarters["oibdpq"] / quarters["saleq"])

    panel = spread_over_fiscal_year(quarters, revenue_per_employee(funda))
    # Left joins keep every firm-quarter; where a firm has no analyst data
    # or no exposure score, those columns stay empty.
    panel = panel.merge(
        quarterly_revisions(revisions, link), on=FIRM_QUARTER, how="left", validate="one_to_one"
    )
    panel = panel.merge(exposure, on="gvkey", how="left", validate="many_to_one")
    # exposure.py leaves `group` empty for a firm whose industry could not be
    # scored. Such a firm cannot be in question 2, but its results are still
    # wanted elsewhere, so it is flagged rather than removed.
    panel["has_exposure_group"] = panel["group"].notna()
    return clip_outcomes(panel).sort_values(FIRM_QUARTER, ignore_index=True)


def group_year_means(panel: pd.DataFrame) -> pd.DataFrame:
    """Return the mean of each outcome per exposure group and calendar year.

    Firms without a group are left out (groupby skips empty keys). Averages
    over fewer than MIN_FIRMS_PER_PRINTED_AVERAGE firms are blanked.
    """
    year = panel["quarter"].dt.year.rename("year")
    by_group_year = panel.groupby(["group", year])
    n_firms = by_group_year["gvkey"].nunique()
    means = by_group_year[OUTCOMES].mean()
    means = means.where(n_firms >= MIN_FIRMS_PER_PRINTED_AVERAGE, axis="index")
    return means.assign(n_firms=n_firms)


def print_checks(panel: pd.DataFrame) -> None:
    """Print counts and group averages only. No firm or row may reach the terminal."""
    firms = panel.drop_duplicates("gvkey")
    print(f"Panel: {len(panel)} firm-quarters, {len(firms)} firms")
    print(f"Firms without an exposure group: {(~firms['has_exposure_group']).sum()}")

    print("Firms per quarter (should be roughly flat):")
    print(panel.groupby("quarter")["gvkey"].nunique().to_string())

    print("Mean of each outcome by exposure group and year:")
    print(group_year_means(panel).to_string())


def main() -> None:
    cfg = load_config()
    wrds_pulls = {
        name: read_parquet(data_path(cfg, "wrds", f"{name}.parquet"))
        for name in ["fundq", "funda", "ibes_link", "ibes_revisions"]
    }
    exposure = read_parquet(data_path(cfg, "derived", "exposure.parquet"))

    panel = build_panel(
        wrds_pulls["fundq"],
        wrds_pulls["funda"],
        wrds_pulls["ibes_link"],
        wrds_pulls["ibes_revisions"],
        exposure,
    )
    print_checks(panel)

    # Parquet has no "quarter" type, so the quarter is saved as text such as
    # "2019Q1". Text in this form still sorts in time order.
    panel["quarter"] = panel["quarter"].astype(str)
    write_parquet(panel, data_path(cfg, "derived", "panel.parquet"))


if __name__ == "__main__":
    main()
