"""Build the v3 talk deck (10 slides, 16:9) for the EECS E6893 final presentation.

Run from the repository root, after the charts:
    .venv/bin/python slides/v3/make_charts_v3.py
    .venv/bin/python slides/v3/build_deck_v3.py

Output is slides/v3/ai-capex-payoff-slides-v3.pptx. Every number on the slides
comes from paper/main.tex, the pipeline code and settings (dags/, config/), or
the public aggregate tables in results/.

v3 keeps the v2 design and tells the story in the order of the course's
grading points (Lecture 11, slide 2): goal and novelty, data, system,
technology, then the results the process produced. One slide each covers the
Airflow pipeline, Spark, the language models, the label test and the three
analytics methods; the answers take one slide, and the last slide says what
the tools taught us and what comes next.

Course terms (Spark DataFrame, UDF, partitions, prompt engineering, context
window, LLM-as-a-judge and so on) are written inside the sentences that use
them and drawn in the lectures' blue, so the class can see where each part of
the course shows up. They are marked in the slide text as [[term]].

The drawing helpers, grid, type scale and colours are imported from the v2 build
script, so the two decks cannot drift apart in style.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

from pptx import Presentation
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches

HERE = Path(__file__).resolve().parent
OUT = HERE / "ai-capex-payoff-slides-v3.pptx"

# Load the v2 build script as a module and point its chart folder at the v3 charts.
_spec = importlib.util.spec_from_file_location("deck_v2", HERE.parent / "v2" / "build_deck_v2.py")
v2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(v2)
v2.CHARTS = HERE / "charts"

# Helpers and tokens, under the same names the v2 slide code uses.
text, title, source, picture = v2.text, v2.title, v2.source, v2.picture
rect, hline, arrow, big_figure, course_frame = v2.rect, v2.hline, v2.arrow, v2.big_figure, v2.course_frame
INK, MUTED, GREY, LIGHT, ACCENT, WHITE, COURSE_BLUE = (
    v2.INK, v2.MUTED, v2.GREY, v2.LIGHT, v2.ACCENT, v2.WHITE, v2.COURSE_BLUE)
LEFT, CONTENT_W, BODY_TOP, CHART_TOP, CAPTION_H = v2.LEFT, v2.CONTENT_W, v2.BODY_TOP, v2.CHART_TOP, v2.CAPTION_H
COVER_PT, BODY_PT, CAPTION_PT = v2.COVER_PT, v2.BODY_PT, v2.CAPTION_PT
TITLE_FONT = v2.TITLE_FONT
SMALL_PT = 14

COURSE_TERM = re.compile(r"\[\[(.+?)\]\]")


def rich(words: str, **base) -> list:
    """Split a sentence into runs, drawing each [[course term]] bold in the lectures' blue.

    `base` sets the style of the plain runs (for example a colour), so one sentence
    can mix plain words and course terms without spelling out every run by hand.
    """
    runs, last = [], 0
    for m in COURSE_TERM.finditer(words):
        if m.start() > last:
            runs.append((words[last:m.start()], dict(base)))
        runs.append((m.group(1), {**base, "bold": True, "color": COURSE_BLUE}))
        last = m.end()
    if last < len(words):
        runs.append((words[last:], dict(base)))
    return runs


def points(slide, x, y, w, h, items, size=SMALL_PT, gap=10):
    """A stack of points, each a bold lead-in and one or two sentences, read top to bottom."""
    paras = [[(lead + " ", {"bold": True})] + rich(words) for lead, words in items]
    text(slide, x, y, w, h, paras, size=size, space_after=gap)


def tag(slide, x, y, w, words):
    """The lecture that teaches the tool a slide or step uses, in the lectures' blue."""
    text(slide, x, y, w, 0.3, words, size=13, bold=True, color=COURSE_BLUE)


# ---- The ten slides --------------------------------------------------------

def slide_1(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    rect(s, LEFT, 2.05, 0.9, 0.07, COURSE_BLUE)
    text(s, LEFT, 2.35, 11.0, 1.4,
         "Is the AI data-centre spending of America's biggest tech firms paying off?",
         size=COVER_PT, bold=True, line_spacing=1.0, color=COURSE_BLUE, font=TITLE_FONT)
    text(s, LEFT, 3.72, 11.0, 0.9,
         "A big-data pipeline over 118 GB of SEC reports, 65 GB of earnings calls "
         "and company accounts back to 1980", size=22, color=MUTED)
    text(s, LEFT, 5.45, 10.8, 1.0,
         [[("Jian Yang Lim, Vy Dang and William Deng", {"bold": True})],
          "EECS E6893 Big Data Analytics, Columbia University, 11 December 2026"],
         size=BODY_PT, space_after=4)


def slide_2(prs):
    """Goal and novelty: each question, the data it needs and the method that answers it."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    title(s, "Our three questions about the builders' AI spending need different data and methods")
    text(s, LEFT, BODY_TOP, CONTENT_W, 0.5,
         "The five builders are Microsoft, Alphabet, Amazon, Meta and Oracle, "
         "which build the most AI data centres.", size=BODY_PT, color=MUTED)
    cols = [
        ("How much AI revenue do their share prices assume?",
         "Share prices, and the yearly sales of every US listed firm since 1980",
         "Work back from share prices to the AI revenue they need (a reverse discounted "
         "cash flow), then count how often past firms grew that fast."),
        ("Are firms that can use AI earning higher margins?",
         "51,829 SEC reports, 65 GB of earnings calls and accounts of 1,764 firms",
         "[[Spark]] finds the AI text and two [[LLMs]] label it. A difference-in-differences "
         "regression then compares firms before and after ChatGPT."),
        ("Do prices react to surprise AI spending?",
         "Share, bond and debt-insurance prices, and analysts' forecasts, 2023 to 2026",
         "An event study measures how prices move in the two days around each "
         "spending announcement."),
    ]
    col_w, gutter = 3.71, 0.45
    for i, (q, data, method) in enumerate(cols):
        x = LEFT + i * (col_w + gutter)
        rect(s, x, 2.35, 0.6, 0.06, ACCENT)
        text(s, x, 2.55, col_w, 0.85, q, size=19, bold=True, line_spacing=1.02)
        text(s, x, 3.45, col_w, 1.05, [[("Data", {"bold": True, "color": MUTED})], data],
             size=15, space_after=2)
        text(s, x, 4.7, col_w, 1.45, [[("Method", {"bold": True, "color": MUTED})], rich(method)],
             size=15, space_after=2)
    hline(s, LEFT, 6.2, CONTENT_W)
    text(s, LEFT, 6.32, CONTENT_W, 0.4,
         [[("New in this work. ", {"bold": True, "color": ACCENT}),
           ("A quarterly dataset of which US firms use AI, and a link from the revenue share prices "
            "need to the profit customers must earn.", {})]],
         size=CAPTION_PT)


def slide_3(prs):
    """Data: the three Vs, existing data and the new dataset, and what made the data hard to get."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    title(s, "Our data is big in volume, velocity and variety, and we built one new dataset from it")
    vs = [
        ("Volume", "118.3 GB of SEC reports, kept as 7.63 GB of Parquet, and a 65 GB table "
                   "of earnings calls"),
        ("Velocity", "New reports every quarter and new prices every day, which the pipeline "
                     "can fetch again"),
        ("Variety", "Text, accounts, forecasts, bond and debt-insurance prices and statistics, "
                    "joined by firm and quarter"),
    ]
    vw = 5.3
    for i, (v, words) in enumerate(vs):
        y = BODY_TOP + 0.05 + i * 0.98
        if i:
            hline(s, LEFT, y - 0.1, vw)
        text(s, LEFT, y, vw, 0.95, [[(v, {"bold": True, "color": ACCENT, "size": 18})], rich(words)],
             size=SMALL_PT, space_after=2)
    # Right column: existing data, grouped by who controls it, then the dataset we made.
    cx, cw = 6.45, CONTENT_W - (6.45 - LEFT)
    text(s, cx, BODY_TOP + 0.05, cw, 0.3, "Existing data", size=CAPTION_PT, bold=True)
    hline(s, cx, BODY_TOP + 0.4, cw)
    text(s, cx, BODY_TOP + 0.5, cw, 1.55, [
        [("Licensed, through WRDS. ", {"bold": True}),
         ("Company accounts, earnings calls, analysts' forecasts, bond trades and "
          "debt-insurance prices", {})],
        [("Public. ", {"bold": True}),
         ("51,829 SEC reports from 2019 to 2026, US national accounts from 1947 and job counts "
          "by industry", {})],
    ], size=SMALL_PT, space_after=6)
    text(s, cx, BODY_TOP + 2.1, cw, 0.3, "New dataset", size=CAPTION_PT, bold=True, color=ACCENT)
    hline(s, cx, BODY_TOP + 2.45, cw)
    text(s, cx, BODY_TOP + 2.55, cw, 0.7,
         "How far each of 1,764 US firms has got with AI in each quarter, which no public "
         "source records", size=SMALL_PT)
    # What made the data hard to get, which the grading points ask about.
    by = 4.75
    rect(s, LEFT, by, CONTENT_W, 1.8, LIGHT, radius=0.12)
    text(s, LEFT + 0.25, by + 0.15, 4, 0.3, "What made the data hard to get", size=CAPTION_PT, bold=True)
    hard = [
        ("Rate limit.", "The SEC allows 10 requests a second, so 8 download threads share that "
                        "limit across 51,829 reports."),
        ("Size.", "The 65 GB call table is too big to download, so we search it for AI words on "
                  "the WRDS server and pull only the matching turns, in 94 monthly files."),
        ("Licence.", "Call text must never reach a hosted model, and every public row must cover "
                     "at least 5 firms, which is our [[data governance]] rule."),
    ]
    hw = (CONTENT_W - 0.5 - 2 * 0.35) / 3
    for i, (lead, words) in enumerate(hard):
        x = LEFT + 0.25 + i * (hw + 0.35)
        text(s, x, by + 0.55, hw, 1.2, [[(lead + " ", {"bold": True})] + rich(words)], size=SMALL_PT)


def slide_4(prs):
    """System: the Airflow DAG over the five steps, and how the DAG is run."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    title(s, "Airflow runs every step in order, from downloading reports to publishing the result tables")
    text(s, LEFT, BODY_TOP + 0.02, CONTENT_W, 0.4,
         [[("Airflow 2.10.5", {"bold": True}),
           (" runs 23 tasks in order, each a ", {}), ("BashOperator", {"bold": True, "color": COURSE_BLUE}),
           (" running one script  ", {}),
           ("Lecture 4 (workflow)", {"color": COURSE_BLUE, "bold": True})]],
         size=CAPTION_PT)
    hline(s, LEFT, BODY_TOP + 0.45, CONTENT_W, color=ACCENT, weight=1.5)
    n, gap = 5, 0.34
    w = (CONTENT_W - (n - 1) * gap) / n
    top, h = BODY_TOP + 0.65, 2.05
    steps = [
        ("Download", "51,829", "SEC reports, fetched by a Python downloader", ""),
        ("Store", "7.63 GB", "of Parquet in Cloud Storage, from 118.3 GB of HTML", ""),
        ("Find AI text", "14.7 min", "on 8 Spark workers, giving 61,888 AI passages",
         "Lectures 1, 2 (Spark)"),
        ("Label", "109,419", "snippets, labelled by gpt-6-luna and Qwen3-8B",
         "Lectures 7 to 9 (LLM)"),
        ("Publish", "23 tables", "in BigQuery, plus a D3 explorer",
         "Lectures 5, 6 (D3)"),
    ]
    for i, (head, fig, detail, link) in enumerate(steps):
        x = LEFT + i * (w + gap)
        rect(s, x, top, w, h, LIGHT, radius=0.12)
        text(s, x + 0.16, top + 0.14, w - 0.32, h - 0.28,
             [[(head, {"size": 15, "color": MUTED, "bold": True})],
              [(fig, {"size": 26, "bold": True, "color": INK})],
              [(detail, {"size": 14, "color": MUTED})]],
             space_after=3, line_spacing=1.05)
        if link:
            text(s, x + 0.16, top + h - 0.36, w - 0.2, 0.3, link, size=12, bold=True, color=COURSE_BLUE)
        if i < n - 1:
            arrow(s, x + w + 0.04, top + h / 2, x + w + gap - 0.04, top + h / 2)
    # Licensed call text enters at the labelling step, on a machine we run ourselves.
    # The detail line is 11 pt, as hand-tuned in the v2 deck.
    lx = LEFT + 3 * (w + gap)
    cy = 4.6
    rect(s, lx, cy, w, 0.92, WHITE, line=GREY, radius=0.12)
    text(s, lx + 0.16, cy + 0.12, w - 0.32, 0.7,
         [[("Earnings calls", {"bold": True, "size": 17})],
          [("Searched for AI on the WRDS server", {"size": 11, "color": MUTED})]], space_after=3)
    arrow(s, lx + w / 2, cy, lx + w / 2, top + h + 0.04)
    text(s, LEFT, cy + 0.05, lx - LEFT - 0.3, 0.8,
         "Call text goes only to Qwen3-8B, which runs on our own GPU, so licensed text "
         "never reaches a hosted model.", size=14, color=MUTED, align=PP_ALIGN.RIGHT)
    # How the DAG is run, in three facts.
    hy = 5.67
    hline(s, LEFT, hy, CONTENT_W)
    facts = [
        ("Manual trigger", "The DAG never runs on a schedule, since each WRDS login needs a Duo "
                           "approval on a phone."),
        ("Retries", "The Spark task retries once on a fresh Dataproc cluster, and a waiting task "
                    "checks until the Colab call labels arrive."),
        ("1 h 22 min", "The cloud run's 16 tasks all passed first time, and every result file "
                       "came out byte for byte the same."),
    ]
    fw = (CONTENT_W - 2 * 0.45) / 3
    for i, (fig, words) in enumerate(facts):
        x = LEFT + i * (fw + 0.45)
        text(s, x, hy + 0.1, fw, 0.4, fig, size=20, bold=True, color=ACCENT, line_spacing=1.0)
        text(s, x, hy + 0.47, fw, 0.55, words, size=13, color=INK)


def slide_5(prs):
    """Technology: how the Spark job works, and what the scaling test showed."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    title(s, "Spark on 8 cloud workers found the AI text in 51,829 reports in 14.7 minutes, but 16 CPUs ran only 2\u00d7 as fast as 4")
    tag(s, LEFT, BODY_TOP, 5.0, "Lectures 1 and 2 (Spark), run on Google Dataproc")
    points(s, LEFT, BODY_TOP + 0.4, 5.1, 2.9, [
        ("Find.", "Each report is a row of a [[Spark DataFrame]]. A Python UDF (user-defined "
                  "function) strips its HTML and keeps the paragraphs that mention AI, with one "
                  "paragraph either side."),
        ("Balance.", "We [[repartition]] the reports into 400 tasks, so large and small reports "
                     "even out across the 8 workers."),
        ("Recover.", "Dataproc stopped 6 of 23 worker processes for using too much memory, and "
                     "Spark re-ran their tasks on its own."),
    ])
    hline(s, LEFT, 4.72, 5.1)
    big_figure(s, LEFT, 4.85, 5.1, "About a third",
               "of the run time cannot be split across CPUs, since listing and reading files and "
               "starting the job stay the same (Amdahl's law, serial share 0.32)",
               fig_pt=30, words_pt=SMALL_PT, gap=0.04)
    cx = 6.2
    text(s, cx, BODY_TOP, 6.5, CAPTION_H,
         [rich("Speed-up when [[scaling out]] from one 4-CPU machine, on the 2024 reports "
               "(0.91 GB), mean of two runs")],
         size=CAPTION_PT, bold=True)
    picture(s, "v3_spark_scaling", cx, CHART_TOP, 6.6)
    source(s, "Source: team runs on Dataproc. Cost per GB, at list prices, rose from $0.042 on one "
              "machine to $0.081 on 8 workers.")


def slide_6(prs):
    """Technology: how the two language models are prompted, routed, cached and served."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    title(s, "Qwen3-8B on our own GPU labelled the licensed call text, and OpenAI's API labelled the public text")
    tag(s, LEFT, BODY_TOP, 5.2, "Lectures 7 (GPU), 8 (LLM) and 9 (LLM system design)")
    points(s, LEFT, BODY_TOP + 0.4, 5.25, 4.6, [
        ("Prompt.", "With [[prompt engineering]], each request sends our written guide, worked "
                    "examples of hard cases and one snippet, about 5,300 [[tokens]]. The model "
                    "answers in JSON with the stage of AI use and an evidence sentence."),
        ("Route.", "A [[model router]] sends public SEC text (57,407 snippets) to gpt-6-luna "
                   "through OpenAI, and licensed call text (52,012) only to Qwen3-8B on a Colab "
                   "L4 GPU, at [[temperature]] 0 so its labels repeat."),
        ("Cache.", "93% of OpenAI input tokens came from its [[prompt cache]], so the whole "
                   "OpenAI bill was $12.82."),
        ("Serve.", "The L4's [[GPU memory]] had room for 26,112 tokens, about 3 requests at the "
                   "8,192-token [[context window]]. vLLM still ran 32 at once, because it stores "
                   "the guide that starts every request only once."),
    ], gap=8)
    cx = 6.2
    text(s, cx, BODY_TOP, 6.45, CAPTION_H,
         "Speed and cost of the three setups we ran (each labelled different text, "
         "so this is not a ranking)", size=CAPTION_PT, bold=True)
    picture(s, "v3_llm_runs", cx - 0.3, CHART_TOP + 0.05, 6.8)
    text(s, cx, 5.5, 6.45, 0.9,
         [rich("The Batch API costs half, but OpenAI's 20-million-token queue limit forced "
               "small batches of 4 to 10 hours each, so we sent live requests, 7 at a time.",
               color=MUTED)],
         size=SMALL_PT)
    source(s, "Source: team label runs. Cost per 1,000 snippets at list prices, "
              "in Colab compute units for the GPU.")


def slide_7(prs):
    """Technology: the blind test of the labels, and the dataset they produce."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    title(s, "Against a stronger LLM's labels, our model got 81% of snippets right and keywords got 58%")
    big_figure(s, LEFT, BODY_TOP + 0.05, 5.0, "81%",
               "of 250 test snippets labelled right by gpt-6-luna, against 58% for a keyword rule",
               words_pt=CAPTION_PT)
    points(s, LEFT, 3.55, 5.1, 3.0, [
        ("Judge.", "With [[LLM-as-a-judge]], Claude Fable 5.2 labelled the 250 snippets blind, "
                   "from the guide and the text only. We kept these snippets out of prompt design."),
        ("Score.", "Kappa, agreement beyond chance, is 0.61 for the model and 0.08 for keywords, "
                   "short of the 0.7 we set in advance."),
        ("Check.", "To catch [[hallucinations]], we look for each label's evidence sentence in its "
                   "snippet. It is there word for word in 99.2% of SEC labels and 92.6% of call labels."),
    ], gap=8)
    cx = 6.35
    text(s, cx, BODY_TOP, 6.3, CAPTION_H,
         "The new dataset. Share of study firms whose reports or calls show them using AI, "
         "counting each firm once a quarter", size=CAPTION_PT, bold=True)
    picture(s, "s5_adoption", cx, CHART_TOP + 0.05, 6.0)
    text(s, cx, 5.9, 6.3, 0.7,
         "Using AI means AI runs in the firm's own operations or in a product "
         "customers can buy.", size=SMALL_PT, color=MUTED)
    source(s, "Source: team blind test on SEC snippets; SEC filings and licensed earnings calls (WRDS).")


def slide_8(prs):
    """Technology: the three analytics methods, each shown by its equation and its output."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    title(s, "The answers come from one valuation model and two linear regressions")
    cols = [
        ("Share prices", "Reverse discounted cash flow", "v3_method_dcf",
         "g is AI revenue's yearly growth and f its cash-flow margin. SciPy finds the g that "
         "makes AI worth the $7.6tn to $8.1tn share prices added."),
        ("Customers", "Difference-in-differences", "v3_method_did",
         "H marks high-AI firms, and \u03b1 and \u03bb take out each firm's usual margin and "
         "each quarter's shocks. Fitted in pyfixest on 1,151 firms."),
        ("Markets", "Event study", "v3_method_event",
         "\u0394p is the price move over the days around an announcement, and s is spending "
         "above analysts' forecast. Every range crosses 0."),
    ]
    col_w, gutter = 3.71, 0.45
    for i, (label, method, chart, words) in enumerate(cols):
        x = LEFT + i * (col_w + gutter)
        text(s, x, BODY_TOP + 0.02, col_w, 0.3, label, size=CAPTION_PT, bold=True, color=MUTED)
        text(s, x, BODY_TOP + 0.32, col_w, 0.4, method, size=18, bold=True, color=ACCENT)
        picture(s, chart, x - 0.04, BODY_TOP + 0.82, col_w + 0.04)
        text(s, x, 5.74, col_w, 0.85, words, size=13, color=INK)
    source(s, "Source: team analysis; equations from the paper's Methods section. Ranges are 95% intervals.")


def slide_9(prs):
    """Results: the three answers on one slide."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    title(s, "None of the three tests shows the AI spending paying off yet")
    cols = [
        ("Share prices", "$3.2tn",
         "of AI revenue a year by 2035 is what the builders' share prices need, in the "
         "central case.",
         "To pay for it, US firms must be 28% more profitable in 2035 than they would otherwise "
         "be. Only 2 of 70 nine-year stretches since 1947 grew profits that fast, both just "
         "after a fall in profits."),
        ("Customers", "+2.1 points",
         "is how much more margins rose since ChatGPT at 563 high-AI firms than at 588 "
         "low-AI ones.",
         "With p = 0.16, a gap this size would turn up about 1 time in 6 even if AI made "
         "no difference."),
        ("Markets", "0 of 40",
         "price-reaction estimates are significant at the 5% level.",
         "Across 310 share-price, 246 bond and 195 debt-insurance events, prices show no "
         "measurable reaction to surprise spending."),
    ]
    col_w, gutter = 3.71, 0.45
    for i, (label, fig, lead, more) in enumerate(cols):
        x = LEFT + i * (col_w + gutter)
        text(s, x, BODY_TOP + 0.05, col_w, 0.3, label, size=CAPTION_PT, bold=True, color=MUTED)
        big_figure(s, x, BODY_TOP + 0.4, col_w, fig, lead, fig_pt=40, words_pt=CAPTION_PT, gap=0.04)
        hline(s, x, 3.95, col_w)
        text(s, x, 4.1, col_w, 1.5, more, size=SMALL_PT)
    rect(s, LEFT, 5.6, CONTENT_W, 0.85, LIGHT, radius=0.12)
    text(s, LEFT + 0.3, 5.6, CONTENT_W - 0.6, 0.85,
         "The spending pays off only if US firms earn enough from AI to keep paying the AI labs, "
         "which in turn pay the builders.", size=BODY_PT, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    source(s, "Source: team analysis of Compustat, BEA, TRACE, Markit and IBES data.")


def slide_10(prs):
    """What the tools taught us, and what we would do next."""
    s = prs.slides.add_slide(prs.slide_layouts[6])
    title(s, "What we learned about each tool, and what we would do next")
    colw = 6.9
    lessons = [
        ("Spark", "Scaling out to 4 times the CPUs gave 2.03 times the speed, because a third of "
                  "the run cannot be split."),
        ("LLM labelling", "A written guide beat keywords, kappa 0.61 against 0.08, but missed our "
                          "0.7 target."),
        ("GPU serving", "vLLM ran 32 requests at once on one L4 by storing the shared guide once, "
                        "at $0.03 per 1,000 snippets."),
        ("Airflow", "One manual trigger reruns everything, and a rerun gave byte-identical "
                    "results, though the Colab labelling step still runs by hand."),
    ]
    for i, (label, words) in enumerate(lessons):
        y = BODY_TOP + 0.1 + i * 1.12
        if i:
            hline(s, LEFT, y - 0.13, colw)
        text(s, LEFT, y, colw, 1.0, [[(label, {"bold": True, "color": COURSE_BLUE})], words],
             size=CAPTION_PT, space_after=2)
    rx = LEFT + colw + 0.55
    rw = CONTENT_W - colw - 0.55
    rect(s, rx, BODY_TOP + 0.05, rw, 2.85, LIGHT, radius=0.12)
    text(s, rx + 0.25, BODY_TOP + 0.2, rw - 0.5, 0.35, "Next", size=CAPTION_PT, bold=True)
    text(s, rx + 0.25, BODY_TOP + 0.65, rw - 0.5, 3.8, [
        "Rerun the margin test each quarter. The low end of its 95% range is −0.3 points, "
        "and once it rises above 0 customers are visibly gaining.",
        "Test the call labels blind, as we did for SEC labels.",
        "Rerun the market test on later quarters, as more spending surprises come in.",
    ], size=SMALL_PT, space_after=12)
    source(s, "Source: team runs and the paper's results.")


def main() -> None:
    prs = Presentation()
    prs.slide_width = Inches(v2.SLIDE_W)
    prs.slide_height = Inches(v2.SLIDE_H)
    for build in (slide_1, slide_2, slide_3, slide_4, slide_5,
                  slide_6, slide_7, slide_8, slide_9, slide_10):
        build(prs)
        course_frame(prs.slides[-1], len(prs.slides))
    prs.save(OUT)
    print(f"Saved {OUT}")


if __name__ == "__main__":
    main()
