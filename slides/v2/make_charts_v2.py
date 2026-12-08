"""Charts for the v2 talk deck, drawn from the public aggregate results in results/.

Run from the repository root:
    .venv/bin/python slides/v2/make_charts_v2.py

Each chart is saved as a PNG under slides/v2/charts/ at exactly the size (in
inches) it takes on the slide. That way a 15 pt label in matplotlib is also
15 pt on the projected slide, so we can keep every label readable in a room
(nothing under about 14 pt) without guessing at scale factors.

Design rules shared with build_deck_v2.py:
- One accent colour (ACCENT) marks the one thing each chart is about. Every
  other mark is a cool grey, so the eye goes straight to the finding.
- Arial everywhere, so the PDF and the .pptx look the same on any machine.
- No chart titles inside the image: the slide's action title says the finding,
  and a short caption on the slide says what is plotted.
- Only aggregate results are read (results/*.csv and llm_accuracy.json). The
  data/ folder is never touched, and every number covers at least 5 firms.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # draw to files only; no window is needed
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "results"
OUT = Path(__file__).resolve().parent / "charts"
OUT.mkdir(exist_ok=True)

# ---- Design tokens (kept identical to build_deck_v2.py) -------------------
INK = "#1B1F24"      # main text
MUTED = "#5B6470"    # secondary text, axis labels
GREY = "#B8C0CA"     # ordinary bars and lines
LIGHT = "#E3E7EC"    # bands and gridlines
ACCENT = "#1F5AA6"   # the single accent colour
FONT = "Arial"
LABEL_PT = 15        # tick labels and annotations
SMALL_PT = 14        # the smallest text allowed on a projected slide

plt.rcParams.update({
    "font.family": FONT,
    "font.size": LABEL_PT,
    "axes.edgecolor": GREY,
    "axes.labelcolor": MUTED,
    "axes.linewidth": 1.0,
    "xtick.color": MUTED,
    "ytick.color": MUTED,
    "xtick.labelsize": LABEL_PT,
    "ytick.labelsize": LABEL_PT,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "savefig.dpi": 300,
    # Transparent backgrounds, so no faint white box shows on the slide.
    "savefig.transparent": True,
})


def save(fig, name: str) -> None:
    """Save at the exact figure size; no bbox trimming, so slide placement is predictable."""
    fig.savefig(OUT / f"{name}.png")
    plt.close(fig)


def chart_base_rate() -> None:
    """Slide 3. How many of the 506 large US firms kept up each real growth rate for nine years.

    Source rows are results/q1_base_rate_exceedance.csv for the $31bn size cut-off
    (5%, 10%, 15%, 20%) and results/q1_base_rate.csv for the lowest required rate
    from the $62bn starting point (43%, rounded from the paper), where 0 firms reached it.
    """
    exc = pd.read_csv(RESULTS / "q1_base_rate_exceedance.csv")
    exc = exc[exc["size_cutoff_musd"] == 31000.0].sort_values("real_growth_at_least")
    base = pd.read_csv(RESULTS / "q1_base_rate.csv")
    low = base[(base["group"] == "big5") & (base["anchor"] == "low")]
    min_needed = low["required_growth_real"].min()          # about 0.43
    firms_at_needed = int(low["n_firms_achieving"].max())   # 0 for every low-anchor path

    labels = [f"{int(r*100)}%" for r in exc["real_growth_at_least"]] + [f"{round(min_needed*100)}%"]
    values = list(exc["n_firms_reaching"].astype(int)) + [firms_at_needed]
    colours = [GREY] * len(exc) + [ACCENT]

    fig, ax = plt.subplots(figsize=(6.9, 4.15))
    fig.subplots_adjust(left=0.04, right=0.98, top=0.93, bottom=0.2)
    bars = ax.bar(range(len(values)), values, color=colours, width=0.62)
    for i, (b, v) in enumerate(zip(bars, values)):
        ax.text(b.get_x() + b.get_width() / 2, v + 4, f"{v}", ha="center", va="bottom",
                color=ACCENT if i == len(values) - 1 else INK, fontsize=LABEL_PT + 1,
                fontweight="bold" if i == len(values) - 1 else "normal")
    ax.set_xticks(range(len(values)), labels)
    ax.set_xlabel("At least this real sales growth a year, for nine years", fontsize=LABEL_PT, labelpad=8)
    ax.text(len(values) - 1, 34, "Lowest rate\nthe prices need", ha="center", va="bottom",
            color=ACCENT, fontsize=SMALL_PT)
    ax.set_yticks([])
    ax.spines["left"].set_visible(False)
    ax.set_ylim(0, max(values) * 1.12)
    save(fig, "s3_base_rate")


def chart_profit_stretches() -> None:
    """Slide 4. Real growth of US corporate profits in each of the 70 nine-year stretches since 1947.

    Source is results/q1_profit_growth_history.csv. The 6.2% line is the central case's
    needed growth and 3.3% the 1995 to 2025 trend (results/q1_customer_payoff.csv, row 'central').
    """
    hist = pd.read_csv(RESULTS / "q1_profit_growth_history.csv")
    pay = pd.read_csv(RESULTS / "q1_customer_payoff.csv")
    central = pay[pay["case"] == "central"].iloc[0]
    needed = central["needed_real_profit_growth"] * 100     # 6.2
    trend = central["profit_trend_real"] * 100              # 3.3

    growth = hist["real_growth"] * 100
    colours = [ACCENT if g >= needed else GREY for g in growth]

    fig, ax = plt.subplots(figsize=(7.6, 4.15))
    fig.subplots_adjust(left=0.08, right=0.98, top=0.97, bottom=0.14)
    ax.bar(hist["start_year"], growth, color=colours, width=0.78)
    ax.axhline(needed, color=ACCENT, lw=1.6, ls=(0, (5, 3)))
    ax.axhline(trend, color=MUTED, lw=1.2, ls=(0, (2, 2)))
    ax.axhline(0, color=GREY, lw=1.0)
    # The two reference lines are labelled in the empty space right of the last bar,
    # so no label covers a bar.
    ax.text(2018.3, needed, f"{needed:.1f}%\nneeded", color=ACCENT, fontsize=LABEL_PT,
            ha="left", va="center", fontweight="bold", linespacing=1.05)
    ax.text(2018.3, trend, f"{trend:.1f}%\ntrend", color=MUTED, fontsize=SMALL_PT,
            ha="left", va="center", linespacing=1.05)
    # Label the two stretches that reached the needed rate. The fall in profits
    # just before each (11% in 1958, 5% in 2001) is printed in paper/main.tex, Q1 results.
    fall_before = {1958: "11%", 2001: "5%"}
    for _, r in hist[hist["real_growth"] * 100 >= needed].iterrows():
        start = int(r.start_year)
        ax.annotate(f"{start} to {int(r.end_year)},\nafter a {fall_before[start]} fall",
                    xy=(r.start_year, r.real_growth * 100), xytext=(0, 6),
                    textcoords="offset points", ha="center", va="bottom",
                    color=ACCENT, fontsize=SMALL_PT, linespacing=1.1)
    ax.set_xlim(1945, 2025.5)
    ax.set_ylim(min(-1.0, growth.min() - 0.5), 10.2)
    ax.set_xticks([1947, 1960, 1970, 1980, 1990, 2000, 2010])
    ax.set_xlabel("First year of the nine-year stretch", fontsize=LABEL_PT, labelpad=6)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
    ax.set_yticks([0, 2, 4, 6, 8])
    ax.grid(axis="y", color=LIGHT, lw=0.8)
    ax.set_axisbelow(True)
    save(fig, "s4_profit_stretches")


def chart_adoption() -> None:
    """Slide 5. Share of study firms at the 'using' stage, by year.

    The four yearly shares are printed in the paper (Data section): 12.0%, 17.3%,
    22.9% and 28.3%. They are typed here from paper/main.tex because the CSVs hold
    the quarterly split by exposure group, not this pooled yearly figure.
    """
    years = ["2022", "2023", "2024", "2025"]
    shares = [12.0, 17.3, 22.9, 28.3]
    fig, ax = plt.subplots(figsize=(6.0, 3.45))
    fig.subplots_adjust(left=0.03, right=0.97, top=0.9, bottom=0.12)
    colours = [GREY, GREY, GREY, ACCENT]
    bars = ax.bar(years, shares, color=colours, width=0.58)
    for b, v, c in zip(bars, shares, colours):
        ax.text(b.get_x() + b.get_width() / 2, v + 0.6, f"{v:.1f}%", ha="center", va="bottom",
                color=INK if c == GREY else ACCENT, fontsize=LABEL_PT + 1,
                fontweight="bold" if c == ACCENT else "normal")
    ax.set_yticks([])
    ax.spines["left"].set_visible(False)
    ax.set_ylim(0, 33)
    save(fig, "s5_adoption")


def chart_label_accuracy() -> None:
    """Slide 7. Accuracy and Cohen's kappa of the model and the keyword rule on 250 blind SEC snippets.

    Point values come from results/llm_accuracy.json. The 95% intervals are the
    ones printed in the paper's Table (accuracy [75.9, 85.6] and [52.2, 64.3];
    kappa [0.506, 0.697] and [-0.005, 0.159]), because the JSON holds no intervals.
    """
    acc = json.loads((RESULTS / "llm_accuracy.json").read_text())["sec"]
    model_acc = acc["llm_vs_human"]["accuracy"] * 100
    kw_acc = acc["baseline_vs_human"]["accuracy"] * 100
    model_k = acc["llm_vs_human"]["kappa"]
    kw_k = acc["baseline_vs_human"]["kappa"]
    acc_ci = [(75.9, 85.6), (52.2, 64.3)]
    k_ci = [(0.506, 0.697), (-0.005, 0.159)]

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(7.4, 4.2))
    fig.subplots_adjust(left=0.02, right=0.98, top=0.86, bottom=0.12, wspace=0.18)
    names = ["Language\nmodel", "Keyword\nrule"]
    for ax, vals, cis, fmt, title, top in [
        (a1, [model_acc, kw_acc], acc_ci, "{:.0f}%", "Share of stages right", 100),
        (a2, [model_k, kw_k], k_ci, "{:.2f}", "Kappa, agreement beyond chance", 1.0),
    ]:
        x = [0, 1]
        ax.bar(x, vals, color=[ACCENT, GREY], width=0.56)
        for xi, v, (lo, hi) in zip(x, vals, cis):
            ax.plot([xi, xi], [lo, hi], color=INK, lw=1.3)
            ax.text(xi + 0.31, v, fmt.format(v), ha="left", va="center",
                    color=ACCENT if xi == 0 else INK, fontsize=LABEL_PT + 1,
                    fontweight="bold" if xi == 0 else "normal")
        ax.set_xticks(x, names)
        ax.set_xlim(-0.5, 1.75)
        ax.set_yticks([])
        ax.spines["left"].set_visible(False)
        ax.set_ylim(min(0, min(c[0] for c in cis)) - 0.02 * top, top)
        ax.axhline(0, color=GREY, lw=1.0)
        ax.set_title(title, loc="left", fontsize=LABEL_PT, color=INK, pad=10)
    a2.axhline(0.7, color=ACCENT, lw=1.4, ls=(0, (5, 3)))
    a2.text(1.72, 0.715, "Target set\nbefore the test, 0.70", ha="right", va="bottom",
            color=ACCENT, fontsize=SMALL_PT)
    save(fig, "s7_label_accuracy")


def chart_margin_gap() -> None:
    """Slide 8. Quarter-by-quarter margin gap, high-AI minus low-AI firms, against their usual pre-ChatGPT gap.

    Source is results/q2_event_coefficients.csv (outcome operating_margin_bounded),
    already centred so the pre-ChatGPT quarters average zero. k = 0 is 2022 Q4.
    Values are in margin points, i.e. dollars kept per $100 of sales.
    """
    ev = pd.read_csv(RESULTS / "q2_event_coefficients.csv")
    ev = ev[ev["outcome"] == "operating_margin_bounded"].sort_values("k")
    # Calendar position of each quarter: k = 0 is 2022 Q4, so add k quarters to 2022.75.
    t = 2022.75 + ev["k"] / 4
    beta, lo, hi = ev["beta"] * 100, ev["ci_low"] * 100, ev["ci_high"] * 100

    fig, ax = plt.subplots(figsize=(8.0, 4.2))
    fig.subplots_adjust(left=0.08, right=0.97, top=0.92, bottom=0.12)
    ax.fill_between(t, lo, hi, color=LIGHT, lw=0)
    ax.axhline(0, color=GREY, lw=1.0)
    ax.axvline(2022.75 - 0.125, color=MUTED, lw=1.0, ls=(0, (2, 2)))
    ax.text(2022.75 - 0.2, 8.1, "ChatGPT,\n30 Nov 2022", ha="right", va="top",
            color=MUTED, fontsize=SMALL_PT)
    pre = ev["k"] < 0
    ax.plot(t[pre], beta[pre], color=MUTED, lw=2.0)
    ax.plot(t[~pre | (ev["k"] == -1)], beta[~pre | (ev["k"] == -1)], color=ACCENT, lw=2.6)
    # The summary effect after ChatGPT, as one level line over the post period.
    q2 = pd.read_csv(RESULTS / "q2_main.csv")
    eff = q2[(q2["outcome"] == "operating_margin_bounded") & (q2["variant"] == "main")]["effect"].iloc[0] * 100
    ax.plot([2022.75, t.max()], [eff, eff], color=ACCENT, lw=1.4, ls=(0, (5, 3)))
    ax.text(t.max(), eff - 0.35, f"Average since\nChatGPT, +{eff:.1f}", ha="right", va="top",
            color=ACCENT, fontsize=SMALL_PT, fontweight="bold")
    ax.set_xticks([2019, 2020, 2021, 2022, 2023, 2024, 2025, 2026])
    ax.set_xlim(2018.9, t.max() + 0.15)
    ax.set_ylim(-5, 9)
    ax.set_yticks([-4, -2, 0, 2, 4, 6, 8])
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:+.0f}" if v else "0")
    ax.set_ylabel("Margin points", fontsize=LABEL_PT)
    ax.grid(axis="y", color=LIGHT, lw=0.8)
    ax.set_axisbelow(True)
    save(fig, "s8_margin_gap")


def chart_reactions() -> None:
    """Slide 9. Reaction of share, bond and CDS prices per 10 points of capex surprise.

    Source is results/q3_reactions.csv, variant 'main', term 'all events'. The slopes
    are per 1.0 (100 points) of surprise, so we multiply by 0.1 to get per 10 points,
    which matches the paper's -0.36 to +0.33 for shares.
    """
    q3 = pd.read_csv(RESULTS / "q3_reactions.csv")
    q3 = q3[(q3["variant"] == "main") & (q3["term"] == "all events")].set_index("reaction")
    rows = [
        ("stock_pct", "Share return against\nthe S&P 500", "percentage points"),
        ("bond_pct", "Bond price against\nother builders", "percent"),
        ("cds_bp", "Price of insuring debt\nagainst other builders", "basis points"),
    ]
    fig, axes = plt.subplots(3, 1, figsize=(7.4, 4.0))
    fig.subplots_adjust(left=0.36, right=0.97, top=0.95, bottom=0.08, hspace=0.9)
    for ax, (key, label, unit) in zip(axes, rows):
        r = q3.loc[key]
        est, lo, hi = r["slope"] * 0.1, r["ci_low"] * 0.1, r["ci_high"] * 0.1
        span = max(abs(lo), abs(hi)) * 1.35
        ax.axvline(0, color=MUTED, lw=1.0)
        ax.plot([lo, hi], [0, 0], color=ACCENT, lw=2.6, solid_capstyle="round")
        ax.plot([est], [0], "o", color=ACCENT, ms=10)
        ax.set_xlim(-span, span)
        ax.set_ylim(-1, 1)
        ax.set_yticks([])
        for s in ("left", "right", "top"):
            ax.spines[s].set_visible(False)
        # Ticks sit at the exact ends of the interval. Small intervals (the bond row)
        # get three decimals, so a tick label never names a value the line does not reach.
        dp = 3 if span < 0.05 else 2
        ax.set_xticks([lo, 0, hi])
        ax.xaxis.set_major_formatter(lambda v, _, dp=dp: "0" if abs(v) < 1e-9 else f"{v:+.{dp}f}")
        ax.text(-span * 1.04, 0, label, ha="right", va="center", color=INK, fontsize=LABEL_PT)
        ax.text(span, 0.55, unit, ha="right", va="bottom", color=MUTED, fontsize=SMALL_PT)
    save(fig, "s9_reactions")


if __name__ == "__main__":
    chart_base_rate()
    chart_profit_stretches()
    chart_adoption()
    chart_label_accuracy()
    chart_margin_gap()
    chart_reactions()
    print(f"Charts written to {OUT}")
