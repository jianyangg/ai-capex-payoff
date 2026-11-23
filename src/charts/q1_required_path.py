"""Chart 1: the AI revenue today's prices require, 2026 to 2035 (Step 22).

Run with:  python -m src.charts.q1_required_path
(after `python -m src.analysis.q1_reverse_dcf`)

One line per starting point ("anchor") for the main group of five firms:
the middle case (9% discount rate, 25% AI margin) as a line, and the range
across all nine rate and margin combinations as a shaded band. The y axis is
logarithmic, so equal steps mean equal growth rates: a steep line is fast
growth. The two lines start far apart in 2026 and end close together in
2035, which is the chart's point: the 2035 requirement hardly depends on
where AI revenue starts.

It reads results/q1_required_path.csv, which holds group totals only, and
writes results/figures/q1_required_path.png and .pdf.
"""

import matplotlib

matplotlib.use("Agg")  # draw to files only; no window
import matplotlib.pyplot as plt
import pandas as pd

from src.analysis.q1_reverse_dcf import AI_FIRST_YEAR, AI_LAST_EXPLICIT_YEAR, HIGH, LOW, RESULTS_DIR

GROUP = "big5"
MIDDLE_RATE, MIDDLE_MARGIN = 0.09, 0.25
# Okabe-Ito colours, chosen to stay distinct for colour-blind readers.
COLOURS = {LOW: "#0072B2", HIGH: "#E69F00"}
LABELS = {
    LOW: "Start: AI revenue Microsoft and AWS report ($62bn, too low)",
    HIGH: "Start: all cloud revenue of four firms ($469bn, too high)",
}
# The two 2035 end labels sit close together, so each is nudged apart (points).
LABEL_NUDGE = {LOW: 7, HIGH: -7}
BAND_ALPHA = 0.18
MILLIONS_PER_BILLION = 1_000
FIGURE_SIZE = (8, 5)
FIGURES_DIR = RESULTS_DIR / "figures"


def main() -> None:
    table = pd.read_csv(RESULTS_DIR / "q1_required_path.csv")
    table = table[table["group"] == GROUP]
    years = list(range(AI_FIRST_YEAR, AI_LAST_EXPLICIT_YEAR + 1))
    columns = [f"required_{year}" for year in years]

    fig, ax = plt.subplots(figsize=FIGURE_SIZE)
    for anchor in (LOW, HIGH):
        rows = table[table["anchor"] == anchor]
        billions = rows[columns] / MILLIONS_PER_BILLION
        middle = billions[(rows["discount_rate"] == MIDDLE_RATE) & (rows["ai_margin"] == MIDDLE_MARGIN)].iloc[0]
        ax.fill_between(years, billions.min(), billions.max(), color=COLOURS[anchor], alpha=BAND_ALPHA, linewidth=0)
        ax.plot(years, middle.to_numpy(), color=COLOURS[anchor], linewidth=2, label=LABELS[anchor])
        # Label the 2035 middle value directly at the end of each line.
        ax.annotate(f"${middle.iloc[-1] / MILLIONS_PER_BILLION:.1f}tn", (years[-1], middle.iloc[-1]),
                    xytext=(6, LABEL_NUDGE[anchor]), textcoords="offset points", va="center", color="#333333")

    ax.set_yscale("log")
    # Plain dollar ticks instead of powers of ten.
    ticks = [50, 100, 250, 500, 1_000, 2_500, 5_000]
    ax.set_yticks(ticks, [f"${t:,}bn" if t < 1_000 else f"${t / 1_000:g}tn" for t in ticks])
    ax.minorticks_off()
    ax.set_xlabel("Year")
    ax.set_ylabel("AI revenue required per year (log scale)")
    ax.set_title("Today's prices need about $3tn a year of AI revenue by 2035,\nwherever AI revenue starts", loc="left")
    ax.grid(axis="y", color="#dddddd", linewidth=0.6)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False, loc="upper left", fontsize=9)
    fig.text(0.01, 0.01, "Lines: 9% discount rate, 25% AI profit margin. Bands: 8-10% and 15-35%. "
             "Microsoft, Alphabet, Amazon, Meta, Oracle combined.", fontsize=7.5, color="#555555")
    fig.tight_layout(rect=(0, 0.03, 1, 1))

    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    for suffix in ("png", "pdf"):
        fig.savefig(FIGURES_DIR / f"q1_required_path.{suffix}", dpi=200)
    print(f"Wrote {FIGURES_DIR / 'q1_required_path.png'} and .pdf")


if __name__ == "__main__":
    main()
