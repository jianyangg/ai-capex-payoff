"""Builds the final-presentation slide deck as a PowerPoint file.

What it makes:
    slides/ai-capex-payoff-slides.pptx   10 slides, 16:9, no speaker notes

What it reads:
    slides/figures/*.png   the three charts drawn by slides/make_slide_charts.py
                           (run that script first)

How the deck hangs together: the whole talk answers one big question, "Is AI
spending paying off?", through three smaller ones (Q1 to Q3). Slide 2 lays
the three out. Every slide after that carries a quiet line of the three
question names at the top, with the one it answers in bold, so a reader of
the uploaded PDF always knows which question a slide belongs to. The last
slide answers the big question, then each small one, using the same names.

Where the numbers come from: every number in the slide text is copied from the
paper, paper/main.tex. The comment above each slide function names the paper
section it was copied from. The charts read their numbers from results/.

Run from the repository root:
    .venv/bin/python slides/make_slide_charts.py
    .venv/bin/python slides/build_deck.py
"""

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parent.parent
FIGURES_DIR = REPO_ROOT / "slides" / "figures"
DECK_PATH = REPO_ROOT / "slides" / "ai-capex-payoff-slides.pptx"

# ---------------------------------------------------------------------------
# Look. One neutral grey family plus one accent blue. The blue is the demo
# page's (docs/demo/index.html), and it only ever marks our own result, so the
# eye learns that blue means "this is what we found".
# ---------------------------------------------------------------------------
FONT = "Helvetica Neue"
TEXT = RGBColor(0x1D, 0x1D, 0x1F)            # near-black, softer than pure black on a projector
TEXT_SECONDARY = RGBColor(0x6E, 0x6E, 0x73)  # sentences under titles, row labels
TEXT_TERTIARY = RGBColor(0x86, 0x86, 0x8B)   # sources, the question names not in play
HAIRLINE = RGBColor(0xD2, 0xD2, 0xD7)        # the only line style used to separate things
ACCENT = RGBColor(0x2A, 0x78, 0xD6)
# The page and the panel. Every slide is Apple's light grey, and the evidence
# on it (a chart, the big numbers, the rows) sits on one white panel. That is
# the same white-on-grey as the receipt on the title slide, so the whole deck
# reads as one material without repeating the receipt itself.
PAGE = RGBColor(0xF5, 0xF5, 0xF7)
PANEL = RGBColor(0xFF, 0xFF, 0xFF)
PANEL_RADIUS = 0.22                           # corner radius in inches

# Type sizes in points. Nothing meant to be read from the back of the room is
# below 18. Only the question rail and the source line are smaller, and both
# are there for a reader of the PDF rather than the room.
TITLE_SIZE = 36
SENTENCE_SIZE = 22
BODY_SIZE = 22
SMALL_SIZE = 18
RAIL_SIZE = 15
SOURCE_SIZE = 13
BIG_NUMBER_SIZE = 132
PAIR_NUMBER_SIZE = 104
FIGURE_SIZE = 56
FIGURE_UNIT_SIZE = 28                         # half the figure size, for units like GB

# The grid, in inches. Every slide uses the same margins, and the rail, the
# title, the sentence under it and the visual always start at the same heights.
SLIDE_WIDTH = 13.333
SLIDE_HEIGHT = 7.5
MARGIN_X = 0.85
CONTENT_WIDTH = SLIDE_WIDTH - 2 * MARGIN_X    # 11.63, the width the charts are drawn at
RAIL_TOP = 0.45
TITLE_TOP = 0.95
SENTENCE_TOP = 1.65
PANEL_TOP = 2.7                              # the white panel holding the slide's evidence
PANEL_BOTTOM = 7.1
PANEL_LEFT = 0.5                              # the panel reaches 0.35 in past the text margin on each side
VISUAL_TOP = 3.0
CHART_HEIGHT = 3.55                            # must match make_slide_charts.py
SOURCE_TOP = 6.7

# The three questions, by the short names used on every slide. The full
# questions are on slide 2 (paper, Introduction).
QUESTIONS = [
    ("Q1", "What the share prices need"),
    ("Q2", "Whether customers are gaining"),
    ("Q3", "Whether markets react"),
]


# ---------------------------------------------------------------------------
# Building blocks
# ---------------------------------------------------------------------------
def add_text(slide, left, top, width, height, runs, size, colour=TEXT, bold=False,
             align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, line_spacing=1.1):
    """Add one paragraph of text and return its text box.

    `runs` is either a plain string or a list of (text, options) pairs, where
    options may override size, colour or bold for that piece. Several runs in
    one paragraph share a baseline, which is how a large number and the small
    words after it are lined up.
    """
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    frame = box.text_frame
    frame.word_wrap = True
    # Zero the box's inner padding so text starts exactly on the grid lines.
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    frame.vertical_anchor = anchor
    paragraph = frame.paragraphs[0]
    paragraph.alignment = align
    paragraph.line_spacing = line_spacing
    if isinstance(runs, str):
        runs = [(runs, {})]
    for text, options in runs:
        run = paragraph.add_run()
        run.text = text
        run.font.name = FONT
        run.font.size = Pt(options.get("size", size))
        run.font.bold = options.get("bold", bold)
        run.font.color.rgb = options.get("colour", colour)
    return box


def add_hairline(slide, left, top, width):
    """A thin grey rule. The deck's only divider: space does the rest."""
    line = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(0.012))
    line.fill.solid()
    line.fill.fore_color.rgb = HAIRLINE
    line.line.fill.background()      # no outline
    line.shadow.inherit = False      # PowerPoint's default theme adds a shadow; switch it off


def add_question_rail(slide, current):
    """The three question names across the top, with the one this slide answers in bold.

    Each name is centred in an equal third of the width, so the rail sits
    centred on the slide and no name moves. The bold one is the only thing
    that changes from slide to slide.
    """
    share = CONTENT_WIDTH / len(QUESTIONS)
    for index, (code, name) in enumerate(QUESTIONS):
        is_current = code == current
        colour = TEXT if is_current else TEXT_TERTIARY
        add_text(slide, MARGIN_X + index * share, RAIL_TOP, share, 0.3,
                 [(f"{code}  ", {}), (name, {})], RAIL_SIZE, colour=colour, bold=is_current,
                 align=PP_ALIGN.CENTER)


def new_slide(deck, question, title, sentence=None):
    """Start a grey slide with the question rail, the title, one sentence under it if given, and the white panel."""
    slide = deck.slides.add_slide(deck.slide_layouts[6])  # layout 6 is the empty one
    fill_page(slide)
    if question:
        add_question_rail(slide, question)
    add_text(slide, MARGIN_X, TITLE_TOP, CONTENT_WIDTH, 0.7, title, TITLE_SIZE, bold=True, line_spacing=1.0)
    if sentence:
        add_text(slide, MARGIN_X, SENTENCE_TOP, CONTENT_WIDTH, 0.85, sentence, SENTENCE_SIZE,
                 colour=TEXT_SECONDARY, line_spacing=1.15)
    add_panel(slide)
    return slide


def add_source(slide, text):
    """The small grey line at the foot of a slide, for a reader of the PDF."""
    add_text(slide, MARGIN_X, SOURCE_TOP, CONTENT_WIDTH, 0.3, text, SOURCE_SIZE, colour=TEXT_TERTIARY)


def add_chart(slide, file_name):
    """Place a chart from slides/figures/ across the full content width."""
    path = FIGURES_DIR / file_name
    if not path.exists():
        raise FileNotFoundError(f"{path} is missing. Run slides/make_slide_charts.py first.")
    slide.shapes.add_picture(str(path), Inches(MARGIN_X), Inches(VISUAL_TOP),
                             width=Inches(CONTENT_WIDTH), height=Inches(CHART_HEIGHT))


def add_rows(slide, top, rows, row_height, size=BODY_SIZE, label_width=2.0, label_colour=TEXT_SECONDARY):
    """A list without boxes: a grey label on the left and its sentence on the right."""
    for index, (label, sentence) in enumerate(rows):
        row_top = top + index * row_height
        add_text(slide, MARGIN_X, row_top, label_width - 0.2, row_height, label, size, colour=label_colour)
        add_text(slide, MARGIN_X + label_width, row_top, CONTENT_WIDTH - label_width, row_height, sentence, size,
                 line_spacing=1.15)


def fill_page(slide):
    """Paint the slide's own background light grey."""
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = PAGE


def add_panel(slide, top=PANEL_TOP, bottom=PANEL_BOTTOM):
    """One white rounded panel across the slide, behind the evidence. Add it before the things it holds."""
    width = SLIDE_WIDTH - 2 * PANEL_LEFT
    panel = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(PANEL_LEFT), Inches(top),
                                   Inches(width), Inches(bottom - top))
    # PowerPoint stores the corner radius as a share of the shorter side.
    panel.adjustments[0] = PANEL_RADIUS / min(width, bottom - top)
    panel.fill.solid()
    panel.fill.fore_color.rgb = PANEL
    panel.line.fill.background()      # no outline: white on grey is enough
    panel.shadow.inherit = False      # no drop shadow, the default theme adds one
    return panel


def add_background(slide, file_name):
    """Fill the whole slide with a picture from slides/figures/, behind everything else."""
    path = FIGURES_DIR / file_name
    if not path.exists():
        raise FileNotFoundError(f"{path} is missing. Run slides/make_slide_charts.py first.")
    slide.shapes.add_picture(str(path), 0, 0, width=Inches(SLIDE_WIDTH), height=Inches(SLIDE_HEIGHT))


# ---------------------------------------------------------------------------
# The slides, in talk order
# ---------------------------------------------------------------------------
def title_slide(deck):
    # Builders' names: paper, Introduction. The receipt picture and why it is
    # there: make_slide_charts.py, draw_title_receipt.
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    add_background(slide, "title_receipt.png")   # added first, so it sits behind the text
    add_text(slide, 0, 1.0, SLIDE_WIDTH, 0.9, "Is AI spending paying off?", 54, bold=True,
             align=PP_ALIGN.CENTER, line_spacing=1.0)
    add_text(slide, 0, 2.05, SLIDE_WIDTH, 0.4, "Jian Yang Lim, Vy Dang, William Deng", 20,
             colour=TEXT_SECONDARY, align=PP_ALIGN.CENTER)


def questions_slide(deck):
    # The three questions and the two new things: paper, Introduction. 1,764 firms: Data and preparation.
    slide = new_slide(deck, None, "Three ways to tell if it's paying off",
                      "We call Microsoft, Alphabet, Amazon, Meta and Oracle the five builders")
    column_gap = 0.5
    column_width = (CONTENT_WIDTH - column_gap * 2) / 3
    details = [
        "How much AI revenue the builders' share prices assume, and what their customers would have to earn to pay it",
        "Whether the companies whose work AI can do best have pulled ahead since ChatGPT came out",
        "Whether shareholders and lenders react when a builder spends more than analysts expected",
    ]
    for index, ((code, name), detail) in enumerate(zip(QUESTIONS, details)):
        left = MARGIN_X + index * (column_width + column_gap)
        add_text(slide, left, VISUAL_TOP, column_width, 0.4, code, SMALL_SIZE, colour=TEXT_TERTIARY, bold=True)
        add_text(slide, left, VISUAL_TOP + 0.45, column_width, 0.8, name, 26, bold=True, line_spacing=1.05)
        add_text(slide, left, VISUAL_TOP + 1.35, column_width, 1.6, detail, SMALL_SIZE,
                 colour=TEXT_SECONDARY, line_spacing=1.2)
    add_hairline(slide, MARGIN_X, 6.12, CONTENT_WIDTH)
    add_rows(slide, 6.3, [
        ("What's new", "We follow the revenue the prices need through to the profits customers must earn, "
                       "and we built a record of which of 1,764 US companies use AI"),
    ], row_height=0.9, size=SMALL_SIZE, label_width=1.7)


def required_revenue_slide(deck):
    # $3.2tn, $1.7tn to $6.8tn, 18 paths, 23 Nov 2026, "none since 1980": paper, Abstract and
    # Results "Q1. What the share prices require". "About 50 times": paper, Conclusion.
    # Railways: paper, Results Q1 (Odlyzko 2010). Revenue went from 6m pounds in 1845 to 15m in 1852,
    # while share prices implied 60m by 1850 or 1852.
    slide = new_slide(deck, "Q1", "What the share prices assume",
                      "We worked backwards from the share prices on 23 Nov 2026 to the AI revenue "
                      "that would justify them (a reverse DCF)")
    add_text(slide, MARGIN_X, 2.9, CONTENT_WIDTH, 2.0, [
        ("$3.2tn", {"size": BIG_NUMBER_SIZE, "bold": True, "colour": ACCENT}),
        ("   of AI revenue a year by 2035", {}),
    ], BODY_SIZE, colour=TEXT_SECONDARY, line_spacing=1.0)
    add_rows(slide, 5.05, [
        ("Range", "$1.7tn to $6.8tn across the 18 cases we tried"),
        ("Today", "About 50 times the AI revenue Microsoft and Amazon report now"),
        ("Since 1980", "No US company this size has grown that fast for nine years"),
        ("Railways", "British investors in 1845 priced in 39% to 58% a year. Revenue grew 14%"),
    ], row_height=0.5, size=SMALL_SIZE, label_width=1.7)


def profit_growth_slide(deck):
    # 28% more profitable (central case), 6.2% against 3.3%, 2 of 70 since 1947, both after a fall,
    # 2025 a record: paper, Table IV, Results "Q1. What the share prices require" and Conclusion.
    # The chart reads the same values from results/.
    slide = new_slide(deck, "Q1", "AI must lift US profits 28% by 2035",
                      "That's on top of normal growth, so 6.2% a year after inflation, not the usual 3.3%. "
                      "Only 2 of 70 past stretches got there, and neither started from a record high.")
    add_chart(slide, "profit_growth.png")
    add_source(slide, "Each bar is the yearly growth of US company profits after inflation over one nine-year stretch since 1947")


def data_slide(deck):
    # 51,829 reports, 118.3 GB, 65 GB, 1,764 firms, the three Vs, licence rule: paper, Data and preparation.
    slide = new_slide(deck, "Q2", "No public source says which companies use AI",
                      "So we read it from 1,764 US companies' own reports and earnings calls, "
                      "and joined it to their accounts and forecasts")
    # Each figure is the number large and its unit small on the same baseline
    # ("118.3" then "GB"), so the three numbers are about the same width and
    # the gaps between the columns look even.
    figures = [
        ("51,829", "", "company reports from the SEC, 2019 to 2026"),
        ("118.3", " GB", "of report pages to search"),
        ("65", " GB", "of earnings calls, searched on the provider's server"),
    ]
    column_width = CONTENT_WIDTH / len(figures)
    for index, (number, unit, words) in enumerate(figures):
        left = MARGIN_X + index * column_width
        add_text(slide, left, 3.0, column_width - 0.1, 0.95, [
            (number, {}),
            (unit, {"size": FIGURE_UNIT_SIZE}),
        ], FIGURE_SIZE, bold=True, line_spacing=1.0)
        add_text(slide, left, 4.15, column_width - 0.6, 0.8, words, SMALL_SIZE, colour=TEXT_SECONDARY, line_spacing=1.2)
    add_rows(slide, 5.45, [
        ("Variety", "Six kinds of source, most through WRDS, a licensed data service"),
        ("Velocity", "New reports every quarter and new prices every day"),
        ("Hard part", "Call text is licensed, so only a model we run ourselves could read it"),
    ], row_height=0.55, size=SMALL_SIZE, label_width=1.7)


def system_slide(deck):
    # 51,829 reports, 7.63 GB, 8 workers, 14.7 minutes, 109,419 snippets, 23 Airflow tasks,
    # byte-for-byte rerun, 2.03 times on 4 times the CPUs: paper, System overview.
    slide = new_slide(deck, "Q2", "How the system works",
                      "It turns every report and call into one AI stage per company per quarter")
    # Number large and unit small ("7.63" then "GB"), as on the data slide,
    # so the six numbers are short and never run into the next column.
    steps = [
        ("Download", "51,829", "", "SEC reports"),
        ("Store", "7.63", " GB", "in Cloud Storage"),
        ("Search", "14.7", " min", "on 8 Spark workers"),
        ("Cut", "109,419", "", "snippets of AI text"),
        ("Label", "2", "", "language models"),
        ("Analyse", "3", "", "questions answered"),
    ]
    step_width = CONTENT_WIDTH / len(steps)
    top = VISUAL_TOP + 0.05
    # A hairline runs under the step names, so the six read as one pipeline
    # from left to right without boxes or arrows.
    add_hairline(slide, MARGIN_X, top + 0.5, CONTENT_WIDTH)
    for index, (name, number, unit, words) in enumerate(steps):
        left = MARGIN_X + index * step_width
        add_text(slide, left, top, step_width - 0.2, 0.4, name, SMALL_SIZE, bold=True)
        add_text(slide, left, top + 0.8, step_width - 0.1, 0.6, [
            (number, {}),
            (unit, {"size": 16}),
        ], 26, bold=True, line_spacing=1.0)     # 26 pt leaves a clear gap after the widest number, 109,419
        add_text(slide, left, top + 1.4, step_width - 0.35, 0.8, words, SMALL_SIZE, colour=TEXT_SECONDARY,
                 line_spacing=1.2)
    add_rows(slide, 5.75, [
        ("Airflow", "Runs all 23 tasks from one trigger. A full rerun gave the same results, byte for byte"),
        ("Spark", "4 times the CPUs made it only 2.03 times faster, since reading the files doesn't speed up"),
    ], row_height=0.6, size=SMALL_SIZE, label_width=1.7)


def labelling_slide(deck):
    # 81.2% and 58.4%, kappa 0.605 and 0.076, 250 blind snippets, 0.7 target missed, reference
    # labels from a second model: paper, Methods "Labelling AI use with language models" and
    # Results "Label accuracy".
    slide = new_slide(deck, "Q2", "A model labels AI use better than keywords",
                      "Each snippet gets one of four stages. The company shows no AI, talks about it, "
                      "is testing it, or is using it.")
    half = CONTENT_WIDTH / 2
    pair = [
        ("81.2%", "of stages right, language model", ACCENT, TEXT),
        ("58.4%", "of stages right, keyword rule", TEXT_TERTIARY, TEXT_SECONDARY),
    ]
    for index, (number, words, number_colour, words_colour) in enumerate(pair):
        left = MARGIN_X + index * half
        add_text(slide, left, 2.95, half - 0.3, 1.55, number, PAIR_NUMBER_SIZE, bold=True,
                 colour=number_colour, line_spacing=1.0)
        add_text(slide, left, 4.5, half - 0.3, 0.45, words, BODY_SIZE, colour=words_colour)
    add_rows(slide, 5.4, [
        ("Kappa", "Agreement beyond chance was 0.605 for the model and 0.076 for keywords"),
        ("Our target", "We set a kappa of 0.7 in advance, and the model missed it"),
        ("The test", "250 snippets it had not seen, checked against a second language model"),
    ], row_height=0.5, size=SMALL_SIZE, label_width=1.7)


def margin_slide(deck):
    # +2.1 points, p = 0.16, about 1 point needed: paper, Results "Q2" and Conclusion.
    slide = new_slide(deck, "Q2", "Margins rose 2.1 points more, maybe by chance",
                      "Operating margin at the companies most exposed to AI minus the least exposed, "
                      "compared with the gap before ChatGPT")
    add_chart(slide, "margin_gap.png")
    add_source(slide, "Paying off needs about 1 point. p = 0.16 means that if AI made no difference, "
                      "a gap this large would still turn up about 1 time in 6")


def markets_slide(deck):
    # 22 builders with share-price events (18 with bonds, 16 with CDS), "per 10 points of spending
    # above the consensus", two days around the announcement, CDS definition: paper, Methods and Results "Q3".
    slide = new_slide(deck, "Q3", "No measurable reaction to surprise spending",
                      "How prices moved over the two days around the news, for each 10 points a builder "
                      "spent above what analysts expected")
    add_chart(slide, "market_reactions.png")
    add_source(slide, "Lines are 95% ranges, for up to 22 AI builders. A basis point is 0.01%. A moderate reaction can't be ruled out")


def conclusion_slide(deck):
    # Headline, +2.1 against about 1, p = 0.16, no market reaction: paper, Abstract and Conclusion.
    # The two limits: paper, Limitations. Repository link: paper, Conclusion.
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    fill_page(slide)
    # The big question, then its answer as the largest thing on the slide.
    add_text(slide, MARGIN_X, 0.6, CONTENT_WIDTH, 0.5, "Is AI spending paying off?", BODY_SIZE, colour=TEXT_SECONDARY)
    add_text(slide, MARGIN_X, 1.05, CONTENT_WIDTH, 1.0, "Not visibly yet", 60, bold=True, line_spacing=1.0)
    # Each small question answered, under the same names as the rail, on the white panel.
    add_panel(slide, top=2.3, bottom=4.7)
    add_rows(slide, 2.55, [
        (QUESTIONS[0][1], "AI must make US companies 28% more profitable than they'd otherwise be"),
        (QUESTIONS[1][1], "Margins rose 2.1 points more, about 1 was needed, maybe chance"),
        (QUESTIONS[2][1], "No measurable reaction, so markets aren't worried yet"),
    ], row_height=0.8, size=SMALL_SIZE, label_width=4.1, label_colour=TEXT)
    # End on what would change the answer rather than a "Questions?" card:
    # the margin gap is already above the 1 point needed, but p = 0.16, so it
    # only counts once it has lasted long enough to rule out chance, so the
# talk ends by saying what to watch and what would change the answer
    # (paper, Results "Q2" and Conclusion, future work).
    add_text(slide, MARGIN_X, 5.1, CONTENT_WIDTH, 0.5,
             "Watch the margin gap. If it lasts, the answer changes",
             26, bold=True, colour=ACCENT)
    # Electricity: paper, Conclusion (David 1990). A slow start has happened before, which is
    # why "not visibly yet" is not the same as "never".
    add_text(slide, MARGIN_X, 5.65, CONTENT_WIDTH, 0.4,
             "Electricity took four decades to lift factory productivity. Share prices give AI until 2035",
             SMALL_SIZE, colour=TEXT)
    # AI labs: paper, Results "AI labs in between" (WSJ, 3 Dec 2026). The payoff is a chain:
    # US firms pay the labs, and the labs pay the builders for compute, so a stall at the
    # labs puts the builders' revenue at risk even if US firms keep buying AI.
    add_text(slide, MARGIN_X, 6.05, CONTENT_WIDTH, 0.4,
             "Much of what firms pay reaches the builders through AI labs, and OpenAI's revenue has stalled",
             SMALL_SIZE, colour=TEXT)
    add_text(slide, MARGIN_X, 6.45, CONTENT_WIDTH, 0.4,
             "Limits. Assumed discount rates and margins, and labels checked by a model, not by people",
             SMALL_SIZE, colour=TEXT_SECONDARY)
    add_text(slide, MARGIN_X, 6.9, CONTENT_WIDTH, 0.3,
             "Code and demo at github.com/jianyangg/ai-capex-payoff", SMALL_SIZE, colour=TEXT_TERTIARY)


def build_deck():
    deck = Presentation()
    deck.slide_width = Inches(SLIDE_WIDTH)
    deck.slide_height = Inches(SLIDE_HEIGHT)
    # The order of the talk. The live demo runs between the system slide and the labelling slide.
    for make_slide in (title_slide, questions_slide, required_revenue_slide, profit_growth_slide, data_slide,
                       system_slide, labelling_slide, margin_slide, markets_slide, conclusion_slide):
        make_slide(deck)
    # No speaker notes are written anywhere: python-pptx only creates a notes
    # page when asked, and this script never asks. Check it stays that way.
    if any(slide.has_notes_slide for slide in deck.slides):
        raise RuntimeError("A slide has speaker notes, and the deck must have none")
    deck.save(DECK_PATH)
    print(f"wrote {DECK_PATH.relative_to(REPO_ROOT)} with {len(deck.slides)} slides")


if __name__ == "__main__":
    build_deck()
