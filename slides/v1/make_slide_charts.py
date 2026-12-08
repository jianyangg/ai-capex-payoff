"""Draws the three charts used in the final-presentation slides.

What it makes (PNG files in slides/v1/figures/, 300 dots per inch):
    profit_growth.png     every nine-year stretch of real US profit growth since
                          1947, against the growth the share prices need
    margin_gap.png        the operating-margin gap between the most and least
                          AI-exposed companies, quarter by quarter around ChatGPT
    market_reactions.png  how shares, bonds and debt insurance (CDS) move when a
                          builder spends more than analysts expected

What it reads: only the public result tables in results/ (never data/, which
holds licensed data). Every plotted value and every number printed on a chart
comes from one of those tables. If a table, a column or a row is missing the
script stops with an error. It never draws made-up or stand-in values.

Run from the repository root:
    .venv/bin/python slides/v1/make_slide_charts.py
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # draw straight to files, no window needed
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib import font_manager

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parents[2]
RESULTS_DIR = REPO_ROOT / "results"
FIGURES_DIR = REPO_ROOT / "slides" / "v1" / "figures"

# ---------------------------------------------------------------------------
# Look. The accent blue is the one the demo page uses (docs/demo/index.html),
# so the slides and the demo look like one piece of work. The greys are one
# neutral family, the same as build_deck.py uses.
# ---------------------------------------------------------------------------
FONT = "Helvetica Neue"
ACCENT = "#2a78d6"          # only ever marks our own result
ACCENT_SOFT = "#dbe9fa"     # the accent as a pale band (an uncertainty range)
TEXT = "#1d1d1f"
TEXT_SECONDARY = "#6e6e73"
CONTEXT = "#d2d2d7"         # background marks, e.g. history
CONTEXT_STRONG = "#86868b"  # a comparison that still has to be read; the zero line
GRID = "#ececf0"

LABEL_SIZE = 18             # points; nothing on a chart is smaller than this
DPI = 300

# The chart area on a slide is 11.63 inches wide and 3.9 inches tall (see
# build_deck.py). Drawing at exactly that size means the picture is placed
# without scaling, so an 18 point label really is 18 points on the slide.
CHART_WIDTH_IN = 11.63
CHART_HEIGHT_IN = 3.55

# Quarter 0 in the Q2 table is 2022 Q4, the quarter ChatGPT came out
# (paper/main.tex, Methods, "Q2. Did AI-exposed firms pull ahead?").
EVENT_YEAR = 2022
EVENT_QUARTER = 4

# The Q3 table gives the reaction per 100 points of surprise spending (a
# surprise of 1.0). The paper reports it per 10 points, which is closer to the
# size of a real surprise, so we divide by 10 to match the paper's Fig. 5.
Q3_TABLE_POINTS = 100
Q3_SHOWN_POINTS = 10


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def use_slide_font():
    """Make matplotlib draw all text in Helvetica Neue, or stop if it is missing."""
    # fallback_to_default=False makes a missing font an error. Without it
    # matplotlib would quietly draw in another font and the charts would no
    # longer match the slides.
    font_manager.findfont(FONT, fallback_to_default=False)
    plt.rcParams["font.family"] = FONT
    plt.rcParams["font.size"] = LABEL_SIZE
    # A plain white plot area, so the chart sits on the slide with no panel behind it.
    plt.rcParams["axes.facecolor"] = "none"     # transparent, so the slide background shows through
    plt.rcParams["figure.facecolor"] = "none"
    plt.rcParams["text.color"] = TEXT
    plt.rcParams["axes.labelcolor"] = TEXT_SECONDARY
    plt.rcParams["xtick.color"] = TEXT_SECONDARY
    plt.rcParams["ytick.color"] = TEXT_SECONDARY


def read_table(name, needed_columns):
    """Read one result table and check it has the columns the chart needs."""
    path = RESULTS_DIR / name
    if not path.exists():
        raise FileNotFoundError(f"Result table not found: {path}")
    table = pd.read_csv(path)
    missing = [column for column in needed_columns if column not in table.columns]
    if missing:
        raise KeyError(f"{name} has no column(s) {missing}")
    return table


def only_row(table, description):
    """Return the single row of a filtered table, or stop if there is not exactly one."""
    if len(table) != 1:
        raise ValueError(f"Expected exactly one row for {description}, found {len(table)}")
    return table.iloc[0]


def plain_axes(axes):
    """Remove the box around a chart and its tick marks. Space, not borders."""
    for side in ("top", "right", "left", "bottom"):
        axes.spines[side].set_visible(False)
    axes.tick_params(length=0)


def signed(value, decimals):
    """Format a number with a real plus or minus sign, e.g. +2.1 or −0.01."""
    text = f"{abs(value):.{decimals}f}"
    return ("−" if value < 0 else "+") + text


def save(figure, name):
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    path = FIGURES_DIR / name
    figure.savefig(path, dpi=DPI, transparent=True)
    plt.close(figure)
    print(f"wrote {path.relative_to(REPO_ROOT)}")


# ---------------------------------------------------------------------------
# Chart 1: profit growth needed, against history
# ---------------------------------------------------------------------------
def draw_profit_growth():
    """One bar per nine-year stretch since 1947, with the needed and usual growth as lines."""
    history = read_table("q1_profit_growth_history.csv", ["start_year", "end_year", "real_growth"])
    payoff = read_table("q1_customer_payoff.csv", ["case", "needed_real_profit_growth", "profit_trend_real"])
    central = only_row(payoff[payoff["case"] == "central"], "the central payoff case")
    needed = central["needed_real_profit_growth"] * 100
    usual = central["profit_trend_real"] * 100

    history = history.sort_values("start_year")
    growth = history["real_growth"] * 100
    reached = growth >= needed

    figure, axes = plt.subplots(figsize=(CHART_WIDTH_IN, CHART_HEIGHT_IN))
    # History is context, so it is grey. The stretches that reached the needed
    # rate are a darker grey so the eye can find them.
    colours = [CONTEXT_STRONG if hit else CONTEXT for hit in reached]
    axes.bar(history["start_year"], growth, width=0.72, color=colours, zorder=2)

    first_year = history["start_year"].min()
    last_year = history["start_year"].max()
    axes.set_xlim(first_year - 1, last_year + 17)  # room on the right for the line labels

    # The needed rate is our result, so it gets the accent colour.
    # The lines stop just past the last bar, so their labels sit in clear space.
    line_start, line_end = first_year - 0.6, last_year + 0.6
    axes.hlines(needed, line_start, line_end, color=ACCENT, linewidth=2.5, zorder=3)
    axes.hlines(usual, line_start, line_end, color=CONTEXT_STRONG, linewidth=1.5, linestyle=(0, (4, 3)), zorder=3)
    axes.hlines(0, line_start, line_end, color=CONTEXT_STRONG, linewidth=1.2, zorder=3)
    label_x = last_year + 1.5
    axes.text(label_x, needed, f"{needed:.1f}% needed", color=ACCENT, weight="bold", va="center")
    axes.text(label_x, usual, f"{usual:.1f}% usual", color=TEXT_SECONDARY, va="center")

    # Name the stretches that reached the needed rate, right above their bars.
    for _, stretch in history[reached].iterrows():
        axes.text(stretch["start_year"], stretch["real_growth"] * 100 + 0.35,
                  f"{int(stretch['start_year'])} to {int(stretch['end_year'])}",
                  ha="center", va="bottom", color=TEXT)

    axes.set_ylim(top=max(growth.max(), needed) + 1.6)
    axes.yaxis.set_major_formatter(lambda value, _: f"{value:.0f}%".replace("-", "−"))
    axes.yaxis.set_major_locator(matplotlib.ticker.MultipleLocator(2))
    # Gridlines are drawn only under the bars, so they do not run through the line labels.
    for level in range(-2, 9, 2):
        axes.hlines(level, line_start, line_end, color=GRID, linewidth=1, zorder=0)
    axes.set_xticks(range(1950, last_year + 1, 10))
    axes.set_xlabel("First year of each nine-year stretch")
    plain_axes(axes)
    figure.subplots_adjust(left=0.065, right=0.995, top=0.97, bottom=0.2)
    save(figure, "profit_growth.png")
    print(f"  {int(reached.sum())} of {len(history)} stretches reached {needed:.1f}%")


# ---------------------------------------------------------------------------
# Chart 2: the margin gap around ChatGPT
# ---------------------------------------------------------------------------
def year_of_quarter(k):
    """Turn a quarter counted from ChatGPT (k = 0 is 2022 Q4) into (year, quarter)."""
    quarters_since_year_zero = EVENT_YEAR * 4 + (EVENT_QUARTER - 1) + k
    return quarters_since_year_zero // 4, quarters_since_year_zero % 4 + 1


def draw_margin_gap():
    """A line with its 95% range: high-AI minus low-AI operating margin, by quarter."""
    coefficients = read_table("q2_event_coefficients.csv", ["k", "beta", "ci_low", "ci_high", "outcome"])
    margin = coefficients[coefficients["outcome"] == "operating_margin_bounded"].sort_values("k")
    if margin.empty:
        raise ValueError("q2_event_coefficients.csv has no operating_margin_bounded rows")
    main = read_table("q2_main.csv", ["outcome", "variant", "effect", "p_wild"])
    summary = only_row(main[(main["outcome"] == "operating_margin_bounded") & (main["variant"] == "main")],
                       "the main operating-margin test")

    # The table stores margin as a fraction of sales; x100 gives percentage points.
    k = margin["k"]
    gap = margin["beta"] * 100
    low = margin["ci_low"] * 100
    high = margin["ci_high"] * 100

    figure, axes = plt.subplots(figsize=(CHART_WIDTH_IN, CHART_HEIGHT_IN))
    axes.fill_between(k, low, high, color=ACCENT_SOFT, linewidth=0, zorder=1)
    axes.axhline(0, color=CONTEXT_STRONG, linewidth=1.2, zorder=2)
    axes.plot(k, gap, color=ACCENT, linewidth=3, marker="o", markersize=5, zorder=3)

    # The dashed line sits between the last quarter before ChatGPT and the first after.
    axes.axvline(-0.5, color=CONTEXT_STRONG, linewidth=1.5, linestyle=(0, (4, 3)), zorder=2)
    # Leave empty space above the data for the two labels.
    top = high.max() + 2.6
    axes.set_ylim(low.min() - 0.6, top)
    axes.text(-0.9, top, "ChatGPT released", ha="right", va="top", color=TEXT_SECONDARY)

    # Labels sit on the chart itself, so no legend is needed.
    axes.text(0.2, top,
              f"{signed(summary['effect'] * 100, 1)} points on average after (p = {summary['p_wild']:.2f})",
              ha="left", va="top", color=ACCENT, weight="bold")
    axes.text(k.max(), low.min() - 0.1, "Shaded area is the 95% range", ha="right", va="bottom", color=TEXT_SECONDARY)

    # One tick per year, at its first quarter, labelled with the year.
    first_quarters = [value for value in k if year_of_quarter(value)[1] == 1]
    axes.set_xticks(first_quarters)
    axes.set_xticklabels([str(year_of_quarter(value)[0]) for value in first_quarters])
    axes.set_xlim(k.min() - 0.5, k.max() + 0.5)
    axes.yaxis.set_major_locator(matplotlib.ticker.MultipleLocator(2))
    axes.yaxis.set_major_formatter(lambda value, _: "0" if value == 0 else signed(value, 0))
    axes.set_ylabel("Points of operating margin")
    axes.grid(axis="y", color=GRID, linewidth=1, zorder=0)
    plain_axes(axes)
    figure.subplots_adjust(left=0.085, right=0.995, top=0.97, bottom=0.11)
    save(figure, "margin_gap.png")


# ---------------------------------------------------------------------------
# Chart 3: market reactions to surprise spending
# ---------------------------------------------------------------------------
# One row per market. Each has its own unit, so each row gets its own axis.
# (reaction name in the table, row name, how the estimate is written, decimals to show)
Q3_ROWS = [
    ("stock_pct", "Shares", "{value} points of return", 2),
    ("bond_pct", "Bonds", "{value}% of the bond price", 3),
    ("cds_bp", "CDS, the price of\ninsuring the debt", "{value} basis points", 2),
]


def draw_market_reactions():
    """Three rows, each a dot with its 95% range on an axis centred on zero."""
    reactions = read_table("q3_reactions.csv",
                           ["reaction", "variant", "term", "slope", "ci_low", "ci_high", "p_cluster", "n_events"])
    scale = Q3_SHOWN_POINTS / Q3_TABLE_POINTS

    figure, all_axes = plt.subplots(nrows=len(Q3_ROWS), figsize=(CHART_WIDTH_IN, CHART_HEIGHT_IN))
    for axes, (reaction, name, unit, decimals) in zip(all_axes, Q3_ROWS):
        row = only_row(reactions[(reactions["reaction"] == reaction) & (reactions["variant"] == "main")
                                 & (reactions["term"] == "all events")], f"{reaction}, main, all events")
        estimate = row["slope"] * scale
        low = row["ci_low"] * scale
        high = row["ci_high"] * scale

        # Centre the axis on zero so "no reaction" is the middle of every row.
        limit = max(abs(low), abs(high)) * 1.25
        axes.set_xlim(-limit, limit)
        axes.set_ylim(-1, 1)
        axes.axvline(0, color=CONTEXT_STRONG, linewidth=1.2, zorder=1)
        axes.plot([low, high], [0, 0], color=ACCENT, linewidth=3, solid_capstyle="butt", zorder=2)
        axes.plot([estimate], [0], marker="o", markersize=13, color=ACCENT, zorder=3)

        # Ticks only at the two ends of the range and at zero, written with the unit.
        axes.set_xticks([low, 0, high])
        axes.set_xticklabels([signed(low, decimals), "0", signed(high, decimals)])
        axes.set_yticks([])
        plain_axes(axes)

        # Row name on the left, the estimate in words on the right.
        axes.text(-0.03, 0.5, name, transform=axes.transAxes, ha="right", va="center",
                  color=TEXT, weight="bold", linespacing=1.15)
        axes.text(1.03, 0.5,
                  f"{unit.format(value=signed(estimate, decimals))}\np = {row['p_cluster']:.2f}, {int(row['n_events'])} events",
                  transform=axes.transAxes, ha="left", va="center", color=TEXT_SECONDARY, linespacing=1.25)

    figure.subplots_adjust(left=0.2, right=0.68, top=0.98, bottom=0.1, hspace=1.1)
    save(figure, "market_reactions.png")


# ---------------------------------------------------------------------------
# Title slide picture: one receipt, photographed like a product
# ---------------------------------------------------------------------------
# Reason for the picture: the talk asks whether a very large bill has paid
# off. A receipt says "money has been spent" at a glance, and its blank
# "Paid off?" line is the question the talk answers. Only one object and four
# lines of print, on Apple's light grey, so the slide stays calm.
# The picture is drawn in pixels at twice the slide's 1920 x 1080 size, so
# it stays sharp on a 4K projector. The title itself is real text in the deck.
TITLE_SCALE = 2
TITLE_WIDTH_PX = 1920 * TITLE_SCALE
TITLE_HEIGHT_PX = 1080 * TITLE_SCALE
TITLE_BACKGROUND = (245, 245, 247)        # Apple's light grey, #f5f5f7
RECEIPT_PAPER = (255, 255, 253)
RECEIPT_INK = (40, 40, 44)
RECEIPT_RULE = (200, 200, 200)
RECEIPT_FONT = "/System/Library/Fonts/Menlo.ttc"   # receipts are printed in a fixed-width font
# Where the receipt sits, in 1920 x 1080 slide pixels. Its bottom runs off the
# slide, so it reads as rising up from below the frame.
RECEIPT_LEFT, RECEIPT_TOP = 700, 460
RECEIPT_WIDTH, RECEIPT_HEIGHT = 520, 900


def draw_title_receipt():
    """Draw the receipt with a studio shadow on light grey and save it as the title slide's background."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    k = TITLE_SCALE
    width, height = RECEIPT_WIDTH * k, RECEIPT_HEIGHT * k

    def mono(size, bold=False):
        # Menlo's file holds four faces; index 1 is bold.
        return ImageFont.truetype(RECEIPT_FONT, size * k, index=1 if bold else 0)

    # The paper: a plain white strip (its bottom is off the slide).
    receipt = Image.new("RGBA", (width, height), RECEIPT_PAPER + (255,))
    draw = ImageDraw.Draw(receipt)

    def centred(text, y, font):
        x = (width - draw.textlength(text, font=font)) / 2
        draw.text((x, y * k), text, font=font, fill=RECEIPT_INK)

    def rule(y, colour=RECEIPT_RULE, thickness=2):
        draw.line([50 * k, y * k, width - 50 * k, y * k], fill=colour, width=thickness * k)

    # The four lines of print. $3.2tn is the central case of the reverse DCF
    # (results/q1, paper section on Q1), the AI revenue a year the share prices need by 2035.
    centred("AI DATA CENTRES", 90, mono(30, bold=True))
    centred("Five builders", 140, mono(22))
    rule(210)
    draw.text((50 * k, 250 * k), "Needed a year", font=mono(24), fill=RECEIPT_INK)
    draw.text((50 * k, 284 * k), "by 2035", font=mono(24), fill=RECEIPT_INK)
    amount_font = mono(40, bold=True)
    draw.text((width - 50 * k - draw.textlength("$3.2tn", font=amount_font), 258 * k), "$3.2tn",
              font=amount_font, fill=RECEIPT_INK)
    rule(370)
    draw.text((50 * k, 420 * k), "Paid off?", font=mono(40, bold=True), fill=RECEIPT_INK)
    rule(530, colour=RECEIPT_INK, thickness=3)        # the blank line the talk fills in

    # Paper is never flat: darken the two long edges a little where it curls,
    # and add a very faint texture so it does not look like a flat vector shape.
    pixels = np.asarray(receipt, dtype=float)
    across = np.linspace(0, 1, width)
    curl = 1 - 0.05 * np.exp(-across / 0.06) - 0.04 * np.exp(-(1 - across) / 0.1)
    pixels[..., :3] *= curl[None, :, None]
    pixels[..., :3] += np.random.default_rng(0).normal(0, 1.2, pixels[..., :3].shape)
    receipt = Image.fromarray(np.clip(pixels, 0, 255).astype("uint8"), "RGBA")

    # A studio shadow is two shadows: a wide, faint one from the soft light,
    # and a tight, darker one where the paper nearly touches the backdrop.
    slide = Image.new("RGBA", (TITLE_WIDTH_PX, TITLE_HEIGHT_PX), TITLE_BACKGROUND + (255,))
    left, top = RECEIPT_LEFT * k, RECEIPT_TOP * k
    for blur, opacity, drop in [(40, 40, 30), (10, 45, 8)]:
        blur, drop = blur * k, drop * k
        pad = blur * 3        # room around the shape, so the blur fades out instead of stopping at a hard edge
        shadow = Image.new("RGBA", (width + 2 * pad, height + 2 * pad), (0, 0, 0, 0))
        shadow.paste((0, 0, 0, opacity), (pad, pad), mask=receipt.split()[3])
        shadow = shadow.filter(ImageFilter.GaussianBlur(blur))
        layer = Image.new("RGBA", slide.size, (0, 0, 0, 0))
        layer.paste(shadow, (left - pad, top + drop - pad), shadow)
        slide.alpha_composite(layer)
    layer = Image.new("RGBA", slide.size, (0, 0, 0, 0))
    layer.paste(receipt, (left, top), receipt)
    slide.alpha_composite(layer)

    path = FIGURES_DIR / "title_receipt.png"
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    slide.convert("RGB").save(path)
    print(f"wrote {path.relative_to(REPO_ROOT)}")


def main():
    use_slide_font()
    draw_profit_growth()
    draw_margin_gap()
    draw_market_reactions()
    draw_title_receipt()


if __name__ == "__main__":
    main()
