"""Draw every figure of the paper from the result tables (Step 28).

Run with:  python -m src.charts.make_charts            (all charts)
           python -m src.charts.make_charts q1_base_rate q3_reactions   (only these)
(after the Step 22 to 26 analysis scripts have written results/*.csv)

This is the only project-specific chart file. Each `chart_...` function
below does four things, in this order:

1. reads one or two tables from results/ (group totals only, never a firm);
2. works out the numbers its title states and CHECKS that the finding still
   holds (`require_finding`). The trial run and the later cloud run use this
   same code, so a title must never outlive the result it describes;
3. calls a generic chart form from forms.py;
4. returns the figure with the tables whose firm counts must pass the
   licence rule (no mark resting on fewer than 5 firms) before it is saved.

    q1_required_path   AI revenue today's share prices require, 2026 to 2035
    q1_base_rate       has any comparable firm ever grown that fast?
    q1_level_check     required 2035 revenue against the most five firms ever sold
    q1_customer_payoff profit growth the builders' customers need, against history
    q2_event_study     did AI-exposed firms pull ahead after ChatGPT?
    q2_robustness      the same answer under every alternative choice
    q2_adoption        share of firms using AI, by exposure group
    q2_talk_vs_use     firms that mention AI against firms that use it, by sector
    q2_usage_effect    do firms that use AI do better than firms that do not?
    q3_reactions       stock, CDS and bond reactions to surprise capex
    sys_spark_scaling  Spark speedup by workers        (cloud run only)
    sys_llm_runs       labelling speed and cost        (cloud run only)

Figures go to the figures/ folder inside the run's results folder (results_dir
in the config): results/trial/figures/ for the trial run and results/figures/
for the cloud run, each as <name>.png and .pdf.

    python -m src.charts.make_charts --paper    (with CAPEX_CONFIG=config/cloud.yaml)
draws only the paper's figures into paper/figures/, without their titles and
notes (the paper's captions and text carry those) and at the width each one
is printed at, so 8-point chart text stays 8-point in the PDF. Their text is
set in a Times look-alike (STIX) to match the paper's body text; every other
run keeps the sans-serif face, which reads better on a screen.
"""

import argparse
import statistics
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib import dates as mdates
from matplotlib.figure import Figure
from scipy import stats

from src.analysis import q1_customer_payoff as payoff
from src.analysis.q1_reverse_dcf import (
    AI_FIRST_YEAR, AI_LAST_EXPLICIT_YEAR, AI_MARGINS, DISCOUNT_RATES, HIGH, LOW,
)
from src.analysis.q2_event_study import (
    EVENT_FISCAL_YEAR, EVENT_QUARTER, FIRM_COUNT_COLUMNS, OUTCOMES, POWER,
)
from src.analysis.q2_event_study import HIGH as HIGH_AI
from src.analysis.q2_event_study import LOW as LOW_AI
from src.analysis.q3_lenders import ALL, DIFFERENCE, HEAVY, LIGHT
from src.charts import forms, helpers, theme
from src.charts.helpers import (
    format_millions_usd, format_share, require_finding, round_log_ticks, save_figure,
)
from src.common.config import load_config
from src.common.paths import results_path
from src.llm.build_stage_table import MIN_FIRMS_PER_PUBLIC_CELL, USING

FIGURES_FOLDER = "figures"  # inside the run's results folder
PAPER_FIGURES_FOLDER = Path("paper/figures")
# Height over width of the paper's robustness chart: 11 rows of 8-point labels
# need about 0.025 of the width each at full width, plus room for panel titles and axes.
PAPER_FOREST_ASPECT = 0.41
# The paper prints the base-rate and adoption charts one column wide (3.4
# inches), so they are drawn taller than the screen versions, which keeps two
# stacked panels and the line labels from running into each other.
PAPER_BASE_RATE_ASPECT = 0.7
PAPER_ADOPTION_ASPECT = 0.55
# One column has room for a tick every second year, not every year.
PAPER_YEAR_TICK_STEP = 2
# Height over width of the paper's Q3 chart: four rows in three side-by-side panels, plus a unit
# label under each x axis (the plot area is kept as short as before the labels were added).
PAPER_REACTIONS_ASPECT = 0.26
# The paper's figures and the width each is printed at: one column of the
# two-column page, or (for the three-panel event study) most of the page width.
PAPER_WIDTHS = {
    "q1_base_rate": theme.HALF_WIDTH,
    "q2_adoption": theme.HALF_WIDTH,
    "q2_event_study": theme.FULL_WIDTH,
    "q2_robustness": theme.FULL_WIDTH,  # three panels with long row labels need the page width
    "q3_reactions": theme.FULL_WIDTH,  # three panels side by side, like the robustness chart
}

# ---- Q1
MAIN_GROUP = "big5"
GROUP_LABELS = {"big5": "Five builders", "big5_plus_nvda": "Five builders and Nvidia"}
ANCHOR_LABELS = {LOW: "reported AI revenue", HIGH: "all cloud revenue"}
ANCHOR_SHORT = {LOW: "low start", HIGH: "high start"}
# The middle case of Step 22's sweep: the middle discount rate and the middle AI margin.
MIDDLE_RATE, MIDDLE_MARGIN = statistics.median(DISCOUNT_RATES), statistics.median(AI_MARGINS)
WINDOW_YEARS = AI_LAST_EXPLICIT_YEAR - AI_FIRST_YEAR
# Width of a base-rate bar and spacing of the x ticks, in growth per year.
LADDER_BAR_WIDTH = 0.03
GROWTH_TICK_STEP = 0.10
# Customer payoff: the title says the needed profit growth was "rarely" kept
# up only while fewer than this share of 9-year stretches reached it.
RARELY_BELOW = 0.10
PAYOFF_ROW_LABELS = {payoff.LOW: "Low assumptions", payoff.CENTRAL: "Central assumptions",
                     payoff.HIGH: "High assumptions"}

# ---- Q2
MAIN_VARIANT = "main"
MAIN_VARIANT_LABEL = "Main result"
# Titles call an effect "not detected" only while its bootstrap p-value is above this.
NOT_SIGNIFICANT_ABOVE = 0.10
CONFIDENCE = 0.95
# Outcomes are stored as shares or log differences; charts show them in points (x 100).
POINTS = 100
QUARTERS_PER_YEAR = 4
# Talk vs use: a sector gets a panel only if it reaches this many firms in some quarter.
# With 5 to 9 firms one firm moves a line by 10 to 20 points, too noisy for a paper figure.
MIN_FIRMS_PER_SECTOR_PANEL = 10
# Step 25's adopter definitions in plain words, in the order the chart lists them.
ADOPTION_LABELS = {
    "using by 2024 Q4": "Using AI by 2024 Q4 (main)",
    "using in at least 2 quarters by 2024 Q4": "Using AI in 2+ quarters by 2024 Q4",
    "share of quarters using, 2022 Q4 to 2024 Q4": "Share of quarters using AI (all vs none)",
}
MAIN_ADOPTION_LABEL = ADOPTION_LABELS["using by 2024 Q4"]
# The event-study line goes after this period: 2022 Q3, or fiscal 2022 for annual outcomes.
LAST_PERIOD_BEFORE = -1
# Step 24's robustness variants in plain words (score_dv: GPT-4's ratings in
# Eloundou et al.; score_felten: Felten, Raj and Seamans' language-model score).
VARIANT_LABELS = {
    MAIN_VARIANT: MAIN_VARIANT_LABEL,
    "continuous score (standardised)": "Exposure as a score (per standard deviation)",
    "groups by score_dv": "Groups from GPT-4's exposure ratings",
    "groups by score_felten": "Groups from a second score (abilities jobs need)",
    "S&P 500 firms only": "S&P 500 firms only",
    "excluding technology sector": "Without technology firms",
    "starting 2021 Q3": "Starting in 2021 Q3 (after COVID)",
    "balanced panel": "Only firms reporting every quarter",
    "margin clipped at 1st/99th percentile": "Margin with top and bottom 1% capped",
    "no deep losses before ChatGPT": "No deep losses before ChatGPT",
    "group-specific linear trend": "Allowing for a steady trend in high-AI firms",
}
# Robustness chart: the right-hand end of the operating-margin panel's axis, in
# percentage points. One row ("Margin with top and bottom 1% capped") has an
# interval about five times wider than any other, reaching about +24. Left to
# itself it sets the scale and squeezes the other ten rows into a fifth of the
# panel. Every other interval ends well inside +10, so the axis stops there
# and the wide interval is drawn with an arrow and the value it really ends at.
MARGIN_AXIS_HIGHEST = 10
GROUP_LABELS_AI = {HIGH_AI: "AI-exposed industries", LOW_AI: "least AI-exposed industries"}
# The same groups in the one-column paper chart, where the full names do not fit beside the lines.
PAPER_GROUP_LABELS_AI = {HIGH_AI: "AI-exposed", LOW_AI: "least exposed"}
# 2-digit NAICS sectors in plain words (manufacturing and retail are split across codes).
SECTOR_NAMES = {
    "11": "Farming, forestry, fishing", "21": "Mining, oil and gas", "22": "Utilities", "23": "Construction",
    "31": "Manufacturing: food, textiles", "32": "Manufacturing: chemicals, paper, plastics",
    "33": "Manufacturing: metals, machines, electronics", "42": "Wholesale",
    "44": "Retail: cars, food, clothing", "45": "Retail: general and online", "48": "Transport",
    "49": "Couriers and warehousing", "51": "Information (software, media, telecoms)",
    "52": "Finance and insurance", "53": "Real estate and rental", "54": "Professional and technical services",
    "55": "Company management", "56": "Administrative services", "61": "Education", "62": "Health care",
    "71": "Arts and recreation", "72": "Hotels and restaurants", "81": "Other services",
    "92": "Public administration", "99": "Unclassified",
}

# ---- Q3
# Slopes are per unit of surprise (1.0 = capex 100% above forecast, which
# never happens); charts show them per 10 points of surprise instead.
SURPRISE_STEP = 0.10
REACTION_LABELS = {
    "stock_pct": "Share price (vs S&P 500)",
    "cds_bp": "CDS spread",
    "bond_pct": "Bond price",
}
# Shorter panel titles for the paper, where three panels share one page width.
REACTION_PAPER_LABELS = {"stock_pct": "Share price", "cds_bp": "CDS spread", "bond_pct": "Bond price"}
# Each panel's unit, printed under its x axis where the numbers are.
REACTION_AXIS_LABELS = {"stock_pct": "Change (%)", "cds_bp": "Change (basis points)", "bond_pct": "Change (%)"}
REACTION_SHORT = {"stock_pct": "share price", "cds_bp": "CDS", "bond_pct": "bonds"}
# Unit of each reaction, for the note's "at most ..." bounds.
REACTION_UNITS = {"stock_pct": "%", "cds_bp": " basis points", "bond_pct": "%"}
TERM_LABELS = {ALL: "All announcements", LIGHT: "Light borrowers", HEAVY: "Heavy borrowers",
               DIFFERENCE: "Heavy minus light"}

# ---- Systems (written by the cloud run only)
SPARK_SCALING_FILE = "spark_scaling.csv"  # columns: workers, wall_seconds; one row per run
# Columns: config, docs_per_hour, usd_per_1000_docs; one row per labelling
# setup. A "doc" in the column names is one labelling unit (src/analysis/llm_runs.py).
LLM_RUNS_FILE = "llm_runs.csv"


@dataclass(frozen=True)
class Drawn:
    """A finished figure and the tables whose firm counts the licence check must pass."""

    figure: Figure
    counted: Sequence[tuple[pd.DataFrame, Sequence[str]]]


def read_result(results: Path, file_name: str, columns: Sequence[str], **read_options) -> pd.DataFrame:
    """Read <results>/<file_name>, stopping with a clear message if a needed column is not there.

    `results` is the run's results folder (results_path(cfg)): results/trial
    for the trial run and results for the cloud run. Every chart function
    takes it as an argument, so a chart is always drawn from the same run's
    tables that main() saves its figure next to.
    """
    table = pd.read_csv(results / file_name, **read_options)
    missing = [column for column in columns if column not in table.columns]
    if missing:
        raise KeyError(f"{results / file_name} has no column {missing}: rerun the analysis script that writes it")
    return table


def money_range(low_musd: float, high_musd: float) -> str:
    return f"{format_millions_usd(low_musd)} to {format_millions_usd(high_musd)}"


def percent_range(low: float, high: float) -> str:
    """Two shares as one range of whole percentages: (0.43, 0.70) -> "43-70%"."""
    return f"{low * POINTS:.0f}-{high:.0%}"


def firm_range(counts: pd.Series) -> str:
    """The smallest and largest firm count as text: "24-31 firms"."""
    low, high = int(counts.min()), int(counts.max())
    return f"{low} firms" if low == high else f"{low}-{high} firms"


def is_middle_case(table: pd.DataFrame) -> pd.Series:
    return np.isclose(table["discount_rate"], MIDDLE_RATE) & np.isclose(table["ai_margin"], MIDDLE_MARGIN)


# ============================================================ Q1


def chart_required_path(results: Path) -> Drawn:
    """Chart A: the AI revenue path today's prices require, from a low and a high starting point."""
    years = list(range(AI_FIRST_YEAR, AI_LAST_EXPLICIT_YEAR + 1))
    year_columns = [f"required_{year}" for year in years]
    table = read_result(results, "q1_required_path.csv", ["group", "anchor", "anchor_musd", *year_columns])
    table = table[table["group"] == MAIN_GROUP]

    # One row per starting point and year: the middle case, and the lowest
    # and highest value over all discount-rate and margin cases.
    paths = []
    for anchor, cases in table.groupby("anchor"):
        middle = cases.loc[is_middle_case(cases), year_columns].iloc[0]
        paths.append(pd.DataFrame({"anchor": anchor, "year": years, "middle": middle.to_numpy(),
                                   "lowest": cases[year_columns].min().to_numpy(),
                                   "highest": cases[year_columns].max().to_numpy()}))
    paths = pd.concat(paths)

    final = paths[paths["year"] == AI_LAST_EXPLICIT_YEAR].set_index("anchor")
    require_finding(final["lowest"].max() <= final["highest"].min(),
                    f"the low and the high start lead to overlapping {AI_LAST_EXPLICIT_YEAR} ranges")
    anchor_musd = table.groupby("anchor")["anchor_musd"].first()
    end_labels = {
        anchor: f"{format_millions_usd(final.loc[anchor, 'middle'])}\nfrom {ANCHOR_LABELS[anchor]}\n"
                f"({format_millions_usd(anchor_musd[anchor])} in {AI_FIRST_YEAR})"
        for anchor in (LOW, HIGH)
    }
    rates, margins = table["discount_rate"], table["ai_margin"]
    figure = forms.line_chart(
        paths, x="year", y="middle", series="anchor", end_labels=end_labels, band=("lowest", "highest"),
        log_y=True, y_ticks=round_log_ticks(paths["lowest"].min(), paths["highest"].max()),
        y_format=format_millions_usd, y_label="AI revenue required per year\n(dollars of each year, log scale)",
        title=f"Today's share prices need roughly {money_range(final['lowest'].min(), final['highest'].max())} "
              f"a year of AI revenue by {AI_LAST_EXPLICIT_YEAR} (middle cases: "
              f"{money_range(final['middle'].min(), final['middle'].max())})",
        note=f"Lines: {MIDDLE_RATE:.0%} discount rate and {MIDDLE_MARGIN:.0%} AI profit margin. Shaded: discount "
             f"rates of {percent_range(rates.min(), rates.max())} and margins of "
             f"{percent_range(margins.min(), margins.max())}. Microsoft, Alphabet, Amazon, Meta and Oracle "
             "combined, from market values and company filings. Amounts are in each year's own dollars (nominal), "
             f"so they are higher than the inflation-adjusted {AI_LAST_EXPLICIT_YEAR} figures in the level check. "
             "The true starting point lies between the two: "
             "reported AI revenue leaves some out, all cloud revenue counts too much. On a log scale a straight "
             "line is steady percentage growth.",
    )
    return Drawn(figure, counted=[])  # public market values and company reports only: no firm counts


def chart_base_rate(results: Path) -> Drawn:
    """Chart B: how many comparable firms ever sustained each growth rate, against the rate required."""
    required = read_result(results, "q1_base_rate.csv", ["group", "anchor", "required_growth_real", "size_cutoff_musd",
                                               "n_firms", "n_firms_achieving", "firm_share_upper_95"])
    ladder = read_result(results, "q1_base_rate_exceedance.csv",
                         ["size_cutoff_musd", "real_growth_at_least", "n_firms_reaching", "n_firms"])
    anchors = read_result(results, "q1_required_path.csv", ["group", "anchor", "anchor_musd"])
    required = required[required["group"] == MAIN_GROUP]
    anchor_musd = anchors[anchors["group"] == MAIN_GROUP].groupby("anchor")["anchor_musd"].first()

    require_finding((required["n_firms_achieving"] == 0).all(),
                    "no comparable firm ever reached the required real growth, in any case")

    bars, bands, panel_titles, bounds = [], {}, {}, []
    for anchor in (LOW, HIGH):
        cases = required[required["anchor"] == anchor]
        cutoff, n_firms = cases["size_cutoff_musd"].iloc[0], int(cases["n_firms"].iloc[0])
        rungs = ladder[np.isclose(ladder["size_cutoff_musd"], cutoff)]
        # Licence: a count of 1 to 4 firms is not published; zero and 5 or more are.
        publishable = (rungs["n_firms_reaching"] == 0) | (rungs["n_firms_reaching"] >= MIN_FIRMS_PER_PUBLIC_CELL)
        if not publishable.all():
            print(f"q1_base_rate: {(~publishable).sum()} bar(s) left out ({anchor} start, 1 to "
                  f"{MIN_FIRMS_PER_PUBLIC_CELL - 1} firms)")
        rungs = rungs[publishable]
        bars.append(rungs.assign(
            anchor=anchor, share=rungs["n_firms_reaching"] / rungs["n_firms"],
            label=[f"{reaching:,}" for reaching in rungs["n_firms_reaching"]],
        ))
        lowest, highest = cases["required_growth_real"].min(), cases["required_growth_real"].max()
        # The paper's one-column version keeps only what the chart must show;
        # its caption and text give the rest.
        band_text = (f"Required: {percent_range(lowest, highest)} a year\n0 of {n_firms:,} firms ever reached it"
                     if helpers.titles_and_notes_shown() else f"Required\n0 of {n_firms:,} did it")
        bands[anchor] = forms.Band(
            lowest, highest, middle=cases.loc[is_middle_case(cases), "required_growth_real"].iloc[0],
            text=band_text,
        )
        panel_titles[anchor] = (
            f"Starting from {ANCHOR_LABELS[anchor]} ({format_millions_usd(anchor_musd[anchor])}): compared with "
            f"the {n_firms:,} firms that ever had sales of {format_millions_usd(cutoff)} or more"
            if helpers.titles_and_notes_shown() else
            f"From {format_millions_usd(anchor_musd[anchor])}: {n_firms:,} firms selling over "
            f"{format_millions_usd(cutoff)}"
        )
        bounds.append(f"{cases['firm_share_upper_95'].iloc[0]:.1%} with {n_firms:,} firms")
    bars = pd.concat(bars)

    last_tick = np.ceil(required["required_growth_real"].max() / GROWTH_TICK_STEP) * GROWTH_TICK_STEP
    on_screen = helpers.titles_and_notes_shown()
    figure = forms.threshold_bars(
        bars, x="real_growth_at_least", height="share", bar_label="label", panel="anchor",
        panel_titles=panel_titles, bands=bands, bar_width=LADDER_BAR_WIDTH,
        x_ticks=np.arange(0, last_tick + GROWTH_TICK_STEP / 2, GROWTH_TICK_STEP),
        x_format=format_share, y_format=format_share,
        x_label=(f"Sales growth per year after inflation, kept up for {WINDOW_YEARS} years (at least)"
                 if on_screen else f"Real sales growth a year, kept up for {WINDOW_YEARS} years"),
        y_label="Share of firms that ever\ndid it (number on bar)" if on_screen else "Share of firms",
        aspect=forms.THRESHOLD_BARS_ASPECT if on_screen else PAPER_BASE_RATE_ASPECT,
        title="No firm of comparable size has ever kept up the growth today's share prices require",
        note=f"Bars: US-listed firms since 1980 that ever grew at least this fast over {WINDOW_YEARS} years, "
             "starting from sales at least half the AI starting point (2025 dollars). Orange: the growth in AI "
             "revenue that today's prices require, across all discount-rate and margin cases; line: the middle "
             "case. Zero firms does not prove it impossible: the true share could still be up to "
             f"{' and '.join(bounds)} (95% bound).",
    )
    return Drawn(figure, counted=[(bars, ["n_firms"]), (required, ["n_firms"])])


def chart_level_check(results: Path) -> Drawn:
    """Chart C: the required 2035 AI revenue against the most any five firms ever sold in a year."""
    level = read_result(results, "q1_base_rate_level.csv", ["group", "anchor", "min", "median", "max",
                                                   "largest_five_firm_sales_musd", "largest_five_firm_year"])
    record, record_year = level["largest_five_firm_sales_musd"].iloc[0], int(level["largest_five_firm_year"].iloc[0])
    require_finding(((level["min"] < record) & (record < level["max"])).all(),
                    "the record five-firm sales lie inside every required range (\"about as much\", not more or less)")
    rows = level.assign(label=[f"{GROUP_LABELS[group]}, {ANCHOR_SHORT[anchor]}"
                               for group, anchor in zip(level["group"], level["anchor"])])
    figure = forms.range_rows(
        rows, row="label", low="min", mid="median", high="max", reference=record,
        reference_label=f"Record: {format_millions_usd(record)} ({record_year})",
        x_format=format_millions_usd,
        x_label=f"AI revenue required in {AI_LAST_EXPLICIT_YEAR}, in 2025 dollars",
        title=f"By {AI_LAST_EXPLICIT_YEAR} the builders' AI revenue alone must be about as large as the biggest "
              "five firms' total sales have ever been",
        note="Dots: median over all discount-rate and margin cases; lines: lowest to highest case. Record: sum of "
             "the five largest firms' real sales in one year. Five builders: Microsoft, Alphabet, Amazon, Meta, "
             f"Oracle. Low start: {ANCHOR_LABELS[LOW]}; high start: {ANCHOR_LABELS[HIGH]}.",
    )
    # The record is a five-firm total by construction (q1_base_rate.LEVEL_FIRMS); the table has no firm counts.
    return Drawn(figure, counted=[])


def format_growth(growth: float) -> str:
    """Growth a year with one decimal: 0.0619 -> "6.2%"."""
    return f"{growth:.1%}"


def chart_customer_payoff(results: Path) -> Drawn:
    """Chart D: the profit growth US businesses need to pay for the builders' AI revenue, against history."""
    table = read_result(results, "q1_customer_payoff.csv", [
        "case", "assumption_set", "us_share", "business_share", "value_multiple", "required_2035_musd",
        "profit_lift_before_ai_bill", "extra_profit_growth", "profit_trend_real", "needed_real_profit_growth",
        "share_of_windows_reaching", "best_window_real_growth", "best_window_start",
    ])
    windows = read_result(results, "q1_profit_growth_history.csv", ["start_year", "end_year", "real_growth"])
    central = table[table["case"] == payoff.CENTRAL].iloc[0]
    normal, best = central["profit_trend_real"], central["best_window_real_growth"]
    best_start = int(central["best_window_start"])
    reached = int((windows["real_growth"] >= central["needed_real_profit_growth"]).sum())

    require_finding(0 < central["share_of_windows_reaching"] < RARELY_BELOW,
                    f"the central case's profit growth was reached before, but in fewer than {RARELY_BELOW:.0%} "
                    f"of {payoff.WINDOW_YEARS}-year stretches")

    # One row per set of assumptions. Its line runs over Step 22's cases (the
    # grid rows), from the smallest to the largest required revenue; the dot
    # is the middle one.
    grid = table[(table["case"] == payoff.GRID) & table["assumption_set"].isin(PAYOFF_ROW_LABELS)]
    rows = grid.groupby("assumption_set")["needed_real_profit_growth"].agg(["min", "median", "max"])
    rows = rows.loc[list(PAYOFF_ROW_LABELS)].assign(label=list(PAYOFF_ROW_LABELS.values()))
    # The three sets of assumptions in words, e.g. "51%, 56%, 61%". No dollar
    # signs: matplotlib reads a pair of them as the start and end of a formula.
    named = table[table["case"] != payoff.GRID].set_index("case").loc[list(PAYOFF_ROW_LABELS)]
    us, business = (", ".join(f"{share:.0%}" for share in named[column]) for column in ("us_share", "business_share"))
    multiples = ", ".join(f"{multiple:g}" for multiple in named["value_multiple"])
    figure = forms.range_rows(
        rows, row="label", low="min", mid="median", high="max", reference=best,
        # Short labels, so the chart still fits one column of the paper; the
        # best stretch's years are in the note and the paper's text.
        reference_label=f"Best {payoff.WINDOW_YEARS} years: {format_growth(best)}",
        second_reference=(normal, f"Normal: {format_growth(normal)}"),
        x_format=format_growth,
        x_label=f"Real profit growth needed a year to {AI_LAST_EXPLICIT_YEAR}",
        title=f"To pay for the builders' AI revenue, US corporate profits must grow "
              f"{central['extra_profit_growth'] * POINTS:.1f} points a year faster than normal in the central "
              f"case, a pace kept up in only {reached} of {len(windows)} {payoff.WINDOW_YEARS}-year stretches "
              f"since {int(windows['start_year'].min())}",
        note=f"Profits are US corporate profits, growth is after inflation, and the best {payoff.WINDOW_YEARS} "
             f"years ran from {best_start} to {best_start + payoff.WINDOW_YEARS}. "
             f"Needed: profits {central['profit_lift_before_ai_bill']:.0%} higher in {AI_LAST_EXPLICIT_YEAR} than "
             "without AI in the central case, counted before the AI bill is paid. Dots: middle of the required "
             "AI revenue over all discount-rate and margin cases; lines: lowest to highest. Low, central and high "
             f"assumptions: US customers pay {us} of the builders' AI revenue; {business} of that needs new "
             f"value; customers gain {multiples} dollars per dollar paid. Normal: real growth of US corporate "
             f"profits (BEA) from {payoff.BASE_YEAR - payoff.TREND_YEARS} to {payoff.BASE_YEAR}. Stretches "
             "overlap, so they are not independent.",
    )
    return Drawn(figure, counted=[])  # public national statistics and company filings only: no firm counts



# ============================================================ Q2


@dataclass(frozen=True)
class OutcomeText:
    """How one Step 24 outcome is worded on charts."""

    title: str
    # The outcome's name alone, for a narrow forest panel (the robustness and
    # usage charts); its unit goes under the x axis instead (`axis_label`).
    narrow_title: str
    axis_label: str
    short: str
    # Turns the high-AI group's average before ChatGPT into a phrase.
    describe_level: Callable[[float], str]


OUTCOME_TEXT = {
    "operating_margin_bounded": OutcomeText(
        "Operating margin gap\n(percentage points)", "Operating margin", "Gap (percentage points)", "margin",
        lambda mean: f"{mean:.0%}"),
    # Sales are in US$ millions and employees in thousands, so the ratio is in
    # US$ thousands; the mean of a log, undone with exp, is a geometric mean.
    "log_revenue_per_employee": OutcomeText(
        "Revenue per employee gap\n(%)", "Revenue per employee", "Gap (%)", "revenue per employee",
        lambda mean: f"${np.exp(mean):,.0f}k"),
    "forecast_revision": OutcomeText(
        "Forecast revisions gap\n(points)", "Forecast revisions", "Gap (points)", "forecast revisions",
        lambda mean: f"{mean * POINTS:+.0f}"),
}


def main_results(results: Path) -> pd.DataFrame:
    """Step 24's one-number summary per outcome, indexed by outcome."""
    main = read_result(results, "q2_main.csv", ["outcome", "variant", "effect", "se", "p_wild", "mde", "p_pre_slope_wild",
                                      "p_pre_slope_recent_wild", "n_clusters", "pre_mean_high", *FIRM_COUNT_COLUMNS])
    return main[main["variant"] == MAIN_VARIANT].set_index("outcome")


def chart_event_study(results: Path) -> Drawn:
    """Chart D: high-AI minus low-AI firms, period by period around ChatGPT, for each outcome."""
    coefficients = read_result(results, "q2_event_coefficients.csv", ["k", "beta", "ci_low", "ci_high", "outcome",
                                                            *FIRM_COUNT_COLUMNS])
    main = main_results(results)
    require_finding((main["p_wild"] > NOT_SIGNIFICANT_ABOVE).all(),
                    f"no outcome's after-ChatGPT effect has a bootstrap p-value below {NOT_SIGNIFICANT_ABOVE}")

    estimates = ["beta", "ci_low", "ci_high"]
    scaled = coefficients.assign(**{column: coefficients[column] * POINTS for column in estimates})
    panels = {}
    for outcome in OUTCOMES:
        text, result = OUTCOME_TEXT[outcome.name], main.loc[outcome.name]
        panels[outcome.name] = forms.EventPanel(
            title=text.title,
            x_label=(f"Years since ChatGPT (0 = fiscal {EVENT_FISCAL_YEAR})" if outcome.annual
                     else f"Quarters since ChatGPT (0 = {EVENT_QUARTER.year} Q{EVENT_QUARTER.quarter})"),
            detectable=result["mde"] * POINTS,
            corner_note=f"High-AI firms before: {text.describe_level(result['pre_mean_high'])}",
        )

    def listed(column: str) -> str:
        return ", ".join(f"{OUTCOME_TEXT[o.name].short} {main.loc[o.name, column]:.2f}" for o in OUTCOMES)

    figure = forms.event_study(
        scaled, period="k", estimate="beta", low="ci_low", high="ci_high", panel="outcome", panels=panels,
        last_period_before=LAST_PERIOD_BEFORE, event_label="ChatGPT",
        y_label="High-AI minus low-AI firms,\nagainst their usual gap before",
        title="Firms in AI-exposed industries did not pull ahead after ChatGPT, as far as this sample can tell",
        note="Dots: the gap between firms in the most and the least AI-exposed third of industries, minus its "
             "average over the periods before ChatGPT (so the dots before it average zero), with firm and period "
             "effects removed. Bars: 95% intervals, "
             "cluster-robust by industry. Grey band: too small to detect (a true effect of this size would be "
             f"missed more than {1 - POWER:.0%} of the time). P-values for the average gap after ChatGPT (wild "
             f"cluster bootstrap): "
             f"{listed('p_wild')}; for a trend before it: {listed('p_pre_slope_wild')}; for a trend over the last "
             f"two years before it: {listed('p_pre_slope_recent_wild')}. "
             f"{int(main[FIRM_COUNT_COLUMNS[0]].max())} high-AI and {int(main[FIRM_COUNT_COLUMNS[1]].max())} "
             "low-AI firms.",
    )
    return Drawn(figure, counted=[(coefficients, FIRM_COUNT_COLUMNS), (main, FIRM_COUNT_COLUMNS)])


def chart_robustness(results: Path) -> Drawn:
    """Chart E: the after-ChatGPT effect under the main choice and every alternative."""
    columns = ["outcome", "variant", "effect", "se", "n_clusters", *FIRM_COUNT_COLUMNS]
    table = pd.concat([read_result(results, "q2_main.csv", columns), read_result(results, "q2_robustness.csv", columns)])
    unnamed = set(table["variant"]) - set(VARIANT_LABELS)
    if unnamed:
        raise KeyError(f"no plain-words label for robustness variant(s) {sorted(unnamed)}: add them to VARIANT_LABELS")
    # 95% interval from the t distribution with (clusters - 1) degrees of
    # freedom, the small-sample correction Step 24 uses everywhere.
    half_width = stats.t.ppf(1 - (1 - CONFIDENCE) / 2, table["n_clusters"] - 1) * table["se"]
    table = table.assign(
        variant=table["variant"].map(VARIANT_LABELS),
        effect=table["effect"] * POINTS,
        ci_low=(table["effect"] - half_width) * POINTS, ci_high=(table["effect"] + half_width) * POINTS,
    )
    # The full run (25 Nov 2026) changed the trial's finding: the main
    # comparison still includes zero, but a few alternative exposure measures
    # do not, and all of those lean the same way (a gain, not a loss). The
    # title says exactly that, so both halves are checked.
    main = table["variant"] == MAIN_VARIANT_LABEL
    excludes_zero = (table["ci_low"] > 0) | (table["ci_high"] < 0)
    require_finding(not excludes_zero[main].any(), "the main comparison's 95% interval includes zero for every outcome")
    require_finding((table.loc[excludes_zero, "ci_low"] > 0).all(),
                    "every variant whose 95% interval excludes zero shows a gain")
    # Untitled (paper) version: the rows sit closer, so the figure takes less of the page.
    figure = forms.forest(
        table, row="variant", estimate="effect", low="ci_low", high="ci_high", panel="outcome",
        aspect=None if helpers.titles_and_notes_shown() else PAPER_FOREST_ASPECT,
        panel_titles={outcome.name: OUTCOME_TEXT[outcome.name].narrow_title for outcome in OUTCOMES},
        x_labels={outcome.name: OUTCOME_TEXT[outcome.name].axis_label for outcome in OUTCOMES},
        x_limits={"operating_margin_bounded": (None, MARGIN_AXIS_HIGHEST)},
        row_order=list(dict.fromkeys(table["variant"])), highlight={MAIN_VARIANT_LABEL},
        title="The main comparison finds no clear effect; a few other ways of measuring AI exposure find "
              "small gains",
        note="Dots: average gap between high-AI and low-AI firms after ChatGPT, relative to before; lines: 95% "
             "intervals, cluster-robust by industry. Each row changes one choice of the main result (blue). "
             "The exposure-score row is per one standard deviation of exposure, so its size is not "
             "comparable with the others. A row is empty where the variant does not apply to that outcome. "
             "An arrow marks an interval that runs past the edge of its panel, with the value it ends at.",
    )
    return Drawn(figure, counted=[(table, FIRM_COUNT_COLUMNS)])


def trailing_average(table: pd.DataFrame, by: str, columns: Sequence[str]) -> pd.DataFrame:
    """Per value of `by`: each quarter's average of `columns` over the latest four quarters.

    First-quarter AI labels run high every year (the annual report is the
    longest filing), so a single quarter mixes the trend with the season; a
    four-quarter average always holds one of each quarter. A quarter is
    left empty when any of its four is missing, so a gap in the data shows
    as a gap in the line instead of an average over a shorter span.
    """
    smoothed = []
    for key, rows in table.groupby(by):
        every_quarter = pd.period_range(rows["quarter"].min(), rows["quarter"].max(), freq="Q")
        rows = rows.set_index("quarter").reindex(every_quarter).rename_axis("quarter")
        average = rows[list(columns)].rolling(QUARTERS_PER_YEAR, min_periods=QUARTERS_PER_YEAR).mean()
        smoothed.append(average.assign(**{by: key}).reset_index())
    smoothed = pd.concat(smoothed)
    return smoothed.assign(date=smoothed["quarter"].dt.to_timestamp())


def with_quarters(table: pd.DataFrame) -> pd.DataFrame:
    """The table with its quarter text ("2023Q1") as a pandas Period, which allows date arithmetic."""
    return table.assign(quarter=pd.PeriodIndex(table["quarter"], freq="Q"))


def chart_adoption(results: Path) -> Drawn:
    """Chart F: the share of firms at the `using` stage, by exposure group."""
    using = f"share_{USING}"
    adoption = with_quarters(read_result(results, "q2_adoption.csv", ["group", "quarter", using, "n_firms"]))
    average = trailing_average(adoption, "group", [using]).dropna(subset=[using])
    before = average[average["quarter"] == EVENT_QUARTER].set_index("group")[using]
    latest = average[average["quarter"] == average["quarter"].max()].set_index("group")[using]
    require_finding((latest > before).all(), "the share of firms using AI rose in both groups after ChatGPT")

    on_screen = helpers.titles_and_notes_shown()
    end_labels = {}
    for group in (HIGH_AI, LOW_AI):
        counts = adoption.loc[adoption["group"] == group, "n_firms"]
        # The one-column paper version breaks the group name over two lines.
        name = GROUP_LABELS_AI[group] if on_screen else PAPER_GROUP_LABELS_AI[group]
        end_labels[group] = f"{latest[group]:.0%}\n{name}\n({firm_range(counts)})"
    figure = forms.line_chart(
        average, x="date", y=using, series="group", end_labels=end_labels, y_format=format_share, zero_based=True,
        y_label="Share of firms using AI\n(4-quarter average)",
        aspect=theme.DEFAULT_ASPECT if on_screen else PAPER_ADOPTION_ASPECT,
        events={EVENT_QUARTER.to_timestamp(): "ChatGPT"},
        title=f"Since ChatGPT the share of firms using AI has risen from {before[HIGH_AI]:.0%} to "
              f"{latest[HIGH_AI]:.0%} in AI-exposed industries and from {before[LOW_AI]:.0%} to "
              f"{latest[LOW_AI]:.0%} in the least exposed",
        note="A firm counts as using AI in a quarter when its SEC filings or earnings calls describe AI in "
             "regular use, as read by a language model. Each point averages the latest four quarters, which "
             "removes a first-quarter jump in the labels. Groups: firms in the most and the least AI-exposed "
             "third of industries; the number of firms with a label changes from quarter to quarter.",
    )
    if not on_screen:
        figure.axes[0].xaxis.set_major_locator(mdates.YearLocator(PAPER_YEAR_TICK_STEP))
    return Drawn(figure, counted=[(adoption, ["n_firms"])])


def chart_talk_vs_use(results: Path) -> Drawn:
    """Chart G: per sector, firms that mention AI at all against firms that use it."""
    shares = ["share_talks_or_above", "share_using"]
    gap = with_quarters(read_result(results, "q2_hype_gap.csv", ["sector", "quarter", "n_firms", *shares],
                                    dtype={"sector": str}))
    largest = gap.groupby("sector")["n_firms"].max()
    small_sectors = largest[largest < MIN_FIRMS_PER_SECTOR_PANEL].index
    gap = gap[~gap["sector"].isin(small_sectors)]
    print(f"q2_talk_vs_use: {len(small_sectors)} sector(s) left out (never {MIN_FIRMS_PER_SECTOR_PANEL} firms)")
    average = trailing_average(gap, "sector", shares)
    # "Mention but do not use" in the latest quarter, for the sectors that
    # still have enough firms then (a sector's line can stop earlier).
    last_quarter = average["quarter"].max()
    latest = average[average["quarter"] == last_quarter].dropna(subset=shares)
    latest_gap = latest[shares[0]] - latest[shares[1]]
    require_finding((latest_gap > 0).all(),
                    f"in every sector with data in {last_quarter}, some firms mention AI without using it")

    panel_titles = {
        sector: f"{SECTOR_NAMES[sector]}\n({firm_range(rows['n_firms'])})" for sector, rows in gap.groupby("sector")
    }
    figure = forms.small_multiples(
        average, x="date", lines={shares[0]: "Mention AI", shares[1]: "Use AI"}, panel="sector",
        panel_titles=panel_titles, y_format=format_share, shade_between=True,
        title=f"More firms talk about AI than use it: in the year to {last_quarter.year} Q{last_quarter.quarter} "
              f"the gap was {latest_gap.min() * POINTS:.0f} to {latest_gap.max() * POINTS:.0f} in every 100 "
              "firms, depending on the sector",
        note="Share of each sector's firms whose filings or calls mention AI at all, and the share that describe "
             "it in regular use (labels by a language model; 4-quarter averages). The shaded gap is firms that "
             "talk about AI or test it without using it. A line breaks where a quarter had fewer than "
             f"{MIN_FIRMS_PER_PUBLIC_CELL} firms. Only sectors with at least {MIN_FIRMS_PER_SECTOR_PANEL} firms "
             "are shown; even so, one firm moves a line by several points.",
    )
    return Drawn(figure, counted=[(gap, ["n_firms"])])


def chart_usage_effect(results: Path) -> Drawn:
    """Chart G2: firms that use AI against firms that do not, per outcome and adopter definition."""
    table = read_result(results, "q2_usage_association.csv", ["outcome", "variant", "b", "ci_low", "ci_high",
                                                     "n_firms_using", "n_firms_not_using"])
    unnamed = set(table["variant"]) - set(ADOPTION_LABELS)
    if unnamed:
        raise KeyError(f"no plain-words label for adopter definition(s) {sorted(unnamed)}: add them to ADOPTION_LABELS")
    table = table.assign(variant=table["variant"].map(ADOPTION_LABELS),
                         **{column: table[column] * POINTS for column in ["b", "ci_low", "ci_high"]})
    # The full run (25 Nov 2026) changed the trial's finding: the yes/no
    # definitions of "using" still include zero, but the intensity measure
    # (share of quarters using) shows a gain for some outcomes. The title says
    # that, so both halves are checked.
    excludes_zero = (table["ci_low"] > 0) | (table["ci_high"] < 0)
    require_finding(not excludes_zero[table["variant"] == MAIN_ADOPTION_LABEL].any(),
                    "the main adopter definition includes zero for every outcome")
    require_finding((table.loc[excludes_zero, "ci_low"] > 0).all(),
                    "every adopter definition whose interval excludes zero shows a gain")
    main = table[table["variant"] == MAIN_ADOPTION_LABEL]
    figure = forms.forest(
        table, row="variant", estimate="b", low="ci_low", high="ci_high", panel="outcome",
        panel_titles={outcome.name: OUTCOME_TEXT[outcome.name].narrow_title for outcome in OUTCOMES},
        x_labels={outcome.name: OUTCOME_TEXT[outcome.name].axis_label for outcome in OUTCOMES},
        row_order=list(ADOPTION_LABELS.values()), highlight={MAIN_ADOPTION_LABEL},
        title="Firms that use AI did not clearly do better after ChatGPT; heavier users did somewhat better on some measures",
        note="Dots: how much more each outcome changed after ChatGPT (average after minus average before) for "
             "firms whose filings or calls describe AI in regular use, than for firms that do not, with the "
             "industry exposure group held fixed. Lines: 95% intervals, cluster-robust by industry. "
             f"{int(main['n_firms_using'].max())} firms using AI and {int(main['n_firms_not_using'].max())} not, "
             "all still reporting in 2024 Q4. The last row compares firms using AI in every quarter from 2022 Q4 "
             "to 2024 Q4 with firms using it in none. This shows a link, not a cause: stronger firms can afford "
             "AI sooner, and firms that disclose more get labelled as using it more often.",
    )
    return Drawn(figure, counted=[(table, ["n_firms_using", "n_firms_not_using"])])


# ============================================================ Q3


def chart_reactions(results: Path) -> Drawn:
    """Chart H: how share prices, CDS spreads and bond prices move with surprise capex."""
    slopes = read_result(results, "q3_reactions.csv", ["reaction", "variant", "term", "slope", "ci_low", "ci_high",
                                              "n_events", "n_firms"])
    main = slopes[(slopes["variant"] == MAIN_VARIANT) & slopes["reaction"].isin(REACTION_LABELS)]
    main = main.assign(**{column: main[column] * SURPRISE_STEP for column in ["slope", "ci_low", "ci_high"]},
                       term=main["term"].map(TERM_LABELS))
    require_finding(((main["ci_low"] < 0) & (main["ci_high"] > 0)).all(),
                    "every reaction's 95% interval includes zero, for light and heavy borrowers alike")

    every_event = main[main["term"] == TERM_LABELS[ALL]].set_index("reaction")
    sample = "; ".join(f"{REACTION_SHORT[reaction]}: {int(row['n_events'])} announcements by "
                       f"{int(row['n_firms'])} firms" for reaction, row in every_event.iterrows())
    # How big a reaction the intervals still allow: the largest distance from
    # zero of any interval edge, per reaction. This decides whether "no
    # reaction" means "small for sure" or just "too noisy to tell".
    widest = main.assign(edge=main[["ci_low", "ci_high"]].abs().max(axis="columns")).groupby("reaction")["edge"].max()
    bounds = "; ".join(f"{REACTION_SHORT[reaction]} by at most {edge:.2g}{REACTION_UNITS[reaction]}"
                       for reaction, edge in widest.items())
    on_screen = helpers.titles_and_notes_shown()
    labels = REACTION_LABELS if on_screen else REACTION_PAPER_LABELS
    figure = forms.forest(
        main, row="term", estimate="slope", low="ci_low", high="ci_high", panel="reaction",
        aspect=None if on_screen else PAPER_REACTIONS_ASPECT,
        panel_titles={r: label for r, label in labels.items() if r in set(main["reaction"])},
        x_labels=REACTION_AXIS_LABELS,
        row_order=list(TERM_LABELS.values()), highlight={TERM_LABELS[DIFFERENCE]},
        title="Neither shareholders nor lenders visibly react when AI builders spend more than expected, and "
              "heavy borrowers are treated no differently",
        note=f"Dots: change over the two days around a capex announcement, per {SURPRISE_STEP * POINTS:.0f} "
             "points of spending above the analysts' forecast; lines: 95% intervals, cluster-robust by firm. "
             "Worried lenders would show as a CDS spread to the right of zero and a bond price to the left, "
             "more so for heavy borrowers (debt over assets above the median); the last row tests that "
             f"difference. Even at the edges of the intervals, a {SURPRISE_STEP * POINTS:.0f}-point surprise "
             f"moves {bounds}. Sample: {sample}.",
    )
    return Drawn(figure, counted=[(main, ["n_firms"])])


# ============================================================ systems


def chart_spark_scaling(results: Path) -> Drawn:
    """Chart I(a): Spark run time on bigger clusters, against the ideal."""
    every_run = read_result(results, SPARK_SCALING_FILE, ["workers", "task_vcpus", "wall_seconds"])
    # The speed test runs each cluster size twice (src/analysis/spark_scaling.py),
    # so the file has two rows per number of workers. The chart draws one point
    # per size, the average of its runs; drawn row by row, the line would jump
    # up and down between the two runs of one size.
    runs = (every_run.groupby("workers", as_index=False)
            .agg(wall_seconds=("wall_seconds", "mean"), task_vcpus=("task_vcpus", "first"))
            .sort_values("workers"))
    # The ideal is set by the CPUs that run Spark tasks, not by the number of
    # machines. The one-machine cluster (workers = 1) runs tasks on its 4
    # CPUs, and each worker has 2, so 2 workers have the same 4 CPUs and 8
    # workers have 16: the ideal for 8 workers is 4 times as fast, not 8.
    runs["tick"] = [f"{'1 machine' if w == 1 else f'{w} workers'}\n{c} CPUs"
                    for w, c in zip(runs["workers"], runs["task_vcpus"])]
    first, last = runs.iloc[0], runs.iloc[-1]
    speedup = first["wall_seconds"] / last["wall_seconds"]
    ideal = last["task_vcpus"] / first["task_vcpus"]
    figure = forms.speedup_chart(
        runs, order="workers", capacity="task_vcpus", seconds="wall_seconds", tick_label="tick",
        measured_label=f"{speedup:.1f}x\nmeasured", ideal_label=f"{ideal:g}x\nideal",
        x_label="Cluster (CPUs running Spark tasks)", y_label=f"Speed relative to {first['tick'].splitlines()[0]}",
        title=f"With {int(last['workers'])} workers ({int(last['task_vcpus'])} CPUs) the Spark passage extraction "
              f"runs {speedup:.1f} times as fast as on {first['tick'].splitlines()[0]} "
              f"({int(first['task_vcpus'])} CPUs), against an ideal of {ideal:g} times",
        note="Speed: the first cluster's run time divided by each cluster's, each averaged over its runs. "
             "Ideal: twice the CPUs running tasks, half the time.",
    )
    return Drawn(figure, counted=[])  # run times, no firm data


def chart_llm_runs(results: Path) -> Drawn:
    """Chart I(b): labelling speed and cost of each setup the full run used, side by side.

    The rows are not one test repeated. Each is a setup as the full run used
    it: a hosted model on SEC units (live and through the Batch API) and our
    own model on call units (src/analysis/llm_runs.py). So the title names
    which setup was fastest and which cheapest, taken from the table itself,
    and the note says what keeps the rows from being a ranking of models.
    """
    runs = read_result(results, LLM_RUNS_FILE, ["config", "source", "docs_per_hour", "usd_per_1000_docs"])
    measured = runs[["docs_per_hour", "usd_per_1000_docs"]]
    # An empty or zero speed or cost would still draw, as a bar of no length
    # under a title that names a winner. Stop instead.
    require_finding(bool((measured > 0).all().all()), "every setup has a measured speed and cost above zero")
    fastest = runs.loc[runs["docs_per_hour"].idxmax()]
    cheapest = runs.loc[runs["usd_per_1000_docs"].idxmin()]
    # The note says the setups read different text. If they ever all read the same, rewrite it.
    require_finding(runs["source"].nunique() > 1, "the setups labelled different kinds of text")
    figure = forms.paired_bars(
        runs, row="config",
        measures={"docs_per_hour": forms.Measure("Units labelled per hour", "{:,.0f}".format),
                  "usd_per_1000_docs": forms.Measure("Cost per 1,000 units", "${:,.2f}".format)},
        title=f"{fastest['config']} labelled fastest ({fastest['docs_per_hour']:,.0f} units an hour); "
              f"{cheapest['config']} was cheapest (${cheapest['usd_per_1000_docs']:,.2f} per 1,000 units)",
        note="Each row is one setup as the full labelling run used it. The rows use different models on different "
             "text (SEC filings for the hosted model, earnings calls for our own), so they describe the setups, "
             "not a ranking. API cost: list prices times tokens. GPU cost: Colab compute units for the labelling hours.",
    )
    return Drawn(figure, counted=[])  # run times and prices, no firm data


# ============================================================ run


@dataclass(frozen=True)
class Chart:
    """One figure: its file name, the function that draws it, and (for cloud-only charts) the file it waits for."""

    name: str
    draw: Callable[[Path], Drawn]  # given the run's results folder
    waits_for: str | None = None


CHARTS = [
    Chart("q1_required_path", chart_required_path),
    Chart("q1_base_rate", chart_base_rate),
    Chart("q1_level_check", chart_level_check),
    Chart("q1_customer_payoff", chart_customer_payoff),
    Chart("q2_event_study", chart_event_study),
    Chart("q2_robustness", chart_robustness),
    Chart("q2_adoption", chart_adoption),
    Chart("q2_talk_vs_use", chart_talk_vs_use),
    Chart("q2_usage_effect", chart_usage_effect),
    Chart("q3_reactions", chart_reactions),
    Chart("sys_spark_scaling", chart_spark_scaling, waits_for=SPARK_SCALING_FILE),
    Chart("sys_llm_runs", chart_llm_runs, waits_for=LLM_RUNS_FILE),
]


def remove_stale_figures(figures: Path) -> None:
    """Delete PNG and PDF files in the run's figures folder that no current chart writes."""
    current = {chart.name for chart in CHARTS}
    for path in sorted(figures.glob("*")):
        if path.suffix in {".png", ".pdf"} and path.stem not in current:
            path.unlink()
            print(f"Removed {path.name}: no chart of that name any more")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("names", nargs="*", help="charts to draw (default: all)")
    parser.add_argument("--paper", action="store_true",
                        help="draw the paper's figures, untitled and at print width, into paper/figures/")
    arguments = parser.parse_args()
    names = arguments.names
    unknown = set(names) - {chart.name for chart in CHARTS}
    if unknown:
        parser.error(f"no chart called {sorted(unknown)}; choose from {[chart.name for chart in CHARTS]}")

    # The tables are read from, and the figures saved under, the results
    # folder of the run CAPEX_CONFIG names, so trial figures are drawn from
    # trial tables and never replace the cloud run's figures.
    results = results_path(load_config())
    figures = results / FIGURES_FOLDER
    if arguments.paper:
        figures = PAPER_FIGURES_FOLDER
        names = names or list(PAPER_WIDTHS)
        helpers.hide_titles_and_notes()

    # The paper's body text is Times, so its figures use the Times look-alike;
    # README and dashboard figures keep the sans-serif screen face.
    typeface = theme.PAPER_TYPEFACE if arguments.paper else theme.SCREEN_TYPEFACE
    for chart in CHARTS:
        if names and chart.name not in names:
            continue
        # Set before every chart: in a paper run each figure has its own print width.
        # A chart asked for by name that is not one of the paper's figures is drawn at full width.
        width = PAPER_WIDTHS.get(chart.name, theme.FULL_WIDTH) if arguments.paper else theme.FULL_WIDTH
        theme.apply_theme(width, typeface)
        if chart.waits_for and not (results / chart.waits_for).exists():
            print(f"Skipped {chart.name}: {results / chart.waits_for} is written by the cloud run only")
            continue
        drawn = chart.draw(results)
        png, _ = save_figure(drawn.figure, figures, chart.name, drawn.counted, MIN_FIRMS_PER_PUBLIC_CELL)
        print(f"Wrote {png} and .pdf")
    if not names and not arguments.paper:
        remove_stale_figures(figures)


if __name__ == "__main__":
    main()
