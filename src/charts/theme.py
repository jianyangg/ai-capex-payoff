"""The look shared by every chart: sizes, fonts, colours and line weights.

Nothing here knows about this project, so the file can be copied into
another one unchanged. Call `apply_theme()` once before drawing; it writes
the choices below into matplotlib's own settings (`rcParams`), so every
figure made afterwards picks them up without any chart repeating them.

Why these choices:
- Figures are drawn at the size they are PRINTED at (FULL_WIDTH or
  HALF_WIDTH inches), so an 8-point label in the code is an 8-point label in
  the paper. Drawing large and letting LaTeX shrink the image is what makes
  chart text unreadably small.
- Both typefaces ship inside matplotlib, so the laptop and the cloud machine
  draw identical text without installing a font. DejaVu Sans is for charts
  seen on a screen (README, dashboard). STIX, a Times look-alike, is for the
  paper's figures, whose surrounding text is set in Times: a sans-serif
  chart inside a serif page looks pasted in from somewhere else.
- The colours are a palette checked with the data-viz rulebook's validator
  (scripts/validate_palette.js, light mode): blue and orange pass every
  check (worst colour-blind separation 24.7, both above 3:1 contrast). Aqua
  as a third colour also passes, but its contrast is under 3:1, so a mark in
  aqua must always carry a text label.
- Grid lines and axes are thin, solid and pale: the data is the only thing
  allowed to be loud.
"""

from dataclasses import dataclass

import matplotlib
from matplotlib import pyplot as plt

# ------------------------------------------------------------------ sizes
# Figure widths in inches. FULL_WIDTH fits a one-column page with one-inch
# margins; HALF_WIDTH fits one column of a two-column page.
FULL_WIDTH = 6.5
HALF_WIDTH = 3.4
# Height of a plain one-panel chart as a share of its width.
DEFAULT_ASPECT = 0.6

# Font sizes in points, at print size.
BASE_FONT = 8
SMALL_FONT = 7
TITLE_FONT = 9.5


@dataclass(frozen=True)
class Typeface:
    """The font for ordinary chart text and the matching font for maths symbols.

    `family` and `maths` are the names matplotlib knows them by (its
    `font.family` and `mathtext.fontset` settings). They are kept together so
    a formula in a label can never be set in a different face from the words
    around it.
    """

    family: str
    maths: str


SCREEN_TYPEFACE = Typeface(family="DejaVu Sans", maths="dejavusans")
PAPER_TYPEFACE = Typeface(family="STIXGeneral", maths="stix")

# Line weights and marker sizes in points.
LINE_WIDTH = 1.6
THIN_LINE = 0.9
HAIRLINE = 0.5
MARKER_SIZE = 5.0
SMALL_MARKER_SIZE = 2.6
# A white ring around a dot keeps it readable where it crosses a line.
MARKER_RING = 0.6

PNG_DPI = 300
# 42 = embed fonts as TrueType, so PDF text stays text (searchable, sharp at
# any zoom) and journals' "all fonts embedded" checks pass.
EMBEDDED_TRUETYPE = 42

# ---------------------------------------------------------------- colours
SURFACE = "#ffffff"
TEXT = "#0b0b0b"
TEXT_SECONDARY = "#52514e"
MUTED = "#898781"  # context marks: the series that is not the point
GRID = "#e1e0d9"

BLUE = "#2a78d6"
ORANGE = "#eb6834"
AQUA = "#1baf7a"
# Colours for series, in the order the validator checked them. Three is the
# most that stay distinct for colour-blind readers in every pairing.
SERIES_COLOURS = [BLUE, ORANGE, AQUA]

# A shaded band is a wash of its line's colour, never a solid block.
BAND_ALPHA = 0.15


def apply_theme(width: float = FULL_WIDTH, typeface: Typeface = SCREEN_TYPEFACE) -> None:
    """Write the theme into matplotlib's settings.

    `width` is the figure width in inches. `typeface` is SCREEN_TYPEFACE for
    charts read on a screen and PAPER_TYPEFACE for figures placed in the paper.
    """
    matplotlib.use("Agg")  # draw to files only: works on a machine with no screen
    plt.rcParams.update({
        "figure.figsize": (width, width * DEFAULT_ASPECT),
        "figure.facecolor": SURFACE,
        "figure.dpi": PNG_DPI,
        "savefig.dpi": PNG_DPI,
        # Constrained layout places axes, titles and labels so none overlap or get cut off.
        "figure.constrained_layout.use": True,
        "pdf.fonttype": EMBEDDED_TRUETYPE,
        "ps.fonttype": EMBEDDED_TRUETYPE,

        "font.family": typeface.family,
        "mathtext.fontset": typeface.maths,
        "font.size": BASE_FONT,
        "text.color": TEXT,
        # Off: otherwise two dollar signs in one label ("$62bn to $3tn") are read as a maths formula.
        "text.parse_math": False,
        "figure.titlesize": TITLE_FONT,
        "figure.titleweight": "bold",
        "axes.titlesize": BASE_FONT,
        "axes.titleweight": "bold",
        "axes.titlelocation": "left",
        "axes.labelsize": BASE_FONT,
        "axes.labelcolor": TEXT_SECONDARY,
        "xtick.labelsize": BASE_FONT,
        "ytick.labelsize": BASE_FONT,
        "xtick.color": TEXT_SECONDARY,
        "ytick.color": TEXT_SECONDARY,

        "axes.facecolor": SURFACE,
        "axes.edgecolor": MUTED,
        "axes.linewidth": HAIRLINE,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.axisbelow": True,  # grid lines go behind the data
        "axes.grid": True,
        "axes.grid.axis": "y",
        "grid.color": GRID,
        "grid.linewidth": HAIRLINE,
        "grid.linestyle": "-",
        "xtick.major.width": HAIRLINE,
        "ytick.major.width": HAIRLINE,
        "xtick.major.size": 2.5,
        "ytick.major.size": 0,  # the grid lines already mark the y values

        "lines.linewidth": LINE_WIDTH,
        "lines.solid_capstyle": "round",
        "lines.solid_joinstyle": "round",
        "legend.frameon": False,
        "legend.fontsize": BASE_FONT,
    })


def figure_width() -> float:
    """The width set by `apply_theme`, in inches."""
    return plt.rcParams["figure.figsize"][0]


def figure_size(aspect: float = DEFAULT_ASPECT) -> tuple[float, float]:
    """(width, height) in inches for a figure whose height is `aspect` times the theme width."""
    return figure_width(), figure_width() * aspect
