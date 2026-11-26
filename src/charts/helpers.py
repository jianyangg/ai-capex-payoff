"""Small tools every chart uses: titles, notes, direct labels, checks and saving.

Like theme.py, nothing here knows about this project.

Three ideas run through the file:
- A chart's TITLE states its message in one sentence, and a NOTE under the
  chart says how to read it and where the numbers come from.
- Lines are LABELLED DIRECTLY at their right-hand end, next to a dot in the
  line's colour. The reader never has to match a legend swatch to a line, and
  the text stays black, because pale colours are unreadable as text.
- Two CHECKS stop a wrong chart from being written at all: `require_finding`
  (the data must still support the title) and `check_min_count` (no mark may
  rest on too few firms, a data-licence rule).
"""

import textwrap
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib import pyplot as plt

from src.charts import theme

POINTS_PER_INCH = 72
# Average width of a character as a share of the font size, for DejaVu Sans.
# Used to decide where a long title or note must wrap; bold text is wider.
# The paper's serif typeface (STIX) is narrower, so with it these numbers
# wrap a little early, which is the safe side: a line never runs too long.
CHARACTER_WIDTH = 0.53
BOLD_CHARACTER_WIDTH = 0.60
# Titles and notes start this far from the figure's left edge (share of its width).
LEFT_EDGE = 0.005
# Distance from a line's last point to its label, and the line spacing of a
# label as a multiple of its font size.
LABEL_GAP_POINTS = 6
LINE_SPACING = 1.25
# Clear space kept between two labels that had to be moved apart.
LABEL_PADDING_POINTS = 4
# A label moved further than this from its line gets a thin connector.
LEADER_FROM_POINTS = 3
# Gap between the figure's edge and a title-with-legend block, in font sizes
# (matplotlib's unit for legend spacing); it lines the block up with plain titles.
LEGEND_EDGE_PAD = 0.3
FIGURE_FORMATS = ("png", "pdf")

MILLIONS_PER_BILLION = 1_000
MILLIONS_PER_TRILLION = 1_000_000

# Whether figures carry their own title and note. True for the dashboard,
# where a chart is seen on its own. A paper gives every figure a caption and
# discusses it in the text, so there the chart's own title and note would say
# the same thing a second time in smaller print; `hide_titles_and_notes()`
# turns them off for the rest of the run.
_show_titles_and_notes = True


def titles_and_notes_shown() -> bool:
    """False after `hide_titles_and_notes()`, so a chart can use the room they would take."""
    return _show_titles_and_notes


def hide_titles_and_notes() -> None:
    """Draw every later figure without its title and note (legends are kept)."""
    global _show_titles_and_notes
    _show_titles_and_notes = False


# ============================================================ checks


class FindingChanged(ValueError):
    """The data no longer supports the sentence a chart's title would state."""


class TooFewFirms(ValueError):
    """A mark would rest on fewer firms than the data licence allows."""


def require_finding(holds: bool, claim: str) -> None:
    """Stop if the data no longer supports `claim`.

    Titles state findings ("no firm has ever..."). The same code is rerun on
    a larger sample later, where a finding may change. Each title is
    therefore guarded: better to stop with a clear message than to print a
    headline the new numbers contradict.
    """
    if not holds:
        raise FindingChanged(f"The data no longer supports the chart title: {claim}. Rewrite the title.")


def check_min_count(data: pd.DataFrame, count_columns: Sequence[str], minimum: int) -> None:
    """Stop if any row of `data` has a count below `minimum` in one of `count_columns`."""
    for column in count_columns:
        too_small = data[data[column] < minimum]
        if len(too_small):
            raise TooFewFirms(
                f"{len(too_small)} row(s) have {column} below {minimum} (smallest: {too_small[column].min()}). "
                "Such rows must be left out before anything is drawn."
            )


# ============================================================ numbers as text


def format_millions_usd(millions: float) -> str:
    """US$ millions as short text: 62000 -> "$62bn", 3200000 -> "$3.2tn", 5000000 -> "$5tn"."""
    if abs(millions) >= MILLIONS_PER_TRILLION:
        return f"${millions / MILLIONS_PER_TRILLION:.1f}".removesuffix(".0") + "tn"
    return f"${millions / MILLIONS_PER_BILLION:,.0f}bn"


def format_share(share: float) -> str:
    """A share as a whole percentage: 0.243 -> "24%"."""
    return f"{share:.0%}"


def round_log_ticks(lowest: float, highest: float, steps: Sequence[float] = (1, 2.5, 5)) -> list[float]:
    """Round tick values for a log axis covering lowest..highest: 1, 2.5, 5, 10, 25, 50, ...

    A log axis's default ticks are powers of ten, which is too few when the
    data spans only two of them. Each power of ten is multiplied by `steps`.
    """
    powers = range(int(np.floor(np.log10(lowest))), int(np.ceil(np.log10(highest))) + 1)
    ticks = [step * 10.0 ** power for power in powers for step in steps]
    return [tick for tick in ticks if lowest <= tick <= highest]


def axis_formatter(to_text: Callable[[float], str]) -> Callable[[float, int], str]:
    """Turn a number-to-text function into the (value, position) form matplotlib's axes want."""
    return lambda value, _position: to_text(value)


# ============================================================ titles and notes


def wrap_to_width(text: str, width_inches: float, font_size: float,
                  character_width: float = CHARACTER_WIDTH) -> str:
    """Break `text` into lines no wider than `width_inches` at `font_size`; existing line breaks are kept."""
    characters = int(width_inches * POINTS_PER_INCH / (font_size * character_width))
    return "\n".join(textwrap.fill(line, width=characters) for line in text.split("\n"))


def wrap_to_figure(text: str, font_size: float, character_width: float = CHARACTER_WIDTH) -> str:
    """Break `text` into lines that fit the figure's width at `font_size`."""
    return wrap_to_width(text, theme.figure_width() * (1 - 2 * LEFT_EDGE), font_size, character_width)


def add_title(fig: Figure, title: str) -> None:
    """The chart's message, bold, left-aligned above everything."""
    if not _show_titles_and_notes:
        return
    fig.suptitle(wrap_to_figure(title, theme.TITLE_FONT, BOLD_CHARACTER_WIDTH), x=LEFT_EDGE, ha="left")


def add_title_with_legend(fig: Figure, title: str, handles: Sequence, labels: Sequence[str]) -> None:
    """The chart's message with one row of legend keys directly under it.

    For figures with many panels, where labelling every line in every panel
    would be clutter. The title is set as the legend's own title: the layout
    engine then reserves room for both as one block. (A separate title and
    an "outside" legend are each placed at the top without knowing about the
    other, and overlap.)
    """
    # Without titles (paper mode) the legend keys stay, since the panels need them.
    title_text = wrap_to_figure(title, theme.TITLE_FONT, BOLD_CHARACTER_WIDTH) if _show_titles_and_notes else None
    legend = fig.legend(
        handles, labels, loc="outside upper left", ncols=len(labels), alignment="left", borderpad=0,
        borderaxespad=LEGEND_EDGE_PAD, title=title_text,
        title_fontproperties={"size": theme.TITLE_FONT, "weight": "bold"},
    )
    legend.get_title().set_multialignment("left")


def add_note(fig: Figure, note: str) -> None:
    """How to read the chart and where the data comes from, small, under everything.

    `supxlabel` is matplotlib's "label under all panels". Using it for the
    note (rather than free-floating text) lets the layout engine reserve
    room for it, however many lines it wraps to.
    """
    if not _show_titles_and_notes:
        return
    fig.supxlabel(wrap_to_figure(note, theme.SMALL_FONT), x=LEFT_EDGE, ha="left",
                  fontsize=theme.SMALL_FONT, color=theme.TEXT_SECONDARY)


# ============================================================ marks


def reference_line(ax: Axes, position: float, label: str, vertical: bool = True) -> None:
    """A thin line at one value with a short text label at its top (or right) end.

    Used for "ChatGPT released here" or "the record so far". The line is
    solid and thin: a dashed line reads as a forecast.
    """
    draw = ax.axvline if vertical else ax.axhline
    draw(position, color=theme.TEXT_SECONDARY, linewidth=theme.HAIRLINE, zorder=1)
    if vertical:
        # x in data units, y as a share of the axes' height (1 = top).
        ax.annotate(label, xy=(position, 1), xycoords=("data", "axes fraction"), xytext=(3, -1),
                    textcoords="offset points", va="top", fontsize=theme.SMALL_FONT, color=theme.TEXT_SECONDARY)
    else:
        ax.annotate(label, xy=(1, position), xycoords=("axes fraction", "data"), xytext=(-1, 2),
                    textcoords="offset points", ha="right", va="bottom", fontsize=theme.SMALL_FONT,
                    color=theme.TEXT_SECONDARY)


def end_dot(ax: Axes, x: float, y: float, colour: str, hollow: bool = False) -> None:
    """A dot in the series colour with a white ring, e.g. at the end of a line."""
    ax.plot([x], [y], marker="o", markersize=theme.MARKER_SIZE, linestyle="none", zorder=4, clip_on=False,
            markerfacecolor=theme.SURFACE if hollow else colour,
            markeredgecolor=colour if hollow else theme.SURFACE, markeredgewidth=theme.MARKER_RING)


@dataclass(frozen=True)
class EndLabel:
    """Text to place just right of the point (x, y), the last point of a line."""

    x: float
    y: float
    text: str
    colour: str


def spread_apart(centres: Sequence[float], heights: Sequence[float]) -> list[float]:
    """Move overlapping labels apart along one direction, as little as possible.

    `centres` are where the labels want to be and `heights` how tall each is
    (same unit). Working upwards, each label is pushed just clear of the one
    below it; then the whole stack is shifted back so its average position
    is unchanged, which shares the movement between the labels.
    """
    order = np.argsort(centres)
    placed = np.array(centres, dtype=float)
    for below, above in zip(order[:-1], order[1:]):
        closest_allowed = placed[below] + (heights[below] + heights[above]) / 2
        placed[above] = max(placed[above], closest_allowed)
    placed += np.mean(centres) - placed.mean()
    return placed.tolist()


def label_line_ends(ax: Axes, labels: Sequence[EndLabel]) -> None:
    """Write each label right of its line's last point, moving labels apart where lines end close together.

    Label heights are in points but line ends are in data units (maybe on a
    log axis), so overlaps can only be judged on the drawn page. The figure
    is therefore laid out once first, the line ends are converted to page
    positions, and each label is given the vertical shift that
    `spread_apart` works out.
    """
    fig = ax.get_figure()
    fig.draw_without_rendering()  # run the layout so data -> page positions are final
    points_per_pixel = POINTS_PER_INCH / fig.dpi
    # convert_xunits turns a date into the number matplotlib plots it at; plain numbers pass through.
    centres = [ax.transData.transform((ax.convert_xunits(label.x), label.y))[1] * points_per_pixel
               for label in labels]
    heights = [(label.text.count("\n") + 1) * theme.BASE_FONT * LINE_SPACING + LABEL_PADDING_POINTS
               for label in labels]
    for label, wanted, placed in zip(labels, centres, spread_apart(centres, heights)):
        shift = placed - wanted
        end_dot(ax, label.x, label.y, label.colour)
        connector = {"arrowstyle": "-", "color": theme.MUTED, "linewidth": theme.HAIRLINE, "shrinkB": 3}
        ax.annotate(label.text, xy=(label.x, label.y), xytext=(LABEL_GAP_POINTS + abs(shift), shift),
                    textcoords="offset points", va="center", linespacing=LINE_SPACING,
                    arrowprops=connector if abs(shift) > LEADER_FROM_POINTS else None)


def horizontal_layout(ax: Axes) -> None:
    """For charts whose values run left to right (rows of dots or ranges): grid on x, no row ticks."""
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", visible=True)
    ax.spines["left"].set_visible(False)
    ax.tick_params(axis="x", length=0)


# ============================================================ saving


def save_figure(fig: Figure, folder: Path, name: str,
                counted: Sequence[tuple[pd.DataFrame, Sequence[str]]], min_count: int) -> list[Path]:
    """Write `fig` as <folder>/<name>.png and .pdf, after the licence check, and close it.

    `counted` lists every table the figure was drawn from, each with the
    names of its firm-count columns: `[(table, ["n_firms"]), ...]`. Any row
    under `min_count` stops the save. A table with no firm counts (public
    data) is passed with an empty list, so leaving the check out is a
    visible choice at the call site rather than an accident.
    """
    for table, count_columns in counted:
        check_min_count(table, count_columns, min_count)
    folder.mkdir(parents=True, exist_ok=True)
    paths = [folder / f"{name}.{suffix}" for suffix in FIGURE_FORMATS]
    for path in paths:
        fig.savefig(path)
    plt.close(fig)
    return paths
