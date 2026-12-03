"""Chart forms: one function per kind of chart, reusable in any project.

Each function takes a tidy table (one row per mark) plus the NAMES of the
columns to draw, and returns a matplotlib Figure. It reads no files and
knows no project words: titles, labels and notes are all passed in. The
project-specific part (which CSV, which message) lives in make_charts.py.

    line_chart         lines over time, optional shaded range, labelled at the end
    threshold_bars     "how many ever reached X?" bars with a required range marked
    range_rows         one low-middle-high range per row against a reference value
    event_study        estimates with intervals by period around an event, per panel
    forest             one estimate with interval per row, per panel
    small_multiples    the same few lines in one small panel per group
    speedup_chart      measured speedup against the ideal straight line
    paired_bars        the same rows measured in several units, one panel per unit

Call `theme.apply_theme()` before any of them.
"""

import math
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass

import pandas as pd
from matplotlib import dates as mdates
from matplotlib import pyplot as plt
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.text import Annotation

from src.charts import theme
from src.charts.helpers import (
    POINTS_PER_INCH, EndLabel, add_note, add_title, add_title_with_legend, axis_formatter, end_dot, horizontal_layout,
    label_line_ends, reference_line, wrap_to_width,
)

NumberToText = Callable[[float], str]

# Blank space kept above the tallest mark (share of the axis), where labels sit.
HEADROOM = 0.30
# threshold_bars: extra height above the tallest bar for the band's text, and
# how far up the panel the band's middle line runs before that text begins.
BAND_TEXT_ROOM = 0.5
BAND_LINE_TOP = 0.64
# Gap left between a marker line's top and the bottom of its label, in pixels.
LINE_TEXT_GAP_PIXELS = 4
# Vertical distance from a mark to its value label, in points.
VALUE_LABEL_GAP = 2
# Half a period: an event "between" period -1 and period 0 is drawn here.
HALF_PERIOD = 0.5
# event_study: extra height above the data (share of the y range) for each line of
# text printed at the top of a panel (the event's label and the corner note).
EVENT_LABEL_ROOM = 0.10
# Distance from a panel's edge, or from the event line, to text placed beside it, in points.
PANEL_TEXT_GAP = 3
# forest: size in points of the arrowhead that ends an interval cut off at the panel's edge.
CUT_ARROW_SIZE = 3.5
# Rows of a horizontal chart are one unit apart; marks leave this much air on each side.
ROW_PADDING = 0.6
BAR_THICKNESS = 0.45
# Small-multiple date axes label every second year, so panels stay uncluttered.
YEARS_BETWEEN_TICKS = 2
# Height of one row of small panels, and of one row of a horizontal chart, as a share of the figure width.
PANEL_ROW_ASPECT = 0.27
ROW_ASPECT = 0.045
ROWS_BASE_ASPECT = 0.16
# forest: the height is sized as if there were at least this many rows. The title, panel titles
# and note take a fixed share of the figure, so with 3 rows the plot shrank until the row labels
# overlapped; a few rows then simply sit further apart.
MIN_FOREST_ROWS = 6
# Share of a panel's grid cell that its plot area (and so its title) can use;
# the rest goes to tick labels and the space between panels.
PANEL_TITLE_WIDTH = 0.8


def panel_grid(n_panels: int, ncols: int, aspect: float, **shared) -> tuple[Figure, list[Axes]]:
    """A figure with `n_panels` axes in rows of `ncols`; spare cells of the grid are hidden."""
    nrows = math.ceil(n_panels / ncols)
    fig, grid = plt.subplots(nrows, ncols, figsize=theme.figure_size(aspect), squeeze=False, **shared)
    axes = list(grid.ravel())
    for spare in axes[n_panels:]:
        spare.set_visible(False)
    return fig, axes[:n_panels]


def panel_plot_width(ncols: int) -> float:
    """Estimated width in inches of one panel's plot area when `ncols` panels share the figure's width.

    An estimate, because the layout engine fixes the real width only when
    the figure is drawn, after the text has to be wrapped.
    """
    return theme.figure_width() / ncols * PANEL_TITLE_WIDTH


def wrap_panel_title(text: str, ncols: int) -> str:
    """`text` broken into lines that fit above one of `ncols` panels."""
    return wrap_to_width(text, panel_plot_width(ncols), theme.BASE_FONT)


def panel_title(ax: Axes, text: str, ncols: int) -> None:
    """A panel's title in regular weight, wrapped so it cannot run into the next panel's."""
    ax.set_title(wrap_panel_title(text, ncols), fontweight="normal")


def finish(fig: Figure, title: str, note: str) -> Figure:
    add_title(fig, title)
    add_note(fig, note)
    return fig


def series_colours(names: Collection[str]) -> dict[str, str]:
    """One theme colour per series, in order; more series than validated colours is an error."""
    if len(names) > len(theme.SERIES_COLOURS):
        raise ValueError(f"{len(names)} series, but only {len(theme.SERIES_COLOURS)} colours stay distinct: "
                         "use small_multiples or highlight one series instead")
    return dict(zip(names, theme.SERIES_COLOURS))


# ================================================================ lines


def line_chart(data: pd.DataFrame, *, x: str, y: str, series: str, end_labels: Mapping[str, str],
               y_format: NumberToText, y_label: str, title: str, note: str,
               band: tuple[str, str] | None = None, log_y: bool = False, y_ticks: Sequence[float] | None = None,
               zero_based: bool = False, events: Mapping[object, str] | None = None,
               aspect: float = theme.DEFAULT_ASPECT) -> Figure:
    """One line per value of `series`, labelled at its right-hand end.

    `end_labels` maps each series value to its label text and also sets the
    order (and so the colours). `band` names two columns (low, high) drawn
    as a pale range around each line. `events` maps an x value to a short
    label for a vertical marker. With `log_y`, equal vertical steps mean
    equal growth rates, so a straight line is steady percentage growth.
    `zero_based` starts the y axis at zero, which shares and amounts need:
    a cut-off axis makes a small change look large.
    """
    colours = series_colours(end_labels)
    fig, ax = plt.subplots(figsize=theme.figure_size(aspect))
    labels = []
    for name, text in end_labels.items():
        rows = data[data[series] == name].sort_values(x)
        if band:
            low, high = band
            ax.fill_between(rows[x], rows[low], rows[high], color=colours[name], alpha=theme.BAND_ALPHA, linewidth=0)
        ax.plot(rows[x], rows[y], color=colours[name])
        last = rows.dropna(subset=[y]).iloc[-1]
        labels.append(EndLabel(last[x], last[y], text, colours[name]))

    if log_y:
        ax.set_yscale("log")
        ax.minorticks_off()
    if y_ticks is not None:
        ax.set_yticks(y_ticks)
    if zero_based:
        ax.set_ylim(bottom=0)
    ax.yaxis.set_major_formatter(axis_formatter(y_format))
    ax.set_ylabel(y_label)
    for position, text in (events or {}).items():
        reference_line(ax, position, text)
    label_line_ends(ax, labels)
    return finish(fig, title, note)


def small_multiples(data: pd.DataFrame, *, x: str, lines: Mapping[str, str], panel: str,
                    panel_titles: Mapping[str, str], y_format: NumberToText, title: str, note: str,
                    ncols: int = 3, shade_between: bool = False) -> Figure:
    """The same lines in one small panel per value of `panel`, all on the same axes.

    `lines` maps a column name to its legend label. Shared axes make the
    panels comparable at a glance. `shade_between` fills the space between
    the first two lines, for when the GAP between them is the point.
    """
    colours = series_colours(lines)
    nrows = math.ceil(len(panel_titles) / ncols)
    fig, axes = panel_grid(len(panel_titles), ncols, PANEL_ROW_ASPECT * nrows + ROWS_BASE_ASPECT,
                           sharex=True, sharey=True)
    for ax, (key, title_text) in zip(axes, panel_titles.items()):
        rows = data[data[panel] == key].sort_values(x)
        if shade_between:
            upper, lower = list(lines)[:2]
            ax.fill_between(rows[x], rows[lower], rows[upper], color=theme.MUTED, alpha=theme.BAND_ALPHA, linewidth=0)
        for column, label in lines.items():
            ax.plot(rows[x], rows[column], color=colours[column], label=label)
        panel_title(ax, title_text, ncols)
        ax.yaxis.set_major_formatter(axis_formatter(y_format))
        ax.tick_params(labelbottom=True)  # shared axes hide inner tick labels; years are worth repeating
        if pd.api.types.is_datetime64_any_dtype(data[x]):
            ax.xaxis.set_major_locator(mdates.YearLocator(YEARS_BETWEEN_TICKS))
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    # One legend for all panels, under the title, so it never covers data.
    add_title_with_legend(fig, title, *axes[0].get_legend_handles_labels())
    add_note(fig, note)
    return fig


def speedup_chart(data: pd.DataFrame, *, order: str, capacity: str, seconds: str, tick_label: str,
                  measured_label: str, ideal_label: str, x_label: str, y_label: str, title: str,
                  note: str) -> Figure:
    """How much faster a job gets on bigger clusters, against the ideal.

    One point per cluster, in the order of the `order` column, evenly spaced
    and named by `tick_label`. Speedup is the first cluster's run time divided
    by each cluster's run time. The ideal grows with `capacity`, the computing
    power that does the work (e.g. CPUs running tasks): twice the capacity,
    half the time. It is a separate column from the order because two
    clusters can have the same capacity, e.g. one 4-CPU machine and two
    2-CPU workers. The gap between the two lines is the cost of coordination.
    """
    runs = data.sort_values(order).reset_index(drop=True)
    first = runs.iloc[0]
    speedup = first[seconds] / runs[seconds]
    ideal = runs[capacity] / first[capacity]
    positions = list(range(len(runs)))
    fig, ax = plt.subplots(figsize=theme.figure_size())
    ax.plot(positions, ideal, color=theme.MUTED, linewidth=theme.THIN_LINE)
    ax.plot(positions, speedup, color=theme.BLUE, marker="o", markersize=theme.MARKER_SIZE)
    ax.set_xticks(positions, runs[tick_label])
    ax.yaxis.set_major_formatter(axis_formatter(lambda value: f"{value:g}x"))
    ax.set_xlabel(x_label)
    ax.set_ylabel(y_label)
    last = positions[-1]
    label_line_ends(ax, [EndLabel(last, ideal.iloc[-1], ideal_label, theme.MUTED),
                         EndLabel(last, speedup.iloc[-1], measured_label, theme.BLUE)])
    return finish(fig, title, note)


# ================================================================ bars


# Default height over width of `threshold_bars`: two stacked panels at full width.
THRESHOLD_BARS_ASPECT = 0.64


@dataclass(frozen=True)
class Band:
    """A required or target range on the x axis: from `low` to `high`, with a typical value `middle`."""

    low: float
    high: float
    middle: float
    text: str


def threshold_bars(bars: pd.DataFrame, *, x: str, height: str, bar_label: str, panel: str,
                   panel_titles: Mapping[str, str], bands: Mapping[str, Band], bar_width: float,
                   x_ticks: Sequence[float], x_format: NumberToText, y_format: NumberToText,
                   x_label: str, y_label: str, title: str, note: str,
                   aspect: float = THRESHOLD_BARS_ASPECT) -> Figure:
    """Bars for "what share ever reached at least x?", with the range that is asked for shaded.

    One panel per value of `panel`, stacked so the x axes line up. Each bar
    carries its own text (`bar_label`, e.g. "86 of 506"). The x axis runs on
    to the far end of every band even where there are no bars: that empty
    stretch is the chart's point when nothing has ever reached the band.
    """
    fig, axes = panel_grid(len(panel_titles), 1, aspect, sharex=True, sharey=True)
    band_texts = []
    for ax, (key, title_text) in zip(axes, panel_titles.items()):
        rows, band = bars[bars[panel] == key], bands[key]
        ax.axvspan(band.low, band.high, color=theme.ORANGE, alpha=theme.BAND_ALPHA, linewidth=0)
        line = ax.axvline(band.middle, ymax=BAND_LINE_TOP, color=theme.ORANGE, linewidth=theme.THIN_LINE)
        # Band text: centred on the band (x in data units), hanging from the top of the panel.
        band_texts.append((ax, line, ax.annotate(band.text, xy=((band.low + band.high) / 2, 1), xycoords=("data", "axes fraction"),
                    xytext=(0, -3), textcoords="offset points", ha="center", va="top", linespacing=1.25)))
        ax.bar(rows[x], rows[height], width=bar_width, color=theme.BLUE)
        for _, row in rows.iterrows():
            ax.annotate(row[bar_label], xy=(row[x], row[height]), xytext=(0, VALUE_LABEL_GAP),
                        textcoords="offset points", ha="center", va="bottom", fontsize=theme.SMALL_FONT)
        panel_title(ax, title_text, ncols=1)
        ax.yaxis.set_major_formatter(axis_formatter(y_format))
        ax.xaxis.set_major_formatter(axis_formatter(x_format))
        ax.set_xticks(x_ticks)
        ax.set_ylabel(y_label)
    axes[-1].set_xlim(0, max(x_ticks))
    axes[-1].set_ylim(0, bars[height].max() * (1 + BAND_TEXT_ROOM))
    axes[-1].set_xlabel(x_label)
    fig = finish(fig, title, note)
    stop_lines_below_text(fig, band_texts)
    return fig


def stop_lines_below_text(fig: Figure, pairs: Sequence[tuple[Axes, Line2D, Annotation]]) -> None:
    """End each vertical marker line just under its label, so the line never runs through the text.

    How tall a label is in axes units depends on the final panel size, which
    is only known once the layout has run. So the figure is laid out first,
    then each label's bottom edge is measured and its line cut there. A
    fixed height (BAND_LINE_TOP) works for one-line labels but runs through
    a two-line label in a short panel, as in the one-column paper figure.
    """
    fig.draw_without_rendering()
    for ax, line, text in pairs:
        bottom_pixels = text.get_window_extent().y0 - LINE_TEXT_GAP_PIXELS
        bottom = ax.transAxes.inverted().transform((0, bottom_pixels))[1]
        line.set_ydata([0, min(BAND_LINE_TOP, bottom)])


@dataclass(frozen=True)
class Measure:
    """One column of `paired_bars`: its panel title and how to print its values."""

    title: str
    to_text: NumberToText


def paired_bars(data: pd.DataFrame, *, row: str, measures: Mapping[str, Measure], title: str, note: str) -> Figure:
    """The same rows measured in several units: one panel of horizontal bars per measure.

    Two units never share one axis (a "dual axis" lets the designer line the
    two scales up however they like, which invents a relationship). Side by
    side panels with the rows aligned show both without that problem.
    """
    aspect = ROWS_BASE_ASPECT + ROW_ASPECT * len(data)
    fig, axes = panel_grid(len(measures), len(measures), aspect, sharey=True)
    positions = range(len(data))
    for ax, (column, measure) in zip(axes, measures.items()):
        ax.barh(positions, data[column], height=BAR_THICKNESS, color=theme.BLUE)
        for position, value in zip(positions, data[column]):
            ax.annotate(measure.to_text(value), xy=(value, position), xytext=(VALUE_LABEL_GAP + 1, 0),
                        textcoords="offset points", va="center", fontsize=theme.SMALL_FONT)
        panel_title(ax, measure.title, len(measures))
        ax.set_xlim(0, data[column].max() * (1 + HEADROOM))
        ax.xaxis.set_major_formatter(axis_formatter(measure.to_text))
        horizontal_layout(ax)
    axes[0].set_yticks(positions, data[row])
    axes[0].set_ylim(len(data) - 1 + ROW_PADDING, -ROW_PADDING)  # first row on top
    return finish(fig, title, note)


# ================================================================ ranges and estimates


def range_rows(data: pd.DataFrame, *, row: str, low: str, mid: str, high: str, reference: float,
               reference_label: str, x_format: NumberToText, x_label: str, title: str, note: str,
               second_reference: tuple[float, str] | None = None) -> Figure:
    """One horizontal low-to-high range per row, a dot at the middle value, and one reference line.

    `second_reference` (a value and its label) adds another line, for a chart
    that needs both "the normal level" and "the record". Its label sits one
    line lower, so the two labels cannot run into each other.
    """
    # A second reference label needs the height of about half a row more.
    n_rows = len(data) + (0.5 if second_reference else 0)
    fig, ax = plt.subplots(figsize=theme.figure_size(ROWS_BASE_ASPECT + 2 * ROW_ASPECT * n_rows))
    positions = range(len(data))
    ax.hlines(positions, data[low], data[high], color=theme.BLUE, linewidth=theme.LINE_WIDTH,
              alpha=3 * theme.BAND_ALPHA, capstyle="round")
    for position, value in zip(positions, data[mid]):
        end_dot(ax, value, position, theme.BLUE)
        ax.annotate(x_format(value), xy=(value, position), xytext=(0, VALUE_LABEL_GAP + theme.MARKER_SIZE / 2),
                    textcoords="offset points", ha="center", va="bottom", fontsize=theme.SMALL_FONT)
    reference_line(ax, reference, reference_label)
    if second_reference:
        second_value, second_label = second_reference
        reference_line(ax, second_value, "\n" + second_label)
    ax.set_yticks(positions, data[row])
    # Extra room on top: the first row's value label and the reference label both sit there.
    # A second reference label takes one more line, so it gets one more row of padding.
    ax.set_ylim(len(data) - 1 + ROW_PADDING, -(3 if second_reference else 2) * ROW_PADDING)
    ax.xaxis.set_major_formatter(axis_formatter(x_format))
    ax.set_xlabel(x_label)
    horizontal_layout(ax)
    return finish(fig, title, note)


@dataclass(frozen=True)
class EventPanel:
    """One panel of an event-study figure.

    `detectable` is the smallest effect the study could reliably have found
    (None draws no band); `corner_note` is one short phrase of context
    printed in the panel's top-left corner, such as the outcome's level
    before the event.
    """

    title: str
    x_label: str
    detectable: float | None = None
    corner_note: str = ""


def event_study(data: pd.DataFrame, *, period: str, estimate: str, low: str, high: str, panel: str,
                panels: Mapping[str, EventPanel], last_period_before: int, event_label: str,
                y_label: str, title: str, note: str, aspect: float = 0.46) -> Figure:
    """Estimates with intervals by period before and after an event, one panel per outcome.

    Each dot is "treated minus comparison group" in that period, measured
    against the two groups' usual gap before the event (the estimates are
    expected to arrive re-centred, so the dots before the event average
    zero). Those dots should hover around zero if the two groups were moving
    alike; a run of them on one side is a trend. The event line is drawn
    between `last_period_before` and the period after it. The grey band
    spans plus and minus the smallest detectable effect: estimates inside it
    are "nothing we could have seen", not "nothing". The panels are too
    dense for a label on the band, so the figure's note must explain it.

    The top of each panel holds two pieces of text, one on each side of the
    event line: the event's label to its right and the corner note to its
    left. The corner note is wrapped to the width left of the line, so the
    line never runs through it, and the y axis is stretched upwards so both
    sit above the data.
    """
    event_position = last_period_before + HALF_PERIOD
    fig, axes = panel_grid(len(panels), len(panels), aspect)
    for ax, (key, spec) in zip(axes, panels.items()):
        rows = data[data[panel] == key]
        if spec.detectable is not None:
            ax.axhspan(-spec.detectable, spec.detectable, color=theme.MUTED, alpha=theme.BAND_ALPHA, linewidth=0)
        ax.axhline(0, color=theme.TEXT_SECONDARY, linewidth=theme.HAIRLINE)
        ax.vlines(rows[period], rows[low], rows[high], color=theme.BLUE, linewidth=theme.THIN_LINE)
        ax.plot(rows[period], rows[estimate], marker="o", markersize=theme.SMALL_MARKER_SIZE, linestyle="none",
                color=theme.BLUE)
        reference_line(ax, event_position, event_label)
        panel_title(ax, spec.title, len(panels))
        ax.set_xlabel(spec.x_label)
        ax.grid(visible=False)  # zero line and band are the references here; a grid would compete
        ax.tick_params(axis="y", length=2.5)

        # The corner note may only use the part of the panel left of the event
        # line: that part's share of the x axis, less a small gap on each side.
        left, right = ax.get_xlim()
        room_inches = (panel_plot_width(len(panels)) * (event_position - left) / (right - left)
                       - 2 * PANEL_TEXT_GAP / POINTS_PER_INCH)
        corner_note = wrap_to_width(spec.corner_note, room_inches, theme.SMALL_FONT)
        ax.annotate(corner_note, xy=(0, 1), xycoords="axes fraction", xytext=(PANEL_TEXT_GAP, -1),
                    textcoords="offset points", va="top", fontsize=theme.SMALL_FONT, color=theme.TEXT_SECONDARY)

        # Room above the data for the text at the top: a fixed gap, plus one share of
        # the y range per line of the taller of the two texts (the event label takes
        # one line). Nothing is printed at the bottom, so that side keeps matplotlib's
        # own small margin and the data fills the rest of the panel.
        text_lines = max(1, len(corner_note.splitlines()))
        lowest, highest = ax.get_ylim()
        ax.set_ylim(lowest, highest + (HEADROOM / 2 + text_lines * EVENT_LABEL_ROOM) * (highest - lowest))
    axes[0].set_ylabel(y_label)
    return finish(fig, title, note)


def cut_end(ax: Axes, x: float, y: float, true_end: str, colour: str, points_right: bool) -> None:
    """Mark an interval that was cut off at the panel's edge (x, y) and say where it really ends.

    The arrowhead shows the interval carries on past the edge; `true_end`,
    printed just above it, is the value it carries on to. Without both, a
    reader would take the edge of the panel for the end of the interval.
    """
    # A triangle marker pointing outwards makes the arrowhead. It is not
    # clipped to the axes, because half of it sits on the panel's edge.
    ax.plot([x], [y], marker=">" if points_right else "<", markersize=CUT_ARROW_SIZE, linestyle="none",
            color=colour, clip_on=False, zorder=3)
    # The text is anchored at the edge and runs back into the panel, so it cannot spill into the next one.
    ax.annotate(f"to {true_end}", xy=(x, y), xytext=(0, VALUE_LABEL_GAP), textcoords="offset points",
                ha="right" if points_right else "left", va="bottom", fontsize=theme.SMALL_FONT,
                color=theme.TEXT_SECONDARY)


def forest(data: pd.DataFrame, *, row: str, estimate: str, low: str, high: str, panel: str,
           panel_titles: Mapping[str, str], row_order: Sequence[str], highlight: Collection[str],
           title: str, note: str, aspect: float | None = None,
           x_limits: Mapping[str, tuple[float | None, float | None]] | None = None,
           cut_end_format: NumberToText = "{:.0f}".format,
           x_labels: Mapping[str, str] | None = None) -> Figure:
    """One estimate with its interval per row, one panel per outcome: a "forest plot".

    `x_labels` puts each panel's unit under its x axis (by panel key), so the
    reader finds the unit where the numbers are, not in the panel title.

    `aspect` (height over width) overrides the default height, which leaves
    room for a title and a note; a figure drawn without them can be shorter.

    `x_limits` gives a panel (by its key) a fixed (lowest, highest) x value;
    None on a side leaves that side to fit the data. It is for a panel where
    one very wide interval would otherwise set the scale and squeeze every
    other row into a sliver. An interval that runs past a limit is drawn up
    to the limit and ends in an arrowhead, with the value it really ends at
    printed above the arrow (via `cut_end_format`), so nothing is hidden. An
    ESTIMATE past a limit is an error: only an interval's end may be cut.

    Matplotlib lines panel titles up by their LAST line, so titles that wrap
    to different numbers of lines start at different heights. Pass titles
    that take the same number of lines if they should look level.

    Rows listed in `highlight` are drawn in colour and the rest in grey, so
    the eye goes to the main result and reads the others as "does anything
    disagree?". The vertical line marks zero (no effect): an interval that
    crosses it cannot tell the estimate from nothing. A row a panel has no
    estimate for is simply left empty there.
    """
    position = {name: index for index, name in enumerate(row_order)}
    if aspect is None:
        aspect = ROWS_BASE_ASPECT + ROW_ASPECT * max(len(row_order), MIN_FOREST_ROWS)
    # Forest panels are narrow: the row labels take a share of the figure too.
    title_columns = len(panel_titles) + 1
    x_limits = x_limits or {}
    unknown = set(x_limits) - set(panel_titles)
    if unknown:
        raise KeyError(f"x_limits names panel(s) {sorted(unknown)}, but the panels are {list(panel_titles)}")

    fig, axes = panel_grid(len(panel_titles), len(panel_titles), aspect, sharey=True)
    for ax, (key, title_text) in zip(axes, panel_titles.items()):
        lowest, highest = x_limits.get(key, (None, None))
        ax.axvline(0, color=theme.TEXT_SECONDARY, linewidth=theme.HAIRLINE)
        for _, estimate_row in data[data[panel] == key].iterrows():
            colour = theme.BLUE if estimate_row[row] in highlight else theme.MUTED
            y = position[estimate_row[row]]
            value, start, end = estimate_row[estimate], estimate_row[low], estimate_row[high]
            if (lowest is not None and value < lowest) or (highest is not None and value > highest):
                raise ValueError(f"the estimate {value:g} of row {estimate_row[row]!r} lies outside the x limits "
                                 f"{(lowest, highest)} of panel {key!r}: widen the limits, an estimate is never cut")
            cut_low = lowest is not None and start < lowest
            cut_high = highest is not None and end > highest
            ax.hlines(y, lowest if cut_low else start, highest if cut_high else end, color=colour,
                      linewidth=theme.THIN_LINE)
            if cut_low:
                cut_end(ax, lowest, y, cut_end_format(start), colour, points_right=False)
            if cut_high:
                cut_end(ax, highest, y, cut_end_format(end), colour, points_right=True)
            end_dot(ax, value, y, colour)
        # After the marks are drawn, so a side left as None has already been fitted to them.
        ax.set_xlim(left=lowest, right=highest)
        panel_title(ax, title_text, title_columns)
        if x_labels and key in x_labels:
            ax.set_xlabel(x_labels[key])
        horizontal_layout(ax)
    axes[0].set_yticks(range(len(row_order)), row_order)
    for label in axes[0].get_yticklabels():
        if label.get_text() in highlight:
            label.set_color(theme.TEXT)
            label.set_fontweight("bold")
    axes[0].set_ylim(len(row_order) - 1 + ROW_PADDING, -ROW_PADDING)  # first row on top
    return finish(fig, title, note)
