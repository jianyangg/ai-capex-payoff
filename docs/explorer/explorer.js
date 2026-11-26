// Draws the three panels of the results explorer with D3.
//
// How the page works: `state` holds every choice the viewer has made. Each
// control changes one entry of `state` and calls renderAll(), which updates
// all three panels. Updating everything on every change is simple and cannot
// leave one chart out of date, and with a few hundred marks it takes a few
// milliseconds.
//
// The marks of a chart (lines, dots, labels) are created once and then kept.
// A later render gives the same marks their new positions, and D3 moves them
// there over about a third of a second. The viewer sees the line they chose
// slide to its new place, so they can follow what their click changed. A
// chart that was wiped and redrawn would only blink.
//
// No number is worked out here except the four-quarter average of panel 3.
// Every other figure is looked up in data.js, which build_explorer.py copies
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
  discount_rate: levels(DATA.required_paths, "discount_rate"),
  ai_margin: levels(DATA.required_paths, "ai_margin"),
  anchor: ["low", "high"],
  us_share: levels(DATA.payoff_grid, "us_share"),
  business_share: levels(DATA.payoff_grid, "business_share"),
  value_multiple: levels(DATA.payoff_grid, "value_multiple"),
  // false draws each quarter as it is, true draws the four-quarter average.
  smooth: [false, true],
};
const REVENUE_CASE_KEYS = ["anchor", "discount_rate", "ai_margin"];
const PAYOFF_KEYS = [...REVENUE_CASE_KEYS, "us_share", "business_share", "value_multiple"];

// What the page shows when it opens: the middle of each assumption, and the
// Information sector (software, media and telecoms), where adoption is highest.
const state = {
  discount_rate: middle(CHOICES.discount_rate),
  ai_margin: middle(CHOICES.ai_margin),
  anchor: "low",
  us_share: middle(CHOICES.us_share),
  business_share: middle(CHOICES.business_share),
  value_multiple: middle(CHOICES.value_multiple),
  sector: "51",
  smooth: true,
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
function addSegments(containerId, key, labelOf) {
  const labels = d3.select(containerId).selectAll("label").data(CHOICES[key]).join("label");
  labels.append("input").attr("type", "radio").attr("name", key)
    .on("change", (event, value) => { state[key] = value; renderAll(true); });
  labels.append("span").text(labelOf);
}

function revenueCaseLabel(path) {
  // Kept short so the whole label fits in the closed drop-down. The "?" beside the control spells out the three parts.
  return `${money(path.revenue_musd.at(-1))} (${percent0(path.discount_rate)} rate, ` +
    `${percent0(path.ai_margin)} margin, ${ANCHOR_NAMES[path.anchor]})`;
}

// The 18 revenue cases as one drop-down, smallest 2035 figure first.
function addRevenueCaseSelect() {
  const paths = d3.sort(DATA.required_paths, (path) => path.revenue_musd.at(-1));
  d3.select("#control-revenue-case")
    .on("change", (event) => {
      Object.assign(state, d3.select(event.target.selectedOptions[0]).datum());
      renderAll(true);
    })
    .selectAll("option").data(paths).join("option")
    // Each option carries the three choices that make up its case.
    .datum((path) => Object.fromEntries(REVENUE_CASE_KEYS.map((key) => [key, path[key]])))
    .text((choice, i) => revenueCaseLabel(paths[i]));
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

function addControls() {
  addSegments("#control-discount-rate", "discount_rate", percent0);
  addSegments("#control-ai-margin", "ai_margin", percent0);
  addSegments("#control-anchor", "anchor", (anchor) => `${anchor === "low" ? "Low" : "High"}, ${money(startingRevenue(anchor))}`);
  addSegments("#control-us-share", "us_share", percent0);
  addSegments("#control-business-share", "business_share", percent0);
  addSegments("#control-value-multiple", "value_multiple", (multiple) => `$${dollars(multiple)}`);
  addSegments("#control-smooth", "smooth", (smooth) => (smooth ? "Four-quarter average" : "One quarter"));
  addRevenueCaseSelect();
  addSectorSelect();
  addHintToggles();
}

// Make every control show the current state. Needed because two controls
// can set the same choice: the drop-down of panel 2 and the segments of panel 1.
function syncControls() {
  d3.selectAll(".segments input").property("checked", function (value) { return state[this.name] === value; });
  d3.select("#control-revenue-case").selectAll("option")
    .property("selected", (choice) => REVENUE_CASE_KEYS.every((key) => choice[key] === state[key]));
  d3.select("#control-sector").property("value", state.sector);
}

// Write a panel's result: one large figure and the sentence that says what it measures.
function setFigure(id, value, sentence) {
  d3.select(`${id} .figure-value`).text(value);
  d3.select(`${id} .figure-text`).text(sentence);
}

// -------------------------------------------------------------- chart helpers
// Return the one child of `parent` with this tag and class, creating it the
// first time. This is what lets a mark live across renders and be moved,
// where the old code deleted and redrew it.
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
  const at = x(quarterIndex(CHATGPT_QUARTER));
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
  morphPath(chosenLine, (path) => line(path.revenue_musd), animate);

  labelPathEnds(area, x, y, chosen, animate);
  addCrosshair(area, x, years, (year) => `<b>${year}</b>${money(chosen.revenue_musd[years.indexOf(year)])} of AI revenue`);
}

// A dot and a figure at the first and the last year of the chosen path.
function labelPathEnds(area, x, y, chosen, animate) {
  const years = DATA.path_years;
  const ends = [
    { year: years[0], revenue: chosen.revenue_musd[0], anchor: "start", dx: 2 },
    { year: years.at(-1), revenue: chosen.revenue_musd.at(-1), anchor: "end", dx: -2 },
  ];
  const groups = area.layer("ends").selectAll("g").data(ends).join((enter) => {
    const group = enter.append("g");
    group.append("circle").attr("r", 5.5).attr("fill", ACCENT).attr("stroke", SURFACE).attr("stroke-width", 2);
    outlined(group.append("text").attr("class", "value-label"));
    return group;
  });
  // The dot and its label sit in one group, so moving the group moves both together.
  glide(groups, animate).attr("transform", (end) => `translate(${x(end.year)},${y(end.revenue)})`);
  groups.select("text").attr("x", (end) => end.dx).attr("y", -14).attr("text-anchor", (end) => end.anchor)
    .text((end) => `${money(end.revenue)} in ${end.year}`);
}

function renderRequired(animate) {
  const chosen = chosenRow(DATA.required_paths, REVENUE_CASE_KEYS);
  const years = DATA.path_years;
  drawRequiredChart(chosen, animate);
  setFigure("#result-required", `${percent0(chosen.required_growth)} a year`,
    `The five builders' AI revenue must grow this fast for ${years.length - 1} years, from ${money(chosen.revenue_musd[0])} ` +
    `in ${years[0]} to ${money(chosen.revenue_musd.at(-1))} a year in ${years.at(-1)}.`);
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
  const rates = [...DATA.profit_history.map((s) => s.real_growth), ...DATA.payoff_grid.map((r) => r.needed_real_profit_growth)];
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

// The sentence beside the large "2 of 70" figure.
function payoffSentence(row) {
  return `nine-year stretches since ${DATA.profit_history[0].start_year} saw US corporate profits grow the ` +
    `${percent1(row.needed_real_profit_growth)} a year, after inflation, that AI needs. ` +
    `Their usual pace is ${percent1(row.profit_trend_real)}.`;
}

// The three smaller figures that lead to the needed growth rate.
function payoffFacts(row) {
  return [
    { value: money(row.ai_bill_musd), meaning: `paid by US businesses to the five builders for AI in ${DATA.path_years.at(-1)}` },
    { value: `$${dollars(row.ai_bill_per_100_sales)}`, meaning: "of every $100 of US business sales goes on that AI bill" },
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
    "The middle case averages the low and the high start of the first chart, so no single choice here matches it exactly. " +
    "The usual pace is the average of 1995 to 2025. " +
    "The stretches overlap, so the dots hold only about 8 fully separate periods.";
}

function renderPayoff(animate) {
  const row = chosenRow(DATA.payoff_grid, PAYOFF_KEYS);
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
  return `Share of the sector's companies, stacked to 100%. Based on ${latest.n_firms} companies in the latest quarter ` +
    `(${quarterLabel(quarterIndex(latest.quarter))}), and between ${fewest} and ${most} companies in every quarter shown.`;
}

// The sentence beside the large figure of panel 3: the "Using" share at the right-hand end of the sector chart.
function sectorSentence(sector, latest) {
  const when = state.smooth
    ? `on average over the four quarters to ${quarterLabel(latest.index)}`
    : `in ${quarterLabel(latest.index)}`;
  return `of the companies in this sector (${sector.name}) were using AI ${when}.`;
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
  return `The latest quarter (${latest}) covers ${parts.join(" and ")}.`;
}

function renderAdoption(animate) {
  const matches = DATA.sectors.filter((candidate) => candidate.code === state.sector);
  if (matches.length !== 1) throw new Error(`expected one sector with code ${state.sector}, found ${matches.length}`);
  const sector = matches[0];
  const points = stagePoints(sector.quarters, state.smooth);
  const latest = latestPoint(points);
  setFigure("#result-adoption", percent0(latest.using), sectorSentence(sector, latest));
  d3.select("#title-sector").text(`Share of companies at each AI stage, ${sector.name}`);
  d3.select("#count-sector").text(sectorCountSentence(sector));
  drawSectorChart(points, animate);

  const pointsByGroup = Object.fromEntries(
    Object.entries(DATA.adoption).map(([group, rows]) => [group, stagePoints(rows, state.smooth)]));
  drawGroupsChart(pointsByGroup, animate);
  d3.select("#count-groups").text(groupsCountSentence());
}

// ----------------------------------------------------------------- the page
// The parts that never change with the viewer's choices.
function fillFixedText() {
  d3.select("#valuation-date").text(longDate(DATA.valuation_date));
  d3.select("#min-firms").text(DATA.min_firms);
  // The key lists the stages in the order they are stacked in the chart, top band first.
  d3.select("#legend-stages").selectAll("li").data(DATA.stages).join("li")
    .html((stage) => `<span class="swatch" style="background:${STAGE_STYLE[stage].colour}"></span>` +
      `<span><strong>${STAGE_STYLE[stage].name}</strong><br>${STAGE_STYLE[stage].meaning}</span>`);
}

// Update every control and every panel from `state`. `animate` is true when
// the viewer has just changed a choice, so the charts move to the new state.
// It is false for the first drawing and for a change of window size, where
// there is no earlier state worth showing the way from.
function renderAll(animate) {
  syncControls();
  renderRequired(animate);
  renderPayoff(animate);
  renderAdoption(animate);
}

addControls();
fillFixedText();
renderAll(false);
// Charts are drawn at the width of the window, so draw them again when it changes (e.g. a phone is turned).
window.addEventListener("resize", () => renderAll(false));
