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
// What moves. Four things play as a short replay when a beat is entered
// going forward: the scan line down the report (step 2), the chart drawing
// left to right and the snippet card flying into it (step 5), and the answer
// arriving in order on the last beat. Each is started after the final state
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
  talks: { name: "Talks", colour: token("--stage-talks"), what: "AI as a trend, a risk or a plan. Nothing concrete yet." },
  testing: { name: "Testing", colour: token("--stage-testing"), what: "A pilot, a trial or a product not yet on sale." },
  using: { name: "Using", colour: NAVY, what: "AI at work in its operations or in a product on sale." },
};
const USE_WORDS = { internal: "in its own operations", product: "in a product it sells", both: "in its operations and its products", na: "" };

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
const STEP_TITLES = ["Map", "What goes in", "Spark finds the AI paragraph", "The model labels it", "The licensed lane",
  "The card joins the crowd", "What comes out", "Proof"];
const lastStep = STEP_TITLES.length - 1;
const runDate = plainDate(FACTS.run_date);
const keywordWord = () => {
  const words = LIVE.testing.words;
  if (!words.length) fail("the keyword rule finds no word in the testing example");
  return words[0].text;
};

// The project's one question, in the README's and the paper's words. It is
// on screen on every step, and each beat's `why` says in one short line why
// that beat matters for it.
const QUESTION = "Is Big Tech's AI spending paying off?";
const WHY_LABEL = "A label says how far a company has got with AI.";
const WHY_RERUN = "An answer only counts if anyone can run it again and get the same numbers.";

// `paper` describes what the shared report scene shows on that beat (see showPaper).
const BEATS = [
  { id: "map", why: () => "To answer it we must know which companies really use AI, and no public dataset says.", step: 0, box: null, scene: "map",
    caption: () => `This replay follows one paragraph of one company report through ${DATA.stages.length} pipeline stages to one answer.` },
  { id: "in", why: () => `To know if the spending pays off, we read what ${whole(FACTS.study_firms)} companies say they do with AI.`, step: 1, box: "download", scene: "paper", paper: { left: "filing", middle: "counter" },
    caption: () => `We downloaded ${whole(stageOf("download").rows_out)} annual and quarterly reports from the SEC, and this is a page of one of them.` },
  { id: "spark", why: () => "Most of a report is not about AI, so we first find the few paragraphs that are.", step: 2, box: "spark", scene: "paper", paper: { left: "filing", middle: "passage", right: "spark-facts", example: "main", found: true, neighbours: true },
    caption: () => `Spark read every report on ${FACTS.spark_workers} workers in ${stageOf("spark").minutes} minutes and kept each paragraph that mentions AI, with a neighbour on each side.` },
  { id: "snippet", why: () => "Each snippet is one piece of evidence about one company in one quarter.", step: 3, box: "snippets", scene: "paper", paper: { left: "ladder", middle: "passage", right: "snippet-facts", example: "main", card: true },
    caption: () => `Each kept paragraph becomes a snippet for a language model to read, ${whole(stageOf("snippets").rows_out)} snippets in all.` },
  { id: "label", why: () => WHY_LABEL, step: 3, box: "label_sec", scene: "paper", paper: { left: "ladder", middle: "passage", right: "verdicts", example: "main", card: true, verdict: true },
    caption: () => "The model reads the snippet, picks one of four stages and quotes the sentence that is its evidence." },
  { id: "talks", why: () => WHY_LABEL, step: 3, box: "label_sec", scene: "paper", paper: { left: "ladder", middle: "passage", right: "verdicts", example: "talks", card: true, verdict: true },
    caption: () => "A risk about AI as a trend is only talk." },
  { id: "none", why: () => WHY_LABEL, step: 3, box: "label_sec", scene: "paper", paper: { left: "ladder", middle: "passage", right: "verdicts", example: "none", card: true, verdict: true },
    caption: () => "Here the word generative describes cash flow, so the model finds no AI at all." },
  { id: "testing", why: () => WHY_LABEL, step: 3, box: "label_sec", scene: "paper", paper: { left: "ladder", middle: "passage", right: "verdicts", example: "testing", card: true, verdict: true },
    caption: () => "An experiment is testing, which is not yet use." },
  { id: "keyword", why: () => "A crude rule would count companies as users of AI when they are not.", step: 3, box: "label_sec", scene: "paper", paper: { left: "ladder", middle: "passage", right: "verdicts", example: "testing", card: true, verdict: true, rule: true },
    caption: () => `A simple keyword rule reads the same snippet, sees the word ${keywordWord()} and says using, although that word is about a web browser.` },
  { id: "score", why: () => "The answer is only as good as these labels, so we tested them.", step: 3, box: "label_sec", scene: "score",
    caption: () => `The model got ${percent(DATA.accuracy.model.accuracy)} of stages right against the rule's ${percent(DATA.accuracy.keyword_rule.accuracy)}, and it still fell short of the bar we had set ourselves.` },
  { id: "lane", why: () => "Calls are where managers say what AI does for them, so the answer needs them too.", step: 4, box: "label_calls", scene: "lane",
    caption: () => `Earnings calls are licensed, so their ${whole(stageOf("label_calls").rows_out)} snippets were labelled on our own GPU, and their text is never shown.` },
  { id: "crowd", why: () => "If AI pays off, customers must be adopting it. Are they?", step: 5, box: "stage_table", scene: "crowd",
    caption: () => `Joined up by company and quarter, the share with AI in regular use rose from ${percent(FACTS.share_using_2022)} in 2022 to ${percent(FACTS.share_using_2025)} in ${DATA.adoption.last_year}.` },
  { id: "gap", why: () => "If AI pays off, the companies it can help most should pull ahead.", step: 6, box: "analysis", scene: "gap",
    caption: () => `After ChatGPT, companies in AI-exposed industries gained ${oneDecimal(DATA.margin.main.effect * 100)} points of profit margin on the least exposed, a gap too uncertain to call.` },
  { id: "payoff", why: () => "What the share prices need, against what customers' results show.", step: 6, box: "analysis", scene: "payoff",
    caption: () => `For the AI builders' share prices to make sense, US company profits must grow ${percent(DATA.payoff.needed)} a year, against the usual ${percent(DATA.payoff.usual)}.` },
  { id: "proof", why: () => WHY_RERUN, step: 7, box: null, scene: "proof", proof: true,
    caption: () => `The whole pipeline ran again from one Airflow trigger, and every result came out byte for byte the same.` },
  { id: "shot", why: () => WHY_RERUN, step: 7, box: null, scene: "proof", proof: true, shot: true,
    caption: () => "This is Airflow's own picture of that run, where the pink boxes are the downloads we skipped on purpose." },
  // The replay ends on the paper's one-line answer (its Conclusion).
  // No "why" line here: the question is already written large above the answer.
  { id: "answer", step: 7, box: null, scene: "answer", proof: true, why: () => "",
    caption: () => "Not visibly yet, and the bar is close to the best nine years US companies have ever had." },
];
if (!FACTS.results_identical) fail("data.js does not say the rerun reproduced the results, so the proof step cannot claim it");
const firstBeatOfStep = (step) => BEATS.findIndex((beat) => beat.step === step);
const beatsInStep = (step) => BEATS.filter((beat) => beat.step === step);

// ------------------------------------------------------- building: the rail
const rail = $("rail");
const railItems = {};
// Stages whose rerun task only reused labels made earlier (see the box state below).
const LABELLED_BEFORE_RERUN = new Set(["label_sec", "label_calls"]);
for (const stage of DATA.stages) {
  const item = element("li");
  const box = element("button", "box");
  box.type = "button";
  box.append(element("span", "box-name", stage.name), element("span", "box-tool", stage.tool));
  // The state line of the last step: a shape and a word, from the Airflow run.
  const state = element("span", "box-state");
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
  box.setAttribute("aria-label", `${stage.name}, ${stage.tool}. ${skipped ? "Skipped in the rerun" : reused ? `Labelled earlier in ${oneDecimal(stage.minutes / 60)} hours; the rerun reused the labels` : "Ran in " + taskTime(stage.airflow.seconds) + " in the rerun"}`);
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
  fact(percent(DATA.payoff.needed) + " a year", "is the profit growth the share prices need from customers, close to the best nine years on record."),
  fact(signed(DATA.margin.main.effect * 100) + " points", "is the margin gain of AI-exposed companies so far, too uncertain to call a gain."));
$("badge-text").textContent = `Replay of the recorded full run of ${runDate}`;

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
  const link = $("filing-link");
  link.href = MAIN.edgar_url;
  link.textContent = MAIN.edgar_url.replace("https://www.", "");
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
  $("filing-foot").textContent = `Paragraphs ${whole(first)} to ${whole(first + FILING.chars.length - 1)} of ${whole(FILING.n_paragraphs_in_report)}, at their real lengths`;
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
    item.append(name, element("div", "ladder-what", words.what));
    $("ladder").append(item);
  }
})();

(function buildCounter() {
  const download = stageOf("download");
  $("counter-figure").textContent = whole(download.rows_out);
  $("counter-what").textContent = `annual and quarterly reports of ${whole(FACTS.study_firms)} US companies, 2019 to 2026`;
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
  $("spark-facts").append(
    fact(whole(spark.rows_out), "AI passages kept"),
    fact(String(FACTS.spark_workers), "Spark workers on Dataproc"),
    fact(`${spark.minutes} min`, "for the Spark job alone"));
  const snippets = stageOf("snippets");
  $("snippet-facts").append(
    fact(whole(snippets.rows_out), "snippets, each read once by a model"),
    fact(whole(stageOf("label_sec").rows_in), "from SEC reports like this one"),
    fact(whole(stageOf("label_calls").rows_in), "from earnings calls"));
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
  // The report's own neighbouring paragraphs, shown while it is still a paragraph in a report.
  $("before").textContent = example.paragraph_before || "";
  $("after").textContent = example.paragraph_after || "";
  show("before", config.neighbours);
  show("after", config.neighbours);
  // Once it is a snippet, its card says which public report it came from.
  const head = $("passage-head");
  const link = element("a", "", example.edgar_url.replace("https://www.", ""));
  link.href = example.edgar_url;
  head.replaceChildren(element("strong", "", example.company), document.createTextNode(`, ${example.form} filed ${plainDate(example.filed)}`), link);
  show("passage-head", config.card);

  const liveLine = $("live");
  if (config.rule) {
    liveLine.replaceChildren(document.createTextNode("The keyword rule, run live in this browser, found "),
      element("b", "", live.words.map((word) => word.text).join(", ")), document.createTextNode("."));
  } else {
    const count = live.ai.length;
    liveLine.replaceChildren(document.createTextNode(`The Spark job's own pattern, run live in this browser, found ${count} AI ${count === 1 ? "term" : "terms"} here.`));
  }
  if (example.note) liveLine.append(document.createTextNode(" " + example.note));

  if (!config.verdict) return;
  const use = USE_WORDS[example.model_use_type];
  const lines = [];
  if (use) lines.push(element("div", "verdict-use", use));
  const quote = element("p", "verdict-quote");
  // The evidence is underlined in the snippet itself, so it is pointed at
  // rather than printed a second time: one place on screen to read it.
  if (example.evidence) quote.textContent = "Its evidence is the sentence underlined in the snippet.";
  else quote.textContent = "It quotes no evidence, because nothing here is about AI.";
  lines.push(quote);
  const guide = STAGE_WORDS[example.guide_stage].name.toLowerCase();
  if (config.rule) lines.push(checkLine(true, `Our labelling guide says ${guide} too.`));
  writeVerdict($("verdict-model"), "The language model says", example.model_stage, lines);
  show("verdict-model", true);
}

// Mark the stage the model picked in the list of four stages (or none of them).
function pickStage(stage) {
  for (const item of $("ladder").children) item.classList.toggle("picked", item.dataset.stage === stage);
}

// ------------------------------------------------------ building: the score
(function buildScore() {
  const accuracy = DATA.accuracy;
  $("score-title").textContent = `Stages labelled like the reference, on ${whole(accuracy.n_snippets)} test snippets from SEC reports`;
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
  svg.append("text").attr("class", "mark-label").attr("x", x(accuracy.kappa_bar)).attr("y", y + 30).attr("text-anchor", "middle").text(`Our bar ${accuracy.kappa_bar}`);
  svg.append("circle").attr("cx", x(accuracy.model.kappa)).attr("cy", y).attr("r", 9).attr("fill", NAVY);
  svg.append("text").attr("class", "mark-label").attr("x", x(accuracy.model.kappa)).attr("y", y - 20).attr("text-anchor", "end").text(`Model ${d3.format(".3f")(accuracy.model.kappa)}`);
  svg.append("circle").attr("cx", x(accuracy.keyword_rule.kappa)).attr("cy", y).attr("r", 8).attr("fill", token("--surface")).attr("stroke", CONTEXT_STRONG).attr("stroke-width", 3);
  svg.append("text").attr("x", x(accuracy.keyword_rule.kappa) - 8).attr("y", y - 20).attr("text-anchor", "start").text(`Rule ${d3.format(".3f")(accuracy.keyword_rule.kappa)}`);
  if (accuracy.passes) fail("data.js says the model met the bar, but this step is written for a bar that was missed; rewrite it");
  $("kappa-text").textContent = `The model scored ${d3.format(".3f")(accuracy.model.kappa)} and our bar was ${accuracy.kappa_bar}, so the bar is not met.`;
})();

// ------------------------------------------------------- building: the lane
(function buildLane() {
  const calls = stageOf("label_calls");
  $("lane-gpu").textContent = `${calls.tool.replace(" on our GPU", "")}, an open model we run ourselves on one rented GPU.`;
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
  const labels = svg.append("g").selectAll("text").data(STACK_ORDER).join("text").attr("class", "band-label")
    .attr("x", CHART.width - margin.right + 10).attr("dominant-baseline", "middle").text((stage) => STAGE_WORDS[stage].name);
  // The dot our paragraph became: the main example's own quarter and stage.
  const dotQuarter = quarterOf(MAIN.filed);
  const dot = svg.append("g").attr("opacity", 0);
  dot.append("line").attr("stroke", TEXT).attr("stroke-width", 1.5);
  // A ring that spreads out once when the card lands (see playCrowd).
  dot.append("circle").attr("class", "ring").attr("r", 7).attr("fill", "none").attr("stroke", TEXT).attr("stroke-width", 2).attr("opacity", 0);
  dot.append("circle").attr("class", "spot").attr("r", 7).attr("fill", token("--surface")).attr("stroke", TEXT).attr("stroke-width", 2.5);
  dot.append("text").attr("class", "mark-label");
  dot.append("text").attr("class", "dot-sub");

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
    const latest = series.quarters[series.quarters.length - 1];
    $("crowd-title").textContent = "Share of companies at each AI stage, by quarter";
    $("crowd-sub").textContent = `${series.name}. ${whole(latest.n_firms)} companies in ${spacedQuarter(latest.quarter)}. Sectors under ${DATA.min_firms} companies in a quarter are left out.`;
    // The dot is drawn on the all-sectors view only: the public data does not
    // say which sector a single company is in.
    const row = series.code === ADOPTION.series[0].code ? series.quarters.find((quarter) => quarter.quarter === dotQuarter) : null;
    if (row && MAIN.model_stage === "using") {
      dotPlace = { x: x(dotQuarter), y: y(row.share_using / 2) };
      const labelY = y(0.56);
      dot.attr("transform", `translate(${dotPlace.x},${dotPlace.y})`);
      dot.select("line").attr("x1", 0).attr("y1", -8).attr("x2", 0).attr("y2", labelY - dotPlace.y + 26);
      dot.select(".mark-label").attr("x", -4).attr("y", labelY - dotPlace.y).text("Our paragraph");
      dot.select(".dot-sub").attr("x", -4).attr("y", labelY - dotPlace.y + 19).attr("fill", TEXT).text(`${MAIN.company}, ${spacedQuarter(dotQuarter)}`);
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
  $("crowd-facts").append(
    fact(whole(stageOf("stage_table").rows_in), "labelled snippets"),
    fact(whole(stageOf("stage_table").rows_out), `company-quarters of ${whole(FACTS.stage_table_firms)} companies`));
  // The flying card: the main snippet as the room saw it in step 3, its
  // company line, its first lines and the stage the model gave it.
  const head = element("p", "fly-head");
  head.append(element("strong", "", MAIN.company), document.createTextNode(`, ${MAIN.form} filed ${plainDate(MAIN.filed)}`));
  const stage = element("span", "fly-stage", STAGE_WORDS[MAIN.model_stage].name);
  $("fly-card").append(head, element("p", "fly-text", MAIN.passage), stage);
  return { svg, clip, dot, labels, margin, select, draw, place: () => dotPlace };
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
  svg.append("text").attr("x", margin.left + 6).attr("y", y(d3.min(points, (p) => p.ci_low)) - 4).text("Shaded, the 95% range");

  $("gap-sub").textContent = `Percentage points of sales, by quarter. ${whole(gap.main.n_firms_high)} companies against ${whole(gap.main.n_firms_low)}.`;
  $("gap-figure").textContent = signed(effect);
  $("gap-text").textContent = `points of operating margin after ChatGPT. The 95% range runs from ${signed(gap.main.ci_low * 100)} to ${signed(gap.main.ci_high * 100)}, so it includes zero.`;
  $("gap-check").textContent = `Not significant, p = ${d3.format(".2f")(gap.main.p_wild)}`;
})();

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
  svg.append("text").attr("class", "mark-label").attr("x", needX + 10).attr("y", floor - 78).text(`${payoff.n_reaching} of ${payoff.n_stretches} were`);
  svg.append("text").attr("class", "mark-label").attr("x", needX + 10).attr("y", floor - 58).text("this fast");

  $("payoff-sub").textContent = `Each dot is one nine-year stretch since ${payoff.stretches[0].start_year}, ${payoff.n_stretches} in all. Filled dots grew as fast as needed.`;
  $("payoff-figure").textContent = percent(payoff.needed);
  $("payoff-text").textContent = `a year is what profits must grow to pay for the AI revenue the builders' share prices assume. Profits grew that fast in ${payoff.n_reaching} of the ${payoff.n_stretches} nine-year stretches since ${payoff.stretches[0].start_year}.`;
})();

// ------------------------------------------------------ building: the proof
(function buildProof() {
  $("proof-figure").textContent = hoursMinutes(RUN.wall_seconds);
  $("proof-text").textContent = `for ${RUN.n_done} tasks, started by one Airflow trigger on ${runDate}.`;
  const lines = [
    ["i-tick", "Every result table and chart came out byte for byte the same as the committed one."],
    ["i-tick", `All ${RUN.n_done} tasks passed on the first try.`],
    ["i-skip", `The ${RUN.n_skipped} download tasks were skipped on purpose, so the data under the results stayed frozen.`],
    ["i-tick", "The two labelling runs took hours on their own beforehand, and the rerun reused their labels."],
  ];
  for (const [name, text] of lines) {
    const item = element("li");
    const mark = icon(name);
    mark.style.color = name === "i-tick" ? NAVY : TEXT;
    item.append(mark, element("span", "", text));
    $("proof-list").append(item);
  }
  // Where the time went: one bar, one piece per stage that ran, as wide as its task time.
  const ran = DATA.stages.filter((stage) => stage.airflow.state === "done");
  const total = d3.sum(ran, (stage) => stage.airflow.seconds);
  const width = 720, height = 210, top = 78, barHeight = 64;
  const x = d3.scaleLinear().domain([0, total]).range([0, width]);
  const svg = d3.select("#timeline-chart").append("svg").attr("class", "plot").attr("viewBox", `0 0 ${width} ${height}`)
    .attr("role", "img").attr("aria-label", "One bar split by stage, as wide as each stage's task time");
  let start = 0;
  const shades = [NAVY, token("--stage-testing")];
  let big = 0;
  for (const stage of ran) {
    const span = x(stage.airflow.seconds);
    const wide = span > 90; // room for a label above the piece
    svg.append("rect").attr("x", x(start) + 1).attr("y", top).attr("width", Math.max(1.5, span - 2)).attr("height", barHeight).attr("rx", 3)
      .attr("fill", wide ? shades[big % shades.length] : CONTEXT_STRONG);
    if (wide) {
      svg.append("text").attr("class", "mark-label").attr("x", x(start) + 2).attr("y", top - 34).text(stage.name);
      svg.append("text").attr("class", "mark-label").attr("x", x(start) + 2).attr("y", top - 12).style("font-size", "20px").text(taskTime(stage.airflow.seconds));
      big++;
    }
    start += stage.airflow.seconds;
  }
  svg.append("text").attr("x", 0).attr("y", top + barHeight + 26).text("The thin grey pieces are the other stages. Their times are in the boxes above.");
  $("timeline-title").textContent = "Where the time went, by stage";
  $("timeline-sub").textContent = "Task time in the Airflow run. The labels were already made, so the two labelling tasks only had to find them.";
  const image = $("shot-img");
  image.src = "../screenshots/airflow_cloud_run.png";
  image.alt = `Airflow's task graph of the cloud run: ${RUN.n_done} green boxes that ran and ${RUN.n_skipped} pink boxes that were skipped`;
  // The key under the picture: a swatch in Airflow's own two colours, each with its word.
  for (const [className, text] of [["ran", `Green ran, ${RUN.n_done} tasks`], ["skipped", `Pink was skipped, the ${RUN.n_skipped} downloads`]]) {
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
  for (const bar of $("filing-bars").children) bar.classList.remove("read");
  crowd.clip.interrupt().attr("width", CHART.width);
  crowd.labels.interrupt().attr("opacity", 1);
  crowd.dot.interrupt();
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
function playScan() {
  const paper = $("scene-paper");
  const bars = $("filing-bars");
  const hit = bars.querySelector(".hit");
  const travel = bars.offsetHeight;
  paper.classList.remove("found");
  paper.classList.add("scanning");
  const line = $("scan");
  const start = SCENE_IN_MS + 200;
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

// Step 5: the chart draws from left to right behind the snippet card the
// room read in step 3, which waits where it sat then. The card then drops
// into the chart on a curve, shrinking and rounding into the dot that marks
// our paragraph among all the company-quarters, and the dot lands with one
// spreading ring before its label fades in. One thing moves at a time: the
// chart draws while the card is still, and the card flies once it is drawn.
const DRAW_MS = 900;
const CARD_HOLD_MS = 950;  // from the scene's start until the card leaves
const FLY_MS = 950;
function playCrowd() {
  crowd.clip.attr("width", 0).transition().delay(SCENE_IN_MS).duration(DRAW_MS).ease(d3.easeCubicOut).attr("width", CHART.width);
  // The bands' names sit past the right edge, so they wait until the drawing has reached them.
  crowd.labels.attr("opacity", 0).transition().delay(SCENE_IN_MS + DRAW_MS * 0.7).duration(260).attr("opacity", 1);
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
  const leave = CARD_HOLD_MS, land = CARD_HOLD_MS + FLY_MS;

  const spot = crowd.dot.select(".spot"), labelParts = crowd.dot.selectAll("line, text");
  crowd.dot.attr("opacity", 1);
  spot.attr("opacity", 0);
  labelParts.attr("opacity", 0);
  // The card fades in with the scene and waits.
  animate($("fly"), [
    { opacity: 0, transform: `translateX(${startX}px)`, offset: 0 },
    { opacity: 1, transform: `translateX(${startX}px)`, offset: 300 / land },
    { opacity: 1, transform: `translateX(${startX}px)`, offset: leave / land },
    { opacity: 1, transform: `translateX(${endX}px)`, offset: 0.96 },
    { opacity: 0, transform: `translateX(${endX}px)` },
  ], { duration: land, delay: SCENE_IN_MS, easing: "linear" });
  // The flight bends: across on an ease-out, down on an ease-in, so the card
  // first slides toward the chart's left and then drops onto its quarter.
  animate($("fly"), [{ transform: `translateX(${startX}px)` }, { transform: `translateX(${endX}px)` }],
    { duration: FLY_MS, delay: SCENE_IN_MS + leave, easing: EASE_OUT, fill: "backwards" });
  animate($("fly-drop"), [{ transform: `translateY(${startY}px)` }, { transform: `translateY(${endY}px)` }],
    { duration: FLY_MS, delay: SCENE_IN_MS + leave, easing: "cubic-bezier(0.55, 0.055, 0.675, 0.19)", fill: "both" });
  // Shrink to the dot: evenly at first so the text stays a card, then
  // squeezed to a round dot of the dot's own size in the last stretch,
  // turning the dark of the dot's ring as it goes.
  // Each stretch has its own curve (the keyframe's `easing`), so the card
  // stays readable for most of the flight and only becomes the dot at the end.
  animate(card, [
    { transform: "scale(1)", borderRadius: "0.625rem", backgroundColor: token("--fill"), easing: EASE_IN_OUT },
    { transform: "scale(0.3)", borderRadius: "1.25rem", backgroundColor: token("--fill"), offset: 0.7, easing: "cubic-bezier(0.55, 0.055, 0.675, 0.19)" },
    { transform: `scale(${dotSize / width}, ${dotSize / height})`, borderRadius: "50%", backgroundColor: TEXT },
  ], { duration: FLY_MS, delay: SCENE_IN_MS + leave, easing: "linear", fill: "both" });
  // Landing: the real dot takes over, one ring spreads from it, then the label.
  later(SCENE_IN_MS + land - 60, () => {
    spot.transition().duration(120).attr("opacity", 1);
    crowd.dot.select(".ring").attr("r", 7).attr("opacity", 0.7)
      .transition().duration(700).ease(d3.easeCubicOut).attr("r", 30).attr("opacity", 0);
    labelParts.transition().delay(180).duration(300).ease(d3.easeCubicOut).attr("opacity", 1);
  });
}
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

// --------------------------------------------------------------- navigation
let current = -1;
const caption = $("caption");
function show(forward) {
  const beat = BEATS[current];
  for (const scene of document.querySelectorAll(".scene")) scene.classList.toggle("on", scene.id === "scene-" + beat.scene);

  // The rail: one lit box, or every box with its done or skipped mark.
  rail.classList.toggle("proof", Boolean(beat.proof));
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

  // The caption is swapped in place with a short fade. It never slides.
  // The "why" line fades only when its words change, so a run of beats that
  // share one reason keeps it perfectly still.
  const why = $("why");
  const whyChanged = why.textContent !== beat.why();
  why.textContent = beat.why();
  caption.textContent = beat.caption();
  for (const line of whyChanged ? [why, caption] : [caption]) {
    line.classList.remove("swap");
    if (!calm.matches) { void line.offsetWidth; line.classList.add("swap"); }
  }

  const inStep = beatsInStep(beat.step);
  const part = inStep.length > 1 ? `, part ${inStep.indexOf(beat) + 1} of ${inStep.length}` : "";
  $("where").textContent = `Step ${beat.step} of ${lastStep}, ${STEP_TITLES[beat.step]}${part}`;
  $("drawer-step").textContent = `Step ${beat.step}, ${STEP_TITLES[beat.step]}`;
  $("drawer-notes").replaceChildren(...(DATA.notes[String(beat.step)] || []).map((note) => element("li", "", note)));
  $("back").disabled = current === 0;
  $("next").disabled = current === BEATS.length - 1;

  // The replays play only when the beat is entered going forward, and never
  // when the viewer has asked for less motion.
  if (forward && !calm.matches) {
    if (beat.id === "spark") playScan();
    if (beat.id === "crowd") playCrowd();
    if (beat.id === "answer") playAnswer();
  }
}

// The keyword rule's verdict, shown under the model's on the one beat about the rule.
function showRule(config) {
  const target = $("verdict-rule");
  target.classList.toggle("show", Boolean(config.rule));
  if (!config.rule) return;
  const example = exampleOf(config.example);
  const live = LIVE[example.id];
  const guide = STAGE_WORDS[example.guide_stage].name.toLowerCase();
  const right = live.stage === example.guide_stage;
  writeVerdict(target, "The keyword rule says", live.stage,
    [checkLine(right, right ? `Our labelling guide says ${guide} too.` : `Our labelling guide says ${guide}.`)]);
}

function go(target) {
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
  else return;
  event.preventDefault();
});
$("back").addEventListener("click", () => go(current - 1));
$("next").addEventListener("click", () => go(current + 1));

go(0);
