// Draws every panel of the results explorer with D3.
//
// How the page works: `state` holds every choice the viewer has made. Each
// control changes one entry of `state` and calls renderAll(), which updates
// every panel. Updating everything on every change is simple and cannot
// leave one chart out of date, and with a few hundred marks it takes a few
// milliseconds.
//
// The marks of a chart (lines, dots, labels) are created once and then kept.
// A later render gives the same marks their new positions, and D3 moves them
// there over about a third of a second. The viewer sees the line they chose
// slide to its new place, so they can follow what their click changed. A
// chart that was wiped and redrawn would only blink.
//
// Every panel is evidence for one question, "Is Big Tech's AI spending paying
// off?". So the sentence beside each large figure ends by saying what the
// figure means for that question, and that ending is chosen from the data
// (e.g. clearOrNot), so it stays true if the result tables change. The top of
// the page and its closing answer quote the paper's central case and do not
// follow the controls (see "the answer" near the end of this file).
//
// The page opens on the paper's central case (see `state`). The first three
// sections share that choice, so a visitor who has read the paper meets the
// paper's figures in each of them.
//
// No number is worked out here except the four-quarter averages of the two
// adoption panels. Every other figure is looked up in data.js, which build_explorer.py copies
// from the project's result tables. A lookup that finds no row, or more than
// one, stops with an error. It never falls back to a default.
"use strict";

const DATA = window.EXPLORER_DATA;
if (!window.d3 || !DATA) {
  // Say so on the page: a blank page in front of an audience explains nothing.
  const message = "This page could not load " + (window.d3 ? "data.js" : "the D3 library in vendor/") +
    ". Run `python -m src.charts.build_explorer` and keep index.html, data.js, explorer.js and vendor/ in one folder.";
  const box = document.getElementById("load-error");
  box.textContent = message;
  box.style.display = "block";
  throw new Error(message);
}

// ------------------------------------------------------------------ the look
// Colours are read from the CSS custom properties at the top of index.html,
// so the charts and the page share one palette. A missing name stops the page
// with an error. It is never replaced by a default colour.
const rootStyle = getComputedStyle(document.documentElement);
function token(name) {
  const value = rootStyle.getPropertyValue(name).trim();
  if (!value) throw new Error(`index.html does not define the colour ${name}`);
  return value;
}
const ACCENT = token("--accent"); // the viewer's own choice, and the series the chart is about
const CONTEXT = token("--context"); // marks that are background, not the point
const CONTEXT_STRONG = token("--context-strong"); // a comparison line that still has to be read
const MUTED = token("--text-muted");
const SURFACE = token("--surface");
const FILL = token("--fill"); // a faint band behind chart marks
// The four stages are ordered (none < talks < testing < using), so they get
// one hue from light to dark, and "none" gets grey because it is an absence.
const STAGE_STYLE = {
  none: { colour: token("--stage-none"), name: "No AI", meaning: "Nothing about AI in the company's reports or calls." },
  talks: { colour: token("--stage-talks"), name: "Talks", meaning: "Mentions AI as a trend, a risk or a plan, with nothing concrete under way." },
  testing: { colour: token("--stage-testing"), name: "Testing", meaning: "Runs a pilot or a trial, or is developing an AI product that is not yet on sale." },
  using: { colour: token("--stage-using"), name: "Using", meaning: "Has AI in regular use in its own operations, or in a product customers can buy." },
};
// Blue for the group the comparison is about, grey for the group it is compared with.
const GROUP_STYLE = {
  high_ai: { colour: ACCENT, name: "Most exposed third of industries", shortName: "Most exposed third" },
  low_ai: { colour: CONTEXT_STRONG, name: "Least exposed third of industries", shortName: "Least exposed third" },
};
const ANCHOR_NAMES = { low: "low", high: "high" };
// ChatGPT came out on 30 Nov 2022, inside the fourth quarter of 2022.
const CHATGPT_QUARTER = "2022Q4";
const QUARTERS_IN_AVERAGE = 4;
// Below this width (a phone) charts get smaller dots and fewer axis labels.
const NARROW = 520;

// --------------------------------------------------------------------- motion
// When a choice changes, marks travel to their new place in MOVE_MS with an
// ease-out curve: fast at first, so the chart answers the click at once, then
// slowing into place. A viewer who has asked their system for reduced motion
// gets the new state at once, with no movement.
const MOVE_MS = 350;
const FADE_MS = 200;
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
function moving(animate) {
  return animate && !reducedMotion.matches;
}

// Return something to set attributes on: a transition when the change should
// be animated, the plain selection when it should be instant. Any move still
// running on these marks is stopped first, so a second click made during a
// move starts from wherever the marks are now, and moves never queue up.
function glide(selection, animate) {
  selection.interrupt();
  return moving(animate) ? selection.transition().duration(MOVE_MS).ease(d3.easeCubicOut) : selection;
}

// The outline of an SVG path with its numbers taken out, e.g. "M#,#L#,#".
function pathShape(d) {
  return d ? d.replace(/-?\d*\.?\d+(?:e-?\d+)?/g, "#") : "";
}

// Change the outline of each path to `outlineOf(datum)`. D3 can bend one
// outline into another only when both have the same number of points. When
// they do, the path bends smoothly. When they do not (e.g. the four-quarter
// average has three fewer points than the single quarters), the new outline
// is swapped in and faded up, because bending it would draw nonsense shapes.
function morphPath(paths, outlineOf, animate) {
  paths.each(function (datum) {
    const path = d3.select(this).interrupt();
    const next = outlineOf(datum);
    if (!moving(animate)) {
      path.attr("d", next).attr("opacity", 1);
    } else if (pathShape(path.attr("d")) === pathShape(next)) {
      path.transition().duration(MOVE_MS).ease(d3.easeCubicOut).attr("d", next).attr("opacity", 1);
    } else {
      path.attr("d", next).attr("opacity", 0.3).transition().duration(FADE_MS).ease(d3.easeCubicOut).attr("opacity", 1);
    }
  });
}

// ----------------------------------------------------------------- formatting
const percent0 = d3.format(".0%");
const percent1 = d3.format(".1%");
const dollars = d3.format(".2f");
const count = d3.format(","); // a whole number with thousands separators, e.g. 6,256

// US$ millions as "$62bn" or "$3.4tn".
function money(millions) {
  return millions >= 1e6 ? `$${d3.format(".1f")(millions / 1e6)}tn` : `$${d3.format(".0f")(millions / 1e3)}bn`;
}

// "2026-11-23" as "23 Nov 2026". Parsed by hand so the viewer's time zone cannot shift the day.
function longDate(isoDate) {
  const [year, month, day] = isoDate.split("-").map(Number);
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return `${day} ${months[month - 1]} ${year}`;
}

// Quarters are counted as one number (year x 4 + quarter - 1), so "the
// quarter before" is minus one and an x-axis can place them evenly.
function quarterIndex(quarter) {
  const [year, number] = quarter.split("Q").map(Number);
  return year * 4 + number - 1;
}
function quarterLabel(index) {
  return `${Math.floor(index / 4)} Q${(index % 4) + 1}`;
}

// ----------------------------------------------------------------- the choices
// The values each control offers, read from the data so the page can never
// offer a choice the result tables do not hold.
function levels(rows, column) {
  return [...new Set(rows.map((row) => row[column]))].sort(d3.ascending);
}
function middle(values) {
  return values[Math.floor(values.length / 2)];
}

const CHOICES = {
  // true shows the paper's central case, false follows one combination of the three choices below.
  middle_case: [true, false],
  discount_rate: levels(DATA.required_paths, "discount_rate"),
  ai_margin: levels(DATA.required_paths, "ai_margin"),
  anchor: ["low", "high"],
  us_share: levels(DATA.payoff_grid, "us_share"),
  business_share: levels(DATA.payoff_grid, "business_share"),
  value_multiple: levels(DATA.payoff_grid, "value_multiple"),
  // false draws each quarter as it is, true draws the four-quarter average.
  smooth: [false, true],
  // The newer panels. Each list is the choices of one control, in the order shown.
  gap_measure: ["gap", "talks", "using"],
  reaction_variant: ["main", "surprise clipped 1st/99th", "surprise rank (0 to 1)"],
  spark_measure: ["speedup", "cost_per_gb", "wall_seconds"],
  label_measure: ["docs_per_hour", "usd_per_1000_docs"],
};
const REVENUE_CASE_KEYS = ["anchor", "discount_rate", "ai_margin"];
const PAYOFF_CHOICE_KEYS = ["us_share", "business_share", "value_multiple"];
const PAYOFF_KEYS = [...REVENUE_CASE_KEYS, ...PAYOFF_CHOICE_KEYS];

// The paper's central case: the middle 2035 revenue of the 18 required paths,
// and what customers must earn at that revenue. It is no single one of the 18
// paths, so build_explorer.py writes it as its own record (see middle_case there).
const MIDDLE = DATA.middle_case;

// What the page shows when it opens: the paper's central case, so that a
// visitor who has read the paper meets the same figures here. Below that, the
// middle of each assumption, and the Information sector (software, media and
// telecoms), where adoption is highest.
//
// `middle_case` and the three choices that name one combination (discount
// rate, margin, starting figure) are kept side by side. While middle_case is
// true the three are not shown as chosen, but they are remembered, so "One
// combination" returns to the line the visitor last followed. Before any
// choice that is the low start with the middle rate and margin.
const state = {
  middle_case: true,
  discount_rate: middle(CHOICES.discount_rate),
  ai_margin: middle(CHOICES.ai_margin),
  anchor: "low",
  us_share: middle(CHOICES.us_share),
  business_share: middle(CHOICES.business_share),
  value_multiple: middle(CHOICES.value_multiple),
  sector: "51",
  smooth: true,
  // The sector whose row is marked in the talking-against-using grid. It is
  // set to the first row of the grid once the grid's order is known (see TALK_ORDER).
  gap_sector: null,
  gap_measure: "gap",
  // The company result of the two comparison panels: operating margin first, as in the paper.
  outcome: DATA.exposure_effects[0].outcome,
  reaction_variant: "main",
  spark_measure: "speedup",
  label_measure: "docs_per_hour",
};

// Return the one row whose columns equal the current choices; stop if there is not exactly one.
function chosenRow(rows, keys) {
  const found = rows.filter((row) => keys.every((key) => row[key] === state[key]));
  if (found.length !== 1) {
    throw new Error(`expected one row for ${keys.map((key) => `${key}=${state[key]}`).join(", ")}, found ${found.length}`);
  }
  return found[0];
}

// ------------------------------------------------------------------- controls
// Fill a container with one radio button per option, drawn as the segments of
// one control. `key` names the entry of `state` it sets. A change made by the
// viewer animates the charts (renderAll(true)).
// Two controls in different sections can set the same choice (e.g. the
// discount rate). Radio buttons that share a `name` form one group in the
// browser, so each control's buttons are named after their own container,
// and the choice they set is kept in `data-key`.
function addSegments(containerId, key, labelOf) {
  const labels = d3.select(containerId).selectAll("label").data(CHOICES[key]).join("label");
  labels.append("input").attr("type", "radio").attr("name", containerId.slice(1)).attr("data-key", key)
    .on("change", (event, value) => {
      state[key] = value;
      // A discount rate, a margin or a starting figure names one combination, so picking one leaves the central case.
      if (REVENUE_CASE_KEYS.includes(key)) state.middle_case = false;
      renderAll(true);
    });
  labels.append("span").text(labelOf);
}

// Fill a drop-down with one entry per option. `options` hold a value and the
// text shown for it, and `key` names the entry of `state` the drop-down sets.
function addSelect(selectId, key, options) {
  d3.select(selectId).attr("data-key", key)
    .on("change", (event) => { state[key] = event.target.value; renderAll(true); })
    .selectAll("option").data(options).join("option")
    .attr("value", (option) => option.value).text((option) => option.text);
}

function revenueCaseLabel(path) {
  // Kept short so the whole label fits in the closed drop-down. The "?" beside the control spells out the three parts.
  return `${money(path.revenue_musd.at(-1))} (${percent0(path.discount_rate)} rate, ` +
    `${percent0(path.ai_margin)} margin, ${ANCHOR_NAMES[path.anchor]})`;
}

// One drop-down of revenue figures for 2035: the paper's central case first,
// then the 18 revenue cases, smallest 2035 figure first. Each option carries
// the entries of `state` it sets. The central case sets middle_case only and
// leaves the remembered combination alone. A revenue case sets its three
// choices and leaves the central case.
function addRevenueCaseSelect() {
  const paths = d3.sort(DATA.required_paths, (path) => path.revenue_musd.at(-1));
  const options = [
    { text: `${money(MIDDLE.required_2035_musd)}, the central case (the paper's)`, sets: { middle_case: true } },
    ...paths.map((path) => ({
      text: revenueCaseLabel(path),
      sets: { middle_case: false, ...Object.fromEntries(REVENUE_CASE_KEYS.map((key) => [key, path[key]])) },
    })),
  ];
  d3.select("#control-revenue-case")
    .on("change", (event) => {
      Object.assign(state, d3.select(event.target.selectedOptions[0]).datum().sets);
      renderAll(true);
    })
    .selectAll("option").data(options).join("option").text((option) => option.text);
}

function addSectorSelect() {
  d3.select("#control-sector")
    .on("change", (event) => { state.sector = event.target.value; renderAll(true); })
    .selectAll("option").data(d3.sort(DATA.sectors, (sector) => sector.name)).join("option")
    .attr("value", (sector) => sector.code).text((sector) => sector.name);
}

function startingRevenue(anchor) {
  return DATA.required_paths.find((path) => path.anchor === anchor).revenue_musd[0];
}

// Each "?" button shows or hides the short explanation of its control.
function addHintToggles() {
  d3.selectAll(".hint-toggle").on("click", function () {
    const opening = this.getAttribute("aria-expanded") !== "true";
    this.setAttribute("aria-expanded", String(opening));
    document.getElementById(this.getAttribute("aria-controls")).hidden = !opening;
  });
}

const viewName = (middleCase) => (middleCase ? "Central case" : "One combination");

function addControls() {
  addSegments("#control-view", "middle_case", viewName);
  addSegments("#control-discount-rate", "discount_rate", percent0);
  addSegments("#control-ai-margin", "ai_margin", percent0);
  addSegments("#control-anchor", "anchor", (anchor) => `${anchor === "low" ? "Low" : "High"}, ${money(startingRevenue(anchor))}`);
  addSegments("#control-us-share", "us_share", percent0);
  addSegments("#control-business-share", "business_share", percent0);
  addSegments("#control-value-multiple", "value_multiple", (multiple) => `$${dollars(multiple)}`);
  addSegments("#control-smooth", "smooth", (smooth) => (smooth ? "Four-quarter average" : "One quarter"));
  addRevenueCaseSelect();
  addSectorSelect();

  // The base-rate panel repeats the choices of the first chart.
  addSegments("#control-base-view", "middle_case", viewName);
  addSegments("#control-base-discount-rate", "discount_rate", percent0);
  addSegments("#control-base-ai-margin", "ai_margin", percent0);
  addSegments("#control-base-anchor", "anchor", (anchor) => `${anchor === "low" ? "Low" : "High"}, ${money(startingRevenue(anchor))}`);
  addSelect("#control-talk-sector", "gap_sector",
    d3.sort(DATA.talk_use_gap, (sector) => sector.name).map((sector) => ({ value: sector.code, text: sector.name })));
  addSegments("#control-talk-measure", "gap_measure", (measure) => TALK_MEASURES[measure].segment);
  addSegments("#control-talk-smooth", "smooth", (smooth) => (smooth ? "Four-quarter average" : "One quarter"));
  const outcomes = DATA.exposure_effects.map((effect) => ({ value: effect.outcome, text: OUTCOME_STYLE[effect.outcome].name }));
  addSelect("#control-exposure-outcome", "outcome", outcomes);
  addSelect("#control-usage-outcome", "outcome", outcomes);
  addSegments("#control-reaction-variant", "reaction_variant", (variant) => VARIANT_STYLE[variant].segment);
  addSegments("#control-spark-measure", "spark_measure", (measure) => SPARK_MEASURES[measure].segment);
  addSegments("#control-label-measure", "label_measure", (measure) => LABEL_MEASURES[measure].segment);
  addReactionCharts();
  addHintToggles();
}

// Make every control show the current state. Needed because two controls
// can set the same choice: the drop-down of panel 2 and the segments of panel 1.
function syncControls() {
  d3.selectAll(".segments input").property("checked", function (value) {
    // The central case is no single combination, so none of the three choices is shown as picked.
    if (state.middle_case && REVENUE_CASE_KEYS.includes(this.dataset.key)) return false;
    return state[this.dataset.key] === value;
  });
  d3.selectAll("select[data-key]").property("value", function () { return state[this.dataset.key]; });
  // The option whose every entry equals the current state: the central case, or the one matching revenue case.
  d3.select("#control-revenue-case").selectAll("option")
    .property("selected", (option) => Object.entries(option.sets).every(([key, value]) => state[key] === value));
  d3.select("#control-sector").property("value", state.sector);
}

// Write a panel's result: one large figure and the sentence that says what it measures.
// The figure is split at its first space, so the number itself ("0", "$3.2tn",
// "+2.1") is drawn large and the rest ("of 506", "a year", "points") smaller on
// the same baseline. The eye lands on the number first, and the figure takes
// less width.
function setFigure(id, value, sentence) {
  const split = value.indexOf(" ");
  const main = split === -1 ? value : value.slice(0, split);
  const rest = split === -1 ? "" : value.slice(split + 1);
  const figure = d3.select(`${id} .figure-value`).text("");
  figure.append("span").attr("class", "figure-main").text(main);
  if (rest) figure.append("span").attr("class", "figure-rest").text(rest);
  d3.select(`${id} .figure-text`).text(sentence);
}

// -------------------------------------------------------------- chart helpers
// Return the one child of `parent` with this tag and class, creating it the
// first time. This is what lets a mark live across renders and be moved
// to its new place instead of being deleted and redrawn.
function ensure(parent, tag, cssClass) {
  const found = parent.select(`${tag}.${cssClass}`);
  return found.empty() ? parent.append(tag).attr("class", cssClass) : found;
}

// Size an <svg> to its container and return a drawing area inside the margins.
// `layer(name)` returns a named group inside the area. Groups stack in the
// order they are first asked for, so a chart asks for its bottom layer first.
function frame(svgId, height, margin) {
  const svg = d3.select(svgId);
  const fullWidth = svg.node().parentNode.clientWidth;
  svg.attr("height", height).attr("viewBox", `0 0 ${fullWidth} ${height}`);
  const plot = ensure(svg, "g", "plot").attr("transform", `translate(${margin.left},${margin.top})`);
  return {
    plot,
    layer: (name) => ensure(plot, "g", name),
    // Never negative: a page measured before it is laid out (a background tab) has no width yet.
    width: Math.max(0, fullWidth - margin.left - margin.right),
    height: height - margin.top - margin.bottom,
    narrow: fullWidth < NARROW,
  };
}

function chartHeight() {
  return window.innerWidth < NARROW ? 300 : 380;
}

// Horizontal grid lines with the y-axis labels on the left, and no axis line.
// When the scale changes, the lines and labels slide to their new heights.
function drawYAxis(area, y, format, animate, ticks = 5) {
  const grid = area.layer("grid").classed("grid", true);
  glide(grid, animate).call(d3.axisLeft(y).ticks(ticks).tickSize(-area.width).tickFormat(format).tickPadding(10));
  return grid;
}

// The baseline and its labels. No tick marks: the labels sit under their values and that is enough.
function drawXAxis(area, axis, animate) {
  const group = area.layer("axis").classed("axis", true).attr("transform", `translate(0,${area.height})`);
  glide(group, animate).call(axis.tickSize(0).tickPadding(12));
}

// An x-axis of quarters with one label per year, placed at the first quarter.
function drawQuarterAxis(area, x, animate) {
  const [first, last] = x.domain();
  const everyYears = area.narrow ? 2 : 1;
  const yearStarts = d3.range(Math.ceil(first / 4) * 4, last + 1, 4 * everyYears);
  drawXAxis(area, d3.axisBottom(x).tickValues(yearStarts).tickFormat((index) => index / 4), animate);
}

// Give text a white outline, so it stays readable on top of lines.
function outlined(text) {
  return text.attr("stroke", SURFACE).attr("stroke-width", 4).attr("stroke-linejoin", "round").attr("paint-order", "stroke");
}

// A thin dashed line at the quarter ChatGPT came out, with a small label above the chart.
function drawChatGptMarker(area, x, animate) {
  drawEventMarker(area, x(quarterIndex(CHATGPT_QUARTER)), animate);
}

// The same marker at a given distance from the left of the chart, for charts
// whose x-axis is not a plain scale of quarters.
function drawEventMarker(area, at, animate) {
  const group = area.layer("chatgpt");
  const line = ensure(group, "line", "rule").attr("y1", -6).attr("y2", area.height)
    .attr("stroke", MUTED).attr("stroke-dasharray", "3 4");
  const label = outlined(ensure(group, "text", "marker-label")).attr("y", -12).attr("text-anchor", "middle")
    // On a phone the short form leaves room for the line labels beside it.
    .text(area.narrow ? "ChatGPT" : "ChatGPT released, Nov 2022");
  glide(line, animate).attr("x1", at).attr("x2", at);
  glide(label, animate).attr("x", at);
}

const tooltip = d3.select("#tooltip");
function showTooltip(event, html) {
  tooltip.html(html).style("display", "block");
  // Keep the box inside the window: flip it to the left of the pointer near the right edge.
  const box = tooltip.node().getBoundingClientRect();
  const left = event.clientX + 16 + box.width > window.innerWidth ? event.clientX - 16 - box.width : event.clientX + 16;
  tooltip.style("left", `${Math.max(4, left)}px`).style("top", `${Math.max(4, event.clientY - box.height - 12)}px`);
}
function hideTooltip() {
  tooltip.style("display", "none");
}

// Let the viewer point anywhere on a chart: a vertical line snaps to the
// nearest x value and a tooltip describes it. The invisible rectangle on
// top catches the pointer, so the target is the whole chart, not a thin line.
function addCrosshair(area, x, xValues, describe) {
  const group = area.layer("hover");
  const line = ensure(group, "line", "rule").attr("y1", 0).attr("y2", area.height)
    .attr("stroke", MUTED).style("display", "none");
  ensure(group, "rect", "catcher").attr("width", area.width).attr("height", area.height).attr("fill", "transparent")
    .on("pointermove pointerdown", (event) => {
      const pointerX = x.invert(d3.pointer(event)[0]);
      const nearest = d3.least(xValues, (value) => Math.abs(value - pointerX));
      line.attr("x1", x(nearest)).attr("x2", x(nearest)).style("display", null);
      showTooltip(event, describe(nearest));
    })
    .on("pointerleave", () => { line.style("display", "none"); hideTooltip(); });
}

// ------------------------------------------ panel 1: what share prices require
function drawRequiredChart(chosen, animate) {
  const area = frame("#chart-required", chartHeight(), { top: 28, right: 24, bottom: 36, left: 56 });
  const years = DATA.path_years;
  const x = d3.scaleLinear().domain(d3.extent(years)).range([0, area.width]);
  // The y-axis covers all 18 paths and never changes, so a line that moves up really is higher.
  const top = d3.max(DATA.required_paths, (path) => path.revenue_musd.at(-1));
  const y = d3.scaleLinear().domain([0, top]).nice().range([area.height, 0]);
  const line = d3.line().x((revenue, i) => x(years[i])).y(y);

  drawYAxis(area, y, (millions) => `$${millions / 1e6}tn`, false);
  drawXAxis(area, d3.axisBottom(x).ticks(area.narrow ? 5 : 10).tickFormat(d3.format("d")), false);
  // All 18 paths stay on the chart in grey. The chosen one is drawn again on
  // top in blue, as one line that bends from the old choice to the new one.
  area.layer("others").selectAll("path").data(DATA.required_paths).join("path")
    .attr("d", (path) => line(path.revenue_musd)).attr("fill", "none").attr("stroke", CONTEXT).attr("stroke-width", 1.25);
  const chosenLine = area.layer("chosen").selectAll("path").data([chosen]).join("path")
    .attr("fill", "none").attr("stroke", ACCENT).attr("stroke-width", 3).attr("stroke-linejoin", "round").attr("stroke-linecap", "round");
  // The central case is a 2035 figure and not a path, so it has no blue line:
  // the line fades out and the 18 grey lines are the whole picture.
  if (state.middle_case) glide(chosenLine, animate).attr("opacity", 0);
  else morphPath(chosenLine, (path) => line(path.revenue_musd), animate);

  labelSpread(area, x, y, animate);
  labelPathEnds(area, x, y, chosen, animate);
  addCrosshair(area, x, years, (year) => `<b>${year}</b>${money(chosen.revenue_musd[years.indexOf(year)])} of AI revenue`);
  // The tooltip reads the chosen path year by year. The central case has a figure for 2035 only, so it gets no tooltip.
  area.layer("hover").style("display", state.middle_case ? "none" : null);
}

// In the central case, name the smallest and the largest of the 18 figures
// for 2035 at the right-hand end of their lines. They are the range the
// sentence beside the large figure gives.
function labelSpread(area, x, y, animate) {
  const lastYear = DATA.path_years.at(-1);
  const labels = [
    { name: "highest", revenue: MIDDLE.highest_required_2035_musd, dy: -10, text: "Highest" },
    { name: "lowest", revenue: MIDDLE.lowest_required_2035_musd, dy: 22, text: "Lowest" },
  ];
  const texts = outlined(area.layer("spread").selectAll("text").data(labels, (label) => label.name).join("text"))
    .attr("class", "marker-label").attr("text-anchor", "end").attr("x", x(lastYear) - 2)
    .attr("y", (label) => y(label.revenue) + label.dy).text((label) => `${label.text}, ${money(label.revenue)}`);
  glide(texts, animate).attr("opacity", state.middle_case ? 1 : 0);
}

// A dot and a figure at the first and the last year of the chosen path. In
// the central case the last-year dot moves to the middle 2035 figure, which
// lies between the 9th and the 10th line, and the first-year dot is hidden
// because the central case has no single starting figure.
function labelPathEnds(area, x, y, chosen, animate) {
  const years = DATA.path_years;
  const middle = state.middle_case;
  const ends = [
    { year: years[0], revenue: chosen.revenue_musd[0], anchor: "start", dx: 2, shown: !middle },
    { year: years.at(-1), revenue: middle ? MIDDLE.required_2035_musd : chosen.revenue_musd.at(-1), anchor: "end", dx: -2,
      shown: true, note: middle ? "Central case, " : "" },
  ];
  const groups = area.layer("ends").selectAll("g").data(ends).join((enter) => {
    const group = enter.append("g");
    group.append("circle").attr("r", 5.5).attr("fill", ACCENT).attr("stroke", SURFACE).attr("stroke-width", 2);
    outlined(group.append("text").attr("class", "value-label"));
    return group;
  });
  // The dot and its label sit in one group, so moving the group moves both together.
  glide(groups, animate).attr("transform", (end) => `translate(${x(end.year)},${y(end.revenue)})`)
    .attr("opacity", (end) => (end.shown ? 1 : 0));
  groups.select("text").attr("x", (end) => end.dx).attr("y", -14).attr("text-anchor", (end) => end.anchor)
    .text((end) => `${end.note || ""}${money(end.revenue)} in ${end.year}`);
}

function renderRequired(animate) {
  // In the central case this is the combination the visitor last followed. Its
  // line is kept, unseen, so that "One combination" has a line to return to.
  const chosen = chosenRow(DATA.required_paths, REVENUE_CASE_KEYS);
  const years = DATA.path_years;
  drawRequiredChart(chosen, animate);
  if (state.middle_case) {
    // The large figure is kept as short as "56% a year", so it fits a phone on one line.
    setFigure("#result-required", `${money(MIDDLE.required_2035_musd)} a year`,
      // The range across the combinations is not repeated here: the chart labels its highest and lowest line.
      `of AI revenue by ${years.at(-1)} in the central case. ` +
      "The spending pays off only if that revenue arrives.");
    d3.select("#caption-required").text(
      `US$ trillions. Grey lines are the ${MIDDLE.n_paths} combinations of the assumptions, and the blue dot is their middle for ${years.at(-1)}.`);
    return;
  }
  setFigure("#result-required", `${percent0(chosen.required_growth)} a year`,
    `is how fast the builders' AI revenue must grow for ${years.length - 1} years, ` +
    `from ${money(chosen.revenue_musd[0])} in ${years[0]} to ${money(chosen.revenue_musd.at(-1))} in ${years.at(-1)}. ` +
    "The spending pays off only if that growth arrives.");
  d3.select("#caption-required").text(
    `US$ trillions. The blue line follows your choices, and the grey lines are the other ${MIDDLE.n_paths - 1} combinations.`);
}

// ------------------------------------------- panel 2: what customers must earn
// Place each dot at its exact growth rate and stack dots that would overlap.
// Works along the sorted dots and puts each on the lowest row where it
// touches no dot already placed. Returns the dots with `cx` and `row` added.
function stackDots(stretches, x, radius) {
  const placed = [];
  for (const stretch of d3.sort(stretches, (s) => s.real_growth)) {
    const cx = x(stretch.real_growth);
    let row = 0;
    while (placed.some((dot) => dot.row === row && Math.abs(dot.cx - cx) < 2 * radius + 1)) row += 1;
    placed.push({ ...stretch, cx, row });
  }
  return placed;
}

// A vertical line at one growth rate with a label beside its top. `marker`
// holds: name (which marker), at (x position), labelY, text, colour, width,
// dash and labelClass.
function drawRateMarker(area, marker, animate) {
  const group = area.layer(`marker-${marker.name}`);
  const line = ensure(group, "line", "rule").attr("y1", marker.labelY - 14).attr("y2", area.height)
    .attr("stroke", marker.colour).attr("stroke-width", marker.width).attr("stroke-dasharray", marker.dash);
  const label = outlined(ensure(group, "text", marker.labelClass)).attr("y", marker.labelY).text(marker.text);
  // The label goes on the side of the line that has more room. When it has to
  // change sides it jumps there, because a label sliding through its own line is harder to follow.
  const anchor = marker.at > area.width / 2 ? "end" : "start";
  const sameSide = label.attr("text-anchor") === anchor;
  label.attr("text-anchor", anchor);
  glide(line, animate).attr("x1", marker.at).attr("x2", marker.at);
  glide(label, animate && sameSide).attr("x", marker.at + (anchor === "end" ? -8 : 8));
}

function drawPayoffChart(row, animate) {
  const narrow = window.innerWidth < NARROW;
  const radius = narrow ? 5 : 8;
  const margin = { top: 64, right: 16, bottom: 62, left: 16 };
  // The x-axis spans every past stretch and every needed rate in the data, so it never changes.
  const rates = [...DATA.profit_history.map((s) => s.real_growth),
    ...[...DATA.payoff_grid, ...MIDDLE.payoff_grid].map((r) => r.needed_real_profit_growth)];
  const fullWidth = d3.select("#chart-payoff").node().parentNode.clientWidth;
  const x = d3.scaleLinear().domain(d3.extent(rates)).nice().range([0, fullWidth - margin.left - margin.right]);
  const dots = stackDots(DATA.profit_history, x, radius);
  const rowHeight = 2 * radius + 1;
  const dotsHeight = (d3.max(dots, (dot) => dot.row) + 1) * rowHeight + 8;
  const area = frame("#chart-payoff", dotsHeight + margin.top + margin.bottom, margin);

  drawXAxis(area, d3.axisBottom(x).ticks(narrow ? 5 : 8).tickFormat(percent0), false);
  ensure(area.layer("axis-title"), "text", "axis-title").attr("x", area.width / 2).attr("y", area.height + 52)
    .attr("text-anchor", "middle").text("Growth of US corporate profits a year, after inflation");
  // The usual rate's label sits one line below the needed rate's, so the two never overlap.
  drawRateMarker(area, {
    name: "usual", at: x(row.profit_trend_real), labelY: -14, text: `Usual pace, ${percent1(row.profit_trend_real)}`,
    colour: MUTED, width: 1, dash: "3 4", labelClass: "marker-label",
  }, animate);
  // The needed rate is the viewer's own result, so it is drawn in the accent.
  drawRateMarker(area, {
    name: "needed", at: x(row.needed_real_profit_growth), labelY: -40,
    text: `Needed with AI, ${percent1(row.needed_real_profit_growth)} a year`,
    colour: ACCENT, width: 2.5, dash: null, labelClass: "value-label",
  }, animate);
  // The dots never move: only their colour changes, as the needed rate passes them.
  const circles = area.layer("dots").selectAll("circle").data(dots, (dot) => dot.start_year).join("circle")
    .attr("cx", (dot) => dot.cx).attr("cy", (dot) => area.height - radius - 4 - dot.row * rowHeight).attr("r", radius)
    .on("pointermove pointerdown", (event, dot) => showTooltip(event,
      `<b>${dot.start_year} to ${dot.end_year}</b>Profits grew ${percent1(dot.real_growth)} a year after inflation`))
    .on("pointerleave", hideTooltip);
  glide(circles, animate).attr("fill", (dot) => (dot.real_growth >= row.needed_real_profit_growth ? ACCENT : CONTEXT));
}

function stretchesReaching(row) {
  return Math.round(row.share_of_windows_reaching * DATA.profit_history.length);
}

// What the count of past stretches means for the question: whether customers
// could earn enough to keep paying. A tenth of the stretches or fewer counts
// as "the best years on record".
const BEST_YEARS_SHARE = 0.1;
function payoffVerdict(row) {
  if (stretchesReaching(row) === 0) return "Customers could pay only with profit growth that has never happened.";
  return row.share_of_windows_reaching <= BEST_YEARS_SHARE
    ? "Customers could pay only in a repeat of the best years on record."
    : "Customers could pay if profits grow as fast as they have done before.";
}

// The past nine-year stretches at least as fast as `growth`, fastest first.
// A reader wants to know WHICH years matched the bar, not only how many, so
// they are named whenever there are few enough to read in one sentence.
const MAX_NAMED_STRETCHES = 3;
function fastStretches(growth) {
  return DATA.profit_history.filter((stretch) => stretch.real_growth >= growth)
    .sort((a, b) => b.real_growth - a.real_growth);
}
function stretchYears(stretch) {
  return `${stretch.start_year} to ${stretch.end_year}`;
}
// e.g. "1958 to 1967 (7.1%) and 2001 to 2010 (6.9%)".
function listStretches(stretches, withGrowth) {
  const names = stretches.map((stretch) =>
    stretchYears(stretch) + (withGrowth ? ` (${percent1(stretch.real_growth)})` : ""));
  return names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
}

// Yearly US corporate profits (BEA, US$ billions). A fast stretch that
// starts the year profits fell partly measures a rebound, while the AI case
// starts from the latest year, so the page says both when that is so.
const PROFITS = new Map(DATA.profit_levels.map((row) => [row.year, row.profits_busd]));
const LATEST_PROFIT_YEAR = d3.max(DATA.profit_levels, (row) => row.year);
const LATEST_IS_RECORD = PROFITS.get(LATEST_PROFIT_YEAR) === d3.max(DATA.profit_levels, (row) => row.profits_busd);
// The change in profits from the year before a stretch to its first year.
function startChange(stretch) {
  return PROFITS.get(stretch.start_year) / PROFITS.get(stretch.start_year - 1) - 1;
}
// e.g. "Both started the year profits fell (11% in 1958, 5% in 2001), so part
// of their growth may be a rebound. The AI case starts from 2025, when profits
// were the highest on record." Empty unless every named stretch started with a fall.
function reboundSentence(stretches) {
  if (stretches.length === 0 || stretches.length > MAX_NAMED_STRETCHES) return "";
  if (!stretches.every((stretch) => startChange(stretch) < 0)) return "";
  const subject = stretches.length === 1 ? "It" : stretches.length === 2 ? "Both" : "All";
  const falls = stretches.map((stretch) => `${percent0(-startChange(stretch))} in ${stretch.start_year}`).join(", ");
  return `${subject} started the year profits fell (${falls}), so part of ${stretches.length === 1 ? "its" : "their"} ` +
    "growth may be a rebound. " +
    (LATEST_IS_RECORD ? `The AI case starts from ${LATEST_PROFIT_YEAR}, when profits were the highest on record. ` : "");
}

// " (1958 to 1967 and 2001 to 2010)", or nothing when there are none or too many to list.
function namedYears(stretches) {
  return stretches.length > 0 && stretches.length <= MAX_NAMED_STRETCHES ? ` (${listStretches(stretches, false)})` : "";
}

// The sentence beside the large "2 of 70" figure.
function payoffSentence(row) {
  // The usual pace is not repeated here: the chart marks it.
  const fast = fastStretches(row.needed_real_profit_growth);
  const which = fast.length === 0 ? ""
    : fast.length <= MAX_NAMED_STRETCHES
      ? `${fast.length === 1 ? "It was" : "They were"} ${listStretches(fast, true)}. `
      : `The fastest was ${listStretches(fast.slice(0, 1), true)}. `;
  return `nine-year stretches since ${DATA.profit_history[0].start_year} saw US profits grow the ` +
    `${percent1(row.needed_real_profit_growth)} a year after inflation that customers would need. ` +
    which + reboundSentence(fast) + payoffVerdict(row);
}

// The three smaller figures that lead to the needed growth rate.
function payoffFacts(row) {
  return [
    { value: money(row.ai_bill_musd), meaning: `paid by US businesses to the five builders for AI in ${DATA.path_years.at(-1)}` },
    { value: `$${dollars(row.ai_bill_per_100_sales)}`, meaning: "of every $100 of US business sales goes on that bill" },
    {
      value: percent0(row.profit_lift_before_ai_bill),
      meaning: `higher US corporate profits needed, before the AI bill is paid, to get $${dollars(row.value_multiple)} back for each $1`,
    },
  ];
}

// The three cases the project's README quotes, for comparison with the viewer's own choice.
function headlineNote() {
  const parts = DATA.headline_cases.map((row) =>
    `${percent1(row.needed_real_profit_growth)} (reached in ${stretchesReaching(row)} of ${DATA.profit_history.length} stretches)`);
  return `The project's mild, middle and demanding cases need ${parts[0]}, ${parts[1]} and ${parts[2]}. ` +
    "The usual pace is the average of 1995 to 2025. " +
    "The stretches overlap, so the dots hold only about 8 fully separate periods.";
}

// ------------------------- profits beside share prices (Shiller's S&P 500)
// Both lines are 100 in 1947 and drawn on a log scale, where the same
// slope means the same growth a year wherever the line sits. On an ordinary
// scale the early years would be squashed flat at the bottom.
const PRICES = new Map(DATA.profits_and_prices.map((row) => [row.year, row]));
const PRICE_LINES = [
  { key: "real_profits_index", name: "Profits", colour: ACCENT },
  { key: "real_stock_price_index", name: "Share prices", colour: CONTEXT_STRONG },
];
const LOG_TICKS = [100, 200, 500, 1000, 2000, 5000, 10000];

// Growth a year of one column over a stretch, from its first year to its last.
function growthOver(stretch, key) {
  const years = stretch.end_year - stretch.start_year;
  return (PRICES.get(stretch.end_year)[key] / PRICES.get(stretch.start_year)[key]) ** (1 / years) - 1;
}

// e.g. "In the shaded stretches profits grew as fast as AI needs. Share prices
// grew 6.2% a year after inflation in 1958 to 1967, but fell 2.8% a year in
// 2001 to 2010." Empty when no stretch reached the bar or too many did to list.
function pricesSentence(stretches) {
  if (stretches.length === 0 || stretches.length > MAX_NAMED_STRETCHES) return "";
  const growths = stretches.map((stretch) => growthOver(stretch, "real_stock_price_index"));
  const parts = stretches.map((stretch, i) =>
    `${growths[i] >= 0 ? "grew" : "fell"} ${percent1(Math.abs(growths[i]))} a year` +
    `${i === 0 ? " after inflation" : ""} in ${stretchYears(stretch)}`);
  // "but" only when prices went different ways in the stretches.
  const mixed = growths.some((g) => g >= 0) && growths.some((g) => g < 0);
  const joined = parts.length < 2 ? parts[0]
    : `${parts.slice(0, -1).join(", ")}${mixed ? ", but" : " and"} ${parts.at(-1)}`;
  return `In the shaded ${stretches.length === 1 ? "stretch" : "stretches"} profits grew as fast as customers would need. ` +
    `Share prices ${joined}.`;
}

function drawPricesChart(row, animate) {
  // The right margin holds each line's name beside its last point.
  const area = frame("#chart-prices", chartHeight(), { top: 24, right: 100, bottom: 36, left: 52 });
  const years = DATA.profits_and_prices.map((one) => one.year);
  const x = d3.scaleLinear().domain(d3.extent(years)).range([0, area.width]);
  const values = DATA.profits_and_prices.flatMap((one) => PRICE_LINES.map((series) => one[series.key]));
  // No .nice() here: on a log scale it would round the ends out to whole
  // powers of ten and leave most of the chart empty.
  const y = d3.scaleLog().domain(d3.extent(values)).range([area.height, 0]);
  const ticks = LOG_TICKS.filter((tick) => tick >= y.domain()[0] && tick <= y.domain()[1]);

  // The stretches that reached the viewer's needed rate are shaded, so the
  // reader can see what share prices did while profits grew that fast.
  const fast = fastStretches(row.needed_real_profit_growth);
  area.layer("bands").selectAll("rect").data(fast, (stretch) => stretch.start_year).join("rect")
    .attr("x", (stretch) => x(stretch.start_year)).attr("width", (stretch) => x(stretch.end_year) - x(stretch.start_year))
    .attr("y", 0).attr("height", area.height).attr("fill", FILL);

  const grid = area.layer("grid").classed("grid", true);
  grid.call(d3.axisLeft(y).tickValues(ticks).tickSize(-area.width).tickFormat(d3.format(",")).tickPadding(10));
  drawXAxis(area, d3.axisBottom(x).ticks(area.narrow ? 5 : 8).tickFormat(d3.format("d")), false);

  const line = (key) => d3.line().x((one) => x(one.year)).y((one) => y(one[key]))(DATA.profits_and_prices);
  area.layer("lines").selectAll("path").data(PRICE_LINES, (series) => series.key).join("path")
    .attr("d", (series) => line(series.key)).attr("fill", "none").attr("stroke", (series) => series.colour)
    .attr("stroke-width", 2.5).attr("stroke-linejoin", "round").attr("stroke-linecap", "round");

  // Each line is named just right of its last point, so the chart needs no colour key.
  const last = DATA.profits_and_prices.at(-1);
  outlined(area.layer("names").selectAll("text").data(PRICE_LINES, (series) => series.key).join("text"))
    .attr("class", "series-label").attr("x", area.width + 8).attr("y", (series) => y(last[series.key]) + 5)
    .style("fill", (series) => series.colour).text((series) => series.name);

  addCrosshair(area, x, years, (year) => {
    const one = PRICES.get(year);
    return `<b>${year}</b>` + PRICE_LINES.map((series) =>
      `${series.name} ${d3.format(",.0f")(one[series.key])}`).join("<br>");
  });
  d3.select("#caption-prices").text(
    `Both are 100 in ${years[0]}. Equal steps up the scale mean equal growth. ${pricesSentence(fast)}`.trim());
}

function renderPayoff(animate) {
  // The central case has its own rows, one per choice of US share, new-value share and cash back.
  const row = state.middle_case ? chosenRow(MIDDLE.payoff_grid, PAYOFF_CHOICE_KEYS) : chosenRow(DATA.payoff_grid, PAYOFF_KEYS);
  drawPayoffChart(row, animate);
  setFigure("#result-payoff", `${stretchesReaching(row)} of ${DATA.profit_history.length}`, payoffSentence(row));
  const facts = d3.select("#facts-payoff").selectAll("div").data(payoffFacts(row)).join((enter) => {
    const fact = enter.append("div");
    fact.append("dt");
    fact.append("dd");
    return fact;
  });
  facts.select("dt").text((fact) => fact.value);
  facts.select("dd").text((fact) => fact.meaning);
  d3.select("#note-payoff").text(headlineNote());
  drawPricesChart(row, animate);
  renderProductivity(row, animate);
}

// ------------------------------------------------ panel 3: who is adopting AI
// Turn a table's quarterly rows into one point per quarter between the first
// and the last. With `smooth`, a point is the plain average of that quarter
// and the three before it, which always include exactly one first quarter.
// A point whose quarters are not all in the data (a row left out because it
// covered too few firms, or the first three quarters of an average) gets
// ok = false and is not drawn. It is never filled in with a guess.
function stagePoints(rows, smooth) {
  const byIndex = new Map(rows.map((row) => [quarterIndex(row.quarter), row]));
  const [first, last] = d3.extent(byIndex.keys());
  const span = smooth ? QUARTERS_IN_AVERAGE : 1;
  return d3.range(first, last + 1).map((index) => {
    const quarters = d3.range(index - span + 1, index + 1).map((i) => byIndex.get(i));
    const ok = quarters.every(Boolean);
    const point = { index, ok, firms: ok ? byIndex.get(index).n_firms : null };
    for (const stage of DATA.stages) point[stage] = ok ? d3.mean(quarters, (row) => row[`share_${stage}`]) : 0;
    return point;
  });
}

function quarterScale(points, area) {
  const drawn = points.filter((point) => point.ok);
  return d3.scaleLinear().domain(d3.extent(drawn, (point) => point.index)).range([0, area.width]);
}

// The last point that can be drawn; stop if there is none, since there is then nothing true to show.
function latestPoint(points) {
  const latest = points.filter((point) => point.ok).at(-1);
  if (!latest) throw new Error("no quarter has enough data to draw");
  return latest;
}

function pointHeading(point) {
  const label = quarterLabel(point.index);
  return state.smooth ? `Average of the four quarters to ${label}` : label;
}

// Move labels apart so that none sits closer than `gap` to the next. `labels`
// are sorted from the top of the chart down and each has a wanted height `y`.
// The first pass pushes labels down off the one above; the second pushes them
// back up if that ran past the bottom of the chart.
function spreadLabels(labels, gap, lowest) {
  for (let i = 1; i < labels.length; i += 1) labels[i].y = Math.max(labels[i].y, labels[i - 1].y + gap);
  labels.at(-1).y = Math.min(labels.at(-1).y, lowest);
  for (let i = labels.length - 2; i >= 0; i -= 1) labels[i].y = Math.min(labels[i].y, labels[i + 1].y - gap);
  return labels;
}

function drawSectorChart(points, animate) {
  // The right margin holds each band's name, written beside the band's right-hand end.
  const area = frame("#chart-sector", chartHeight(), { top: 34, right: 70, bottom: 36, left: 52 });
  const x = quarterScale(points, area);
  const y = d3.scaleLinear().domain([0, 1]).range([area.height, 0]);
  // "Using" sits at the bottom, so its height reads straight off the axis.
  const layers = d3.stack().keys([...DATA.stages].reverse())(points);
  const band = d3.area().defined((d) => d.data.ok).x((d) => x(d.data.index)).y0((d) => y(d[0])).y1((d) => y(d[1]));

  const bands = area.layer("bands").selectAll("path").data(layers, (layer) => layer.key).join("path")
    .attr("fill", (layer) => STAGE_STYLE[layer.key].colour).attr("stroke", SURFACE).attr("stroke-width", 1.5);
  morphPath(bands, band, animate);
  // The grid is drawn over the bands in thin white lines (the on-fill style in index.html).
  drawYAxis(area, y, percent0, false).classed("on-fill", true);
  drawQuarterAxis(area, x, animate);
  drawChatGptMarker(area, x, animate);

  // Name each band at the middle of its right-hand end, so no colour key has to be looked up.
  const lastIndex = points.indexOf(latestPoint(points));
  const names = spreadLabels(
    [...layers].reverse().map((layer) => ({ stage: layer.key, y: y((layer[lastIndex][0] + layer[lastIndex][1]) / 2) })), 18, area.height);
  const nameLabels = area.layer("band-names").selectAll("text").data(names, (name) => name.stage).join("text")
    .attr("class", "series-label").attr("x", area.width + 10).attr("dominant-baseline", "central")
    .text((name) => STAGE_STYLE[name.stage].name);
  glide(nameLabels, animate).attr("y", (name) => name.y);

  const byIndex = new Map(points.filter((point) => point.ok).map((point) => [point.index, point]));
  addCrosshair(area, x, [...byIndex.keys()], (index) => sectorTooltip(byIndex.get(index)));
}

function sectorTooltip(point) {
  const lines = [...DATA.stages].reverse().map((stage) => `${STAGE_STYLE[stage].name} ${percent0(point[stage])}`);
  return `<b>${pointHeading(point)}</b>${lines.join("<br>")}<br>${point.firms} companies in ${quarterLabel(point.index)}`;
}

function sectorCountSentence(sector) {
  const latest = sector.quarters.at(-1);
  const [fewest, most] = d3.extent(sector.quarters, (row) => row.n_firms);
  return `The sector chart rests on ${latest.n_firms} companies in the latest quarter ` +
    `(${quarterLabel(quarterIndex(latest.quarter))}), and on ${fewest} to ${most} in every quarter shown.`;
}

// The sentence beside the large figure of panel 3: the "Using" share at the right-hand end of the sector chart.
function sectorSentence(sector, latest) {
  const when = state.smooth
    ? `on average over the four quarters to ${quarterLabel(latest.index)}`
    : `in ${quarterLabel(latest.index)}`;
  return `of companies in ${sector.name} were using AI ${when}.`;
}

function drawGroupsChart(pointsByGroup, animate) {
  const area = frame("#chart-groups", chartHeight(), { top: 34, right: 56, bottom: 36, left: 52 });
  const drawn = Object.values(pointsByGroup).flat().filter((point) => point.ok);
  const x = quarterScale(drawn, area);
  const y = d3.scaleLinear().domain([0, d3.max(drawn, (point) => point.using)]).nice().range([area.height, 0]);
  const line = d3.line().defined((point) => point.ok).x((point) => x(point.index)).y((point) => y(point.using));

  drawYAxis(area, y, percent0, animate);
  drawQuarterAxis(area, x, animate);
  drawChatGptMarker(area, x, animate);

  const series = Object.entries(pointsByGroup).map(([group, points]) => ({ group, points, last: latestPoint(points) }));
  const lines = area.layer("lines").selectAll("path").data(series, (one) => one.group).join("path")
    .attr("fill", "none").attr("stroke", (one) => GROUP_STYLE[one.group].colour).attr("stroke-width", 3)
    .attr("stroke-linejoin", "round").attr("stroke-linecap", "round");
  morphPath(lines, (one) => line(one.points), animate);

  // Each line ends in a dot with its latest share to the right, and carries
  // its name (drawn further down), so the chart needs no separate colour key.
  const ends = area.layer("ends").selectAll("g").data(series, (one) => one.group).join((enter) => {
    const group = enter.append("g");
    group.append("circle").attr("r", 5.5).attr("fill", (one) => GROUP_STYLE[one.group].colour)
      .attr("stroke", SURFACE).attr("stroke-width", 2);
    outlined(group.append("text").attr("class", "value-label").attr("x", 10).attr("y", 5));
    return group;
  });
  ends.select(".value-label").text((one) => percent0(one.last.using));
  glide(ends, animate).attr("transform", (one) => `translate(${x(one.last.index)},${y(one.last.using)})`);

  // Where each line's name goes. On a wide chart it sits just above the
  // line's right-hand end. On a phone that spot is taken by the ChatGPT label
  // and the other line, so the short name sits above the line's left-hand
  // part, just clear of the highest point the line reaches under the name.
  const nameAt = (one) => {
    if (!area.narrow) return { x: x(one.last.index), y: y(one.last.using) - 14 };
    const underName = one.points.filter((point) => point.ok && x(point.index) <= 0.5 * area.width);
    return { x: 0, y: y(d3.max(underName, (point) => point.using)) - 12 };
  };
  const names = outlined(area.layer("names").selectAll("text").data(series, (one) => one.group).join("text"))
    .attr("class", "series-label").attr("text-anchor", area.narrow ? "start" : "end")
    // A phone has room for the short name only. The chart's title says the thirds are of industries.
    .text((one) => (area.narrow ? GROUP_STYLE[one.group].shortName : GROUP_STYLE[one.group].name));
  glide(names, animate).attr("x", (one) => nameAt(one).x).attr("y", (one) => nameAt(one).y);

  addCrosshair(area, x, [...new Set(drawn.map((point) => point.index))], (index) => groupsTooltip(pointsByGroup, index));
}

function groupsTooltip(pointsByGroup, index) {
  const lines = Object.entries(pointsByGroup).map(([group, points]) => {
    const point = points.find((candidate) => candidate.index === index && candidate.ok);
    return point ? `${GROUP_STYLE[group].name}<br>${percent0(point.using)} using AI, ${point.firms} companies` : "";
  });
  return `<b>${pointHeading({ index })}</b>${lines.filter(Boolean).join("<br>")}`;
}

function groupsCountSentence() {
  const parts = Object.entries(DATA.adoption).map(([group, rows]) =>
    `${rows.at(-1).n_firms} companies in the ${GROUP_STYLE[group].name.toLowerCase()}`);
  const latest = quarterLabel(quarterIndex(DATA.adoption.high_ai.at(-1).quarter));
  return `In the lower chart, the latest quarter (${latest}) covers ${parts.join(" and ")}.`;
}

function renderAdoption(animate) {
  const matches = DATA.sectors.filter((candidate) => candidate.code === state.sector);
  if (matches.length !== 1) throw new Error(`expected one sector with code ${state.sector}, found ${matches.length}`);
  const sector = matches[0];
  const points = stagePoints(sector.quarters, state.smooth);
  const latest = latestPoint(points);
  setFigure("#result-adoption", percent0(latest.using), sectorSentence(sector, latest));
  d3.select("#title-sector").text(`Share of companies at each AI stage, ${sector.name}`);
  drawSectorChart(points, animate);

  const pointsByGroup = Object.fromEntries(
    Object.entries(DATA.adoption).map(([group, rows]) => [group, stagePoints(rows, state.smooth)]));
  drawGroupsChart(pointsByGroup, animate);
  d3.select("#note-adoption").text(`${sectorCountSentence(sector)} ${groupsCountSentence()}`);
}

// ------------------------------------------------- shared by the newer panels
// A chart of rows, one per estimate: a dot at the estimate and a line across
// its 95% range (a "dot and whisker" chart). The main row is blue and the
// rest are grey. `rows` hold: id, label, estimate, low, high, main (true for
// the blue row), valueText (written at the right) and tooltip.
// `options` hold: domain (the two ends of the x-axis), format (for the axis
// numbers), axisTitle and labelWidth (room for the row names on a wide chart).
//
// On a wide chart the row names sit to the left of the rows. Below
// SIDE_LABELS_FROM pixels there is no room for that, so each name sits on
// its own line above its row.
//
// A range that runs past the end of the axis is cut there and ends in a
// small arrow. Its true ends are in the tooltip.
const SIDE_LABELS_FROM = 700;
const ARROW = "M0,-5L8,0L0,5Z";

function drawForest(svgId, rows, options, animate) {
  const fullWidth = d3.select(svgId).node().parentNode.clientWidth;
  const stacked = fullWidth < SIDE_LABELS_FROM;
  const rowHeight = stacked ? 56 : 36;
  // Where the dot and its line sit inside a row: lower when the name is above them.
  const lineY = stacked ? 12 : 0;
  const margin = { top: 6, right: 64, bottom: 64, left: stacked ? 8 : options.labelWidth };
  const area = frame(svgId, rows.length * rowHeight + margin.top + margin.bottom, margin);
  // clamp: a value beyond the axis is drawn at the end of the axis.
  const x = d3.scaleLinear().domain(options.domain).range([0, area.width]).clamp(true);
  const [lowest, highest] = options.domain;
  const colourOf = (row) => (row.main ? ACCENT : CONTEXT_STRONG);
  const rowY = (row, i) => `translate(0,${i * rowHeight + rowHeight / 2})`;

  const grid = area.layer("grid").classed("grid", true).attr("transform", `translate(0,${area.height})`);
  glide(grid, animate).call(d3.axisBottom(x).ticks(area.width < 320 ? 4 : 6).tickSize(-area.height).tickFormat(options.format).tickPadding(12));
  ensure(area.layer("axis-title"), "text", "axis-title").attr("x", area.width / 2).attr("y", area.height + 52)
    .attr("text-anchor", "middle").text(options.axisTitle);
  // The line at zero, i.e. "no difference". A range that crosses it is not clearly different from zero.
  const zero = ensure(area.layer("zero"), "line", "rule").attr("y1", 0).attr("y2", area.height).attr("stroke", MUTED);
  glide(zero, animate).attr("x1", x(0)).attr("x2", x(0));

  // Set every position inside a row. Called without movement for a row that
  // has just appeared, and with movement for a row that was already there.
  function place(groups, withMovement) {
    groups.select(".whisker").attr("stroke", colourOf).attr("stroke-width", (row) => (row.main ? 3 : 2)).attr("y1", lineY).attr("y2", lineY);
    glide(groups.select(".whisker"), withMovement).attr("x1", (row) => x(row.low)).attr("x2", (row) => x(row.high));
    groups.select(".dot").attr("fill", colourOf).attr("r", (row) => (row.main ? 6.5 : 5.5)).attr("cy", lineY);
    glide(groups.select(".dot"), withMovement).attr("cx", (row) => x(row.estimate));
    groups.select(".arrow-high").attr("fill", colourOf).attr("transform", `translate(${area.width},${lineY})`)
      .style("display", (row) => (row.high > highest ? null : "none"));
    groups.select(".arrow-low").attr("fill", colourOf).attr("transform", `translate(0,${lineY}) scale(-1,1)`)
      .style("display", (row) => (row.low < lowest ? null : "none"));
    // Above its row a name lies across the grid lines, so it gets a white outline to stay readable.
    (stacked ? outlined(groups.select(".row-label")) : groups.select(".row-label")).classed("chosen", (row) => row.main).text((row) => row.label)
      .attr("x", stacked ? 0 : -16).attr("y", stacked ? -12 : 0).attr("text-anchor", stacked ? "start" : "end")
      .attr("dominant-baseline", "central");
    groups.select(".row-value").classed("chosen", (row) => row.main).text((row) => row.valueText)
      .attr("x", area.width + 12).attr("y", lineY).attr("dominant-baseline", "central");
    groups.select(".catcher").attr("x", -margin.left).attr("y", -rowHeight / 2).attr("width", fullWidth).attr("height", rowHeight);
  }

  const groups = area.layer("rows").selectAll("g.row").data(rows, (row) => row.id);
  groups.exit().remove();
  const entering = groups.enter().append("g").attr("class", "row").attr("transform", rowY);
  entering.append("line").attr("class", "whisker").attr("stroke-linecap", "round");
  entering.append("path").attr("class", "arrow-high").attr("d", ARROW);
  entering.append("path").attr("class", "arrow-low").attr("d", ARROW);
  entering.append("circle").attr("class", "dot").attr("stroke", SURFACE).attr("stroke-width", 2);
  entering.append("text").attr("class", "row-label");
  entering.append("text").attr("class", "row-value");
  entering.append("rect").attr("class", "catcher").attr("fill", "transparent");
  place(entering, false);
  // A new row fades in where it belongs. Sliding it in from a corner would say it came from somewhere.
  if (moving(animate)) entering.attr("opacity", 0).transition().duration(FADE_MS).ease(d3.easeCubicOut).attr("opacity", 1);
  place(groups, animate);
  glide(groups, animate).attr("transform", rowY).attr("opacity", 1);
  entering.merge(groups).select(".catcher")
    .on("pointermove pointerdown", (event, row) => showTooltip(event, row.tooltip))
    .on("pointerleave", hideTooltip);
}

// Horizontal bars, one per row, for a handful of amounts that share a unit.
// Each row's name sits above its bar and its value at the bar's end, so the
// chart needs no axis. `rows` hold: id, label, value, valueText, main (true
// for a blue bar, false for grey) and tooltip. `highest` is the value a
// full-width bar stands for.
const BAR_VALUE_ROOM = 150;
function drawBars(svgId, rows, highest, animate) {
  const rowHeight = 62;
  const area = frame(svgId, rows.length * rowHeight, { top: 0, right: 0, bottom: 0, left: 0 });
  const x = d3.scaleLinear().domain([0, highest]).range([0, Math.max(0, area.width - BAR_VALUE_ROOM)]);

  const groups = area.layer("rows").selectAll("g.row").data(rows, (row) => row.id).join((enter) => {
    const group = enter.append("g").attr("class", "row");
    group.append("text").attr("class", "series-label").attr("y", 18);
    // The bar starts at zero width, so on the first drawing it is set at once and never grows from nothing.
    group.append("rect").attr("class", "bar").attr("y", 28).attr("height", 16).attr("rx", 3);
    group.append("text").attr("class", "value-label").attr("y", 36).attr("dominant-baseline", "central");
    group.append("rect").attr("class", "catcher").attr("fill", "transparent").attr("height", rowHeight);
    return group;
  }).attr("transform", (row, i) => `translate(0,${i * rowHeight})`);
  groups.select(".series-label").text((row) => row.label);
  groups.select(".value-label").text((row) => row.valueText);
  groups.select(".catcher").attr("width", area.width)
    .on("pointermove pointerdown", (event, row) => showTooltip(event, row.tooltip))
    .on("pointerleave", hideTooltip);
  glide(groups.select(".bar"), animate).attr("width", (row) => x(row.value)).attr("fill", (row) => (row.main ? ACCENT : CONTEXT_STRONG));
  glide(groups.select(".value-label"), animate).attr("x", (row) => x(row.value) + 10);
}

// Write a panel's smaller figures: `facts` hold a value and what it means.
function setFacts(id, facts) {
  const items = d3.select(id).selectAll("div").data(facts).join((enter) => {
    const fact = enter.append("div");
    fact.append("dt");
    fact.append("dd");
    return fact;
  });
  items.select("dt").text((fact) => fact.value);
  items.select("dd").text((fact) => fact.meaning);
}

// Return the one record with this value in this field; stop if there is not exactly one.
function oneOf(records, field, value) {
  const found = records.filter((record) => record[field] === value);
  if (found.length !== 1) throw new Error(`expected one record with ${field} = ${value}, found ${found.length}`);
  return found[0];
}

// --------------------------------- how often companies have grown that fast
const BASE = DATA.base_rates;
// The ladder of all companies above US$1bn, drawn in grey for comparison.
const CONTEXT_LADDER = BASE.ladders.context;

function firmsOf(ladder, rung) {
  return `${count(rung.n_firms_reaching)} of ${count(ladder.n_firms)}`;
}

// `range` is the slowest and fastest growth to mark as a band (the middle
// case), or null to mark the one rate of `chosen` as a line.
function drawBaseRateChart(chosen, ladder, range, animate) {
  const area = frame("#chart-base-rate", chartHeight(), { top: 44, right: 24, bottom: 62, left: 52 });
  // Both axes cover every choice the controls offer, so they never change:
  // a blue line further right really is a higher growth rate.
  const fastest = d3.max(BASE.cases, (one) => one.required_growth_real);
  const x = d3.scaleLinear().domain([0, Math.ceil(fastest * 10) / 10]).range([0, area.width]);
  const everyRung = Object.values(BASE.ladders).flatMap((one) => one.rungs);
  const y = d3.scaleLinear().domain([0, d3.max(everyRung, (rung) => rung.share_of_firms)]).nice().range([area.height, 0]);
  // A column is 3 points of growth wide, centred on its rate.
  const columnWidth = x(0.03) - x(0);

  drawYAxis(area, y, percent0, false, 4);
  drawXAxis(area, d3.axisBottom(x).ticks(area.narrow ? 4 : 7).tickFormat(percent0), false);
  ensure(area.layer("axis-title"), "text", "axis-title").attr("x", area.width / 2).attr("y", area.height + 52)
    .attr("text-anchor", "middle").text(area.narrow ? "Sales growth a year, after inflation" : "Sales growth a year after inflation, kept up for nine years");

  drawNeededRange(area, x, chosen, range, animate);

  // Grey line: all companies above US$1bn. It never moves.
  const contextLine = d3.line().x((rung) => x(rung.real_growth_at_least)).y((rung) => y(rung.share_of_firms));
  area.layer("context").selectAll("path").data([CONTEXT_LADDER.rungs]).join("path")
    .attr("d", contextLine).attr("fill", "none").attr("stroke", CONTEXT).attr("stroke-width", 2);
  area.layer("context").selectAll("circle").data(CONTEXT_LADDER.rungs).join("circle")
    .attr("cx", (rung) => x(rung.real_growth_at_least)).attr("cy", (rung) => y(rung.share_of_firms))
    .attr("r", 4).attr("fill", CONTEXT).attr("stroke", SURFACE).attr("stroke-width", 1.5);

  // Columns: the companies of comparable size. They change height when the starting point changes.
  const columns = area.layer("columns").selectAll("rect").data(ladder.rungs, (rung) => rung.real_growth_at_least).join("rect")
    .attr("x", (rung) => x(rung.real_growth_at_least) - columnWidth / 2).attr("width", columnWidth).attr("fill", CONTEXT_STRONG);
  glide(columns, animate).attr("y", (rung) => y(rung.share_of_firms)).attr("height", (rung) => area.height - y(rung.share_of_firms));
  // The number of companies on each column. A column of no height still gets its "0".
  const counts = outlined(area.layer("counts").selectAll("text").data(ladder.rungs, (rung) => rung.real_growth_at_least).join("text"))
    .attr("class", "series-label").classed("small-label", area.narrow).attr("text-anchor", "middle")
    .attr("x", (rung) => x(rung.real_growth_at_least)).text((rung) => count(rung.n_firms_reaching));
  glide(counts, animate).attr("y", (rung) => y(rung.share_of_firms) - 8);

  drawRateMarker(area, {
    name: "needed", at: x(chosen.required_growth_real), labelY: -18,
    text: `Needed, ${percent0(chosen.required_growth_real)} a year`,
    colour: ACCENT, width: 2.5, dash: null, labelClass: "value-label",
  }, animate);
  // The line gives way to the band in the central case. It keeps its place, unseen, for the way back.
  glide(area.layer("marker-needed"), animate).attr("opacity", range ? 0 : 1);

  // One invisible full-height strip per rung, so the tooltip opens anywhere above or on a column.
  area.layer("hover").selectAll("rect").data(ladder.rungs).join("rect")
    .attr("x", (rung) => x(rung.real_growth_at_least) - x(0.025)).attr("width", x(0.05)).attr("y", 0).attr("height", area.height)
    .attr("fill", "transparent")
    .on("pointermove pointerdown", (event, rung) => {
      const context = oneOf(CONTEXT_LADDER.rungs, "real_growth_at_least", rung.real_growth_at_least);
      showTooltip(event, `<b>At least ${percent0(rung.real_growth_at_least)} a year for ${BASE.window_years} years</b>` +
        `${firmsOf(ladder, rung)} companies above ${money(ladder.size_cutoff_musd)} (${percent0(rung.share_of_firms)})<br>` +
        `${firmsOf(CONTEXT_LADDER, context)} companies above ${money(CONTEXT_LADDER.size_cutoff_musd)} (${percent0(context.share_of_firms)})`);
    })
    .on("pointerleave", hideTooltip);
}

// A pale blue band from the slowest to the fastest growth the central case
// needs, with a label at its top. For one combination the band closes onto
// that combination's rate and fades out, so the band and the line that
// replaces it meet at the same place.
function drawNeededRange(area, x, chosen, range, animate) {
  const [from, to] = range
    ? [range.required_growth_real.min, range.required_growth_real.max]
    : [chosen.required_growth_real, chosen.required_growth_real];
  const layer = area.layer("needed-range");
  const band = ensure(layer, "rect", "band").attr("y", -6).attr("height", area.height + 6).attr("fill", ACCENT);
  const label = outlined(ensure(layer, "text", "value-label")).attr("y", -18).attr("text-anchor", "end");
  if (range) {
    const span = `${percent0(from)} to ${percent0(to)} a year`;
    // A phone has room for the short form only. The sentence above the chart names the low start.
    label.text(area.narrow ? `Needed, ${span}` : `Needed from the low start, ${span}`);
  }
  glide(band, animate).attr("x", x(from)).attr("width", x(to) - x(from)).attr("opacity", range ? 0.14 : 0);
  glide(label, animate).attr("x", x(to)).attr("opacity", range ? 1 : 0);
}

// What the panel says for the central case. The central case is no single
// path, so it has no one growth rate. The panel then gives the range the
// paths from each starting figure need, and how many comparable companies
// kept up even the slowest of them.
//
// The chart shows one starting figure, since its columns are the companies
// comparable with that figure. It is the low start, which counts only the AI
// revenue the builders report. The high start is given in the figures below
// the headline.
const OPENING_START = "low";
const OTHER_START = "high";

function growthSpan(range, column) {
  return `${percent0(range[column].min)} to ${percent0(range[column].max)}`;
}

// What a count of companies that kept up the needed growth means for the
// question: whether the share prices count on something that has happened before.
function precedentSentence(firmsKeepingUp) {
  return firmsKeepingUp === 0
    ? "So the share prices count on growth no company this large has kept up."
    : "So the growth the share prices count on has happened before at this size.";
}

function middleBaseRateSentence(range, ladder) {
  return `companies with yearly sales of at least ${money(ladder.size_cutoff_musd)} in some year went on to grow ` +
    `${percent0(range.required_growth_real.min)} a year for ${BASE.window_years} years after inflation, ` +
    "the slowest growth the AI revenue needs. " +
    precedentSentence(range.n_firms_achieving_slowest);
}

function middleBaseRateFacts(ladder) {
  const other = BASE.ranges[OTHER_START];
  const otherLadder = BASE.ladders[OTHER_START];
  // The middle 2035 revenue of each starting figure's paths, in 2025 dollars, smaller first.
  const middles = d3.sort(Object.values(BASE.level.required_2035_real_musd).map((level) => level.median));
  return [
    reachedFact(ladder),
    {
      value: `${count(other.n_firms_achieving_slowest)} of ${count(other.n_firms)}`,
      meaning: `companies with yearly sales of at least ${money(otherLadder.size_cutoff_musd)} kept up ` +
        `${percent0(other.required_growth_real.min)} a year, the slowest growth needed from the ${ANCHOR_NAMES[OTHER_START]} start ` +
        `(${growthSpan(other, "required_growth_real")})`,
    },
    {
      value: `${money(middles[0])} to ${money(middles.at(-1))}`,
      meaning: `of AI revenue in ${DATA.path_years.at(-1)}, in 2025 dollars, in the middle of the combinations from each starting figure. ` +
        largestFiveSentence(),
    },
  ];
}

function largestFiveSentence() {
  return `The five largest US companies never sold more than ${money(BASE.level.largest_five_firm_sales_musd)} together in one year (${BASE.level.largest_five_firm_year})`;
}

// The fastest rate that at least one comparable company kept up, and the next rate up, which none did.
function reachedFact(ladder) {
  const reached = ladder.rungs.filter((rung) => rung.n_firms_reaching > 0).at(-1);
  if (!reached) throw new Error("no comparable company reached even the lowest growth rate, so there is no fact to state");
  const next = ladder.rungs[ladder.rungs.indexOf(reached) + 1];
  return {
    value: firmsOf(ladder, reached),
    meaning: `of those companies ever kept up ${percent0(reached.real_growth_at_least)} a year` +
      (next ? `, and none kept up ${percent0(next.real_growth_at_least)}` : ", the fastest rate that was counted"),
  };
}

// The three smaller figures of the panel.
function baseRateFacts(chosen, ladder) {
  const level = BASE.level.required_2035_real_musd[state.anchor];
  return [
    reachedFact(ladder),
    {
      value: percent1(chosen.firm_share_upper_95),
      meaning: `is the most the true share of such companies could be, with 95% confidence, when none of ${count(chosen.n_firms)} did it`,
    },
    {
      value: money(level.median),
      meaning: `of AI revenue in ${DATA.path_years.at(-1)} in the middle of the combinations from this starting figure, in 2025 dollars. ` +
        largestFiveSentence(),
    },
  ];
}

function renderBaseRate(animate) {
  // In the central case `chosen` is the combination the visitor last followed, kept for the way back (see renderRequired).
  const chosen = chosenRow(BASE.cases, REVENUE_CASE_KEYS);
  const anchor = state.middle_case ? OPENING_START : state.anchor;
  const ladder = BASE.ladders[anchor];
  const range = state.middle_case ? BASE.ranges[anchor] : null;
  drawBaseRateChart(chosen, ladder, range, animate);
  if (range) {
    setFigure("#result-base-rate", `${count(range.n_firms_achieving_slowest)} of ${count(range.n_firms)}`,
      middleBaseRateSentence(range, ladder));
    setFacts("#facts-base-rate", middleBaseRateFacts(ladder));
  } else {
    setFigure("#result-base-rate", `${count(chosen.n_firms_achieving)} of ${count(chosen.n_firms)}`,
      `companies with yearly sales of at least ${money(ladder.size_cutoff_musd)} in some year went on to grow ${percent0(chosen.required_growth_real)} a year ` +
      `for ${BASE.window_years} years after inflation, the growth the AI revenue needs with these choices. ` +
      precedentSentence(chosen.n_firms_achieving));
    setFacts("#facts-base-rate", baseRateFacts(chosen, ladder));
  }
  d3.select("#caption-base-rate").text(
    `Columns are the ${count(ladder.n_firms)} companies with sales of at least ${money(ladder.size_cutoff_musd)} in a year since ${BASE.first_year}, ` +
    `the grey line the ${count(CONTEXT_LADDER.n_firms)} above ${money(CONTEXT_LADDER.size_cutoff_musd)}. ` +
    (range ? `Blue marks the growth needed from the ${ANCHOR_NAMES[anchor]} start.` : "Blue marks the growth needed."));
  // The growth needed before inflation, and why the central case is a band, moved here from the large figure's sentence.
  const needed = range
    ? `The central case is no single line, so the chart marks the growth the lines from the ${ANCHOR_NAMES[anchor]} start need, ` +
      `${growthSpan(range, "required_growth_real")} a year after inflation, or ${growthSpan(range, "required_growth_nominal")} before. `
    : `Before inflation the growth needed is ${percent0(chosen.required_growth_nominal)} a year. `;
  d3.select("#note-base-rate").text(needed +
    `A company is comparable when its sales were at least ${percent0(BASE.size_share_of_start)} of the AI revenue in 2026, in 2025 dollars. ` +
    `Its growth is measured over the ${BASE.window_years} years after every such year, ${count(ladder.n_cases)} starting years in all, ` +
    "and it counts as keeping up a rate if it did so from any one of them. " +
    `A company that disappeared within the ${BASE.window_years} years counts as not reaching the rate. ` +
    "The needed growth is for AI revenue inside five companies, while each column counts whole companies.");
}

// ------------------------------ productivity, inside "what customers must earn"
// Plain names for the four periods of q1_productivity_history.csv. A period
// the list does not know stops the page. It is never shown under its raw name.
const PERIOD_NOTES = {
  "1973-1995 slowdown": "the slow years",
  "1995-2004 IT boom": "the computer and internet boom",
  "2007-2019": "after the financial crisis",
  "since ChatGPT": "since ChatGPT came out",
};
const SINCE_CHATGPT_PERIOD = "since ChatGPT";
const points1 = (share) => d3.format(".1f")(share * 100);
const points2 = (share) => d3.format(".2f")(share * 100);

function renderProductivity(row, animate) {
  const rows = DATA.productivity_history.map((period) => {
    if (!(period.period in PERIOD_NOTES)) throw new Error(`no plain name for the productivity period "${period.period}"`);
    // Years only in the row's name, so it fits a phone. The tooltip gives the exact quarters.
    const span = `${period.start_quarter.slice(0, 4)} to ${period.end_quarter.slice(0, 4)}`;
    const quarters = `${quarterLabel(quarterIndex(period.start_quarter))} to ${quarterLabel(quarterIndex(period.end_quarter))}`;
    return {
      id: period.period, label: `${span}, ${PERIOD_NOTES[period.period]}`, value: period.growth,
      valueText: `${percent1(period.growth)} a year`, main: period.period === SINCE_CHATGPT_PERIOD,
      tooltip: `<b>${quarters}</b>Output per hour grew ${percent1(period.growth)} a year`,
    };
  });
  drawBars("#chart-productivity", rows, d3.max(rows, (one) => one.value), animate);
  d3.select("#caption-productivity").text(
    `AI would have to add ${points2(row.extra_productivity_growth)} percentage points a year to this growth. ` +
    `The computer and internet boom added ${points1(row.it_boom_extra_productivity_growth)} percentage points over the slow years before it.`);
}

// ----------------------------------------- talking about AI against using it
// The three shares the grid can show. `top` is the share the darkest colour
// stands for. It is fixed per share, so a colour means the same in every
// sector and quarter.
const TALK_MEASURES = {
  gap: { column: "hype_gap", segment: "Talk or test", verb: "talked about AI or tested it without yet using it", top: 0.65 },
  talks: { column: "share_talks_or_above", segment: "Talk or more", verb: "at least talked about AI", top: 1 },
  using: { column: "share_using", segment: "Use", verb: "used AI", top: 1 },
};
const HEAT_LOW = token("--fill");
const HEAT_HIGH = token("--stage-using");

// One point per quarter of a sector, like stagePoints: with `smooth`, the
// plain average of the quarter and the three before it. A point whose
// quarters are not all in the data gets ok = false and is not drawn.
function talkPoints(rows, smooth) {
  const byIndex = new Map(rows.map((row) => [quarterIndex(row.quarter), row]));
  const [first, last] = d3.extent(byIndex.keys());
  const span = smooth ? QUARTERS_IN_AVERAGE : 1;
  return d3.range(first, last + 1).map((index) => {
    const quarters = d3.range(index - span + 1, index + 1).map((i) => byIndex.get(i));
    const ok = quarters.every(Boolean);
    const point = { index, ok, firms: ok ? byIndex.get(index).n_firms : null };
    for (const [name, measure] of Object.entries(TALK_MEASURES)) point[name] = ok ? d3.mean(quarters, (row) => row[measure.column]) : null;
    return point;
  });
}

// The sectors in the order the grid lists them: by the share that talk or
// test without using, on the four-quarter average, in the latest period,
// largest first. The order is worked out once, so rows never jump about
// when a control changes.
const TALK_ORDER = d3.sort(DATA.talk_use_gap, (sector) => -latestPoint(talkPoints(sector.quarters, true)).gap).map((sector) => sector.code);

function talkTooltip(sector, point) {
  return `<b>${sector.name}, ${pointHeading(point).replace(/^A/, "a")}</b>` +
    `${percent0(point.talks)} at least talk about AI<br>${percent0(point.using)} use it<br>` +
    `${percent0(point.gap)} talk or test without using<br>${point.firms} companies in ${quarterLabel(point.index)}`;
}

function drawTalkChart(sectors, animate) {
  const measure = state.gap_measure;
  const fullWidth = d3.select("#chart-talk").node().parentNode.clientWidth;
  const stacked = fullWidth < SIDE_LABELS_FROM;
  // On a wide chart a sector's name sits left of its strip of cells. On a narrow one it sits above the strip.
  const rowHeight = stacked ? 44 : 26;
  const stripHeight = stacked ? 16 : 22;
  const stripTop = (row) => row * rowHeight + (stacked ? rowHeight - stripHeight - 2 : (rowHeight - stripHeight) / 2);
  const margin = { top: 34, right: 52, bottom: 34, left: stacked ? 4 : 350 };
  const area = frame("#chart-talk", sectors.length * rowHeight + margin.top + margin.bottom, margin);
  const [first, last] = d3.extent(sectors.flatMap((sector) => sector.points.map((point) => point.index)));
  const cellWidth = area.width / (last - first + 1);
  const left = (index) => (index - first) * cellWidth;
  // The two end colours are mixed in plain RGB, the same way the CSS strip in the controls mixes them.
  const colour = d3.scaleLinear().domain([0, TALK_MEASURES[measure].top]).range([HEAT_LOW, HEAT_HIGH])
    .interpolate(d3.interpolateRgb).clamp(true);

  const cells = sectors.flatMap((sector, row) => sector.points.filter((point) => point.ok)
    .map((point) => ({ key: `${sector.code}-${point.index}`, sector, row, point })));
  const rects = area.layer("cells").selectAll("rect").data(cells, (cell) => cell.key).join(
    (enter) => enter.append("rect").attr("class", "clickable").attr("fill", (cell) => colour(cell.point[measure])),
    (update) => update,
    (exit) => exit.remove())
    // 1px of white between cells, so a row of similar shares still reads as separate quarters.
    .attr("x", (cell) => left(cell.point.index)).attr("y", (cell) => stripTop(cell.row))
    .attr("width", Math.max(0, cellWidth - 1)).attr("height", stripHeight)
    .on("pointermove pointerdown", (event, cell) => showTooltip(event, talkTooltip(cell.sector, cell.point)))
    .on("pointerleave", hideTooltip)
    .on("click", (event, cell) => { state.gap_sector = cell.sector.code; renderAll(true); });
  glide(rects, animate).attr("fill", (cell) => colour(cell.point[measure]));

  const chosenRowNumber = sectors.findIndex((sector) => sector.code === state.gap_sector);
  const names = area.layer("names").selectAll("text").data(sectors, (sector) => sector.code).join("text");
  // Above its strip a name lies across the ChatGPT marker, so it gets a white outline there.
  (stacked ? outlined(names) : names)
    .attr("class", "row-label clickable").classed("chosen", (sector) => sector.code === state.gap_sector)
    .attr("x", stacked ? 0 : -14).attr("text-anchor", stacked ? "start" : "end")
    .attr("y", (sector, row) => (stacked ? stripTop(row) - 12 : stripTop(row) + stripHeight / 2)).attr("dominant-baseline", "central")
    .text((sector) => sector.name)
    .on("click", (event, sector) => { state.gap_sector = sector.code; renderAll(true); });
  // The latest share of each sector, written at the right-hand end of its row.
  area.layer("latest").selectAll("text").data(sectors, (sector) => sector.code).join("text")
    .attr("class", "row-value").classed("chosen", (sector) => sector.code === state.gap_sector)
    .attr("x", area.width + 8).attr("y", (sector, row) => stripTop(row) + stripHeight / 2).attr("dominant-baseline", "central")
    .text((sector) => percent0(latestPoint(sector.points)[measure]));
  // A blue outline marks the chosen sector's row.
  const ring = ensure(area.layer("ring"), "rect", "outline").attr("x", -4).attr("width", area.width + 7).attr("height", stripHeight + 8)
    .attr("rx", 5).attr("fill", "none").attr("stroke", ACCENT).attr("stroke-width", 2.5).attr("pointer-events", "none");
  glide(ring, animate).attr("y", stripTop(chosenRowNumber) - 4);

  // One year label under the first quarter of each year.
  const everyYears = stacked ? 2 : 1;
  const yearStarts = d3.range(Math.ceil(first / 4) * 4, last + 1, 4 * everyYears);
  area.layer("years").selectAll("text").data(yearStarts).join("text")
    .attr("x", left).attr("y", area.height + 22).text((index) => index / 4);
  // The marker sits on the line between 2022 Q3 and 2022 Q4, so it does not cut a cell in two.
  drawEventMarker(area, left(quarterIndex(CHATGPT_QUARTER)) - 0.5, false);
}

function renderTalk(animate) {
  const measure = TALK_MEASURES[state.gap_measure];
  const sectors = TALK_ORDER.map((code) => {
    const sector = oneOf(DATA.talk_use_gap, "code", code);
    return { ...sector, points: talkPoints(sector.quarters, state.smooth) };
  });
  const chosen = oneOf(sectors, "code", state.gap_sector);
  const latest = latestPoint(chosen.points);
  const when = state.smooth ? `on average over the four quarters to ${quarterLabel(latest.index)}` : `in ${quarterLabel(latest.index)}`;
  setFigure("#result-talk", percent0(latest.gap),
    `of companies in ${chosen.name} talked about AI or tested it without yet using it, ${when}.`);
  d3.select("#title-talk").text(`Share of companies that ${measure.verb}, by sector and quarter`);
  d3.select("#caption-talk").text(
    "A darker cell is a larger share, and each row ends with its latest share.");
  d3.select("#note-talk").text(
    `In ${chosen.name}, ${percent0(latest.talks)} at least talked about AI and ${percent0(latest.using)} used it, ${when}. ` +
    "Sectors are ordered by the share that talk or test without using, largest first. " +
    `A cell is left empty when the quarter has fewer than ${DATA.min_firms} companies` +
    (state.smooth ? ", or when the four quarters of its average are not all there." : "."));
  d3.select("#key-talk-low").text("0%");
  d3.select("#key-talk-high").text(`${percent0(measure.top)}${measure.top < 1 ? " or more" : ""}`);
  drawTalkChart(sectors, animate);
}

// --------------------------- whether exposed companies pulled ahead, and users
// How each company result is named and counted. Results are stored as shares
// or as differences of logarithms, and shown times 100: points of sales for
// margin, percent for revenue per employee, and analysts per 100 for revisions.
const OUTCOME_STYLE = {
  operating_margin_bounded: { name: "Operating margin", inSentence: "operating margin", unit: " points", axis: "Percentage points of sales" },
  log_revenue_per_employee: { name: "Revenue per employee", inSentence: "revenue per employee", unit: "%", axis: "Percent" },
  forecast_revision: {
    name: "Analyst forecast revisions", inSentence: "analyst forecast revisions", unit: " points",
    axis: "Analysts raising minus cutting their forecast, per 100 analysts",
  },
};
// One row of the "one choice changed" chart for operating margin has a range
// about five times wider than any other, ending near +24 points. Left alone
// it would set the axis and squeeze the other rows into a fifth of the chart.
// So that axis stops at +10 points and the wide range ends in an arrow. The
// paper's own chart makes the same cut (MARGIN_AXIS_HIGHEST in make_charts.py).
const EFFECT_AXIS_HIGHEST = { operating_margin_bounded: 0.10 };
const signed1 = d3.format("+.1f");
const signed0 = d3.format("+.0f");

function effectText(outcome, effect) {
  return `${signed1(effect * 100)}${OUTCOME_STYLE[outcome].unit}`;
}
function rangeText(outcome, low, high) {
  return `${signed1(low * 100)} to ${signed1(high * 100)}${OUTCOME_STYLE[outcome].unit}`;
}
// Axis numbers: whole numbers with a sign, and a plain 0.
function effectTick(outcome) {
  const unit = OUTCOME_STYLE[outcome].unit === "%" ? "%" : "";
  return (effect) => (effect === 0 ? "0" : `${signed0(effect * 100)}${unit}`);
}
// A p-value with two decimals, or three when it is below 0.01, so a small one never shows as "0.00".
function pText(p) {
  return d3.format(p < 0.01 ? ".3f" : ".2f")(p);
}
// One sentence on what a 95% range means for the question. `meanings` hold
// the end of that sentence for the three things a range can do: include zero
// (unclear), lie all above it (above) or lie all below it (below).
function clearOrNot(low, high, meanings) {
  if (low < 0 && high > 0) return `The 95% range includes zero, so ${meanings.unclear}.`;
  return low >= 0 ? `The 95% range is all above zero, so ${meanings.above}.` : `The 95% range is all below zero, so ${meanings.below}.`;
}
const EXPOSURE_MEANINGS = {
  unclear: "this is no clear gain from AI yet",
  above: "the most exposed companies have clearly gained since ChatGPT",
  below: "the most exposed companies have clearly fallen behind since ChatGPT",
};
const USAGE_MEANINGS = {
  unclear: "users of AI are not clearly ahead yet",
  above: "the companies using AI are clearly ahead",
  below: "the companies using AI are clearly behind",
};
// The 95% range and the p-value are explained in full in the first of the two
// comparison panels. The second passes `brief`, so the same two definitions
// are not printed twice a screen apart.
function rangeFact(outcome, low, high, brief = false) {
  return { value: rangeText(outcome, low, high), meaning: brief ? "is the 95% range" : "is the 95% range, i.e. the values the data are compatible with" };
}
function pFact(p, brief = false) {
  return {
    value: `p = ${pText(p)}`,
    meaning: brief ? "counts as clear only below 0.05" : "is the chance of a gap at least this large if there were truly none. Below 0.05 counts as clear",
  };
}

// Where each period of the comparison sits on a quarter axis. Period 0 is
// the quarter ChatGPT came out. A yearly result has one point per fiscal
// year, placed at that year's first quarter so the year labels fall under it.
function eventPoints(effect) {
  const zero = effect.annual ? DATA.event_fiscal_year * 4 : quarterIndex(DATA.event_quarter);
  const step = effect.annual ? 4 : 1;
  return effect.points.map((point) => ({ ...point, index: zero + point.k * step }));
}
function periodLabel(effect, point) {
  return effect.annual ? `Fiscal year ${point.index / 4}` : quarterLabel(point.index);
}

function drawExposureChart(effect, animate) {
  const outcome = effect.outcome;
  const area = frame("#chart-exposure", chartHeight(), { top: 34, right: 24, bottom: 36, left: 56 });
  const points = eventPoints(effect);
  const x = d3.scaleLinear().domain(d3.extent(points, (point) => point.index)).range([0, area.width]);
  const detectable = effect.main.mde;
  const y = d3.scaleLinear().domain(d3.extent([...points.flatMap((point) => [point.ci_low, point.ci_high]), detectable, -detectable]))
    .nice().range([area.height, 0]);

  // Grey band: gaps smaller than the data could detect. A dot inside it says little either way.
  const band = area.layer("detectable");
  glide(ensure(band, "rect", "band").attr("width", area.width).attr("fill", token("--fill")), animate)
    .attr("y", y(detectable)).attr("height", y(-detectable) - y(detectable));
  glide(ensure(band, "text", "marker-label").attr("x", 8).text("Too small to detect"), animate).attr("y", y(-detectable) - 8);
  drawYAxis(area, y, effectTick(outcome), animate);
  const zero = ensure(area.layer("zero"), "line", "rule").attr("x1", 0).attr("x2", area.width).attr("stroke", MUTED);
  glide(zero, animate).attr("y1", y(0)).attr("y2", y(0));

  // The 95% range of every period as one pale band, with the estimates as a line and dots on top.
  const range = d3.area().x((point) => x(point.index)).y0((point) => y(point.ci_low)).y1((point) => y(point.ci_high));
  const line = d3.line().x((point) => x(point.index)).y((point) => y(point.beta));
  morphPath(area.layer("range").selectAll("path").data([points]).join("path").attr("fill", ACCENT).attr("fill-opacity", 0.18), range, animate);
  morphPath(area.layer("line").selectAll("path").data([points]).join("path").attr("fill", "none").attr("stroke", ACCENT)
    .attr("stroke-width", 3).attr("stroke-linejoin", "round").attr("stroke-linecap", "round"), line, animate);
  const dots = area.layer("dots").selectAll("circle").data(points, (point) => point.index).join("circle")
    .attr("r", area.narrow ? 3 : 4).attr("fill", ACCENT).attr("stroke", SURFACE).attr("stroke-width", 1.5)
    .attr("cx", (point) => x(point.index)).attr("cy", (point) => y(point.beta));

  drawQuarterAxis(area, x, animate);
  // ChatGPT came out in period 0 for a quarterly result. A yearly result's
  // period 0 is the first fiscal year mostly after it, so the marker sits just before that year.
  const eventAt = effect.annual ? (DATA.event_fiscal_year - 0.5) * 4 : quarterIndex(DATA.event_quarter);
  drawEventMarker(area, x(eventAt), animate);

  const byIndex = new Map(points.map((point) => [point.index, point]));
  addCrosshair(area, x, [...byIndex.keys()], (index) => {
    const point = byIndex.get(index);
    return `<b>${periodLabel(effect, point)}</b>Gap ${effectText(outcome, point.beta)}<br>` +
      `95% range ${rangeText(outcome, point.ci_low, point.ci_high)}<br>` +
      `${count(point.n_firms_high)} most exposed and ${count(point.n_firms_low)} least exposed companies`;
  });
}

function versionRows(effect) {
  return effect.versions.map((version) => ({
    id: version.label, label: version.label, estimate: version.effect, low: version.ci_low, high: version.ci_high,
    main: version.is_main, valueText: signed1(version.effect * 100),
    tooltip: `<b>${version.label}</b>${effectText(effect.outcome, version.effect)}, p = ${pText(version.p_wild)}<br>` +
      `95% range ${rangeText(effect.outcome, version.ci_low, version.ci_high)}<br>` +
      `${count(version.n_firms_high)} most exposed and ${count(version.n_firms_low)} least exposed companies`,
  }));
}

// The two ends of a dot-and-whisker axis: wide enough for every range and
// for zero, rounded outwards, and cut at `highest` when one is given.
function forestDomain(rows, highest) {
  const [low, high] = d3.scaleLinear().domain(d3.extent([0, ...rows.flatMap((row) => [row.low, row.high])])).nice().domain();
  return [low, highest === undefined ? high : Math.min(high, highest)];
}

function renderExposure(animate) {
  const effect = oneOf(DATA.exposure_effects, "outcome", state.outcome);
  const style = OUTCOME_STYLE[effect.outcome];
  const main = effect.main;
  setFigure("#result-exposure", effectText(effect.outcome, main.effect),
    `more change in ${style.inSentence} after ChatGPT in the most exposed third of industries than the least exposed. ` +
    clearOrNot(main.ci_low, main.ci_high, EXPOSURE_MEANINGS));
  setFacts("#facts-exposure", [
    { value: `${count(main.n_firms_high)} and ${count(main.n_firms_low)}`, meaning: "companies in the most and the least exposed third" },
    rangeFact(effect.outcome, main.ci_low, main.ci_high), pFact(main.p_wild),
    { value: effectText(effect.outcome, main.mde).replace("+", ""), meaning: "is the smallest change the data would find 80% of the time. A smaller true change could be missed" },
  ]);
  d3.select("#caption-exposure").text(
    `${style.axis}, by ${effect.annual ? "fiscal year" : "quarter"}. Each dot is the gap between the groups minus their usual gap before ChatGPT. ` +
    "The pale band is the 95% range.");
  d3.select("#note-exposure").text(
    "The most exposed third are the industries where AI could do most of the work, and the least exposed third where it could do least. " +
    "Subtracting the usual gap makes the dots before ChatGPT average zero. " +
    "A range that includes zero does not mean no effect, since a true change smaller than the data can detect would be missed. " +
    `A test for a trend in the gap before ChatGPT gives p = ${pText(main.p_pre_slope_wild)} over the whole period before and ` +
    `p = ${pText(main.p_pre_slope_recent_wild)} over its last two years. A small p-value there means the two groups were already drifting apart, which weakens the comparison. ` +
    "P-values allow for companies in one industry moving together (wild cluster bootstrap by industry). " +
    "In the chart with one choice changed, the 'Exposure as a score' row is per standard deviation of exposure, so its size cannot be compared with the other rows.");
  drawExposureChart(effect, animate);

  const rows = versionRows(effect);
  drawForest("#chart-versions", rows, {
    domain: forestDomain(rows, EFFECT_AXIS_HIGHEST[effect.outcome]), format: effectTick(effect.outcome),
    axisTitle: style.axis, labelWidth: 350,
  }, animate);
}

function renderUsage(animate) {
  const outcome = state.outcome;
  const style = OUTCOME_STYLE[outcome];
  const usage = oneOf(DATA.usage_effects, "outcome", outcome);
  const main = oneOf(usage.rows, "is_main", true);
  setFigure("#result-usage", effectText(outcome, main.b),
    `more change in ${style.inSentence} after ChatGPT at companies using AI by 2024 Q4 than at the rest. ` +
    clearOrNot(main.ci_low, main.ci_high, USAGE_MEANINGS));
  // The heaviest users, the last row of the chart, are the comparison the paper finds a link for.
  const heaviest = usage.rows.at(-1);
  setFacts("#facts-usage", [
    { value: `${count(main.n_firms_using)} and ${count(main.n_firms_not_using)}`, meaning: "companies using AI by 2024 Q4, and not" },
    rangeFact(outcome, main.ci_low, main.ci_high, true), pFact(main.p_wild, true),
    {
      value: effectText(outcome, heaviest.b),
      meaning: `for a company using AI in every quarter from 2022 Q4 to 2024 Q4 against one that never used it (p = ${pText(heaviest.p_wild)}), the chart's last row`,
    },
  ]);
  const rows = usage.rows.map((row) => ({
    id: row.label, label: row.label, estimate: row.b, low: row.ci_low, high: row.ci_high, main: row.is_main,
    valueText: signed1(row.b * 100),
    tooltip: `<b>${row.label}</b>${effectText(outcome, row.b)}, p = ${pText(row.p_wild)}<br>` +
      `95% range ${rangeText(outcome, row.ci_low, row.ci_high)}<br>` +
      `${count(row.n_firms_using)} companies using AI and ${count(row.n_firms_not_using)} not`,
  }));
  drawForest("#chart-usage", rows, { domain: forestDomain(rows), format: effectTick(outcome), axisTitle: style.axis, labelWidth: 350 }, animate);
}

// ------------------------------------------ how markets reacted to the spending
// The three reactions that are drawn, each in its own small chart because
// their units differ. `digits` is how many decimals a slope is written with.
// Two are needed because several slopes are a few hundredths, which one decimal would show as 0.0.
const REACTION_STYLE = {
  stock_pct: { title: "Share price, against the S&P 500", unit: "%", axis: "Percentage points", digits: 2, events: "share-price" },
  bond_pct: { title: "Bond price, against the other builders", unit: "%", axis: "Percentage points", digits: 2, events: "bond" },
  cds_bp: { title: "CDS spread (cost of insuring debt), against the other builders", unit: " basis points", axis: "Basis points", digits: 2, events: "CDS" },
};
const REACTIONS = Object.keys(REACTION_STYLE);
const DRAWN_REACTION_ROWS = DATA.reactions.rows.filter((row) => REACTIONS.includes(row.reaction));
// How each way of measuring a surprise is named on its button, and what one unit of it means.
const VARIANT_STYLE = {
  main: { segment: "Clipped 5%", per: "for a surprise as large as the whole forecast", clip: "Surprises are cut at their 5th and 95th percentiles. " },
  "surprise clipped 1st/99th": { segment: "Clipped 1%", per: "for a surprise as large as the whole forecast", clip: "Surprises are cut at their 1st and 99th percentiles. " },
  "surprise rank (0 to 1)": { segment: "Rank", per: "going from the smallest surprise to the largest", clip: "" },
};
// The term of the first row, every announcement together, which the charts draw in blue.
const ALL_EVENTS_LABEL = DATA.reactions.terms[0];

function reactionRows(reaction, variant) {
  const style = REACTION_STYLE[reaction];
  const number = d3.format(`+.${style.digits}f`);
  const found = DRAWN_REACTION_ROWS.filter((row) => row.reaction === reaction && row.variant === variant);
  // Keep the order of the terms fixed: all, light borrowers, heavy borrowers, heavy minus light.
  return DATA.reactions.terms.map((label) => {
    const row = oneOf(found, "label", label);
    return {
      id: label, label, estimate: row.slope, low: row.ci_low, high: row.ci_high, main: label === ALL_EVENTS_LABEL,
      valueText: number(row.slope),
      tooltip: `<b>${label}</b>${number(row.slope)}${style.unit}, p = ${pText(row.p_cluster)}<br>` +
        `95% range ${number(row.ci_low)} to ${number(row.ci_high)}${style.unit}<br>` +
        `${count(row.n_events)} announcements by ${row.n_firms} companies`,
    };
  });
}

// One empty small chart per reaction, each with its title. Made once.
function addReactionCharts() {
  const blocks = d3.select("#multiples-reactions").selectAll("div").data(REACTIONS).join("div");
  blocks.append("h5").attr("class", "multiple-title").attr("id", (reaction) => `title-${reaction}`).text((reaction) => REACTION_STYLE[reaction].title);
  blocks.append("div").attr("class", "chart").append("svg").attr("id", (reaction) => `chart-${reaction}`)
    .attr("role", "img").attr("aria-labelledby", (reaction) => `title-${reaction}`);
}

// The three smaller figures: how many announcements each reaction rests on,
// from the rows for all announcements under the main measure of a surprise.
function reactionFacts() {
  return REACTIONS.map((reaction) => {
    const row = oneOf(DRAWN_REACTION_ROWS.filter((one) => one.reaction === reaction && one.variant === "main"), "label", ALL_EVENTS_LABEL);
    return { value: count(row.n_events), meaning: `${REACTION_STYLE[reaction].events} announcements by ${row.n_firms} companies` };
  });
}

function renderReactions(animate) {
  const summary = DATA.reactions;
  setFigure("#result-reactions", `${summary.n_clear} of ${summary.n_estimates}`,
    "estimates of how share prices, bonds and the cost of insuring debt move when a builder spends more than forecast " +
    "are clearly different from zero. " +
    (summary.n_clear === 0
      ? "So shareholders and lenders show no clear view on whether the spending will pay off."
      : "The other estimates show no clear reaction to extra AI spending."));
  setFacts("#facts-reactions", reactionFacts());
  d3.select("#caption-reactions").text(
    `Each dot is the move ${VARIANT_STYLE[state.reaction_variant].per}. Lines are 95% ranges.`);
  d3.select("#note-reactions").text(
    `An estimate counts as clear when its p-value is below ${summary.clear_below_p}. The smallest is ${pText(summary.smallest_p)}. ` +
    VARIANT_STYLE[state.reaction_variant].clip +
    "Heavy borrowers are the companies whose debt, as a share of their assets, is above the median. " +
    "A CDS spread is the yearly price of insuring a company's debt against default, in basis points (hundredths of a percentage point). " +
    "Worried lenders would show as a CDS spread right of zero and a bond price left of zero, more so for heavy borrowers. " +
    "The ranges are wide, so moderate reactions cannot be ruled out. " +
    `The ${summary.n_estimates} estimates also include ${summary.n_estimates - DRAWN_REACTION_ROWS.length} on the logarithm of the CDS spread, which are not drawn. ` +
    "P-values allow for one company's announcements moving together (clustered by company).");
  for (const reaction of REACTIONS) {
    // The axis covers all three ways of measuring a surprise, so it stays put when the choice changes.
    const every = DRAWN_REACTION_ROWS.filter((row) => row.reaction === reaction).map((row) => ({ low: row.ci_low, high: row.ci_high }));
    drawForest(`#chart-${reaction}`, reactionRows(reaction, state.reaction_variant), {
      domain: forestDomain(every), format: (slope) => (slope === 0 ? "0" : d3.format("+")(slope)),
      axisTitle: REACTION_STYLE[reaction].axis, labelWidth: 200,
    }, animate);
  }
}

// ------------------------------------------------ what more Spark workers bought
const SPARK = DATA.spark;
const SPARK_MEASURES = {
  speedup: {
    segment: "Speed-up", column: "speedup", title: "Speed of the Spark job against one machine",
    label: (value) => `${d3.format(".2f")(value)}×`, tick: (value) => `${value}×`,
    figure: (value) => `${d3.format(".2f")(value)} times`,
  },
  cost_per_gb: {
    segment: "Cost per GB", column: "cost_per_gb", title: "Cost of the Spark job per GB of filings read",
    label: (value) => `$${d3.format(".3f")(value)}`, tick: (value) => `$${d3.format(".2f")(value)}`,
  },
  wall_seconds: {
    segment: "Run time", column: "wall_seconds", title: "Run time of the Spark job",
    label: (value) => `${d3.format(".0f")(value)} s`, tick: (value) => `${value} s`,
  },
};
function clusterName(size) {
  return size.workers === 1 ? "1 machine" : `${size.workers} workers`;
}

function drawSparkChart(animate) {
  const measure = SPARK_MEASURES[state.spark_measure];
  const showIdeal = state.spark_measure === "speedup";
  const area = frame("#chart-spark", chartHeight(), { top: 34, right: 44, bottom: 58, left: 60 });
  const sizes = SPARK.sizes;
  const x = d3.scalePoint().domain(sizes.map((size) => size.workers)).range([0, area.width]).padding(0.35);
  const top = d3.max(sizes, (size) => Math.max(size[measure.column], showIdeal ? size.ideal_speedup : 0));
  const y = d3.scaleLinear().domain([0, top]).nice().range([area.height, 0]);

  drawYAxis(area, y, measure.tick, animate, 4);
  // Two lines under each point: the cluster, then the CPUs that run Spark tasks on it.
  const names = area.layer("sizes").selectAll("text").data(sizes).join("text")
    .attr("text-anchor", "middle").attr("transform", (size) => `translate(${x(size.workers)},${area.height + 24})`);
  names.selectAll("tspan").data((size) => [clusterName(size), `${size.task_vcpus} CPUs`]).join("tspan")
    .attr("x", 0).attr("dy", (line, i) => (i === 0 ? 0 : 19)).text((line) => line);

  // The ideal: twice the CPUs, twice the speed. Only the speed-up has one.
  const ideal = d3.line().x((size) => x(size.workers)).y((size) => y(showIdeal ? size.ideal_speedup : size[measure.column]));
  const idealGroup = area.layer("ideal");
  morphPath(idealGroup.selectAll("path").data([sizes]).join("path").attr("fill", "none").attr("stroke", CONTEXT_STRONG)
    .attr("stroke-width", 2).attr("stroke-dasharray", "5 5"), ideal, animate);
  const last = sizes.at(-1);
  glide(outlined(ensure(idealGroup, "text", "series-label")).attr("text-anchor", "end").text("Ideal"), animate)
    .attr("x", x(last.workers) - 10).attr("y", y(showIdeal ? last.ideal_speedup : last[measure.column]) + 5);
  // morphPath sets each path's own opacity, so the whole group is faded instead.
  idealGroup.interrupt();
  (moving(animate) ? idealGroup.transition().duration(FADE_MS).ease(d3.easeCubicOut) : idealGroup).attr("opacity", showIdeal ? 1 : 0);

  const line = d3.line().x((size) => x(size.workers)).y((size) => y(size[measure.column]));
  morphPath(area.layer("line").selectAll("path").data([sizes]).join("path").attr("fill", "none").attr("stroke", ACCENT)
    .attr("stroke-width", 3).attr("stroke-linejoin", "round").attr("stroke-linecap", "round"), line, animate);
  const ends = area.layer("points").selectAll("g").data(sizes, (size) => size.workers).join((enter) => {
    const group = enter.append("g");
    group.append("circle").attr("r", 5.5).attr("fill", ACCENT).attr("stroke", SURFACE).attr("stroke-width", 2);
    // The figure sits under its dot. Above it, it would lie on the dashed ideal line, which is never below the measured one.
    outlined(group.append("text").attr("class", "value-label").attr("text-anchor", "middle").attr("y", 28));
    // A larger invisible circle, so a finger does not have to hit the dot itself.
    group.append("circle").attr("class", "catcher").attr("r", 22).attr("fill", "transparent");
    return group;
  });
  ends.select("text").text((size) => measure.label(size[measure.column]));
  glide(ends, animate).attr("transform", (size) => `translate(${x(size.workers)},${y(size[measure.column])})`);
  ends.select(".catcher")
    .on("pointermove pointerdown", (event, size) => showTooltip(event,
      `<b>${clusterName(size)}, ${size.task_vcpus} CPUs</b>` +
      `Run time ${size.run_seconds.map((seconds) => `${d3.format(".0f")(seconds)} s`).join(" and ")}<br>` +
      `${SPARK_MEASURES.speedup.label(size.speedup)} the speed of one machine, ideal ${size.ideal_speedup}×<br>` +
      `${SPARK_MEASURES.cost_per_gb.label(size.cost_per_gb)} per GB`))
    .on("pointerleave", hideTooltip);
}

function renderSpark(animate) {
  const [first, last] = [SPARK.sizes[0], SPARK.sizes.at(-1)];
  const measure = SPARK_MEASURES[state.spark_measure];
  const firstCluster = `${clusterName(first)} (${first.task_vcpus} CPUs)`;
  const lastCluster = `${clusterName(last)} (${last.task_vcpus} CPUs)`;
  // Each sentence ends with what the figure means for the question: the
  // evidence of part 3 has to be rebuilt as new filings arrive, and this job is its first step.
  const sentences = {
    speedup: `as fast on ${lastCluster} as on ${firstCluster}, against ${last.ideal_speedup} times for a job that split perfectly.`,
    cost_per_gb: `per GB of filings on ${lastCluster}, against ${measure.label(first.cost_per_gb)} on ${firstCluster}. The larger cluster finished sooner but cost more.`,
    wall_seconds: `to read ${d3.format(".2f")(SPARK.input_gb)} GB of filings on ${lastCluster}, against ${measure.label(first.wall_seconds)} on ${firstCluster}.`,
  };
  setFigure("#result-spark", (measure.figure || measure.label)(last[measure.column]), sentences[state.spark_measure]);
  d3.select("#title-spark").text(measure.title);
  d3.select("#caption-spark").text(
    `Each point averages two runs on ${d3.format(".2f")(SPARK.input_gb)} GB of filings.` +
    (state.spark_measure === "speedup" ? " The dashed line is the ideal, twice the speed for twice the CPUs." : ""));
  d3.select("#note-spark").text(
    "The job ran on the 2024 filings on four sizes of Google Cloud cluster. " +
    "One machine and 2 workers both run Spark tasks on 4 CPUs, so the ideal speed-up between them is 1. " +
    "The job's speed sets how fast the evidence in part 3 can be rebuilt as new filings arrive.");
  drawSparkChart(animate);
}

// --------------------------------------------------- what the labelling cost
const LABELLING = DATA.labelling;
// `best` picks the setup the large figure quotes: the fastest, or the cheapest.
const LABEL_MEASURES = {
  docs_per_hour: {
    segment: "Snippets an hour", column: "docs_per_hour", title: "Snippets labelled an hour, by setup",
    label: (value) => count(Math.round(value)), best: d3.greatest,
    // The snippet count and hours are in the chart's tooltip.
    sentence: (setup) => `snippets an hour from the fastest setup, ${setup.config}.`,
  },
  usd_per_1000_docs: {
    segment: "US$ per 1,000", column: "usd_per_1000_docs", title: "Cost of labelling 1,000 snippets, by setup",
    label: (value) => `$${d3.format(".2f")(value)}`, best: d3.least,
    // The snippet count and total cost are in the chart's tooltip.
    sentence: (setup) => `per 1,000 snippets from the cheapest setup, ${setup.config}.`,
  },
};
const TEXT_SOURCES = { sec: "SEC filings", call: "earnings calls" };

function labellingFacts() {
  const scores = LABELLING.accuracy;
  const kappa = d3.format(".2f");
  return [
    {
      value: percent1(scores.model.accuracy),
      meaning: `of ${scores.n_units} test snippets got the same stage from the model as from the reference labels (kappa ${kappa(scores.model.kappa)})`,
    },
    {
      value: percent1(scores.keyword_rule.accuracy),
      meaning: `for a keyword rule, the method the model had to beat (kappa ${kappa(scores.keyword_rule.kappa)})`,
    },
    {
      value: scores.passes ? "Bar met" : "Bar not met",
      // What kappa is and when the bar was set are in the section's "How this is worked out" note.
      meaning: "on the agreement bar the project set before the test",
    },
  ];
}

function renderLabelling(animate) {
  const measure = LABEL_MEASURES[state.label_measure];
  const best = measure.best(LABELLING.setups, (setup) => setup[measure.column]);
  setFigure("#result-labelling", measure.label(best[measure.column]), measure.sentence(best));
  setFacts("#facts-labelling", labellingFacts());
  d3.select("#title-labelling").text(measure.title);
  const rows = LABELLING.setups.map((setup) => {
    if (!(setup.source in TEXT_SOURCES)) throw new Error(`no plain name for the text source "${setup.source}"`);
    return {
      id: setup.config, label: `${setup.config} (${TEXT_SOURCES[setup.source]})`, value: setup[measure.column],
      valueText: measure.label(setup[measure.column]), main: true,
      tooltip: `<b>${setup.config}</b>${count(setup.n_units)} snippets from ${TEXT_SOURCES[setup.source]}<br>` +
        `${LABEL_MEASURES.docs_per_hour.label(setup.docs_per_hour)} an hour, ${d3.format(".1f")(setup.wall_hours)} hours<br>` +
        `${LABEL_MEASURES.usd_per_1000_docs.label(setup.usd_per_1000_docs)} per 1,000, $${d3.format(".2f")(setup.usd_total)} in all`,
    };
  });
  drawBars("#chart-labelling", rows, d3.max(rows, (row) => row.value), animate);
}

// ---------------------------------------------------------------- the answer
// The top of the page and its closing answer state the project's answer, so
// they quote the paper's central case and its main results whatever the viewer
// has chosen further down. Each figure is looked up in the same records the
// panels use, and each verdict is chosen from the data, like the panels' own.
const MARGIN_OUTCOME = "operating_margin_bounded";

// The central case of "what customers must earn": the middle 2035 revenue with the middle of each customer assumption.
function middlePayoffRow() {
  const found = MIDDLE.payoff_grid.filter((row) => PAYOFF_CHOICE_KEYS.every((key) => row[key] === middle(CHOICES[key])));
  if (found.length !== 1) throw new Error(`expected one middle-case row of what customers must earn, found ${found.length}`);
  return found[0];
}

// The three figures under the short answer at the top of the page.
function answerFacts() {
  const payoff = middlePayoffRow();
  const margin = oneOf(DATA.exposure_effects, "outcome", MARGIN_OUTCOME).main;
  const unclear = margin.ci_low < 0 && margin.ci_high > 0;
  return [
    {
      value: `${money(MIDDLE.required_2035_musd)} a year`,
      meaning: `of AI revenue by ${DATA.path_years.at(-1)} is what the share prices of the five builders count on ` +
        "(Microsoft, Alphabet, Amazon, Meta and Oracle)",
    },
    {
      value: `${stretchesReaching(payoff)} of ${DATA.profit_history.length}`,
      meaning: `nine-year stretches since ${DATA.profit_history[0].start_year} saw the ` +
        `${percent1(payoff.needed_real_profit_growth)} a year profit growth that customers would need` +
        namedYears(fastStretches(payoff.needed_real_profit_growth)),
    },
    {
      value: effectText(MARGIN_OUTCOME, margin.effect),
      meaning: "change in operating margin since ChatGPT at the companies most exposed to AI, " +
        (unclear ? "too small to tell from zero" : "clearly different from zero"),
    },
  ];
}

// The closing answer: one sentence per part, in the order of the parts. The
// parts above give the figures, so each sentence gives only what its part
// found, in the words the part's own headline uses.
function answerChain() {
  const range = BASE.ranges[OPENING_START];
  const payoff = middlePayoffRow();
  const margin = oneOf(DATA.exposure_effects, "outcome", MARGIN_OUTCOME).main;
  const unclear = margin.ci_low < 0 && margin.ci_high > 0;
  const reactions = DATA.reactions;
  return [
    (range.n_firms_achieving_slowest === 0
      ? "The share prices count on AI revenue growing faster than any company that large has kept up"
      : "The share prices count on AI revenue growing as fast as only a few companies that large have kept up") +
      ` (${count(range.n_firms_achieving_slowest)} of ${count(range.n_firms)}).`,
    `${payoffVerdict(payoff).slice(0, -1)} (${stretchesReaching(payoff)} of ${DATA.profit_history.length} nine-year stretches).`,
    `Customers are adopting AI, ${unclear ? "but their results show no clear gain yet" : "and their results have clearly changed"}.`,
    reactions.n_clear === 0
      ? "Shareholders and lenders show no measurable reaction when a builder spends more than analysts expected, so the people funding the buildout are not yet worried."
      : `Shareholders and lenders react in ${reactions.n_clear} of ${reactions.n_estimates} tests when a builder spends more than analysts expected.`,
  ];
}

// The one line a reader should leave with: how much more profitable AI must
// make US companies in the central case (paper, Table IV and Conclusion).
// The lift compares 2035 profits with what they would be without AI, so it
// comes on top of normal growth; "than they would otherwise be" keeps it from
// reading as growth from today.
function profitLiftSentence(row) {
  return `In the central case, that means AI must make US companies ${percent0(row.profit_lift_before_ai_bill)} ` +
    "more profitable in 2035 than they would otherwise be.";
}

function fillAnswer() {
  d3.select("#answer-lead").text(
    "To pay off at today's share prices, US profits must grow faster than they ever have when starting from a record high. " +
    profitLiftSentence(middlePayoffRow()));
  setFacts("#facts-answer", answerFacts());
  d3.select("#answer-chain").selectAll("li").data(answerChain()).join("li").text((sentence) => sentence);
  const margin = oneOf(DATA.exposure_effects, "outcome", MARGIN_OUTCOME).main;
  d3.select("#answer-limit").text(
    "So the spending has not visibly paid off. It is too early to rule out that it will, since " +
    `the data could only detect a margin gain of ${effectText(MARGIN_OUTCOME, margin.mde).replace("+", "")} or more. ` +
    // Paul David, "The Dynamo and the Computer", American Economic Review 80(2), 1990.
    "A slow start has happened before. Electricity took about four decades to lift factory productivity " +
    "(Paul David, 1990), while today's share prices give AI until 2035.");
}

// ----------------------------------------------------------------- the index
// The index at the top of the window marks the part of the page on screen, so
// the reader always knows where they are in the argument. The part on screen
// is the last one whose top has passed a line a third of the way down the
// window. At the very end of the page that is always the closing answer,
// which is too short to reach the line on a tall window.
const INDEX_LINKS = [...document.querySelectorAll("#index a")].filter((link) => link.getAttribute("href") !== "#top");
const INDEX_PARTS = INDEX_LINKS.map((link) => {
  const part = document.querySelector(link.getAttribute("href"));
  if (!part) throw new Error(`the index links to ${link.getAttribute("href")}, which is not on the page`);
  return part;
});
let currentPart = null;

function markCurrentPart() {
  const line = window.innerHeight / 3;
  const atEnd = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 2;
  const passed = INDEX_PARTS.filter((part) => part.getBoundingClientRect().top <= line);
  const part = atEnd ? INDEX_PARTS.at(-1) : passed.at(-1) || null;
  if (part === currentPart) return;
  currentPart = part;
  INDEX_LINKS.forEach((link, i) => {
    if (INDEX_PARTS[i] === part) link.setAttribute("aria-current", "true");
    else link.removeAttribute("aria-current");
  });
  // On a phone the index is wider than the window and scrolls sideways inside
  // itself. Bring the marked link into view there, without moving the page.
  const marked = INDEX_LINKS[INDEX_PARTS.indexOf(part)];
  if (!marked) return;
  const list = marked.closest("ol");
  const [box, frameBox] = [marked.getBoundingClientRect(), list.getBoundingClientRect()];
  if (box.left < frameBox.left || box.right > frameBox.right) list.scrollLeft += box.left - frameBox.left - 16;
}

// Scrolling fires many times a second, so the check runs at most once per drawn frame.
let indexCheckQueued = false;
function queueIndexCheck() {
  if (indexCheckQueued) return;
  indexCheckQueued = true;
  requestAnimationFrame(() => { indexCheckQueued = false; markCurrentPart(); });
}

// ----------------------------------------------------------------- the page
// The parts that never change with the viewer's choices.
function fillFixedText() {
  d3.select("#min-firms").text(DATA.min_firms);
  // The key lists the stages in the order they are stacked in the chart, top band first.
  d3.select("#legend-stages").selectAll("li").data(DATA.stages).join("li")
    .html((stage) => `<span class="swatch" style="background:${STAGE_STYLE[stage].colour}"></span>` +
      `<span><strong>${STAGE_STYLE[stage].name}</strong><br>${STAGE_STYLE[stage].meaning}</span>`);
}

// A chart inside a closed <details> has no width, so it is drawn at zero
// size. Opening any disclosure draws the page again at the real widths.
// Choosing "One combination" opens the first section's assumptions, since
// those are the choices that pick the line to follow.
function addDisclosures() {
  d3.selectAll("details").on("toggle", function () { if (this.open) renderAll(false); });
  d3.selectAll("#control-view input").on("change.open", (event, middleCase) => {
    if (!middleCase) document.getElementById("more-required").open = true;
  });
}

// Update every control and every panel from `state`. `animate` is true when
// the viewer has just changed a choice, so the charts move to the new state.
// It is false for the first drawing and for a change of window size, where
// there is no earlier state worth showing the way from.
function renderAll(animate) {
  syncControls();
  renderRequired(animate);
  renderBaseRate(animate);
  renderPayoff(animate);
  renderAdoption(animate);
  renderTalk(animate);
  renderExposure(animate);
  renderUsage(animate);
  renderReactions(animate);
  renderSpark(animate);
  renderLabelling(animate);
}

// The grid opens on its first row, the sector where the most companies talk about AI or test it without using it.
state.gap_sector = TALK_ORDER[0];
addControls();
addDisclosures();
fillFixedText();
fillAnswer();
renderAll(false);
markCurrentPart();
window.addEventListener("scroll", queueIndexCheck, { passive: true });
// Charts are drawn at the width of the window, so draw them again when it changes (e.g. a phone is turned).
window.addEventListener("resize", () => { renderAll(false); queueIndexCheck(); });
