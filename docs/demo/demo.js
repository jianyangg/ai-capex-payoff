// Draws and steps through the pipeline replay (docs/demo/index.html).
//
// How the page works. The replay is a fixed list of "beats" (see BEATS). A
// beat is one thing the presenter says: it names the step it belongs to, the
// stage box that is lit, the drawing ("scene") that is shown and one caption
// sentence. `current` is the number of the beat on screen. Every key press
// only changes `current` and calls show(), which puts the whole page into
// that beat's final state at once. Because the page is always rebuilt from
// one number, pressing keys quickly, going backwards or jumping to a step
// can never leave a half-finished drawing behind.
//
// What moves. Five things play as a short replay when a beat is entered
// going forward: the scan down the call table inside WRDS (step 1), the
// followed report opening out of its dot and the scan line down it (step 2),
// the chart drawing left to right and the snippet card flying into it
// (step 5), and the answer arriving in order on the last beat. Each is started after the final state
// is already in place and is only a way of arriving there, so cancelling one
// (cancelMotion) leaves the page correct. The lit stage box slides along the
// rail on every beat (placeLit); it is a CSS transition, so it retargets. Nothing here
// pretends to compute: the top right corner says on every step that this is
// a replay of the recorded run.
//
// What is live. Two rules of the real pipeline run in the browser on the
// passages shown: the Spark job's pattern for AI terms and the keyword rule.
// data.js carries their patterns, copied from the Python source by
// build_demo.py, together with what Python found in each passage. The page
// compares its own result with Python's when it loads and shows an error if
// they differ (see checkLiveRules).
//
// No result is worked out here. Every figure is looked up in data.js, and a
// missing one stops the page with a message instead of showing a default.
"use strict";

const DATA = window.DEMO_DATA;
const errorBox = document.getElementById("load-error");
function fail(message) {
  // Say so on the page: a blank page in front of an audience explains nothing.
  errorBox.textContent = message;
  errorBox.style.display = "block";
  throw new Error(message);
}
if (!window.d3 || !DATA) {
  fail("This page could not load " + (window.d3 ? "data.js" : "the D3 library in ../explorer/vendor/") +
    ". Run `python -m src.charts.build_demo` and keep docs/demo/ and docs/explorer/vendor/ where they are.");
}

// ------------------------------------------------------------------ helpers
const $ = (id) => document.getElementById(id);
const rootStyle = getComputedStyle(document.documentElement);
// Colours are read from the CSS names at the top of index.html, so the
// drawings and the page share one palette. A missing name stops the page.
function token(name) {
  const value = rootStyle.getPropertyValue(name).trim();
  if (!value) fail(`index.html does not define the colour ${name}`);
  return value;
}
const CONTEXT = token("--context");
const CONTEXT_STRONG = token("--context-strong");
const TEXT = token("--text");
const NAVY = token("--stage-using");
// One rem in pixels: the page's sizes are in rem and grow with the window.
const remPx = () => parseFloat(getComputedStyle(document.documentElement).fontSize);
// The house curves from index.html, for animations started from here.
const EASE_OUT = token("--ease-out");
const EASE_IN_OUT = token("--ease-in-out");

// The viewer's "reduce motion" setting. Checked each time something would
// move, so switching the setting while the page is open is respected.
const calm = window.matchMedia("(prefers-reduced-motion: reduce)");

const whole = d3.format(",");
const oneDecimal = d3.format(".1f");
const percent = (share) => oneDecimal(share * 100) + "%";
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
// "2021-02-25" becomes "25 Feb 2021".
function plainDate(iso) {
  const [year, month, day] = iso.split("-").map(Number);
  return `${day} ${MONTHS[month - 1]} ${year}`;
}
// "2021-02-25" becomes "2021Q1", the calendar quarter the report was filed in.
function quarterOf(iso) {
  const [year, month] = iso.split("-").map(Number);
  return `${year}Q${Math.ceil(month / 3)}`;
}
const spacedQuarter = (quarter) => quarter.replace("Q", " Q"); // "2021Q1" becomes "2021 Q1"
// A task time as people say it: "19.3 min" from a minute and a half up, "45 s" below.
function taskTime(seconds) {
  return seconds >= 90 ? oneDecimal(seconds / 60) + " min" : Math.round(seconds) + " s";
}
// 4,907 seconds becomes "1 h 22 min".
function hoursMinutes(seconds) {
  const minutes = Math.round(seconds / 60);
  return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}
// A signed number with a real minus sign, e.g. "+2.1" or "−0.3".
const signed = (value) => (value < 0 ? "−" : "+") + oneDecimal(Math.abs(value));

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", "#" + name);
  svg.appendChild(use);
  return svg;
}
// Look one record up by a field. Zero or several matches stop the page.
function one(list, field, value, what) {
  const found = list.filter((item) => item[field] === value);
  if (found.length !== 1) fail(`data.js has ${found.length} ${what} with ${field} = ${value}, expected one`);
  return found[0];
}
const stageOf = (id) => one(DATA.stages, "id", id, "stages");
const exampleOf = (id) => one(DATA.examples, "id", id, "examples");

// The four AI stages in plain words, as the explorer names them.
const STAGE_WORDS = {
  none: { name: "No AI", colour: token("--stage-none"), what: "Nothing in the text is about artificial intelligence." },
  talks: { name: "Talks", colour: token("--stage-talks"), what: "The text mentions AI as a trend, a risk or a plan, with nothing concrete yet." },
  testing: { name: "Testing", colour: token("--stage-testing"), what: "The company is running an AI pilot or trial, or has an AI product not yet on sale." },
  using: { name: "Using", colour: NAVY, what: "The company uses AI in its operations or in a product on sale." },
};
// "for its products", not "in a product it sells": a testing label can
// go with a product use, and "sells" would clash with testing's "not yet on sale".
const USE_WORDS = { internal: "in its own operations", product: "for its products", both: "in its operations and its products", na: "" };

// ------------------------------------------------- the two rules, run live
// Each pattern arrives as text plus flags and is compiled by the browser.
// "g" is added so that every match is found, not only the first.
const compile = (rule) => new RegExp(rule.source, rule.flags + "g");
const AI_PATTERNS = DATA.rules.ai_terms.map(compile);
const KEYWORD_RULES = DATA.rules.keyword_rule.map((rule) => ({ stage: rule.stage, words: compile(rule) }));

function allMatches(pattern, text, extra) {
  return Array.from(text.matchAll(pattern), (match) => ({ start: match.index, end: match.index + match[0].length, text: match[0], ...extra }));
}
// Every AI term the Spark job's two patterns find, in reading order.
function aiTerms(text) {
  return AI_PATTERNS.flatMap((pattern) => allMatches(pattern, text)).sort((a, b) => a.start - b.start);
}
// Every word of the keyword rule found in the text, with the stage its rule gives.
function keywordWords(text) {
  return KEYWORD_RULES.flatMap((rule) => allMatches(rule.words, text, { stage: rule.stage })).sort((a, b) => a.start - b.start);
}
// The keyword rule itself: the first rule whose words appear decides, else the default stage.
function keywordStage(text) {
  for (const rule of KEYWORD_RULES) {
    rule.words.lastIndex = 0;
    if (rule.words.test(text)) return rule.stage;
  }
  return DATA.rules.default_stage;
}
// What the browser found in each passage, kept for drawing.
const LIVE = {};
function checkLiveRules() {
  const same = (ours, theirs) => JSON.stringify(ours) === JSON.stringify(theirs);
  for (const example of DATA.examples) {
    const live = { ai: aiTerms(example.passage), words: keywordWords(example.passage), stage: keywordStage(example.passage) };
    if (!same(live.ai, example.ai_terms) || !same(live.words, example.keyword_words) || live.stage !== example.keyword_stage) {
      fail(`This browser reads the pipeline's patterns differently from Python on the ${example.company} passage, ` +
        "so the live highlights would be wrong. Open the page in a current Chrome, Edge, Firefox or Safari.");
    }
    LIVE[example.id] = live;
  }
}
checkLiveRules();

// ------------------------------------------------------------------ the beats
const FACTS = DATA.facts;
const RUN = DATA.run;
const MAIN = exampleOf("main");
const STEP_TITLES = ["Where the data comes from", "What goes in", "Spark finds the AI passages", "The model labels it", "Labelling the licensed calls",
  "Labels joined by company and quarter", "What comes out", "Proof that it reruns"];
const lastStep = STEP_TITLES.length - 1;
const runDate = plainDate(FACTS.run_date);
// A company's name as people say it: "Baker Hughes Co" becomes "Baker Hughes",
// "Interpublic Group of Companies, Inc." becomes "Interpublic Group".
function shortName(company) {
  return company.replace(/,? (Inc\.?|Co\.?|Corp\.?|Corporation|Company)$/, "").replace(/ of Companies$/, "");
}
const keywordWord = () => {
  const words = LIVE.testing.words;
  if (!words.length) fail("the keyword rule finds no word in the testing example");
  return words[0].text;
};

// The project's one question, in the README's and the paper's words. It is
// on screen on every step.
const QUESTION = "Is Big Tech's AI spending paying off?";

// `paper` describes what the shared report scene shows on that beat (see showPaper).
// `bigQuestion` marks the two beats that print the question large in the
// scene itself, so the small copy in the header is hidden there rather than
// shown twice. The question is on screen on every beat either way.
// `builds` lists the secondary parts of a beat that arrive a moment after
// the scene, so the eye lands on the beat's one main element first (see
// playBuilds). Each entry is [CSS selector, delay in ms, gap in ms between
// the matched elements]. With reduced motion they are simply there at once.
// Time between the snippet beat's three rows, long enough for each row's
// change (see playFunnel) to finish before the next row arrives.
const FUNNEL_ROW_MS = 1300;
const BEATS = [
  // The story follows one thing at a time and always says when it changes:
  // all the reports, then one report (Baker Hughes), then its passage, then
  // its snippet, then the label, then the company in the crowd, then the
  // answer. The calls run beside it and join at the snippets.
  { id: "map", step: 0, box: null, scene: "map", bigQuestion: true,
    builds: [["#scene-map .source-well", 500, 140]],
    caption: () => `No public dataset says which companies use AI, so we built one from three sources. We follow one paragraph of one report from download to the answer.` },
  // `system` beats show one view of systems.html in a frame (0 the whole
  // system, 1 Spark, 2 the language models, 3 Airflow). Words in *stars* in
  // a caption are shown in the accent colour.
  { id: "world", step: 0, box: "overview", scene: "system", system: 0,
    caption: () => `Spark searches ${FACTS.sec_html_gb} GB of *SEC* reports. The ${FACTS.call_table_gb} GB table of *WRDS* earnings calls is searched with SQL inside WRDS. Both routes end as ${stageOf("analysis").rows_out} result tables in BigQuery.` },
  { id: "in", step: 1, box: "download", scene: "paper", paper: { left: "filing", middle: "counter" },
    builds: [["#counter .sizes", 600, 0]],
    caption: () => `A Python script downloads all ${whole(stageOf("download").rows_out)} annual and quarterly reports from the SEC. We follow one of them, from ${shortName(MAIN.company)}.` },
  // The calls are the other way in: the table is too big and too private to
  // download, so the search goes to the data instead of the data to the search.
  { id: "calls", step: 1, box: "download", scene: "calls",
    caption: () => `The earnings calls cannot be downloaded whole. A SQL query searches the ${FACTS.call_table_gb} GB table inside WRDS, and only the speaker turns that mention AI come out.` },
  // All the reports first, then one of them: the Spark view ends by ringing
  // the followed report's dot, and the next beat opens that dot into its page.
  { id: "cluster", step: 2, box: "spark", scene: "system", system: 1,
    caption: () => `Spark splits the ${whole(stageOf("spark").rows_in)} reports into 400 tasks, and ${FACTS.spark_workers} workers search them side by side. Each grey dot is one report.` },
  { id: "spark", step: 2, box: "spark", scene: "paper", paper: { left: "filing", middle: "passage", right: "spark-facts", example: "main", found: true, neighbours: true, live: true },
    caption: () => `Spark found ${DATA.filing.n_ai_paragraphs_in_report} AI paragraphs in ${shortName(MAIN.company)}'s ${whole(DATA.filing.n_paragraphs_in_report)}. It keeps each with one paragraph either side, as a passage.` },
  { id: "snippet", step: 3, box: "snippets", scene: "paper", paper: { left: "filing", middle: "passage", right: "snippet-facts", example: "main", card: true, found: true, neighbours: true },
    builds: [["#snippet-facts > *", 450, FUNNEL_ROW_MS]],
    caption: () => `Long text is cut into pieces of at most ${whole(FACTS.max_snippet_chars)} characters. Pieces holding only the text around an AI mention are dropped. ${shortName(MAIN.company)}'s passage stays whole.` },
  { id: "label", step: 3, box: "label_sec", scene: "paper", paper: { left: "ladder", middle: "passage", right: "verdicts", example: "main", card: true, verdict: true, neighbours: true },
    builds: [["#verdict-model", 500, 0]],
    caption: () => "A language model gives each snippet one of four AI stages and underlines the sentence it used." },
  { id: "talks", step: 3, box: "label_sec", scene: "paper", paper: { left: "ladder", middle: "passage", right: "verdicts", example: "talks", card: true, verdict: true },
    builds: [["#verdict-model", 500, 0]],
    caption: () => `Three other snippets show the other stages. ${shortName(exampleOf("talks").company)} mentions AI only as a risk, so the label is talks.` },
  { id: "none", step: 3, box: "label_sec", scene: "paper", paper: { left: "ladder", middle: "passage", right: "verdicts", example: "none", card: true, verdict: true },
    builds: [["#verdict-model", 500, 0]],
    caption: () => `Here "generative" describes cash flow, not AI, so the label is no AI.` },
  { id: "testing", step: 3, box: "label_sec", scene: "paper", paper: { left: "ladder", middle: "passage", right: "verdicts", example: "testing", card: true, verdict: true },
    builds: [["#verdict-model", 500, 0]],
    caption: () => `${shortName(exampleOf("testing").company)} describes experimenting with a new AI model, so the label for this snippet is testing.` },
  { id: "keyword", step: 3, box: "label_sec", scene: "paper", paper: { left: "ladder", middle: "passage", right: "verdicts", example: "testing", card: true, verdict: true, rule: true },
    builds: [["#verdict-rule", 450, 0]],
    caption: () => `A keyword rule sees "${keywordWord()}" and labels the snippet using, but here the word refers to a browser.` },
  { id: "score", step: 3, box: "label_sec", scene: "score",
    builds: [["#scene-score .honest > *", 700, 500]],
    caption: () => `On ${DATA.accuracy.n_snippets} test snippets, the model matched the reference label ${percent(DATA.accuracy.model.accuracy)} of the time and the keyword rule matched it ${percent(DATA.accuracy.keyword_rule.accuracy)}. The model still missed the target we set in advance.` },
  { id: "lane", step: 4, box: "label_calls", scene: "lane",
    builds: [["#scene-lane > :nth-child(n+3)", 400, 220]],
    caption: () => "The call snippets are licensed, so their text is never shown. An open model we run ourselves on a Colab GPU labels them." },
  { id: "race", step: 4, box: "label_calls", scene: "system", system: 2,
    caption: () => "*SEC* snippets went to the OpenAI API. *WRDS* call snippets went to an open model we run on a *Colab GPU*, at a twentieth of the cost per label but twice the time." },
  { id: "crowd", step: 5, box: "stage_table", scene: "crowd",
    builds: [["#crowd-rule", 900, 0]],
    caption: () => `Each company takes the highest stage among its snippets in a quarter. The share using AI rose from ${percent(FACTS.share_using_2022)} in 2022 to ${percent(FACTS.share_using_2025)} in ${DATA.adoption.last_year}.` },
  { id: "tables", step: 6, box: "analysis", scene: "tables",
    builds: [["#scene-tables .tgroup", 200, 120], ["#scene-tables .tables-foot", 1100, 0]],
    caption: () => `The analysis writes ${stageOf("analysis").rows_out} small tables of totals and averages, and each becomes a BigQuery table anyone can query with SQL.` },
  { id: "gap", step: 6, box: "analysis", scene: "gap",
    builds: [["#scene-gap .side", 700, 0]],
    caption: () => `WRDS company accounts show operating margins in the most AI-exposed industries rose ${oneDecimal(DATA.margin.main.effect * 100)} points more after ChatGPT than in the least exposed. It may be chance.` },
  { id: "payoff", step: 6, box: "analysis", scene: "payoff",
    builds: [["#scene-payoff .side", 700, 0]],
    caption: () => `Public statistics show US company profits must grow ${percent(DATA.payoff.needed)} a year after inflation until 2035 to justify the five AI builders' share prices. From 1995 to 2025 they grew ${percent(DATA.payoff.usual)}.` },
  { id: "airflow", step: 7, box: "airflow", scene: "system", system: 3, proof: true,
    caption: () => "One Airflow trigger runs phases 1 to 6. In phase 4 it waits for the call labels, which we make by hand on the Colab GPU. Phase 7, the BigQuery load, is run by hand." },
  { id: "proof", step: 7, box: "airflow", scene: "proof", proof: true,
    builds: [["#proof-list li", 600, 160]],
    caption: () => "Airflow reran the pipeline from one trigger, reusing the downloads and the labels, and every result table and chart came out byte for byte the same." },
  { id: "shot", step: 7, box: "airflow", scene: "proof", proof: true, shot: true,
    caption: () => "This is Airflow's own graph of that run." },
  // The replay ends on the paper's one-line answer (its Conclusion). No "why"
  // line and no caption here: the question sits right above the answer, and
  // the two figures under it already say the rest, so nothing competes with
  // "Not visibly yet".
  { id: "answer", step: 7, box: null, scene: "answer", proof: true, bigQuestion: true,
    caption: () => "" },
];
if (!FACTS.results_identical) fail("data.js does not say the rerun reproduced the results, so the proof step cannot claim it");
const firstBeatOfStep = (step) => BEATS.findIndex((beat) => beat.step === step);

// ------------------------------------------------------- building: the rail
const rail = $("rail");
const railItems = {};
// Stages whose rerun task only reused labels made earlier (see the box state below).
const LABELLED_BEFORE_RERUN = new Set(["label_sec", "label_calls"]);
// Two boxes that are not pipeline stages join the seven: the overview of
// all the machines first, and Airflow, which runs every stage, last. They
// follow the order the replay visits them in.
const RAIL = [
  { id: "overview", name: "Overview", extra: true, state: "9 systems", label: "Overview of the systems the run uses" },
  ...DATA.stages,
  { id: "airflow", name: "Airflow", extra: true, state: "82 min", label: "Airflow ran all 23 tasks in 1 hour 22 minutes" },
];
for (const stage of RAIL) {
  const item = element("li");
  const box = element("button", "box");
  box.type = "button";
  // data-name lets the CSS reserve the bold width of the name in every box,
  // so the bold current name never changes a box's width (see .box-name::after).
  const name = element("span", "box-name", stage.name);
  name.dataset.name = stage.name;
  box.append(name);
  // The state line of the last step: a shape and a word, from the Airflow run.
  const state = element("span", "box-state");
  if (stage.extra) {
    state.append(icon("i-tick"), element("span", "num", stage.state));
    box.append(state);
    box.setAttribute("aria-label", stage.label);
    box.addEventListener("click", () => go(BEATS.findIndex((beat) => beat.box === stage.id)));
    item.append(box);
    rail.append(item);
    railItems[stage.id] = item;
    continue;
  }
  const skipped = stage.airflow.state === "skipped";
  // The two labelling stages ran for hours before the rerun, and the rerun's
  // tasks only reused their labels (49 s and 35 s). Showing those seconds would
  // suggest labelling 109,419 snippets takes under a minute, so these boxes show
  // the labelling run's own time instead.
  const reused = LABELLED_BEFORE_RERUN.has(stage.id);
  const shown = skipped ? "skipped" : reused ? `${oneDecimal(stage.minutes / 60)} h, earlier` : taskTime(stage.airflow.seconds);
  state.append(icon(skipped ? "i-skip" : "i-tick"), element("span", "num", shown));
  if (skipped) item.classList.add("skipped");
  box.append(state);
  box.setAttribute("aria-label", `${stage.name}, ${stage.tool}. ${skipped ? "Skipped in the rerun" : reused ? `Labelled earlier in ${oneDecimal(stage.minutes / 60)} hours. The rerun reused the labels` : "Ran in " + taskTime(stage.airflow.seconds) + " in the rerun"}`);
  // A click on a box goes to the first beat that lights it: every key has a pointer alternative.
  box.addEventListener("click", () => {
    const target = BEATS.findIndex((beat) => beat.box === stage.id);
    if (target >= 0) go(target);
  });
  item.append(box);
  rail.append(item);
  railItems[stage.id] = item;
}
// The white-on-dark copy of the rail (see .rail-lit in index.html). It is a
// copy of the boxes' text only: no buttons, nothing to focus or click.
const railLit = $("rail-lit");
for (const item of rail.children) {
  const copy = element("li");
  const box = element("div", "box");
  box.append(...Array.from(item.querySelector(".box").children).map((child) => child.cloneNode(true)));
  copy.append(box);
  railLit.append(copy);
}
// Cut the copy down to one box and its pointer. With `jump`, it is placed
// at once instead of sliding (used when it appears from nowhere).
let litId = null;
function placeLit(id) {
  const showing = id !== null;
  const jump = litId === null;
  litId = id;
  railLit.classList.toggle("on", showing);
  if (!showing) return;
  const item = railItems[id];
  const left = item.offsetLeft;
  const right = rail.offsetWidth - left - item.offsetWidth;
  // The bottom edge is pushed down past the box so the pointer under it shows.
  const clip = `inset(0px ${right}px -0.75rem ${left}px)`;
  if (jump) {
    railLit.style.transition = "opacity var(--t-fade) var(--ease-out)";
    railLit.style.clipPath = clip;
    void railLit.offsetWidth; // apply the jump before the slide transition comes back
    railLit.style.transition = "";
  } else {
    railLit.style.clipPath = clip;
  }
}
// A new window size moves the boxes, so the clip is placed again at once.
window.addEventListener("resize", () => { const id = litId; litId = null; placeLit(id); });

$("question").textContent = QUESTION;
for (const place of document.querySelectorAll(".question-text")) place.textContent = QUESTION;
// The two figures behind the answer, one from each result of step 6.
$("answer-facts").append(
  // Each line says whose number it is and against what, so it reads on its own.
  fact(percent(DATA.payoff.needed) + " a year",
    `the growth in US company profits, after inflation, needed until 2035 to justify the five AI builders' share prices. Only ${DATA.payoff.n_reaching} of ${DATA.payoff.n_stretches} nine-year stretches since ${DATA.payoff.stretches[0].start_year} grew that fast.`),
  fact(signed(DATA.margin.main.effect * 100) + " points",
    "how much more operating margins rose after ChatGPT in the industries most exposed to AI than in the least exposed. Its 95% range includes zero, so it may be chance."));
$("badge-text").textContent = `Replay of the ${runDate} run`;

// ------------------------------------------------- building: the report scene
// The report as a column of paragraphs. Each block's height follows the real
// length of that paragraph, so the column has the report's own rhythm.
const FILING = DATA.filing;
const BARS_HEIGHT_REM = 18.4; // the room the column has, gaps included
const BAR_GAP_REM = 0.22;
const MIN_BAR_REM = 0.2;
(function buildFiling() {
  $("filing-company").textContent = MAIN.company;
  $("filing-form").textContent = `${MAIN.form}, filed ${plainDate(MAIN.filed)}`;
  // The company's name is the link to the full report on sec.gov. The address
  // itself is not printed: it is too long to read from the back of a room.
  $("filing-link").href = MAIN.edgar_url;
  const total = d3.sum(FILING.chars);
  const room = BARS_HEIGHT_REM - BAR_GAP_REM * (FILING.chars.length - 1);
  const bars = $("filing-bars");
  FILING.chars.forEach((chars, position) => {
    const bar = element("div", "para");
    bar.style.height = Math.max(MIN_BAR_REM, (chars / total) * room) + "rem";
    const distance = Math.abs(position - FILING.ai_position);
    if (distance === 0) bar.classList.add("hit");
    else if (distance <= DATA.rules.context_paragraphs) bar.classList.add("near");
    bars.append(bar);
  });
  const first = FILING.first_shown + 1; // people count paragraphs from 1
  $("filing-foot").textContent = `Paragraphs ${whole(first)} to ${whole(first + FILING.chars.length - 1)} of ${whole(FILING.n_paragraphs_in_report)}`;
})();

(function buildLadder() {
  for (const stage of DATA.adoption.stages) {
    const words = STAGE_WORDS[stage];
    const item = element("li");
    item.dataset.stage = stage;
    const name = element("div", "ladder-name");
    const swatch = element("i");
    swatch.style.background = words.colour;
    name.append(swatch, document.createTextNode(words.name));
    item.append(name);
    $("ladder").append(item);
  }
})();

(function buildCounter() {
  const download = stageOf("download");
  $("counter-figure").textContent = whole(download.rows_out);
  $("counter-what").textContent = `reports from ${whole(FACTS.study_firms)} US companies, 2019 to 2026`;
  $("size-html").textContent = `${FACTS.sec_html_gb} GB`;
  $("size-stored").textContent = `${FACTS.sec_stored_gb} GB`;
  $("size-stored-bar").style.width = (FACTS.sec_stored_gb / FACTS.sec_html_gb) * 100 + "%";
})();

function fact(value, text) {
  const block = element("div");
  block.append(element("div", "fact-value", value), element("div", "fact-text", text));
  return block;
}
(function buildFacts() {
  const spark = stageOf("spark");
  // One figure per beat. The workers and minutes are in the caption, so
  // they are not printed a second time here.
  $("spark-facts").append(fact(whole(spark.rows_out), "AI passages kept from all the reports"));
  buildFunnel();
})();

// The snippet beat's picture: one story told in three bars on one scale
// (every piece of text that goes in = the full width), so a reader can
// follow each count from the row above. Blue is text from the reports, grey
// text from the earnings calls, hatching the pieces dropped.
//   1. In: the two sources meet. Report passages come from the Spark job,
//      which already cut each long AI window (the AI paragraph plus one
//      paragraph either side) into passages of at most the cap, at paragraph
//      ends. Earnings-call turns come from WRDS, and the pandas script cuts
//      each long turn the same way, at sentence ends.
//   2. Dropped: a cut can leave a piece that holds only the context around
//      an AI mention (a neighbouring paragraph, or the sentences after the
//      AI one), with no AI word of its own. It has nothing to label, so the
//      pandas script drops it.
//   3. Out: the snippets the language models label, by source.
// Only the totals are recorded (data.js). The per-source splits are
// differences of recorded counts, worked out here and checked to add up:
//   report pieces in  = AI passages Spark wrote          (61,888 in the run)
//   earnings-call pieces in = all pieces in - report ones (68,581)
//   dropped by source = pieces in - snippets labelled     (4,481 and 16,569)
//
// All three bars are built from the same four segments, in the same order
// (report pieces kept, report pieces dropped, call pieces kept, call pieces
// dropped), so the eye can follow each segment down the rows:
//   row 1  all four solid: the dropped pieces are not yet told apart;
//   row 2  the two dropped segments turn hatched;
//   row 3  the two dropped segments are gone (width 0).
// playFunnel animates the step between rows; the bars above are the end
// state, so a cancelled or skipped animation leaves them correct.
function buildFunnel() {
  const snippets = stageOf("snippets");
  const reportsIn = stageOf("spark").rows_out;
  const callsIn = snippets.rows_in - reportsIn;
  const reportsOut = stageOf("label_sec").rows_in, callsOut = stageOf("label_calls").rows_in;
  const reportsDropped = reportsIn - reportsOut, callsDropped = callsIn - callsOut;
  const dropped = reportsDropped + callsDropped;
  if (reportsOut + callsOut !== snippets.rows_out) fail("data.js: the report and call snippets do not add up to the snippets cut");
  if (Math.min(callsIn, reportsDropped, callsDropped) < 0) fail("data.js: the snippet counts do not fit the passage counts; a split by source would be negative");
  const width = (count) => (count / snippets.rows_in) * 100 + "%";
  // One bar in one of the three states above. A dropped segment holds a
  // solid layer in its source's colour (the <b>), hidden from row 2 on, so
  // row 2 can fade it away to show the hatching beneath.
  const bar = (state) => {
    const element_ = element("div", "funnel-bar");
    for (const [source, count, isDrop] of [["reports", reportsOut, false], ["reports", reportsDropped, true],
                                           ["calls", callsOut, false], ["calls", callsDropped, true]]) {
      const piece = element("i", isDrop ? "drop" : source);
      piece.style.width = width(count);
      if (isDrop) {
        piece.dataset.width = width(count);
        piece.append(element("b", source));
        if (state === "in") piece.classList.add("solid");
        // Width 0 is set inline, not by a class with !important, which
        // would beat playFunnel's shrinking animation in the cascade.
        if (state === "out") piece.style.width = "0%";
      }
      element_.append(piece);
    }
    return element_;
  };
  // lead: [number, words after it]; below: a key (array of [class, text]) or one plain note line.
  const row = ([number, words], state, below) => {
    const block = element("div", "funnel-row");
    block.dataset.state = state;
    const line = element("p");
    line.append(element("b", "", whole(number)), document.createTextNode(words));
    block.append(line, bar(state));
    if (Array.isArray(below)) {
      const key = element("div", "funnel-key");
      for (const [className, text] of below) {
        const entry = element("span");
        entry.append(element("i", className), document.createTextNode(text));
        key.append(entry);
      }
      block.append(key);
    } else {
      block.append(element("p", "funnel-note", below));
    }
    return block;
  };
  $("snippet-facts").append(
    row([snippets.rows_in, " pieces of text go in"], "in",
      [["reports", `${whole(reportsIn)} from 10-K and 10-Q reports`],
       ["calls", `${whole(callsIn)} from earnings calls`]]),
    row([dropped, " are dropped, having no AI word of their own"], "dropped",
      `${whole(reportsDropped)} from reports, ${whole(callsDropped)} from earnings calls`),
    row([snippets.rows_out, " snippets are left to label"], "out",
      [["reports", `${whole(reportsOut)} from reports`], ["calls", `${whole(callsOut)} from earnings calls`]]));
}

// The snippet beat's replay, timed against its builds (FUNNEL_ROW_MS apart):
// each row arrives looking like the row above, then changes into itself.
// Row 2's dropped segments start solid and fade to hatching; row 3's start
// hatched at full width and shrink to nothing, so the bar visibly loses them.
function playFunnel() {
  const rows = document.querySelectorAll("#snippet-facts > .funnel-row");
  const arrive = (index) => SCENE_IN_MS + 450 + index * FUNNEL_ROW_MS + 380;
  rows[1].querySelectorAll(".drop > b").forEach((layer) => {
    animate(layer, [{ opacity: 1 }, { opacity: 0 }],
      { duration: 500, delay: arrive(1) + 150, easing: EASE_OUT, fill: "backwards" });
  });
  rows[2].querySelectorAll(".drop").forEach((piece) => {
    animate(piece, [{ width: piece.dataset.width }, { width: "0%" }],
      { duration: 600, delay: arrive(2) + 150, easing: EASE_IN_OUT, fill: "backwards" });
  });
}

// ------------------------------------------------------ building: the calls
// The call table drawn as rows of bars, one bar per speaker turn. Which bars
// match is drawn, not recorded (the scene says so): the point is that the
// search runs inside WRDS and only the matching turns leave it.
// 8 rows of 4, which fits the vault at any 16:9 size; 6 of the 32 match.
const CALL_BARS = 32;
const CALL_MATCHES = new Set([2, 9, 14, 20, 27, 29]);
(function buildCalls() {
  $("calls-what").textContent = `Earnings call transcripts, one ${FACTS.call_table_gb} GB table. This query, shortened from our code, runs where the data is.`;
  // The query as it is in src/ingest/wrds_calls.py, shortened: the keywords
  // and the case-insensitive match operator ~* are picked out.
  const lines = [
    [["select", true], [" transcriptid, componenttext"]],
    [["from", true], [" ciq_transcripts.ciqtranscriptcomponent"]],
    [["where", true], [" componenttext "], ["~*", true], [" 'artificial\\s+intelligence|…'"]],
  ];
  const sql = $("calls-sql");
  lines.forEach((parts, k) => {
    if (k) sql.append("\n");
    for (const [text, strong] of parts) sql.append(strong ? element("b", "", text) : text);
  });
  const turns = $("calls-turns"), kept = $("calls-kept");
  for (let i = 0; i < CALL_BARS; i++) {
    const bar = element("i");
    // Widths vary like the length of people's answers; the pattern is fixed.
    bar.style.width = 45 + ((i * 37) % 55) + "%";
    if (CALL_MATCHES.has(i)) {
      bar.classList.add("match");
      bar.dataset.match = "";
      const copy = element("i");
      copy.style.width = bar.style.width;
      kept.append(copy);
    }
    turns.append(bar);
  }
  $("calls-out-what").textContent = `Only the speaker turns that mention AI, in ${FACTS.call_month_files} monthly files. At step 3 they become call snippets.`;
})();

// ------------------------------------------------------ building: the tables
// The 23 public result tables as tiles, grouped by what they answer. Each
// tile's little grid has more lines for more rows, on a log scale, so a
// 3-row table and a 639-row table look different at a glance. Tiles the
// demo's own charts are drawn from are filled soft blue.
(function buildTables() {
  const groups = DATA.result_tables;
  // A data.js from before the tables picture existed (an old copy, or one a
  // browser kept in its cache) has no list. Say so instead of a blank page.
  if (!Array.isArray(groups)) fail("data.js has no list of result tables. Rerun `python -m src.charts.build_demo`, or reload the page if it is an old copy.");
  const total = d3.sum(groups, (group) => group.tables.length);
  if (total !== stageOf("analysis").rows_out) fail(`data.js lists ${total} result tables, but the analysis stage says ${stageOf("analysis").rows_out}`);
  const glyph = (rows) => {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    const add = (tag, attrs) => { const node = document.createElementNS(svg.namespaceURI, tag); for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v); svg.append(node); };
    add("rect", { x: 1.5, y: 1.5, width: 21, height: 21, rx: 3, fill: "#ffffff", stroke: CONTEXT_STRONG, "stroke-width": 1.2 });
    add("rect", { x: 1.5, y: 1.5, width: 21, height: 5, rx: 2, fill: CONTEXT_STRONG });
    // 1 line for a handful of rows, up to 5 lines for several hundred.
    const lines = Math.max(1, Math.min(5, Math.round(Math.log10(rows) * 1.8)));
    for (let k = 0; k < lines; k++) add("rect", { x: 4, y: 9 + k * 2.6, width: 16, height: 1.3, rx: 0.6, fill: CONTEXT });
    return svg;
  };
  const tile = (table) => {
    const node = element("div", "tile" + (table.in_demo ? " used" : ""));
    const words = element("div");
    words.append(element("div", "tname", table.name), element("div", "trows", `${whole(table.rows)} ${table.rows === 1 ? "row" : "rows"}`));
    node.append(glyph(table.rows), words);
    return node;
  };
  const group = (data) => {
    const node = element("div", "tgroup");
    const tiles = element("div", "tiles");
    tiles.append(...data.tables.map(tile));
    node.append(element("h3", "", data.name), tiles);
    return node;
  };
  // Columns: Question 1, Question 2, then the three small groups under each other.
  const columns = [element("div", "tcol"), element("div", "tcol"), element("div", "tcol")];
  groups.forEach((data, k) => columns[Math.min(k, 2)].append(group(data)));
  // One line across the bottom: the key, and a real query on the loaded
  // dataset (the main margin result, 3 rows).
  const foot = element("div", "tables-foot");
  const key = element("p", "tables-key");
  key.append(element("i"), document.createTextNode("The demo's charts and figures are drawn from the tables in blue"));
  const sql = element("pre", "sql");
  sql.append(element("b", "", "select"), " * ", element("b", "", "from"), " capex.q2_main  -- in BigQuery");
  foot.append(key, sql);
  $("scene-tables").append(...columns, foot);
})();

// Write a passage into the page with three kinds of mark around its words:
// the AI terms the Spark pattern found, the model's evidence sentence and the
// words the keyword rule reacted to. The text is cut at every place where a
// mark starts or ends, and each piece gets the marks that cover it. The marks
// are always written; the scene's classes decide which of them are drawn.
function writePassage(example) {
  const live = LIVE[example.id];
  const text = example.passage;
  const evidence = example.evidence_start === null ? null
    : { start: example.evidence_start, end: example.evidence_start + example.evidence.length };
  const cuts = new Set([0, text.length]);
  for (const range of [...live.ai, ...live.words, ...(evidence ? [evidence] : [])]) { cuts.add(range.start); cuts.add(range.end); }
  const edges = Array.from(cuts).sort((a, b) => a - b);
  const inside = (ranges, at) => ranges.some((range) => range.start <= at && at < range.end);
  const target = $("passage-text");
  target.replaceChildren();
  for (let i = 0; i < edges.length - 1; i++) {
    let node = document.createTextNode(text.slice(edges[i], edges[i + 1]));
    const wrap = (tag, className) => { const outer = element(tag, className); outer.append(node); node = outer; };
    if (inside(live.ai, edges[i])) wrap("mark", "ai");
    if (inside(live.words, edges[i])) wrap("span", "kw");
    if (evidence && inside([evidence], edges[i])) wrap("span", "evidence");
    target.append(node);
  }
}

function writeVerdict(target, who, stage, lines) {
  target.replaceChildren(element("div", "verdict-who", who));
  const name = element("div", "verdict-stage", STAGE_WORDS[stage].name);
  target.append(name, ...lines);
}
function checkLine(right, text) {
  const line = element("p", "verdict-check");
  line.append(icon(right ? "i-tick" : "i-cross"), element("span", "", text));
  if (right) line.style.color = NAVY;
  return line;
}

// Put the report scene into the state one beat describes.
function showPaper(config) {
  const paper = $("scene-paper");
  const show = (id, on) => $(id).classList.toggle("show", Boolean(on));
  show("filing", config.left === "filing");
  show("ladder-part", config.left === "ladder");
  show("counter", config.middle === "counter");
  show("passage", config.middle === "passage");
  for (const id of ["spark-facts", "snippet-facts", "verdicts"]) show(id, config.right === id);
  paper.classList.toggle("found", Boolean(config.found));
  paper.classList.toggle("card", Boolean(config.card));
  paper.classList.toggle("evidence-on", Boolean(config.verdict));
  paper.classList.toggle("keyword-on", Boolean(config.rule));
  for (const item of $("ladder").children) item.classList.remove("picked");
  if (!config.example) return;

  const example = exampleOf(config.example);
  const live = LIVE[example.id];
  writePassage(example);
  // The paragraph's neighbours in the report. They stay in the snippet too
  // (the snippet is the AI paragraph plus one paragraph either side), so
  // the followed example shows them from step 2 through its label.
  $("before").textContent = example.paragraph_before || "";
  $("after").textContent = example.paragraph_after || "";
  show("before", config.neighbours);
  show("after", config.neighbours);
  // Once it is a snippet, its card says which public report it came from.
  // The company's name links to the report; the address is not printed.
  const head = $("passage-head");
  const link = element("a", "", example.company);
  link.href = example.edgar_url;
  head.replaceChildren(link, document.createTextNode(`, ${example.form} filed ${plainDate(example.filed)}`));
  show("passage-head", config.card);

  // The line under the passage. It says that a rule ran live only on the
  // beat where that rule is the point (the Spark pattern on step 2; the
  // keyword rule says so in its own verdict), and otherwise carries only a
  // passage's note, such as what MUM is.
  const liveLine = $("live");
  liveLine.replaceChildren();
  if (config.live) {
    const count = live.ai.length;
    liveLine.append(document.createTextNode(`The Spark job's search pattern, run live in this browser, finds ${count} AI ${count === 1 ? "term" : "terms"}.`));
  }
  if (example.note) liveLine.append(document.createTextNode((config.live ? " " : "") + example.note));

  if (!config.verdict) return;
  // The model's verdict is its stage in large type and, when it names one,
  // the kind of use. The evidence is underlined in the snippet itself, and
  // the caption says so, so it is not described a third time here.
  const use = USE_WORDS[example.model_use_type];
  const lines = [];
  if (use) lines.push(element("div", "verdict-use", use));
  if (config.rule) lines.push(checkLine(true, "Matches our labelling guide"));
  writeVerdict($("verdict-model"), "The model says", example.model_stage, lines);
  show("verdict-model", true);
}

// Mark the stage the model picked in the list of four stages (or none of them).
// The picked stage's meaning is printed once under the list; it fades in
// only when it changes, so a run of beats on one stage keeps it still.
function pickStage(stage) {
  for (const item of $("ladder").children) item.classList.toggle("picked", item.dataset.stage === stage);
  const what = $("ladder-what");
  const text = stage ? STAGE_WORDS[stage].what : "";
  if (what.textContent === text) return;
  what.textContent = text;
  what.classList.remove("swap");
  if (!calm.matches) { void what.offsetWidth; what.classList.add("swap"); }
}

// ------------------------------------------------------ building: the score
(function buildScore() {
  const accuracy = DATA.accuracy;
  $("score-title").textContent = `Share of stages that match the reference label, on ${whole(accuracy.n_snippets)} test snippets`;
  const rows = [
    { name: `Language model, ${MAIN.model}`, score: accuracy.model, className: "model" },
    { name: "Keyword rule", score: accuracy.keyword_rule, className: "" },
  ];
  for (const row of rows) {
    const block = element("div");
    const line = element("div", "score-line");
    const track = element("div", "score-track");
    const bar = element("div", "score-bar " + row.className);
    bar.style.width = row.score.accuracy * 100 + "%";
    track.append(bar);
    line.append(track, element("div", "score-value", percent(row.score.accuracy)));
    block.append(element("div", "score-name", row.name), line);
    $("score-rows").append(block);
  }
  // The agreement score (Cohen's kappa) on a line from 0 to 1, with the bar the plan set.
  const width = 432, height = 104, left = 8, right = 8, y = 54;
  const x = d3.scaleLinear().domain([0, 1]).range([left, width - right]);
  const svg = d3.select("#kappa-scale").append("svg").attr("class", "plot").attr("viewBox", `0 0 ${width} ${height}`);
  d3.select("#kappa-scale").style("height", "auto");
  svg.append("line").attr("x1", x(0)).attr("x2", x(1)).attr("y1", y).attr("y2", y).attr("stroke", CONTEXT).attr("stroke-width", 6).attr("stroke-linecap", "round");
  for (const tick of [0, 0.5, 1]) svg.append("text").attr("x", x(tick)).attr("y", y + 44).attr("text-anchor", tick === 0 ? "start" : tick === 1 ? "end" : "middle").text(tick);
  // The bar is a tall tick with its label under the line; the two scores are dots with labels above it.
  svg.append("line").attr("x1", x(accuracy.kappa_bar)).attr("x2", x(accuracy.kappa_bar)).attr("y1", y - 14).attr("y2", y + 14).attr("stroke", TEXT).attr("stroke-width", 3);
  svg.append("text").attr("class", "mark-label").attr("x", x(accuracy.kappa_bar)).attr("y", y + 30).attr("text-anchor", "middle").text(`Our target ${accuracy.kappa_bar}`);
  svg.append("circle").attr("cx", x(accuracy.model.kappa)).attr("cy", y).attr("r", 9).attr("fill", NAVY);
  svg.append("text").attr("class", "mark-label").attr("x", x(accuracy.model.kappa)).attr("y", y - 20).attr("text-anchor", "end").text(`Model ${d3.format(".3f")(accuracy.model.kappa)}`);
  svg.append("circle").attr("cx", x(accuracy.keyword_rule.kappa)).attr("cy", y).attr("r", 8).attr("fill", token("--surface")).attr("stroke", CONTEXT_STRONG).attr("stroke-width", 3);
  svg.append("text").attr("x", x(accuracy.keyword_rule.kappa) - 8).attr("y", y - 20).attr("text-anchor", "start").text(`Rule ${d3.format(".3f")(accuracy.keyword_rule.kappa)}`);
  if (accuracy.passes) fail("data.js says the model met the bar, but this step is written for a bar that was missed; rewrite it");
  // The two numbers are already on the scale above, so this line only gives the verdict.
  $("kappa-text").textContent = "The model's kappa, its agreement with the reference beyond chance, falls short of the target we set in advance";
})();

// ------------------------------------------------------- building: the lane
(function buildLane() {
  const calls = stageOf("label_calls");
  // The box's heading already says where it runs (Colab GPU), so the line
  // says only what runs there.
  $("lane-gpu").textContent = `${calls.tool.replace(" on our GPU", "")}, an open model we run ourselves`;
  $("lane-count").textContent = whole(calls.rows_out);
})();

// ------------------------------------------------- building: the crowd chart
// One drawing size for the three charts: 880 x 372 units, where a unit is a
// pixel on a 1280-wide page.
const CHART = { width: 880, height: 372 };
const ADOPTION = DATA.adoption;
// Stacked from the bottom up, so "using", the stage the step is about, stands on the axis.
const STACK_ORDER = [...ADOPTION.stages].reverse();
const crowd = (function buildCrowd() {
  const margin = { top: 30, right: 96, bottom: 30, left: 50 };
  const select = $("sector");
  for (const series of ADOPTION.series) select.append(new Option(series.name, series.code));
  const quarters = ADOPTION.series[0].quarters.map((quarter) => quarter.quarter);
  const x = d3.scalePoint().domain(quarters).range([margin.left, CHART.width - margin.right]);
  const y = d3.scaleLinear().domain([0, 1]).range([CHART.height - margin.bottom, margin.top]);
  const svg = d3.select("#crowd-chart").append("svg").attr("class", "plot").attr("viewBox", `0 0 ${CHART.width} ${CHART.height}`)
    .attr("role", "img").attr("aria-label", "Stacked chart of the share of companies at each AI stage, by quarter");
  // The clip is what lets the chart draw from left to right: the bands are
  // complete from the start, and the clip's width grows across them.
  const clip = svg.append("clipPath").attr("id", "crowd-clip").append("rect")
    .attr("x", margin.left - 2).attr("y", 0).attr("height", CHART.height).attr("width", CHART.width);
  const bands = svg.append("g").attr("clip-path", "url(#crowd-clip)");
  const area = d3.area().x((d) => x(d.data.quarter)).y0((d) => y(d[0])).y1((d) => y(d[1]));
  const stack = d3.stack().keys(STACK_ORDER.map((stage) => "share_" + stage));
  const paths = bands.selectAll("path").data(STACK_ORDER).join("path").attr("fill", (stage) => STAGE_WORDS[stage].colour);
  bands.append("g").attr("class", "grid").attr("transform", `translate(${margin.left},0)`)
    .call(d3.axisLeft(y).tickValues([0.25, 0.5, 0.75]).tickSize(-(CHART.width - margin.left - margin.right)).tickFormat(""));
  svg.append("g").attr("class", "axis bare").attr("transform", `translate(${margin.left - 6},0)`)
    .call(d3.axisLeft(y).tickValues([0, 0.25, 0.5, 0.75, 1]).tickSize(0).tickFormat(d3.format(".0%")));
  svg.append("g").attr("class", "axis bare").attr("transform", `translate(0,${CHART.height - margin.bottom + 6})`)
    .call(d3.axisBottom(x).tickValues(quarters.filter((quarter) => quarter.endsWith("Q1"))).tickSize(0).tickFormat((quarter) => quarter.slice(0, 4)));
  // The line at ChatGPT's release, in the quarter it came out.
  const eventX = x(ADOPTION.event_quarter);
  if (eventX === undefined) fail(`the adoption chart has no quarter ${ADOPTION.event_quarter}`);
  svg.append("line").attr("x1", eventX).attr("x2", eventX).attr("y1", margin.top - 8).attr("y2", CHART.height - margin.bottom).attr("stroke", TEXT).attr("stroke-width", 2);
  svg.append("text").attr("class", "mark-label").attr("x", eventX + 7).attr("y", margin.top - 12).text(`ChatGPT, ${plainDate(FACTS.chatgpt_release)}`);
  // A bracket beside each band's name spans that band's height in the last
  // quarter, so a name points at its own band even when names are pushed
  // apart. Its two short ends point back at the chart.
  const BRACKET_X = CHART.width - margin.right + 9;
  const brackets = svg.append("g").selectAll("path").data(STACK_ORDER).join("path").attr("class", "band-bracket")
    .attr("fill", "none").attr("stroke", TEXT).attr("stroke-width", 1.5);
  const labels = svg.append("g").selectAll("text").data(STACK_ORDER).join("text").attr("class", "band-label")
    .attr("x", BRACKET_X + 9).attr("dominant-baseline", "middle").text((stage) => STAGE_WORDS[stage].name);
  // The dot our paragraph became: the main example's own quarter and stage.
  const dotQuarter = quarterOf(MAIN.filed);
  const dot = svg.append("g").attr("opacity", 0);
  dot.append("line").attr("stroke", TEXT).attr("stroke-width", 1.5);
  // A ring that spreads out once when the card lands (see playCrowd).
  dot.append("circle").attr("class", "ring").attr("r", 7).attr("fill", "none").attr("stroke", TEXT).attr("stroke-width", 2).attr("opacity", 0);
  dot.append("circle").attr("class", "spot").attr("r", 7).attr("fill", token("--surface")).attr("stroke", TEXT).attr("stroke-width", 2.5);
  dot.append("text").attr("class", "mark-label");
  dot.append("text").attr("class", "dot-sub");
  dot.append("text").attr("class", "dot-sub dot-stage");

  let dotPlace = null; // where the dot sits, in drawing units; null when the sector shown has no dot
  function draw(code, animate) {
    const series = one(ADOPTION.series, "code", code, "adoption series");
    const layers = stack(series.quarters);
    const moving = animate && !calm.matches;
    const duration = moving ? 400 : 0;
    paths.data(layers).interrupt().transition().duration(duration).ease(d3.easeCubicOut).attr("d", area);
    // Each band's name sits at its middle on the right edge. Thin bands would
    // put two names on top of each other, so names are pushed apart, bottom up.
    const last = layers.map((layer) => layer[layer.length - 1]);
    let floor = Infinity;
    const places = last.map((point) => { const place = Math.min(y((point[0] + point[1]) / 2), floor - 19); floor = place; return place; });
    labels.data(places).interrupt("move").transition("move").duration(duration).ease(d3.easeCubicOut).attr("y", (place) => place);
    // Each bracket runs from its band's top to its bottom, 1.5 units short at
    // both ends so two neighbouring brackets never touch.
    const bracket = (point) => {
      const top = y(point[1]) + 1.5, bottom = Math.max(top + 1, y(point[0]) - 1.5);
      return `M${BRACKET_X - 5},${top}H${BRACKET_X}V${bottom}H${BRACKET_X - 5}`;
    };
    brackets.data(last).interrupt("move").transition("move").duration(duration).ease(d3.easeCubicOut).attr("d", bracket);
    const latest = series.quarters[series.quarters.length - 1];
    $("crowd-title").textContent = "Share of companies at each AI stage, by quarter";
    // Which sectors are left out for being too small is in the step's notes (key d).
    $("crowd-sub").textContent = `${series.name}, ${whole(latest.n_firms)} companies in ${spacedQuarter(latest.quarter)}`;
    // The dot is drawn on the all-sectors view only: the public data does not
    // say which sector a single company is in.
    const row = series.code === ADOPTION.series[0].code ? series.quarters.find((quarter) => quarter.quarter === dotQuarter) : null;
    if (row && MAIN.model_stage === "using") {
      dotPlace = { x: x(dotQuarter), y: y(row.share_using / 2) };
      const labelY = y(0.56);
      dot.attr("transform", `translate(${dotPlace.x},${dotPlace.y})`);
      dot.select("line").attr("x1", 0).attr("y1", -8).attr("x2", 0).attr("y2", labelY - dotPlace.y + 45);
      dot.select(".mark-label").attr("x", -4).attr("y", labelY - dotPlace.y).text("Our snippet");
      dot.select(".dot-sub:not(.dot-stage)").attr("x", -4).attr("y", labelY - dotPlace.y + 19).attr("fill", TEXT).text(`${MAIN.company}, ${spacedQuarter(dotQuarter)}`);
      // The third line ties the dot to its band: the model's label is the band it sits in.
      dot.select(".dot-stage").attr("x", -4).attr("y", labelY - dotPlace.y + 38).attr("fill", TEXT).text("labelled using");
    } else {
      dotPlace = null;
    }
    dot.attr("opacity", dotPlace ? 1 : 0);
  }
  select.addEventListener("change", () => {
    draw(select.value, true);
    // Give the keyboard back to the replay, so the next arrow key moves on.
    select.blur();
  });
  draw(select.value, false);
  // The join's output only. Its input, the 109,419 snippets, was step 3's figure.
  $("crowd-facts").append(
    fact(whole(stageOf("stage_table").rows_out), `quarters of data on ${whole(FACTS.stage_table_firms)} companies`));
  // The join rule as a picture: a made-up company's snippets in one quarter,
  // and the one stage the quarter gets, the highest of them.
  const rule = element("div", "rule-pic");
  rule.id = "crowd-rule";
  const chip = (stage, top) => {
    const node = element("span", "chip" + (top ? " top" : ""));
    const swatch = element("i");
    swatch.style.background = STAGE_WORDS[stage].colour;
    node.append(swatch, document.createTextNode(STAGE_WORDS[stage].name));
    return node;
  };
  const snippetRow = element("div", "rule-row");
  snippetRow.append(element("span", "rule-label", "Snippets"), chip("talks"), chip("none"), chip("using"));
  const quarterRow = element("div", "rule-row");
  quarterRow.append(element("span", "rule-label", "The quarter"), chip("using", true));
  rule.append(element("p", "", "For example, one company in one quarter"), snippetRow, quarterRow);
  $("crowd-facts").append(rule);
  // The flying card: the main snippet as the room saw it in step 3, its
  // company line, its first lines and the stage the model gave it.
  const head = element("p", "fly-head");
  head.append(element("strong", "", MAIN.company), document.createTextNode(`, ${MAIN.form} filed ${plainDate(MAIN.filed)}`));
  // The label line says plainly which stage the model gave the snippet,
  // since that stage is the band the dot lands in.
  // Using is the highest stage, so this one snippet already decides the
  // company's quarter, whatever its other snippets say. For any lower stage
  // that would not hold, so the page stops rather than claim it.
  if (MAIN.model_stage !== "using") fail("the followed snippet is not labelled using, so it alone cannot set its company's quarter; rewrite step 5");
  const stage = element("p", "fly-stage");
  stage.append(document.createTextNode("Labelled "), element("strong", "", STAGE_WORDS[MAIN.model_stage].name.toLowerCase()),
    document.createTextNode(`, the highest stage, so ${shortName(MAIN.company)} counts as using in ${spacedQuarter(quarterOf(MAIN.filed))}.`));
  $("fly-card").append(head, element("p", "fly-text", MAIN.passage), stage);
  return { svg, clip, dot, labels, brackets, margin, select, draw, place: () => dotPlace };
})();

// --------------------------------------------------- building: the gap chart
(function buildGap() {
  const margin = { top: 30, right: 22, bottom: 30, left: 50 };
  const gap = DATA.margin;
  const points = gap.points.map((point) => ({ ...point, beta: point.beta * 100, ci_low: point.ci_low * 100, ci_high: point.ci_high * 100 }));
  const x = d3.scaleLinear().domain(d3.extent(points, (point) => point.k)).range([margin.left, CHART.width - margin.right]);
  const y = d3.scaleLinear().domain([d3.min(points, (point) => point.ci_low), d3.max(points, (point) => point.ci_high)]).nice()
    .range([CHART.height - margin.bottom, margin.top]);
  const svg = d3.select("#gap-chart").append("svg").attr("class", "plot").attr("viewBox", `0 0 ${CHART.width} ${CHART.height}`)
    .attr("role", "img").attr("aria-label", "Line chart of the margin gap by quarter with its 95% range");
  svg.append("g").attr("class", "grid plain").attr("transform", `translate(${margin.left},0)`)
    .call(d3.axisLeft(y).ticks(6).tickSize(-(CHART.width - margin.left - margin.right)).tickFormat(""));
  svg.append("g").attr("class", "axis bare").attr("transform", `translate(${margin.left - 6},0)`)
    .call(d3.axisLeft(y).ticks(6).tickSize(0).tickFormat((value) => (value > 0 ? "+" : value < 0 ? "−" : "") + Math.abs(value)));
  const firstQuarters = points.filter((point) => point.quarter.endsWith("Q1"));
  // 12 units below the drawing, so the years do not touch the lowest value label.
  svg.append("g").attr("class", "axis bare").attr("transform", `translate(0,${CHART.height - margin.bottom + 12})`)
    .call(d3.axisBottom(x).tickValues(firstQuarters.map((point) => point.k)).tickSize(0).tickFormat((k) => one(points, "k", k, "quarters").quarter.slice(0, 4)));
  // The 95% range as a soft band, the gap as a line with a dot per quarter.
  svg.append("path").attr("fill", token("--accent-soft")).attr("d", d3.area().x((p) => x(p.k)).y0((p) => y(p.ci_low)).y1((p) => y(p.ci_high))(points));
  svg.append("line").attr("x1", margin.left).attr("x2", CHART.width - margin.right).attr("y1", y(0)).attr("y2", y(0)).attr("stroke", CONTEXT_STRONG).attr("stroke-width", 1.5);
  svg.append("path").attr("fill", "none").attr("stroke", NAVY).attr("stroke-width", 3).attr("d", d3.line().x((p) => x(p.k)).y((p) => y(p.beta))(points));
  svg.append("g").selectAll("circle").data(points).join("circle").attr("cx", (p) => x(p.k)).attr("cy", (p) => y(p.beta)).attr("r", 4).attr("fill", NAVY);
  const eventX = x(0);
  svg.append("line").attr("x1", eventX).attr("x2", eventX).attr("y1", margin.top - 8).attr("y2", CHART.height - margin.bottom).attr("stroke", TEXT).attr("stroke-width", 2);
  svg.append("text").attr("class", "mark-label").attr("x", eventX + 7).attr("y", margin.top - 12).text(`ChatGPT, ${spacedQuarter(gap.event_quarter)}`);
  // The average after ChatGPT, the one number of the step, as a dashed line over those quarters.
  const effect = gap.main.effect * 100;
  svg.append("line").attr("x1", eventX).attr("x2", x(points[points.length - 1].k)).attr("y1", y(effect)).attr("y2", y(effect))
    .attr("stroke", TEXT).attr("stroke-width", 2).attr("stroke-dasharray", "7 5");
  // Its label hangs just under the right end of the dashed line: there the
  // last quarters are all above the average, so no point of the gap line
  // runs through the words (above the line, or at its left end, they do).
  svg.append("text").attr("class", "mark-label halo").attr("x", x(points[points.length - 1].k)).attr("y", y(effect) + 8)
    .attr("dominant-baseline", "hanging").attr("text-anchor", "end")
    .text(`Average, ${signed(effect)}`);
  svg.append("text").attr("x", margin.left + 6).attr("y", y(d3.min(points, (p) => p.ci_low)) - 4).text("Shaded band, the 95% range");

  $("gap-sub").textContent = `Operating profit per 100 of sales, ${whole(gap.main.n_firms_high)} companies in the most exposed industries against ${whole(gap.main.n_firms_low)} in the least`;
  $("gap-figure").textContent = signed(effect);
  $("gap-text").textContent = `points more margin gained after ChatGPT by the most AI-exposed industries than by the least. The 95% range, ${signed(gap.main.ci_low * 100)} to ${signed(gap.main.ci_high * 100)}, includes zero, so the true gap may be zero.`;
  $("gap-check").textContent = `Not significant, p = ${d3.format(".2f")(gap.main.p_wild)}`;
})();

// The past nine-year stretches at least as fast as the profit growth needed,
// fastest first, named by their years (e.g. "1958 to 1967 and 2001 to 2010"),
// so the audience hears which years matched the bar, not only how many.
// Yearly US corporate profits (BEA, US$ billions), to show that each fast
// stretch started the year profits fell, while the AI case starts from the
// latest year, a record when it is the highest in the table.
const PROFITS = new Map(DATA.payoff.levels.map((row) => [row.year, row.profits_busd]));
const LATEST_PROFIT_YEAR = d3.max(DATA.payoff.levels, (row) => row.year);
const LATEST_IS_RECORD = PROFITS.get(LATEST_PROFIT_YEAR) === d3.max(DATA.payoff.levels, (row) => row.profits_busd);
function startChange(stretch) {
  return PROFITS.get(stretch.start_year) / PROFITS.get(stretch.start_year - 1) - 1;
}

// ------------------------------------------------ building: the payoff chart
(function buildPayoff() {
  const margin = { top: 10, right: 80, bottom: 34, left: 190 };
  const payoff = DATA.payoff;
  const growth = payoff.stretches.map((stretch) => stretch.real_growth * 100);
  const x = d3.scaleLinear().domain([Math.min(0, d3.min(growth)), Math.max(d3.max(growth), payoff.needed * 100)]).nice()
    .range([margin.left, CHART.width - margin.right]);
  const svg = d3.select("#payoff-chart").append("svg").attr("class", "plot").attr("viewBox", `0 0 ${CHART.width} ${CHART.height}`)
    .attr("role", "img").attr("aria-label", "Two bars, the profit growth needed and the usual, above a dot for each past nine-year stretch");
  const bars = [
    { name: "Needed to 2035", value: payoff.needed * 100, colour: NAVY, top: 24 },
    { name: "Usual, 1995 to 2025", value: payoff.usual * 100, colour: CONTEXT_STRONG, top: 92 },
  ];
  const barHeight = 50;
  for (const bar of bars) {
    svg.append("rect").attr("x", x(0)).attr("y", bar.top).attr("width", x(bar.value) - x(0)).attr("height", barHeight).attr("rx", 3).attr("fill", bar.colour);
    svg.append("text").attr("class", "mark-label").attr("x", margin.left - 12).attr("y", bar.top + barHeight / 2).attr("text-anchor", "end").attr("dominant-baseline", "middle").text(bar.name);
    svg.append("text").attr("class", "mark-label").attr("x", x(bar.value) + 10).attr("y", bar.top + barHeight / 2).attr("dominant-baseline", "middle")
      .style("font-size", "24px").text(oneDecimal(bar.value) + "%");
  }
  // One dot per past nine-year stretch on the same scale. Dots that would
  // overlap are stacked upwards, so the pile shows where most stretches lie.
  const radius = 6.5, floor = CHART.height - margin.bottom - 12;
  const placed = [];
  const sorted = payoff.stretches.map((stretch) => ({ cx: x(stretch.real_growth * 100), fast: stretch.real_growth >= payoff.needed })).sort((a, b) => a.cx - b.cx);
  for (const item of sorted) {
    let level = 0;
    while (placed.some((other) => other.level === level && Math.abs(other.cx - item.cx) < radius * 2 + 1.5)) level++;
    item.level = level;
    placed.push(item);
  }
  const needX = x(payoff.needed * 100);
  svg.append("line").attr("x1", needX).attr("x2", needX).attr("y1", bars[0].top + barHeight).attr("y2", floor + radius + 4).attr("stroke", TEXT).attr("stroke-width", 2).attr("stroke-dasharray", "7 5");
  // A stretch that was fast enough is a filled dark dot; the others are grey rings.
  svg.append("g").selectAll("circle").data(placed).join("circle").attr("cx", (d) => d.cx).attr("cy", (d) => floor - d.level * (radius * 2 + 1.5)).attr("r", radius)
    .attr("fill", (d) => (d.fast ? NAVY : token("--surface"))).attr("stroke", (d) => (d.fast ? NAVY : CONTEXT_STRONG)).attr("stroke-width", 2.5);
  svg.append("text").attr("class", "mark-label").attr("x", margin.left - 12).attr("y", floor - 20).attr("text-anchor", "end").text("Past nine-year");
  svg.append("text").attr("class", "mark-label").attr("x", margin.left - 12).attr("y", floor).attr("text-anchor", "end").text("stretches");
  svg.append("line").attr("x1", x.range()[0]).attr("x2", x.range()[1]).attr("y1", floor + radius + 5).attr("y2", floor + radius + 5).attr("stroke", token("--grid"));
  svg.append("g").attr("class", "axis bare").attr("transform", `translate(0,${floor + radius + 10})`)
    .call(d3.axisBottom(x).ticks(6).tickSize(0).tickFormat((value) => (value < 0 ? "−" : "") + Math.abs(value) + "%"));
  // The count, then one line per fast stretch, so the audience reads which years they were.
  const fast = payoff.stretches.filter((stretch) => stretch.real_growth >= payoff.needed)
    .sort((a, b) => b.real_growth - a.real_growth);
  // Each fast stretch with the fall in profits it started from, if any.
  // The years and the fall go on separate lines: the label sits right of
  // the dashed line, where only about 170 px of the chart is left, and a
  // one-line "1958 to 1967, after profits fell 11%" (about 260 px) ran out
  // of the chart and over the big number's text beside it.
  const labelLines = [`${payoff.n_reaching} of ${payoff.n_stretches} were this fast`,
    ...fast.flatMap((stretch, i) => {
      const change = startChange(stretch);
      const years = `${i === 0 ? "" : "and "}${stretch.start_year} to ${stretch.end_year}`;
      return change < 0 ? [`${years},`, `after profits fell ${Math.round(-change * 100)}%`] : [years];
    })];
  labelLines.forEach((line, i) => svg.append("text").attr("class", "mark-label").attr("x", needX + 10)
    .attr("y", floor - 58 - (labelLines.length - 1 - i) * 20).text(line));

  $("payoff-sub").textContent = `Each dot is a nine-year stretch since ${payoff.stretches[0].start_year}`;
  $("payoff-figure").textContent = percent(payoff.needed);
  // How many stretches were that fast is written in the chart, next to the
  // filled dots, so this line does not repeat it.
  $("payoff-text").textContent = "a year of growth in US company profits, after inflation, until 2035. That pays for the AI revenue the five builders' share prices assume" +
    (LATEST_IS_RECORD ? `, starting from record profits in ${LATEST_PROFIT_YEAR}.` : ".");
})();

// ------------------------------------------------------ building: the proof
(function buildProof() {
  $("proof-figure").textContent = hoursMinutes(RUN.wall_seconds);
  $("proof-text").textContent = `for ${RUN.n_done} tasks, all passing on the first try`;
  // Two lines, each giving the reason behind a mark the stage boxes show on
  // this step: why the downloads say "skipped", and why the two labelling
  // boxes give hours "earlier" rather than the rerun's seconds. The time of
  // each stage is in its box, so no separate timeline repeats it.
  const lines = [
    ["i-skip", `The ${RUN.n_skipped} downloads were skipped on purpose, so the input data stayed exactly as it was.`],
    ["i-tick", "Labelling ran for hours before the rerun, and the rerun reused those labels."],
  ];
  for (const [name, text] of lines) {
    const item = element("li");
    const mark = icon(name);
    mark.style.color = name === "i-tick" ? NAVY : TEXT;
    item.append(mark, element("span", "", text));
    $("proof-list").append(item);
  }
  const image = $("shot-img");
  image.src = "../screenshots/airflow_cloud_run.png";
  image.alt = `Airflow's task graph of the cloud run: ${RUN.n_done} green boxes that ran and ${RUN.n_skipped} pink boxes that were skipped`;
  // The key under the picture: a swatch in Airflow's own two colours, each with its word.
  for (const [className, text] of [["ran", `Ran, ${RUN.n_done} tasks`], ["skipped", `Skipped, ${RUN.n_skipped} downloads`]]) {
    const entry = element("span");
    entry.append(element("i", className), document.createTextNode(text));
    document.querySelector(".shot-key").append(entry);
  }
})();

// ------------------------------------------------------------------- motion
// Everything that plays over time is registered here, so one call can stop
// it all. A stopped replay needs no clean-up of its own, because show() has
// already put the final state in place before the replay started: the Web
// Animations below hold no end state (no `fill: "forwards"`), so cancelling
// one drops the element straight back to its CSS, which is the final state.
const motion = { timers: [], animations: [] };
function later(milliseconds, action) { motion.timers.push(window.setTimeout(action, milliseconds)); }
function animate(node, frames, options) {
  const run = node.animate(frames, options);
  motion.animations.push(run);
  return run;
}
// The scene that is coming in fades up over 340 ms after a 140 ms wait (see
// .scene.on), so a replay's first visible move is timed from here.
const SCENE_IN_MS = 140;
function cancelMotion() {
  motion.timers.forEach(window.clearTimeout);
  motion.animations.forEach((animation) => animation.cancel());
  motion.timers = [];
  motion.animations = [];
  $("scene-paper").classList.remove("scanning");
  for (const bar of $("calls-turns").querySelectorAll("[data-match]")) bar.classList.add("match");
  for (const bar of $("filing-bars").children) bar.classList.remove("read");
  crowd.clip.interrupt().attr("width", CHART.width);
  crowd.labels.interrupt().attr("opacity", 1);
  crowd.brackets.interrupt().attr("opacity", 1);
  crowd.dot.interrupt();
  crowdFlight = null;
  $("fly").classList.remove("waiting");
  crowd.dot.selectAll("line, text, .spot").interrupt().attr("opacity", 1);
  crowd.dot.select(".ring").interrupt().attr("opacity", 0).attr("r", 7);
}

// Step 2: a line runs down the report once, at a steady pace, because it
// stands for Spark reading every paragraph. Each paragraph it passes turns
// a step darker (read). On the AI paragraph the line stops for a moment and
// the paragraph and its neighbours light up: that stop is the beat's point.
// Then the line finishes the page, and only after that does the paragraph's
// text arrive, coming in from the report on its left, with the three figures
// a moment later, one after another.
const SCAN_MS = 1300;       // the line's travel time, top to bottom
const SCAN_HOLD_MS = 360;   // the stop on the AI paragraph
// Before the scan, the report opens out of a dot, because the beat before
// (the Spark view) ended on this report as one ringed dot among 51,829. It
// grows from its own top centre, where the column starts, on an ease-out.
const ZOOM_MS = 650;
function playScan(fromDot) {
  const paper = $("scene-paper");
  const bars = $("filing-bars");
  const hit = bars.querySelector(".hit");
  const travel = bars.offsetHeight;
  paper.classList.remove("found");
  paper.classList.add("scanning");
  const line = $("scan");
  if (fromDot) {
    animate(bars, [
      { transform: "scale(0.04)", opacity: 0.6, borderRadius: "0.3rem", backgroundColor: TEXT },
      { transform: "scale(1)", opacity: 1, borderRadius: "0", backgroundColor: "transparent" },
    ], { duration: ZOOM_MS, delay: SCENE_IN_MS, easing: EASE_OUT, fill: "backwards" });
    bars.style.transformOrigin = "50% 0";
  }
  const start = SCENE_IN_MS + (fromDot ? ZOOM_MS + 150 : 200);
  // Where the line is when it reaches the middle of the AI paragraph, as a
  // share of the column, and so when (in ms after `start`) it gets there.
  const hitY = hit.offsetTop + hit.offsetHeight / 2;
  const hitAt = SCAN_MS * (hitY / travel);
  const total = SCAN_MS + SCAN_HOLD_MS;
  // Linear between the stops: the line shows reading at a steady rate.
  animate(line, [
    { transform: "translateY(0)", opacity: 0 },
    { transform: `translateY(${0.02 * travel}px)`, opacity: 1, offset: (0.02 * SCAN_MS) / total },
    { transform: `translateY(${hitY}px)`, opacity: 1, offset: hitAt / total },
    { transform: `translateY(${hitY}px)`, opacity: 1, offset: (hitAt + SCAN_HOLD_MS) / total },
    { transform: `translateY(${travel}px)`, opacity: 1, offset: 0.97 },
    { transform: `translateY(${travel}px)`, opacity: 0 },
  ], { duration: total, delay: start, easing: "linear" });
  // Each paragraph is marked read when the line's edge passes its bottom.
  for (const bar of bars.querySelectorAll(".para")) {
    const bottom = bar.offsetTop + bar.offsetHeight;
    const at = SCAN_MS * (bottom / travel) + (bottom > hitY ? SCAN_HOLD_MS : 0);
    if (!bar.classList.contains("hit")) later(start + at, () => bar.classList.add("read"));
  }
  later(start + hitAt, () => {
    paper.classList.add("found");
    // One soft swell of the paragraph that was found, then it settles.
    animate(hit, [{ transform: "scaleX(1)" }, { transform: "scaleX(1.06)" }, { transform: "scaleX(1)" }],
      { duration: 420, easing: EASE_IN_OUT });
  });
  later(start + total, () => {
    paper.classList.remove("scanning");
    // The text arrives from the report's side (origin-aware), then the figures.
    animate($("passage"), [{ opacity: 0, transform: "translateX(-1rem)" }, { opacity: 1, transform: "none" }],
      { duration: 420, easing: EASE_OUT, fill: "backwards" });
    Array.from($("spark-facts").children).forEach((fact, index) => {
      animate(fact, [{ opacity: 0, transform: "translateY(0.5rem)" }, { opacity: 1, transform: "none" }],
        { duration: 380, delay: 180 + index * 110, easing: EASE_OUT, fill: "backwards" });
    });
  });
}

// Step 1, the calls: a scan passes down the call table inside the vault. A
// matching turn turns soft blue as the scan reaches it, and after the scan
// the matching turns appear outside the vault, one after another, coming in
// from the vault's side. The final state (matches marked, copies outside) is
// already in place; this only replays the way there.
const CALL_SCAN_MS = 1800;
function playCalls() {
  const turns = $("calls-turns");
  const height = turns.offsetHeight;
  const matches = Array.from(turns.querySelectorAll("[data-match]"));
  for (const bar of matches) {
    bar.classList.remove("match");
    later(SCENE_IN_MS + 300 + CALL_SCAN_MS * ((bar.offsetTop + bar.offsetHeight) / height), () => bar.classList.add("match"));
  }
  animate($("calls-scan"), [
    { transform: "translateY(0)", opacity: 0 },
    { transform: `translateY(${0.05 * height}px)`, opacity: 1, offset: 0.05 },
    { transform: `translateY(${0.97 * height}px)`, opacity: 1, offset: 0.97 },
    { transform: `translateY(${height + 40}px)`, opacity: 0 },
  ], { duration: CALL_SCAN_MS, delay: SCENE_IN_MS + 300, easing: "linear" });
  Array.from($("calls-kept").children).forEach((bar, index) => {
    animate(bar, [{ opacity: 0, transform: "translateX(-1.5rem)" }, { opacity: 1, transform: "none" }],
      { duration: 380, delay: SCENE_IN_MS + 300 + CALL_SCAN_MS + 150 + index * 110, easing: EASE_OUT, fill: "backwards" });
  });
}

// Step 5 happens in two presses. On entering the step, the chart draws from
// left to right behind the snippet card the room read in step 3, and the
// card waits there, saying which stage the model gave it. The next press
// (or a click on the card) sends it into the chart: it drops on a curve,
// shrinking and rounding into the dot that marks our paragraph in the
// "using" band, and the dot lands with one spreading ring before its label
// fades in. Only the press after that moves to the next step, so the
// presenter can talk over the card for as long as needed.
const DRAW_MS = 900;
const FLY_MS = 950;
let crowdFlight = null;  // the flight waiting for a press, or null
function playCrowd() {
  crowd.clip.attr("width", 0).transition().delay(SCENE_IN_MS).duration(DRAW_MS).ease(d3.easeCubicOut).attr("width", CHART.width);
  // The bands' names and brackets sit past the right edge, so they wait until the drawing has reached them.
  for (const part of [crowd.labels, crowd.brackets]) part.attr("opacity", 0).transition().delay(SCENE_IN_MS + DRAW_MS * 0.7).duration(260).attr("opacity", 1);
  const place = crowd.place();
  if (!place) return;
  // Where the dot is in the scene, worked out from the drawing's own units.
  const scene = $("scene-crowd").getBoundingClientRect();
  const drawing = crowd.svg.node().getBoundingClientRect();
  const unit = drawing.width / CHART.width;
  const targetX = drawing.left - scene.left + place.x * unit;
  const targetY = drawing.top - scene.top + place.y * unit;
  const card = $("fly-card");
  const width = card.offsetWidth, height = card.offsetHeight;
  // The card starts where the snippet's text sat in step 3: the middle column
  // of the report scene (15.5rem column plus a 2.25rem gap), just under the
  // snippet's company line. Both scenes fill the same stage, so the two
  // places line up on screen.
  const rem = remPx();
  const startX = 17.75 * rem, startY = 4.55 * rem;
  const endX = targetX - width / 2, endY = targetY - height / 2;
  const dotSize = 14 * unit;

  const spot = crowd.dot.select(".spot"), labelParts = crowd.dot.selectAll("line, text");
  crowd.dot.attr("opacity", 1);
  spot.attr("opacity", 0);
  labelParts.attr("opacity", 0);
  // The card fades in with the scene and stays until the press.
  animate($("fly"), [{ opacity: 0, transform: `translateX(${startX}px)` }, { opacity: 1, transform: `translateX(${startX}px)` }],
    { duration: 300, delay: SCENE_IN_MS, easing: EASE_OUT, fill: "forwards" });
  animate($("fly-drop"), [{ transform: `translateY(${startY}px)` }, { transform: `translateY(${startY}px)` }], { duration: 1, fill: "forwards" });
  $("fly").classList.add("waiting");

  crowdFlight = () => {
    crowdFlight = null;
    $("fly").classList.remove("waiting");
    // The flight bends: across on an ease-out, down on an ease-in, so the card
    // first slides toward the chart's left and then drops onto its quarter.
    // It fades out over the last few percent as the real dot takes over.
    animate($("fly"), [
      { opacity: 1, transform: `translateX(${startX}px)`, easing: EASE_OUT },
      { opacity: 1, transform: `translateX(${endX}px)`, offset: 0.96 },
      { opacity: 0, transform: `translateX(${endX}px)` },
    ], { duration: FLY_MS, fill: "forwards" });
    animate($("fly-drop"), [{ transform: `translateY(${startY}px)` }, { transform: `translateY(${endY}px)` }],
      { duration: FLY_MS, easing: "cubic-bezier(0.55, 0.055, 0.675, 0.19)", fill: "forwards" });
    // Shrink to the dot: evenly at first so the text stays a card, then
    // squeezed to a round dot of the dot's own size in the last stretch,
    // turning the dark of the dot's ring as it goes. Each stretch has its own
    // curve (the keyframe's `easing`), so the card stays readable for most of
    // the flight and only becomes the dot at the end.
    animate(card, [
      { transform: "scale(1)", borderRadius: "0.625rem", backgroundColor: token("--fill"), easing: EASE_IN_OUT },
      { transform: "scale(0.3)", borderRadius: "1.25rem", backgroundColor: token("--fill"), offset: 0.7, easing: "cubic-bezier(0.55, 0.055, 0.675, 0.19)" },
      { transform: `scale(${dotSize / width}, ${dotSize / height})`, borderRadius: "50%", backgroundColor: TEXT },
    ], { duration: FLY_MS, easing: "linear", fill: "both" });
    // Landing: the real dot takes over, one ring spreads from it, then the label.
    later(FLY_MS - 60, () => {
      spot.transition().duration(120).attr("opacity", 1);
      crowd.dot.select(".ring").attr("r", 7).attr("opacity", 0.7)
        .transition().duration(700).ease(d3.easeCubicOut).attr("r", 30).attr("opacity", 0);
      labelParts.transition().delay(180).duration(300).ease(d3.easeCubicOut).attr("opacity", 1);
    });
  };
}
$("fly-card").addEventListener("click", () => { if (crowdFlight) crowdFlight(); });
// If a replay is cancelled half way, the dot must still end up visible.
function settleCrowd() { crowd.dot.attr("opacity", crowd.place() ? 1 : 0); }

// The last beat: the question is there as the scene fades in; the answer
// rises into place after a short pause, and the two figures behind it
// follow, one after the other. Longer than the other beats on purpose: it
// is the line the room should leave with, and nothing waits on it.
function playAnswer() {
  animate(document.querySelector("#scene-answer .answer-big"),
    [{ opacity: 0, transform: "translateY(1.25rem)" }, { opacity: 1, transform: "none" }],
    { duration: 700, delay: SCENE_IN_MS + 420, easing: EASE_OUT, fill: "backwards" });
  Array.from($("answer-facts").children).forEach((fact, index) => {
    animate(fact, [{ opacity: 0, transform: "translateY(0.75rem)" }, { opacity: 1, transform: "none" }],
      { duration: 520, delay: SCENE_IN_MS + 1100 + index * 160, easing: EASE_OUT, fill: "backwards" });
  });
  // The caption says the answer in a sentence, so it waits for the answer
  // itself rather than giving it away before it lands.
  animate(caption, [{ opacity: 0 }, { opacity: 1 }],
    { duration: 400, delay: SCENE_IN_MS + 1500, easing: EASE_OUT, fill: "backwards" });
}

// A beat's secondary parts (its `builds`) arrive after the main element, so
// the room reads one thing first. Each part fades up from slightly below.
// Like the other replays, this only plays the way into a state that show()
// has already put in place: the animation holds no end state, so cancelling
// it (cancelMotion) leaves the part fully shown.
function playBuilds(beat) {
  for (const [selector, delay, gap] of beat.builds || []) {
    document.querySelectorAll(selector).forEach((node, index) => {
      animate(node, [{ opacity: 0, transform: "translateY(0.5rem)" }, { opacity: 1, transform: "none" }],
        { duration: 380, delay: SCENE_IN_MS + delay + index * gap, easing: EASE_OUT, fill: "backwards" });
    });
  }
}

// --------------------------------------------------------------- navigation
let current = -1;
const caption = $("caption");
function show(forward) {
  const beat = BEATS[current];
  // The two big-question beats use their own layout: no title row and no
  // white panel, so the question sits on the grey page. That layout flips the
  // moment the page class changes below, but a leaving scene normally fades
  // out over --t-exit. Between the question beats and the rest, that fade
  // would show the old scene (the large question) inside the newly white
  // panel for a moment. So when the layout changes, the leaving scene goes at
  // once instead of fading. The arriving scene still fades in as usual.
  const layoutChanges = $("page").classList.contains("big-question") !== Boolean(beat.bigQuestion);
  for (const scene of document.querySelectorAll(".scene")) {
    const on = scene.id === "scene-" + beat.scene;
    if (!on && layoutChanges && scene.classList.contains("on")) {
      scene.style.transition = "none";
      scene.classList.remove("on");
      void scene.offsetWidth;          // apply the hidden state before the transition comes back
      scene.style.transition = "";
    }
    scene.classList.toggle("on", on);
  }

  // The rail: one lit box, or every box with its done or skipped mark.
  rail.classList.toggle("proof", Boolean(beat.proof));
  // The highlighted copy shows the same state lines, so the lit Airflow box
  // on the last step keeps its time.
  railLit.classList.toggle("proof", Boolean(beat.proof));
  for (const [id, item] of Object.entries(railItems)) {
    const lit = beat.box === id;
    item.classList.toggle("lit", lit);
    if (lit) item.setAttribute("aria-current", "step"); else item.removeAttribute("aria-current");
  }
  placeLit(beat.box);

  if (beat.paper) {
    showPaper(beat.paper);
    pickStage(beat.paper.verdict ? exampleOf(beat.paper.example).model_stage : null);
    showRule(beat.paper);
  }
  $("shot").classList.toggle("show", Boolean(beat.shot));
  settleCrowd();

  // The caption is the slide's title, swapped in place with a short fade. It
  // never slides. On the two beats that print the question large, the title
  // row gives its room to the scene, and step 0's text sits under the question.
  // Built from text nodes, never innerHTML, so a caption cannot add markup.
  caption.textContent = "";
  if (!beat.bigQuestion) {
    beat.caption().split("*").forEach((part, k) => {
      if (part) caption.append(k % 2 ? element("mark", "", part) : part);
    });
  }
  $("page").classList.toggle("big-question", Boolean(beat.bigQuestion));
  if (beat.id === "map") $("map-lead").textContent = beat.caption();
  caption.classList.remove("swap");
  if (!calm.matches) { void caption.offsetWidth; caption.classList.add("swap"); }

  // The small copy of the question in the header steps aside on the two
  // beats that print it large, so it is never on screen twice.
  $("question").classList.toggle("aside", Boolean(beat.bigQuestion));

  // The foot says only where the replay is. The stage's name is already in
  // the lit box above, so it is not repeated down here.
  $("where").textContent = `Step ${beat.step} of ${lastStep}`;
  $("drawer-step").textContent = `Step ${beat.step}, ${STEP_TITLES[beat.step]}`;
  $("drawer-notes").replaceChildren(...(DATA.notes[String(beat.step)] || []).map((note) => element("li", "", note)));
  $("back").disabled = current === 0;
  $("next").disabled = current === BEATS.length - 1;

  showSystem(beat);

  // The replays play only when the beat is entered going forward, and never
  // when the viewer has asked for less motion.
  if (forward && !calm.matches) {
    if (beat.id === "calls") playCalls();
    // The report opens out of its dot only when the Spark view, which ends on
    // that dot, came just before.
    if (beat.id === "spark") playScan(BEATS[current - 1].id === "cluster");
    if (beat.id === "crowd") playCrowd();
    if (beat.id === "snippet") playFunnel();
    if (beat.id === "answer") playAnswer();
    playBuilds(beat);
  }
}

// The system frame plays its view each time a system beat is shown, in
// either direction, and stops when the demo moves to another beat. The
// demo's rem goes with it, so the frame's text is the demo's size. If the
// frame has not loaded yet, the beat is sent once it says it is ready.
const systemFrame = $("system-frame");
let systemReady = false;
function showSystem(beat) {
  if (!systemReady) return;
  const view = beat.system === undefined ? -1 : beat.system;
  const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
  // One frame later, so the scene is laid out and the Spark canvas has its size.
  // `follow` names the report the story follows, so the Spark view can ring its dot.
  const follow = { name: shortName(MAIN.company), what: `${MAIN.form}, filed ${plainDate(MAIN.filed)}` };
  requestAnimationFrame(() => systemFrame.contentWindow.postMessage({ view, rem, follow }, "*"));
}
window.addEventListener("message", (event) => {
  if (event.source !== systemFrame.contentWindow || !event.data) return;
  if (event.data.systemsReady) {
    if (systemReady) return;
    systemReady = true;
    showSystem(BEATS[current]);
  }
  // Keys pressed while the frame has focus come here, so the clicker and the
  // arrows still move the demo.
  else if (typeof event.data.systemsKey === "string") handleKey(event.data.systemsKey);
});
// The frame can finish loading before this script runs, and then its first
// "ready" is sent before anyone listens. Asking it now, and again when it
// loads, covers both orders. Answers after the first change nothing.
const pingSystem = () => systemFrame.contentWindow.postMessage({ ping: true }, "*");
pingSystem();
systemFrame.addEventListener("load", pingSystem);

// The keyword rule's verdict, shown under the model's on the one beat about the rule.
function showRule(config) {
  const target = $("verdict-rule");
  target.classList.toggle("show", Boolean(config.rule));
  if (!config.rule) return;
  const example = exampleOf(config.example);
  const live = LIVE[example.id];
  const guide = STAGE_WORDS[example.guide_stage].name.toLowerCase();
  const right = live.stage === example.guide_stage;
  writeVerdict(target, "The keyword rule, run live here, says", live.stage,
    [checkLine(right, right ? "Matches our labelling guide" : `Our labelling guide says ${guide}`)]);
}

function go(target) {
  // On step 5, while the card waits, the forward press sends it into the chart.
  if (crowdFlight && target === current + 1) { crowdFlight(); return; }
  const next = Math.max(0, Math.min(BEATS.length - 1, target));
  if (next === current) return;
  const forward = next === current + 1;
  cancelMotion();
  current = next;
  if (current > 0) startClock();
  show(forward);
}

// ------------------------------------------------------------------ the clock
// Counts from the first move off the opening step, so the presenter can see
// how the three minutes are going. Key c hides it, key 0 sets it back to zero.
const clock = $("clock");
let clockStart = null;
let clockTimer = null;
function drawClock() {
  const seconds = clockStart === null ? 0 : Math.floor((Date.now() - clockStart) / 1000);
  clock.textContent = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}
function startClock() {
  if (clockStart !== null) return;
  clockStart = Date.now();
  clockTimer = window.setInterval(drawClock, 500);
}
function resetClock() {
  window.clearInterval(clockTimer);
  clockStart = null;
  drawClock();
}

// ----------------------------------------------------------------- the drawer
const drawer = $("drawer");
function toggleDrawer(open) {
  const willOpen = open === undefined ? !drawer.classList.contains("open") : open;
  drawer.classList.toggle("open", willOpen);
  drawer.setAttribute("aria-hidden", String(!willOpen));
}

// -------------------------------------------------------------------- keys
document.addEventListener("keydown", (event) => {
  if (event.metaKey || event.ctrlKey || event.altKey) return;
  const key = event.key;
  // While the sector picker has the keyboard, arrows and letters belong to it.
  // Page Down and Page Up, the keys a slide clicker sends, still move the replay.
  if (event.target instanceof HTMLSelectElement) {
    if (key === "Escape") event.target.blur();
    if (key !== "PageDown" && key !== "PageUp") return;
    event.target.blur();
  }
  if (handleKey(key)) event.preventDefault();
});
// One key's action. Returns false for a key the demo does not use.
function handleKey(key) {
  if (key === "ArrowRight" || key === "PageDown" || key === " ") go(current + 1);
  else if (key === "ArrowLeft" || key === "PageUp") go(current - 1);
  else if (key === "Home") go(0);
  else if (key === "End") go(BEATS.length - 1);
  else if (key >= "0" && key <= String(lastStep) && key.length === 1) {
    go(firstBeatOfStep(Number(key)));
    if (key === "0") resetClock();
  } else if (key === "d" || key === "D") toggleDrawer();
  else if (key === "c" || key === "C") clock.hidden = !clock.hidden;
  else if (key === "Escape") toggleDrawer(false);
  else return false;
  return true;
}
$("back").addEventListener("click", () => go(current - 1));
$("next").addEventListener("click", () => go(current + 1));

// ----------------------------------------------------------------- pointer
// A laser pointer for the talk. The hidden button in the bottom-left corner
// turns it on and off; while it is on, a red spot follows the mouse in place
// of the cursor. The spot never takes clicks (see #laser in the CSS), so
// every button and chart still works underneath it.
const laser = $("laser");
const pointerToggle = $("pointer-toggle");
function moveLaser(event) {
  laser.style.transform = `translate(${event.clientX}px, ${event.clientY}px)`;
  laser.classList.add("inside");
}
pointerToggle.addEventListener("click", (event) => {
  const on = !document.body.classList.contains("pointer-on");
  document.body.classList.toggle("pointer-on", on);
  pointerToggle.setAttribute("aria-pressed", String(on));
  // Put the spot where the click happened, so it shows at once rather than
  // on the next mouse move. A keyboard press has no position (0, 0), so the
  // spot then waits for the mouse.
  if (on && (event.clientX || event.clientY)) moveLaser(event);
  // Give the keyboard back to the page, so the arrow keys and the clicker
  // keep moving the replay instead of pressing this button again.
  pointerToggle.blur();
});
document.addEventListener("mousemove", moveLaser);
// Hide the spot when the mouse leaves the window, so it does not sit frozen
// at the edge of the screen.
document.documentElement.addEventListener("mouseleave", () => laser.classList.remove("inside"));

go(0);
