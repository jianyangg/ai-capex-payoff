"""Charts for the v3 talk deck, drawn from the public aggregate results in results/.

Run from the repository root:
    .venv/bin/python slides/v3/make_charts_v3.py

v3 keeps the v2 design and leads with the process: how each course technique
(Spark, language models on a GPU, Airflow) turned the raw data into results.
So it reuses the v2 chart code and style, and adds two charts about the system
itself: the Spark scaling test and the three labelling setups.

As in v2, every chart is saved at exactly the size (in inches) it takes on the
slide, so a 15 pt label is 15 pt when projected. Only aggregate results are
read; the data/ folder is never touched.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

HERE = Path(__file__).resolve().parent
OUT = HERE / "charts"
OUT.mkdir(exist_ok=True)

# Load the v2 chart module, so v3 shares its design tokens and chart code exactly.
_spec = importlib.util.spec_from_file_location("charts_v2", HERE.parent / "v2" / "make_charts_v2.py")
v2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(v2)
v2.OUT = OUT  # v2's save() writes to v2.OUT, so its charts land in the v3 folder

RESULTS, INK, MUTED, GREY, LIGHT, ACCENT = v2.RESULTS, v2.INK, v2.MUTED, v2.GREY, v2.LIGHT, v2.ACCENT
LABEL_PT, SMALL_PT = v2.LABEL_PT, v2.SMALL_PT


def chart_spark_scaling() -> None:
    """Spark slide. Speed-up of the AI-text job on the 2024 filings against the number of CPUs.

    Source is results/spark_scaling.csv: two runs per cluster size, averaged. CPUs are
    the CPUs that run tasks (task_vcpus): 4 on one machine, 4, 8 and 16 on 2, 4 and 8
    workers. The dashed line is the ideal, where 4 times the CPUs gives 4 times the speed.
    """
    runs = pd.read_csv(RESULTS / "spark_scaling.csv")
    mean = runs.groupby("workers", as_index=False)[["task_vcpus", "speedup"]].mean()
    single, cluster = mean[mean["workers"] == 1], mean[mean["workers"] > 1]

    fig, ax = plt.subplots(figsize=(6.6, 4.0))
    fig.subplots_adjust(left=0.1, right=0.97, top=0.93, bottom=0.17)
    ax.plot([4, 16], [1, 4], color=GREY, lw=1.6, ls=(0, (5, 3)))
    ax.text(15.6, 3.72, "Ideal", ha="right", va="bottom", color=MUTED, fontsize=SMALL_PT)
    ax.plot(cluster["task_vcpus"], cluster["speedup"], color=ACCENT, lw=2.6, marker="o", ms=8)
    ax.plot(single["task_vcpus"], single["speedup"], "o", color=MUTED, ms=8)
    ax.text(4.3, 0.72, "One machine", ha="left", va="center", color=MUTED, fontsize=SMALL_PT)
    last = cluster.iloc[-1]
    ax.text(last["task_vcpus"] - 0.3, last["speedup"] + 0.18, f"{last['speedup']:.2f}× on 8 workers",
            ha="right", va="bottom", color=ACCENT, fontsize=LABEL_PT, fontweight="bold")
    ax.set_xticks([4, 8, 12, 16])
    ax.set_xlim(3, 17)
    ax.set_ylim(0.5, 4.3)
    ax.set_yticks([1, 2, 3, 4])
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}×")
    ax.set_xlabel("CPUs running tasks", fontsize=LABEL_PT, labelpad=6)
    ax.grid(axis="y", color=LIGHT, lw=0.8)
    ax.set_axisbelow(True)
    v2.save(fig, "v3_spark_scaling")


def chart_llm_runs() -> None:
    """Labelling slide. Speed and cost of the three labelling setups, from results/llm_runs.csv.

    Two panels share one row per setup: snippets labelled an hour, and US$ per 1,000
    snippets at list prices. Qwen3-8B on vLLM is the accent, since it is the setup the
    licence requires for call text. The rows label different text, so they are not a ranking.
    """
    runs = pd.read_csv(RESULTS / "llm_runs.csv")
    names = {
        "gpt-6-luna, live API": "gpt-6-luna, live API",
        "gpt-6-luna, Batch API": "gpt-6-luna, Batch API",
        "Qwen3-8B, vLLM on one L4": "Qwen3-8B, vLLM, our GPU",
    }
    runs = runs.assign(label=runs["config"].map(names))
    if runs["label"].isna().any():
        raise KeyError(f"no slide label for {sorted(runs.loc[runs['label'].isna(), 'config'])}")
    order = list(names.values())
    runs = runs.set_index("label").loc[order].reset_index()
    colours = [GREY, GREY, ACCENT]

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(7.0, 3.3), sharey=True)
    fig.subplots_adjust(left=0.40, right=0.97, top=0.84, bottom=0.06, wspace=0.12)
    y = range(len(runs))[::-1]
    for ax, col, fmt, title in [
        (a1, "docs_per_hour", "{:,.0f}", "Snippets an hour"),
        (a2, "usd_per_1000_docs", "${:.2f}", "$ per 1,000 snippets"),
    ]:
        vals = runs[col]
        ax.barh(list(y), vals, color=colours, height=0.56)
        for yi, v, c in zip(y, vals, colours):
            ax.text(v + vals.max() * 0.03, yi, fmt.format(v), va="center", ha="left",
                    color=ACCENT if c == ACCENT else INK, fontsize=LABEL_PT,
                    fontweight="bold" if c == ACCENT else "normal")
        ax.set_xlim(0, vals.max() * 1.55)
        ax.set_xticks([])
        ax.spines["bottom"].set_visible(False)
        ax.set_title(title, loc="left", fontsize=LABEL_PT, color=INK, pad=8)
    a1.set_yticks(list(y), runs["label"])
    a1.tick_params(axis="y", length=0)
    a2.tick_params(axis="y", length=0)
    v2.save(fig, "v3_llm_runs")


# ---- Methods slide: one small chart per method, with its equation on top ------------
# The three panels share one size, so they sit side by side as equals on the slide.
# Each shows the method's own output, so the class sees what the method does, not
# only its name. Only aggregates are drawn: no single firm or event appears.
PANEL = (3.75, 3.3)
PANEL_PT = 13
EQ_PT = 14


def chart_method_dcf() -> None:
    """Q1. The 18 AI revenue paths that the reverse discounted cash flow solves for.

    Source is results/q1_required_path.csv, group 'big5': one row per set of
    assumptions (3 discount rates x 3 AI cash-flow margins x 2 starting points),
    with the required AI revenue each year from 2026 to 2035, in US$ millions.
    """
    paths = pd.read_csv(RESULTS / "q1_required_path.csv")
    paths = paths[paths["group"] == "big5"]
    if len(paths) != 18:
        raise ValueError(f"expected 18 big5 paths, found {len(paths)}")
    years = list(range(2026, 2036))
    values = paths[[f"required_{y}" for y in years]].to_numpy() / 1e6  # US$ trillions
    fig, ax = plt.subplots(figsize=PANEL)
    fig.subplots_adjust(left=0.18, right=0.97, top=0.78, bottom=0.12)
    for row in values:
        ax.plot(years, row, color=ACCENT, lw=1.1, alpha=0.45)
    end = values[:, -1]
    median = float(pd.Series(end).median())
    ax.plot([2035], [median], "o", color=ACCENT, ms=7)
    ax.text(2026.2, 6.5, f"Median ${median:.1f}tn in 2035", ha="left", va="center",
            color=ACCENT, fontsize=PANEL_PT, fontweight="bold")
    # The two starting points sit left of where their paths begin, clear of the lines.
    ax.text(2025.8, 0.469, "$469bn", ha="right", va="center", color=MUTED, fontsize=PANEL_PT)
    ax.text(2025.8, 0.062, "$62bn", ha="right", va="center", color=MUTED, fontsize=PANEL_PT)
    ax.set_xlim(2023.4, 2035.5)
    ax.set_yscale("log")
    ax.set_ylim(0.03, 12)
    ax.set_yticks([0.1, 1, 10])
    ax.yaxis.set_major_formatter(lambda v, _: f"${v:g}tn")
    ax.yaxis.set_minor_formatter(lambda v, _: "")
    ax.set_xticks([2026, 2030, 2035])
    ax.tick_params(labelsize=PANEL_PT)
    ax.grid(axis="y", color=LIGHT, lw=0.8)
    fig.text(0.03, 0.95, r"$\mathrm{PV}_w\left[f\,A_{2026}(1+g)^t\right] = \mathrm{AI\ value}$",
             ha="left", va="top", fontsize=EQ_PT, color=INK)
    fig.text(0.03, 0.84, "AI revenue a year, 18 paths from two starts", ha="left", va="top",
             fontsize=PANEL_PT, color=MUTED)
    v2.save(fig, "v3_method_dcf")


def chart_method_did() -> None:
    """Q2. The difference-in-differences coefficients, quarter by quarter around ChatGPT.

    Source is results/q2_event_coefficients.csv, outcome 'operating_margin_bounded'.
    beta_k is the margin gap between high-AI and low-AI firms k quarters after the
    quarter of ChatGPT's launch, against the quarter before it (k = -1, fixed at 0).
    Shares of sales are drawn as percentage points.
    """
    coef = pd.read_csv(RESULTS / "q2_event_coefficients.csv")
    coef = coef[coef["outcome"] == "operating_margin_bounded"].sort_values("k")
    ref = pd.DataFrame({"k": [-1], "beta": [0.0], "ci_low": [0.0], "ci_high": [0.0]})
    coef = pd.concat([coef, ref]).sort_values("k")
    k, b = coef["k"], coef["beta"] * 100
    lo, hi = coef["ci_low"] * 100, coef["ci_high"] * 100
    fig, ax = plt.subplots(figsize=PANEL)
    fig.subplots_adjust(left=0.15, right=0.97, top=0.78, bottom=0.17)
    ax.fill_between(k, lo, hi, color=LIGHT, lw=0)
    before, after = coef["k"] < 0, coef["k"] >= -1
    ax.plot(k[before], b[before], color=MUTED, lw=1.8)
    ax.plot(k[after], b[after], color=ACCENT, lw=2.2)
    ax.axhline(0, color=GREY, lw=0.9)
    ax.axvline(-0.5, color=MUTED, lw=1.0, ls=(0, (2, 2)))
    ax.text(-0.9, ax.get_ylim()[1] * 0.92, "ChatGPT", ha="right", va="top", color=MUTED, fontsize=PANEL_PT)
    ax.set_xlabel("Quarters from ChatGPT's launch, k", fontsize=PANEL_PT, labelpad=3)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:+.0f}" if v else "0")
    ax.tick_params(labelsize=PANEL_PT)
    ax.grid(axis="y", color=LIGHT, lw=0.8)
    ax.set_axisbelow(True)
    fig.text(0.03, 0.95, r"$y_{it} = \alpha_i + \lambda_t + \sum_k \beta_k\, H_i\, \mathbf{1}[t-t_0=k] + \varepsilon_{it}$",
             ha="left", va="top", fontsize=EQ_PT - 1, color=INK)
    fig.text(0.03, 0.84, r"$\beta_k$, margin gap in points, with 95% range", ha="left", va="top",
             fontsize=PANEL_PT, color=MUTED)
    v2.save(fig, "v3_method_did")


def chart_method_event() -> None:
    """Q3. The event-study slope b for each price, with its 95% range, per 10 points of surprise.

    Source is results/q3_reactions.csv, variant 'main', term 'all events'. Slopes are
    per 1.0 (100 points) of surprise, so they are multiplied by 0.1. Each row is drawn
    as a share of its own interval's half-width, so the three prices, which have
    different units, share one axis; the labels give each row's real numbers.
    """
    q3 = pd.read_csv(RESULTS / "q3_reactions.csv")
    q3 = q3[(q3["variant"] == "main") & (q3["term"] == "all events")].set_index("reaction")
    rows = [("stock_pct", "Shares", "points"), ("bond_pct", "Bonds", "%"), ("cds_bp", "Debt insurance", "bp")]
    fig, ax = plt.subplots(figsize=PANEL)
    fig.subplots_adjust(left=0.04, right=0.96, top=0.78, bottom=0.06)
    for i, (key, label, unit) in enumerate(rows):
        r = q3.loc[key]
        est, lo, hi = r["slope"] * 0.1, r["ci_low"] * 0.1, r["ci_high"] * 0.1
        half = max(abs(lo), abs(hi))
        y = 2 - i
        ax.plot([lo / half, hi / half], [y, y], color=ACCENT, lw=2.6, solid_capstyle="round")
        ax.plot([est / half], [y], "o", color=ACCENT, ms=8)
        dp = 3 if half < 0.05 else 2
        ax.text(-1.0, y + 0.2, label, ha="left", va="bottom", color=INK, fontsize=PANEL_PT, fontweight="bold")
        ax.text(1.0, y + 0.2, f"{lo:+.{dp}f} to {hi:+.{dp}f} {unit}", ha="right", va="bottom",
                color=MUTED, fontsize=PANEL_PT)
        # A short zero mark on each row, so no line runs through the row labels.
        ax.plot([0, 0], [y - 0.16, y + 0.16], color=MUTED, lw=1.2)
    ax.text(0, -0.3, "0 = no reaction", ha="center", va="center", color=MUTED, fontsize=PANEL_PT)
    ax.set_xlim(-1.08, 1.08)
    ax.set_ylim(-0.6, 2.75)
    ax.axis("off")
    fig.text(0.03, 0.95, r"$\Delta p_i = a + b\,s_i + e_i$", ha="left", va="top", fontsize=EQ_PT, color=INK)
    fig.text(0.03, 0.84, "b per 10 points of surprise, with 95% range", ha="left", va="top",
             fontsize=PANEL_PT, color=MUTED)
    v2.save(fig, "v3_method_event")


if __name__ == "__main__":
    v2.chart_adoption()                          # label test slide: the new dataset
    chart_spark_scaling()
    chart_llm_runs()
    chart_method_dcf()
    chart_method_did()
    chart_method_event()
    print(f"Charts written to {OUT}")
