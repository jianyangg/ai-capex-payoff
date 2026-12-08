"""Build the v2 talk deck (10 slides, 16:9) for the EECS E6893 final presentation.

Run from the repository root, after the charts:
    .venv/bin/python slides/v2/make_charts_v2.py
    .venv/bin/python slides/v2/build_deck_v2.py

Output is slides/v2/ai-capex-payoff-slides-v2.pptx. Every number on the slides
comes from paper/main.tex or from the public aggregate tables in results/.

How the deck is designed, in short:
- Each slide makes one point, and its title states that point as a full
  sentence (an "action title"), so someone reading only the titles gets the talk.
- Positions come from one grid. The slide is 13.333 x 7.5 inches; text and
  charts sit between 0.65-inch side margins, the title starts 0.5 inches from
  the top, the body starts at BODY_TOP, and the source line sits at SOURCE_TOP.
- Type comes from one scale (in points): 40 for the cover title, 28 for slide
  titles, 54 for the one big figure on a slide, 20 to 16 for body text and
  captions, and 14 for sources, the smallest size allowed in a projected room.
- Colour: near-black ink, one cool grey family, and a single blue accent that
  marks the one thing each slide is about.
- Speaker notes stay in slides/speaker-notes.md and are not copied into the
  .pptx: Keynote (used for the PDF export) refuses to open any file that has
  python-pptx notes pages, which we checked with a one-slide test file.
"""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CHARTS = HERE / "charts"
OUT = HERE / "ai-capex-payoff-slides-v2.pptx"

# ---- Design tokens (kept identical to make_charts_v2.py) -------------------
INK = RGBColor(0x1B, 0x1F, 0x24)
MUTED = RGBColor(0x5B, 0x64, 0x70)
GREY = RGBColor(0xB8, 0xC0, 0xCA)
LIGHT = RGBColor(0xEE, 0xF1, 0xF4)   # node fill in diagrams
RULE = RGBColor(0xD5, 0xDA, 0xE0)    # hairlines
ACCENT = RGBColor(0x1F, 0x5A, 0xA6)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
FONT = "Arial"
# Course look, taken from the EECS E6893 lecture slides so the deck feels familiar to the
# class: titles in Trebuchet MS bold, in the lectures' blue darkened from #7889FB to #5464D6
# so it reaches a 5:1 contrast on white, the Columbia crown top right, and the lectures'
# footer (page number, course name, authors).
TITLE_FONT = "Trebuchet MS"
COURSE_BLUE = RGBColor(0x54, 0x64, 0xD6)
LOGO = HERE / "columbia_logo.png"    # Columbia crown and wordmark, stacked like the lectures, from a vector copy
LOGO_W = 0.8
FOOTER_TOP = 7.1
FOOTER_PT = 11

# Grid, in inches.
SLIDE_W, SLIDE_H = 13.333, 7.5
LEFT = 0.65
CONTENT_W = SLIDE_W - 2 * LEFT       # 12.03
TITLE_TOP = 0.5
TITLE_H = 1.1                        # room for two lines at 28 pt
BODY_TOP = 1.6                       # close under a two-line title, so the title and what follows read as one unit
SOURCE_TOP = 6.68
CAPTION_H = 0.6                      # a chart caption may take two lines
CHART_TOP = 2.27                     # every chart starts here, under its caption

# Type scale, in points.
COVER_PT = 40
TITLE_PT = 26                        # Trebuchet runs wider than Arial, so 26 keeps titles to two lines
BIG_PT = 54
LEAD_PT = 20
BODY_PT = 18
CAPTION_PT = 16
SOURCE_PT = 14


# ---- Small drawing helpers -------------------------------------------------

def text(slide, x, y, w, h, paragraphs, size=BODY_PT, color=INK, bold=False,
         align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, space_after=0, line_spacing=1.08, font=FONT):
    """Add a text box. `paragraphs` is a list; each item is a string or a list of runs.

    A run is a tuple (text, overrides) where overrides is a dict that may set
    size, color or bold for that run only. This keeps mixed styling (a bold
    figure inside a sentence) readable in the slide code below.
    """
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.auto_size = None
    tf.vertical_anchor = anchor
    for side in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
        setattr(tf, side, 0)
    if isinstance(paragraphs, str):
        paragraphs = [paragraphs]
    for i, para in enumerate(paragraphs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line_spacing
        p.space_after = Pt(space_after)
        runs = [(para, {})] if isinstance(para, str) else para
        for run_text, over in runs:
            r = p.add_run()
            r.text = run_text
            f = r.font
            f.name = font
            f.size = Pt(over.get("size", size))
            f.bold = over.get("bold", bold)
            f.color.rgb = over.get("color", color)
    return box


def title(slide, words):
    """The action title: one finding, stated as a sentence, at most two lines."""
    text(slide, LEFT, TITLE_TOP, CONTENT_W - LOGO_W - 0.3, TITLE_H, words, size=TITLE_PT, bold=True,
         line_spacing=1.0, color=COURSE_BLUE, font=TITLE_FONT)


def source(slide, words):
    """One plain source line at the foot of every slide that shows a number."""
    text(slide, LEFT, SOURCE_TOP, CONTENT_W, 0.35, words, size=SOURCE_PT, color=MUTED)


def picture(slide, name, x, y, w):
    slide.shapes.add_picture(str(CHARTS / f"{name}.png"), Inches(x), Inches(y), width=Inches(w))


def rect(slide, x, y, w, h, fill, line=None, radius=0.0):
    """A filled box. `radius` (inches) rounds the corners; 0 keeps them square (used for hairlines)."""
    shape = MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
    shp = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    shp.fill.solid()
    shp.fill.fore_color.rgb = fill
    if line is None:
        shp.line.fill.background()
    else:
        shp.line.color.rgb = line
    if radius:
        # The corner size is set as a share of the shorter side, so the same radius looks the same on every box.
        shp.adjustments[0] = min(0.5, radius / min(w, h))
    shp.shadow.inherit = False
    return shp


def hline(slide, x, y, w, color=RULE, weight=1.0):
    """A horizontal rule, drawn as a thin filled rectangle.

    A connector line would be simpler, but Keynote draws connectors from
    python-pptx with a soft shadow, which makes a hairline look doubled.
    """
    return rect(slide, x, y, w, weight / 72, color)


def arrow(slide, x1, y1, x2, y2, color=MUTED, weight=1.75):
    """A straight connector with a filled arrowhead at the end (python-pptx needs raw XML for this)."""
    ln = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    ln.line.color.rgb = color
    ln.line.width = Pt(weight)
    a_ln = ln.line._get_or_add_ln()
    tail = a_ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"})
    a_ln.append(tail)
    return ln


def node(slide, x, y, w, h, heading, detail, fill=LIGHT, line=None):
    """A diagram node: a flat light fill, a bold name and one line of detail. No shadow.

    Nodes have no border by default; `line` adds a hairline for an outside source.
    """
    rect(slide, x, y, w, h, fill, line=line, radius=0.12)
    text(slide, x + 0.16, y + 0.14, w - 0.32, h - 0.28,
         [[(heading, {"bold": True, "size": 17})], [(detail, {"size": 14, "color": MUTED})]],
         space_after=4)


def big_figure(slide, x, y, w, figure, words, fig_pt=BIG_PT, words_pt=LEAD_PT, gap=0.08):
    """A large figure in the accent colour with its meaning in a sentence underneath."""
    fig_h = fig_pt / 72 * 1.05
    text(slide, x, y, w, fig_h, figure, size=fig_pt, bold=True, color=ACCENT, line_spacing=1.0)
    text(slide, x, y + fig_h + gap, w, 1.2, words, size=words_pt, color=INK)


def course_frame(slide, number):
    """The lectures' frame: Columbia crown top right and a three-part footer.

    The cover keeps the crown but no footer, as the lectures' first page does.
    """
    slide.shapes.add_picture(str(LOGO), Inches(SLIDE_W - LEFT - LOGO_W), Inches(0.32), width=Inches(LOGO_W))
    if number == 1:
        return
    y = FOOTER_TOP
    text(slide, LEFT, y, 1.0, 0.25, str(number), size=FOOTER_PT, color=MUTED)
    text(slide, LEFT, y, CONTENT_W, 0.25, "E6893 Big Data Analytics \u2014 Final Project",
         size=FOOTER_PT, color=MUTED, align=PP_ALIGN.CENTER)
    text(slide, LEFT, y, CONTENT_W, 0.25, "Lim, Dang and Deng, Columbia University",
         size=FOOTER_PT, color=MUTED, align=PP_ALIGN.RIGHT)


# ---- The ten slides --------------------------------------------------------

def slide_1(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    rect(s, LEFT, 2.05, 0.9, 0.07, COURSE_BLUE)
    text(s, LEFT, 2.35, 11.0, 1.4,
         "Is the AI data-centre spending of America's biggest tech firms paying off?",
         size=COVER_PT, bold=True, line_spacing=1.0, color=COURSE_BLUE, font=TITLE_FONT)
    text(s, LEFT, 3.72, 11.0, 0.9,
         "What the share prices of Microsoft, Alphabet, Amazon, Meta and Oracle need, "
         "and whether their customers are earning it", size=22, color=MUTED)
    text(s, LEFT, 5.45, 10.8, 1.0,
         [[("Jian Yang Lim, Vy Dang and William Deng", {"bold": True})],
          "EECS E6893 Big Data Analytics, Columbia University, 11 December 2026"],
         size=BODY_PT, space_after=4)


def slide_2(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    title(s, "We judge the five builders' AI spending three ways, from share prices, customers and markets")
    text(s, LEFT, BODY_TOP, CONTENT_W, 0.5,
         "The five builders are Microsoft, Alphabet, Amazon, Meta and Oracle, "
         "which build the most AI data centres.", size=BODY_PT, color=MUTED)
    cols = [
        ("How much AI revenue do their share prices assume?",
         "We work back from share prices on 23 Nov 2026 to the AI revenue they need by 2035, "
         "then to the profit US customers must earn to pay for it."),
        ("Are the firms that can use AI earning higher margins?",
         "We compare 1,764 US firms before and after ChatGPT, using our own dataset of "
         "which firms use AI."),
        ("Do markets react when a builder spends more than analysts expected?",
         "We track share, bond and debt-insurance prices around the spending "
         "announcements of 22 builders, including chip and data-centre firms."),
    ]
    col_w, gutter = 3.71, 0.45
    for i, (q, how) in enumerate(cols):
        x = LEFT + i * (col_w + gutter)
        rect(s, x, 2.6, 0.6, 0.06, ACCENT)
        text(s, x, 2.85, col_w, 1.15, q, size=21, bold=True, line_spacing=1.02)
        text(s, x, 4.05, col_w, 1.5, how, size=BODY_PT, color=INK)
    hline(s, LEFT, 5.8, CONTENT_W)
    text(s, LEFT, 5.97, CONTENT_W, 0.7,
         "Two things are new. We link the revenue the share prices need to the profit customers must "
         "earn, and we built a quarterly dataset of which US firms use AI, which no public source gives.",
         size=BODY_PT)


def slide_3(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    title(s, "Share prices need about $3.2tn of AI revenue a year by 2035, "
             "growth no firm this large has kept up")
    big_figure(s, LEFT, BODY_TOP + 0.05, 4.5, "$3.2tn",
               "of AI revenue a year by 2035 for the five builders together, in the central case")
    text(s, LEFT, 3.75, 4.4, 2.6,
         ["Across the 18 sets of assumptions we tried, the figure runs from $1.7tn to $6.8tn.",
          "Microsoft and Amazon report $62bn of AI revenue today. From there, the prices need "
          "43% to 65% growth a year after inflation, for nine years."],
         size=BODY_PT, space_after=12)
    cx = 5.75
    text(s, cx, BODY_TOP, 6.9, CAPTION_H,
         "Of 506 US firms with over $31bn of yearly sales since 1980, the number "
         "that kept up each growth rate", size=CAPTION_PT, bold=True, color=INK)
    picture(s, "s3_base_rate", cx, CHART_TOP, 6.9)
    source(s, "Source: team analysis of Compustat accounts, 1980 to 2025, and share prices on 23 Nov 2026. "
              "Growth is after inflation.")


def slide_4(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    title(s, "To pay for AI, US firms must be 28% more profitable by 2035, "
             "a pace reached in only 2 of 70 past stretches")
    big_figure(s, LEFT, BODY_TOP + 0.05, 4.4, "28%",
               "more profit in 2035 than US firms would otherwise make, in the central case",
               words_pt=BODY_PT)
    # A small ledger: per $100 of US business sales in 2035 (paper, Q1 results).
    y0 = 3.6
    text(s, LEFT, y0, 4.3, 0.35, "Per $100 of US business sales in 2035", size=CAPTION_PT, bold=True)
    rows = [
        ("Profit firms would make anyway", "$10.30", False),
        ("Extra profit AI must add", "$2.88", True),
        ("Two-thirds pays the AI bill", "$1.92", False),
        ("One-third is the firms' reward", "$0.96", False),
    ]
    for i, (label, val, strong) in enumerate(rows):
        y = y0 + 0.45 + i * 0.37
        indent = 0.25 if i >= 2 else 0
        text(s, LEFT + indent, y, 3.3 - indent, 0.35, label, size=CAPTION_PT,
             color=INK if i < 2 else MUTED, bold=strong)
        text(s, LEFT + 3.35, y, 0.95, 0.35, val, size=CAPTION_PT, align=PP_ALIGN.RIGHT,
             color=ACCENT if strong else INK, bold=strong)
    hline(s, LEFT, y0 + 0.4, 4.3)
    text(s, LEFT, 5.57, 4.4, 0.9,
         "That needs real profit growth of 6.2% a year, against 3.3% from 1995 to 2025, "
         "starting from record profits in 2025.", size=CAPTION_PT)
    cx = 5.25
    text(s, cx, BODY_TOP, 7.4, CAPTION_H,
         "Real growth a year of US company profits, in each nine-year stretch since 1947",
         size=CAPTION_PT, bold=True)
    picture(s, "s4_profit_stretches", cx - 0.1, CHART_TOP, 7.6)
    source(s, "Source: team analysis of BEA national accounts, 1947 to 2025. Central case assumes $1.50 "
              "back for each $1 firms pay for AI.")


def slide_5(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    title(s, "No public source says which firms use AI, so we built one "
             "from 51,829 reports and 65 GB of earnings calls")
    # The left column uses Lecture 1's definition of big data, volume, velocity and variety,
    # so the class can match our data to the course's own terms.
    big_figure(s, LEFT, BODY_TOP + 0.05, 5.0, "1,764",
               "US firms worth at least $300M at the end of 2022, leaving out banks and utilities",
               fig_pt=40, words_pt=CAPTION_PT)
    vs = [
        ("Volume", "118.3 GB of SEC reports and a 65 GB table of licensed earnings calls"),
        ("Velocity", "New reports every quarter and new prices every day, which the pipeline "
                     "can fetch again"),
        ("Variety", "Reports, call transcripts, accounts, analysts' forecasts, bond and "
                    "debt-insurance prices, and public statistics, joined on firm and quarter"),
    ]
    for i, (v, words) in enumerate(vs):
        y = 3.08 + i * 1.12
        hline(s, LEFT, y - 0.12, 5.4)
        text(s, LEFT, y, 5.4, 1.0, [[(v, {"bold": True, "color": ACCENT})], words],
             size=CAPTION_PT, space_after=2)
    cx = 6.35
    text(s, cx, BODY_TOP, 6.3, CAPTION_H,
         "Share of study firms whose reports or calls show them using AI, "
         "counting each firm once a quarter", size=CAPTION_PT, bold=True)
    picture(s, "s5_adoption", cx, CHART_TOP, 6.0)
    text(s, cx, 5.95, 6.3, 0.6,
         "Using AI means AI runs in the firm's own operations or in a product "
         "customers can buy.", size=CAPTION_PT, color=MUTED)
    source(s, "Source: team analysis of SEC filings and licensed earnings-call transcripts (WRDS), "
              "labelled by language models.")


def slide_6(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    title(s, "Spark finds the AI text, two language models label it, and Airflow runs every step from one trigger")
    # Airflow spans the whole pipeline, so it is drawn as a rule above the five steps.
    text(s, LEFT, BODY_TOP + 0.02, CONTENT_W, 0.4,
         [[("Airflow 2.10.5", {"bold": True}), (" runs all 23 tasks in order from one trigger  ", {}),
           ("Course thrust 4: workflow and analytics pipeline", {"color": COURSE_BLUE, "bold": True})]],
         size=CAPTION_PT)
    hline(s, LEFT, BODY_TOP + 0.45, CONTENT_W, color=ACCENT, weight=1.5)
    # Each step leads with one number, so the eye can read the pipeline left to right
    # as five figures instead of five paragraphs. The detail line says what the number counts.
    n, gap = 5, 0.34
    w = (CONTENT_W - (n - 1) * gap) / n
    top, h = BODY_TOP + 0.65, 2.05
    # The last field names the course's "Course Main Thrust" (Lecture 1) a step uses, if any,
    # so the class sees where each part of the course appears in the project.
    steps = [
        ("Download", "51,829", "SEC reports, fetched by a Python downloader", ""),
        ("Store", "7.63 GB", "of Parquet in Cloud Storage, from 118.3 GB of HTML", ""),
        ("Find AI text", "14.7\u00a0min", "on 8 Spark workers, giving 61,888 AI passages",
         "Thrust 2: Spark"),
        ("Label", "109,419", "snippets, labelled by gpt-6-luna and Qwen3-8B",
         "Thrusts 6, 7: GPU, LLM"),
        ("Analyse", "52,054", "firm quarters, in BigQuery and a D3 explorer",
         "Thrust 5: visualisation"),
    ]
    for i, (head, fig, detail, thrust) in enumerate(steps):
        x = LEFT + i * (w + gap)
        rect(s, x, top, w, h, LIGHT, radius=0.12)
        text(s, x + 0.16, top + 0.14, w - 0.32, h - 0.28,
             [[(head, {"size": 15, "color": MUTED, "bold": True})],
              [(fig, {"size": 26, "bold": True, "color": INK})],
              [(detail, {"size": 14, "color": MUTED})]],
             space_after=3, line_spacing=1.05)
        if thrust:
            text(s, x + 0.16, top + h - 0.36, w - 0.2, 0.3, thrust, size=12, bold=True,
                 color=COURSE_BLUE)
        if i < n - 1:
            arrow(s, x + w + 0.04, top + h / 2, x + w + gap - 0.04, top + h / 2)
    # Licensed call text enters at the labelling step, on a machine we run ourselves.
    lx = LEFT + 3 * (w + gap)
    cy = top + h + 0.25
    node(s, lx, cy, w, 0.95, "Earnings calls", "Searched for AI on the WRDS server",
         fill=WHITE, line=GREY)
    arrow(s, lx + w / 2, cy, lx + w / 2, top + h + 0.04)
    text(s, lx + w + gap, cy + 0.05, w + 0.1, 0.9,
         "Licensed call text reaches only Qwen3-8B, which we run ourselves on vLLM.",
         size=14, color=MUTED)
    # The three measured results are the slide's point, so they get the accent colour.
    hy = cy + 1.08
    hline(s, LEFT, hy, CONTENT_W)
    facts = [
        ("2.03\u00d7", "as fast on 16 CPUs as on one 4-CPU machine, against an ideal of 4. "
                  "About a third of the job cannot be split."),
        ("32", "requests at once on one GPU with memory for about 3, since vLLM stores "
               "the shared guide only once"),
        ("1 h 22 min", "for the 16 tasks of the cloud run, all passing first time, with "
                       "results identical byte for byte"),
    ]
    fw = (CONTENT_W - 2 * 0.45) / 3
    for i, (fig, words) in enumerate(facts):
        x = LEFT + i * (fw + 0.45)
        text(s, x, hy + 0.15, fw, 0.5, fig, size=30, bold=True, color=ACCENT, line_spacing=1.0)
        text(s, x, hy + 0.67, fw, 0.65, words, size=14, color=INK)


def slide_7(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    title(s, "A language model labels AI use far better than keywords, "
             "81% right against 58%, but missed our kappa target")
    big_figure(s, LEFT, BODY_TOP + 0.05, 4.4, "81%",
               "of stages right for the language model, against 58% for a keyword rule",
               words_pt=BODY_PT)
    text(s, LEFT, 3.7, 4.3, 2.9,
         ["Its kappa, agreement beyond chance, is 0.61 against 0.08 for keywords, "
          "short of the 0.7 we set before the test.",
          "When the model says a firm is using AI it is right 43 times in 49, but it misses "
          "about a third of real users.",
          "The test used 250 SEC snippets, 50 a year from 2022 to 2026, labelled blind by a "
          "second model, Claude Fable 5.2."],
         size=CAPTION_PT, space_after=12)
    cx = 5.35
    text(s, cx, BODY_TOP, 7.3, CAPTION_H, "Agreement with the blind reference labels on 250 SEC snippets",
         size=CAPTION_PT, bold=True)
    picture(s, "s7_label_accuracy", cx, CHART_TOP - 0.2, 7.4)
    source(s, "Source: team blind test of gpt-6-luna and a keyword rule. Black lines show 95% intervals.")


def slide_8(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    title(s, "Since ChatGPT, margins where AI can help most rose 2.1 points more, "
             "not statistically significant (p = 0.16)")
    big_figure(s, LEFT, BODY_TOP + 0.05, 3.7, "+2.1",
               "points of margin for high-AI firms against low-AI firms, after paying for AI",
               words_pt=BODY_PT)
    text(s, LEFT, 3.7, 3.75, 2.8,
         ["The 95% range runs from \u22120.3 to +4.6. A gap this large would appear about 1 time in 6 "
          "even if AI had no effect.",
          "High-AI firms (563) are in the third of industries where a language model could do the most "
          "of their workers' tasks, and low-AI firms (588) in the third where it could do the least."],
         size=CAPTION_PT, space_after=12)
    cx = 4.7
    text(s, cx, BODY_TOP, 8.0, CAPTION_H,
         "Operating margin gap, high-AI minus low-AI firms, against their usual gap "
         "before ChatGPT, with its 95% range", size=CAPTION_PT, bold=True)
    picture(s, "s8_margin_gap", cx - 0.1, CHART_TOP - 0.1, 8.0)
    source(s, "Source: team analysis of Compustat quarterly accounts for 1,151 firms and job ratings "
              "from Eloundou et al. (2024).")


def slide_9(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    title(s, "Share, bond and debt-insurance prices show no measurable reaction "
             "when a builder spends more than analysts expected")
    big_figure(s, LEFT, BODY_TOP + 0.05, 4.3, "0 of 40",
               "estimates are significant at the 5% level, across share, bond and "
               "debt-insurance prices", words_pt=BODY_PT)
    text(s, LEFT, 3.7, 4.2, 2.9,
         ["A spending surprise is how far a builder's reported capital spending is above "
          "analysts' average forecast, as a share of that forecast.",
          "We tested 310 share-price, 246 bond and 195 debt-insurance events, from the day "
          "before to the day after. Moderate reactions cannot be ruled out."],
         size=CAPTION_PT, space_after=12)
    cx = 5.3
    text(s, cx, BODY_TOP, 7.4, CAPTION_H,
         "Price move per 10 points of spending surprise, our estimate and its 95% range",
         size=CAPTION_PT, bold=True)
    picture(s, "s9_reactions", cx - 0.05, CHART_TOP, 7.4)
    source(s, "Source: team analysis of share prices, bond trades (TRACE), debt-insurance quotes (Markit) "
              "and analysts' forecasts, 2023 to 2026.")


def slide_10(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    title(s, "AI spending is not visibly paying off yet, and it rests on US firms "
             "earning enough to keep paying the labs and builders")
    findings = [
        ("Share prices", "AI must make US firms 28% more profitable by 2035, "
                         "a pace seen in 2 of 70 past stretches."),
        ("Customers", "Margins where AI can help most rose 2.1 points more, "
                      "not statistically significant."),
        ("Markets", "No measurable price reaction to surprise spending in the events we tested."),
    ]
    for i, (label, words) in enumerate(findings):
        y = BODY_TOP + 0.1 + i * 1.3
        if i:
            hline(s, LEFT, y - 0.17, 5.85)
        text(s, LEFT, y, 5.85, 1.1,
             [[(label, {"bold": True, "color": ACCENT})], words], size=BODY_PT, space_after=2)
    # The chain of payments the payoff depends on, left to right.
    cx, cw = 6.85, CONTENT_W - (6.85 - LEFT)
    text(s, cx, BODY_TOP + 0.1, cw, 0.4, "Who pays whom for AI", size=CAPTION_PT, bold=True)
    bw, bgap, by, bh = 1.45, 0.74, 2.65, 1.0
    chain = ["US firms", "AI labs such as OpenAI", "The five builders"]
    for i, name in enumerate(chain):
        x = cx + i * (bw + bgap)
        fill = ACCENT if i == 1 else LIGHT
        rect(s, x, by, bw, bh, fill, radius=0.12)
        text(s, x + 0.1, by, bw - 0.2, bh, name, size=CAPTION_PT, bold=True,
             color=WHITE if i == 1 else INK, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
        if i < 2:
            arrow(s, x + bw + 0.04, by + bh / 2, x + bw + bgap - 0.04, by + bh / 2)
    # Arrow labels sit above each arrow, centred in the gap, so each names its own payment.
    for i, label in enumerate(["pay for\nAI", "pay for\ncompute"]):
        gx = cx + bw + i * (bw + bgap)
        text(s, gx - 0.1, by - 0.55, bgap + 0.2, 0.5, label.split("\n"), size=14, color=MUTED,
             align=PP_ALIGN.CENTER, line_spacing=1.0)
    text(s, cx, 4.0, cw, 1.6,
         "The middle link already shows strain. OpenAI's yearly revenue pace stayed flat at about "
         "$50bn from September to November 2026, while it has committed to buy about $750bn of "
         "compute by the end of the decade.", size=BODY_PT)
    source(s, "Sources: team analysis; Wall Street Journal, 3 Dec 2026, for OpenAI's revenue and "
              "compute commitments.")


def main() -> None:
    prs = Presentation()
    prs.slide_width = Inches(SLIDE_W)
    prs.slide_height = Inches(SLIDE_H)
    for build in (slide_1, slide_2, slide_3, slide_4, slide_5,
                  slide_6, slide_7, slide_8, slide_9, slide_10):
        build(prs)
        course_frame(prs.slides[-1], len(prs.slides))
    prs.save(OUT)
    print(f"Saved {OUT}")


if __name__ == "__main__":
    main()
