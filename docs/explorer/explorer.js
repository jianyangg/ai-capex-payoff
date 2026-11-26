// Draws the three panels of the results explorer with D3.
//
// How the page works: `state` holds every choice the viewer has made. Each
// control changes one entry of `state` and calls renderAll(), which redraws
// all three panels from scratch. Redrawing everything on every change is
// simple and cannot leave one chart out of date, and with a few hundred
// marks it takes a few milliseconds.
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
// The colours of the paper's charts (src/charts/theme.py). Blue and orange
// were checked to stay distinct for colour-blind readers.
const BLUE = "#2a78d6";
const ORANGE = "#eb6834";
const TEXT = "#0b0b0b";
const MUTED = "#898781";
const CONTEXT = "#c9c7c0"; // marks that are background, not the point
const SURFACE = "#ffffff";
// The four stages are ordered (none < talks < testing < using), so they get
// one hue from light to dark, and "none" gets grey because it is an absence.
const STAGE_STYLE = {
  none: { colour: "#dddbd4", name: "No AI", meaning: "Nothing about AI in the company's reports or calls." },
  talks: { colour: "#86b6ef", name: "Talks", meaning: "Mentions AI as a trend, a risk or a plan, with nothing concrete under way." },
  testing: { colour: "#3987e5", name: "Testing", meaning: "Runs a pilot or a trial, or is developing an AI product that is not yet on sale." },
  using: { colour: "#104281", name: "Using", meaning: "Has AI in regular use in its own operations, or in a product customers can buy." },
};
const GROUP_STYLE = {
  high_ai: { colour: BLUE, name: "Most exposed third of industries" },
  low_ai: { colour: ORANGE, name: "Least exposed third of industries" },
};
const ANCHOR_NAMES = { low: "low start", high: "high start" };
// ChatGPT came out on 30 Nov 2022, inside the fourth quarter of 2022.
const CHATGPT_QUARTER = "2022Q4";
const QUARTERS_IN_AVERAGE = 4;
// Below this width (a phone) charts get smaller dots and fewer axis labels.
const NARROW = 520;

// ----------------------------------------------------------------- formatting
const percent0 = d3.format(".0%");
const percent1 = d3.format(".1%");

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
// Fill a container with one radio button per option. `key` names the entry of `state` it sets.
function addPills(containerId, key, labelOf) {
  const labels = d3.select(containerId).selectAll("label").data(CHOICES[key]).join("label");
  labels.append("input").attr("type", "radio").attr("name", key)
    .on("change", (event, value) => { state[key] = value; renderAll(); });
  labels.append("span").text(labelOf);
}

function revenueCaseLabel(path) {
  return `${money(path.revenue_musd.at(-1))} (discount rate ${percent0(path.discount_rate)}, ` +
    `margin ${percent0(path.ai_margin)}, ${ANCHOR_NAMES[path.anchor]})`;
}

// The 18 revenue cases as one drop-down, smallest 2035 figure first.
function addRevenueCaseSelect() {
  const paths = d3.sort(DATA.required_paths, (path) => path.revenue_musd.at(-1));
  d3.select("#control-revenue-case")
    .on("change", (event) => {
      Object.assign(state, d3.select(event.target.selectedOptions[0]).datum());
      renderAll();
    })
    .selectAll("option").data(paths).join("option")
    // Each option carries the three choices that make up its case.
    .datum((path) => Object.fromEntries(REVENUE_CASE_KEYS.map((key) => [key, path[key]])))
    .text((choice, i) => revenueCaseLabel(paths[i]));
}

function addSectorSelect() {
  d3.select("#control-sector")
    .on("change", (event) => { state.sector = event.target.value; renderAll(); })
    .selectAll("option").data(d3.sort(DATA.sectors, (sector) => sector.name)).join("option")
    .attr("value", (sector) => sector.code).text((sector) => sector.name);
}

function startingRevenue(anchor) {
  return DATA.required_paths.find((path) => path.anchor === anchor).revenue_musd[0];
}

function addControls() {
  addPills("#control-discount-rate", "discount_rate", percent0);
  addPills("#control-ai-margin", "ai_margin", percent0);
  addPills("#control-anchor", "anchor", (anchor) => `${anchor === "low" ? "Low" : "High"}, ${money(startingRevenue(anchor))}`);
  addPills("#control-us-share", "us_share", percent0);
  addPills("#control-business-share", "business_share", percent0);
  addPills("#control-value-multiple", "value_multiple", (multiple) => `$${d3.format(".2f")(multiple)}`);
  addRevenueCaseSelect();
  addSectorSelect();
  d3.select("#control-smooth").on("change", (event) => { state.smooth = event.target.checked; renderAll(); });
}

// Make every control show the current state. Needed because two controls
// can set the same choice: the drop-down of panel 2 and the pills of panel 1.
function syncControls() {
  d3.selectAll(".pills input").property("checked", function (value) { return state[this.name] === value; });
  d3.select("#control-revenue-case").selectAll("option")
    .property("selected", (choice) => REVENUE_CASE_KEYS.every((key) => choice[key] === state[key]));
  d3.select("#control-sector").property("value", state.sector);
  d3.select("#control-smooth").property("checked", state.smooth);
}

// -------------------------------------------------------------- chart helpers
// Empty an <svg>, size it to its container and return a drawing area inside the margins.
function frame(svgId, height, margin) {
  const svg = d3.select(svgId);
  svg.selectAll("*").remove();
  const fullWidth = svg.node().parentNode.clientWidth;
  svg.attr("height", height).attr("viewBox", `0 0 ${fullWidth} ${height}`);
  return {
    plot: svg.append("g").attr("transform", `translate(${margin.left},${margin.top})`),
    // Never negative: a page measured before it is laid out (a background tab) has no width yet.
    width: Math.max(0, fullWidth - margin.left - margin.right),
    height: height - margin.top - margin.bottom,
    narrow: fullWidth < NARROW,
  };
}

function chartHeight() {
  return window.innerWidth < NARROW ? 300 : 400;
}

// Horizontal grid lines with the y-axis labels on the left, and no axis line.
function drawYAxis(area, y, format, ticks = 5) {
  area.plot.append("g").attr("class", "grid")
    .call(d3.axisLeft(y).ticks(ticks).tickSize(-area.width).tickFormat(format).tickPadding(8));
}

function drawXAxis(area, axis) {
  area.plot.append("g").attr("class", "axis").attr("transform", `translate(0,${area.height})`)
    .call(axis.tickSizeOuter(0).tickPadding(8));
}

// An x-axis of quarters with one label per year, placed at the first quarter.
function drawQuarterAxis(area, x) {
  const [first, last] = x.domain();
  const everyYears = area.narrow ? 2 : 1;
  const yearStarts = d3.range(Math.ceil(first / 4) * 4, last + 1, 4 * everyYears);
  drawXAxis(area, d3.axisBottom(x).tickValues(yearStarts).tickFormat((index) => index / 4));
}

// Text with a white outline, so it stays readable on top of lines.
function addLabel(parent, x, y, text, anchor, cssClass) {
  return parent.append("text").attr("x", x).attr("y", y).attr("text-anchor", anchor).attr("class", cssClass)
    .attr("stroke", SURFACE).attr("stroke-width", 4).attr("paint-order", "stroke").text(text);
}

function drawChatGptMarker(area, x) {
  const at = x(quarterIndex(CHATGPT_QUARTER));
  area.plot.append("line").attr("x1", at).attr("x2", at).attr("y1", -6).attr("y2", area.height)
    .attr("stroke", TEXT).attr("stroke-dasharray", "4 4");
  addLabel(area.plot, at, -12, "ChatGPT released, Nov 2022", "middle", "marker-label");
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
  const line = area.plot.append("line").attr("y1", 0).attr("y2", area.height)
    .attr("stroke", MUTED).style("display", "none");
  area.plot.append("rect").attr("width", area.width).attr("height", area.height).attr("fill", "transparent")
    .on("pointermove pointerdown", (event) => {
      const pointerX = x.invert(d3.pointer(event)[0]);
      const nearest = d3.least(xValues, (value) => Math.abs(value - pointerX));
      line.attr("x1", x(nearest)).attr("x2", x(nearest)).style("display", null);
      showTooltip(event, describe(nearest));
    })
    .on("pointerleave", () => { line.style("display", "none"); hideTooltip(); });
}

// ------------------------------------------ panel 1: what share prices require
function drawRequiredChart(chosen) {
  const area = frame("#chart-required", chartHeight(), { top: 24, right: 20, bottom: 36, left: 58 });
  const years = DATA.path_years;
  const x = d3.scaleLinear().domain(d3.extent(years)).range([0, area.width]);
  // The y-axis covers all 18 paths and never changes, so a line that moves up really is higher.
  const top = d3.max(DATA.required_paths, (path) => path.revenue_musd.at(-1));
  const y = d3.scaleLinear().domain([0, top]).nice().range([area.height, 0]);
  const line = d3.line().x((revenue, i) => x(years[i])).y(y);

  drawYAxis(area, y, (millions) => `$${millions / 1e6}tn`);
  drawXAxis(area, d3.axisBottom(x).ticks(area.narrow ? 5 : 10).tickFormat(d3.format("d")));
  area.plot.selectAll(".other").data(DATA.required_paths.filter((path) => path !== chosen)).join("path")
    .attr("d", (path) => line(path.revenue_musd)).attr("fill", "none").attr("stroke", CONTEXT).attr("stroke-width", 1.5);
  area.plot.append("path").attr("d", line(chosen.revenue_musd)).attr("fill", "none")
    .attr("stroke", BLUE).attr("stroke-width", 3.5).attr("stroke-linejoin", "round");

  labelPathEnds(area, x, y, chosen);
  addCrosshair(area, x, years, (year) => `<b>${year}</b>${money(chosen.revenue_musd[years.indexOf(year)])} of AI revenue`);
}

// A dot and a figure at the first and the last year of the chosen path.
function labelPathEnds(area, x, y, chosen) {
  const years = DATA.path_years;
  const ends = [
    { year: years[0], revenue: chosen.revenue_musd[0], anchor: "start", dx: 2 },
    { year: years.at(-1), revenue: chosen.revenue_musd.at(-1), anchor: "end", dx: -2 },
  ];
  for (const end of ends) {
    area.plot.append("circle").attr("cx", x(end.year)).attr("cy", y(end.revenue)).attr("r", 6)
      .attr("fill", BLUE).attr("stroke", SURFACE).attr("stroke-width", 2);
    addLabel(area.plot, x(end.year) + end.dx, y(end.revenue) - 14, `${money(end.revenue)} in ${end.year}`, end.anchor, "value-label");
  }
}

function renderRequired() {
  const chosen = chosenRow(DATA.required_paths, REVENUE_CASE_KEYS);
  const years = DATA.path_years;
  drawRequiredChart(chosen);
  d3.select("#result-required").html(
    `With these assumptions, the five builders' AI revenue must grow <strong>${percent0(chosen.required_growth)} a year</strong> ` +
    `for ${years.length - 1} years, from ${money(chosen.revenue_musd[0])} in ${years[0]} to ` +
    `<strong>${money(chosen.revenue_musd.at(-1))} a year in ${years.at(-1)}</strong>.`);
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

// A vertical line at one growth rate with a label beside its top.
function drawRateMarker(area, at, labelY, text, dashed) {
  area.plot.append("line").attr("x1", at).attr("x2", at).attr("y1", labelY - 14).attr("y2", area.height)
    .attr("stroke", TEXT).attr("stroke-width", dashed ? 1 : 2.5).attr("stroke-dasharray", dashed ? "4 4" : null);
  // The label goes on the side of the line that has more room.
  const onLeft = at > area.width / 2;
  addLabel(area.plot, at + (onLeft ? -8 : 8), labelY, text, onLeft ? "end" : "start", dashed ? "marker-label" : "value-label");
}

function drawPayoffChart(row) {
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

  drawXAxis(area, d3.axisBottom(x).ticks(narrow ? 5 : 8).tickFormat(percent0));
  area.plot.append("text").attr("x", area.width / 2).attr("y", area.height + 50).attr("text-anchor", "middle")
    .text("Growth of US corporate profits a year, after inflation");
  // The usual rate's label sits one line below the needed rate's, so the two never overlap.
  drawRateMarker(area, x(row.profit_trend_real), -14, `Usual pace, ${percent1(row.profit_trend_real)}`, true);
  drawRateMarker(area, x(row.needed_real_profit_growth), -40, `Needed with AI, ${percent1(row.needed_real_profit_growth)} a year`, false);
  area.plot.selectAll("circle").data(dots).join("circle")
    .attr("cx", (dot) => dot.cx).attr("cy", (dot) => area.height - radius - 4 - dot.row * rowHeight).attr("r", radius)
    .attr("fill", (dot) => (dot.real_growth >= row.needed_real_profit_growth ? BLUE : CONTEXT))
    .on("pointermove pointerdown", (event, dot) => showTooltip(event,
      `<b>${dot.start_year} to ${dot.end_year}</b>Profits grew ${percent1(dot.real_growth)} a year after inflation`))
    .on("pointerleave", hideTooltip);
}

function stretchesReaching(row) {
  return Math.round(row.share_of_windows_reaching * DATA.profit_history.length);
}

function payoffSentence(row) {
  const stretches = DATA.profit_history;
  return `US businesses would pay the five builders ${money(row.ai_bill_musd)} for AI in ${DATA.path_years.at(-1)}, ` +
    `about $${d3.format(".2f")(row.ai_bill_per_100_sales)} of every $100 of their sales. ` +
    `To get $${d3.format(".2f")(row.value_multiple)} back for each $1, AI must make US corporate profits ` +
    `${percent0(row.profit_lift_before_ai_bill)} higher than they would otherwise be, before the AI bill is paid. ` +
    `That means profits growing <strong>${percent1(row.needed_real_profit_growth)} a year</strong> after inflation, ` +
    `against ${percent1(row.profit_trend_real)} at their usual pace. ` +
    `<strong>Reached in ${stretchesReaching(row)} of ${stretches.length} stretches since ${stretches[0].start_year}.</strong>`;
}

// The three cases the project's README quotes, for comparison with the viewer's own choice.
function headlineNote() {
  const parts = DATA.headline_cases.map((row) =>
    `${percent1(row.needed_real_profit_growth)} (reached in ${stretchesReaching(row)} of ${DATA.profit_history.length} stretches)`);
  return `The project's mild, middle and demanding cases need ${parts[0]}, ${parts[1]} and ${parts[2]}. ` +
    "The middle case averages the low and the high start of chart 1, so no single choice above matches it exactly. " +
    "The usual pace is the average of 1995 to 2025. " +
    "The stretches overlap, so the dots hold only about 8 fully separate periods.";
}

function renderPayoff() {
  const row = chosenRow(DATA.payoff_grid, PAYOFF_KEYS);
  drawPayoffChart(row);
  d3.select("#result-payoff").html(payoffSentence(row));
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

function pointHeading(point) {
  const label = quarterLabel(point.index);
  return state.smooth ? `Average of the four quarters to ${label}` : label;
}

function drawSectorChart(points) {
  const area = frame("#chart-sector", chartHeight(), { top: 34, right: 16, bottom: 36, left: 52 });
  const x = quarterScale(points, area);
  const y = d3.scaleLinear().domain([0, 1]).range([area.height, 0]);
  // "Using" sits at the bottom, so its height reads straight off the axis.
  const layers = d3.stack().keys([...DATA.stages].reverse())(points);
  const band = d3.area().defined((d) => d.data.ok).x((d) => x(d.data.index)).y0((d) => y(d[0])).y1((d) => y(d[1]));

  area.plot.selectAll(".band").data(layers).join("path").attr("d", band)
    .attr("fill", (layer) => STAGE_STYLE[layer.key].colour).attr("stroke", SURFACE).attr("stroke-width", 1.5);
  drawYAxis(area, y, percent0);
  // The grid is drawn over the bands; thin white lines keep the shares readable without hiding the colours.
  area.plot.selectAll(".grid line").attr("stroke", SURFACE).attr("stroke-opacity", 0.6);
  drawQuarterAxis(area, x);
  drawChatGptMarker(area, x);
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

function drawGroupsChart(pointsByGroup) {
  const area = frame("#chart-groups", chartHeight(), { top: 34, right: 52, bottom: 36, left: 52 });
  const drawn = Object.values(pointsByGroup).flat().filter((point) => point.ok);
  const x = quarterScale(drawn, area);
  const y = d3.scaleLinear().domain([0, d3.max(drawn, (point) => point.using)]).nice().range([area.height, 0]);
  const line = d3.line().defined((point) => point.ok).x((point) => x(point.index)).y((point) => y(point.using));

  drawYAxis(area, y, percent0);
  drawQuarterAxis(area, x);
  drawChatGptMarker(area, x);
  for (const [group, points] of Object.entries(pointsByGroup)) {
    const last = points.filter((point) => point.ok).at(-1);
    area.plot.append("path").attr("d", line(points)).attr("fill", "none")
      .attr("stroke", GROUP_STYLE[group].colour).attr("stroke-width", 3).attr("stroke-linejoin", "round");
    area.plot.append("circle").attr("cx", x(last.index)).attr("cy", y(last.using)).attr("r", 5.5)
      .attr("fill", GROUP_STYLE[group].colour).attr("stroke", SURFACE).attr("stroke-width", 2);
    addLabel(area.plot, x(last.index) + 10, y(last.using) + 5, percent0(last.using), "start", "value-label");
  }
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

function renderAdoption() {
  const matches = DATA.sectors.filter((candidate) => candidate.code === state.sector);
  if (matches.length !== 1) throw new Error(`expected one sector with code ${state.sector}, found ${matches.length}`);
  const sector = matches[0];
  d3.select("#title-sector").text(`Share of companies at each AI stage, ${sector.name}`);
  d3.select("#count-sector").text(sectorCountSentence(sector));
  drawSectorChart(stagePoints(sector.quarters, state.smooth));

  const pointsByGroup = Object.fromEntries(
    Object.entries(DATA.adoption).map(([group, rows]) => [group, stagePoints(rows, state.smooth)]));
  drawGroupsChart(pointsByGroup);
  d3.select("#count-groups").text(groupsCountSentence());
}

// ----------------------------------------------------------------- the page
// The parts that never change with the viewer's choices.
function fillFixedText() {
  d3.select("#valuation-date").text(longDate(DATA.valuation_date));
  d3.select("#min-firms").text(DATA.min_firms);
  d3.select("#legend-stages").selectAll("li").data(DATA.stages).join("li")
    .html((stage) => `<span class="swatch" style="background:${STAGE_STYLE[stage].colour}"></span>` +
      `<strong>${STAGE_STYLE[stage].name}.</strong> ${STAGE_STYLE[stage].meaning}`);
  d3.select("#legend-groups").selectAll("li").data(Object.keys(DATA.adoption)).join("li")
    .html((group) => `<span class="swatch line" style="background:${GROUP_STYLE[group].colour}"></span>${GROUP_STYLE[group].name}`);
}

function renderAll() {
  syncControls();
  renderRequired();
  renderPayoff();
  renderAdoption();
}

addControls();
fillFixedText();
renderAll();
// Charts are drawn at the width of the window, so draw them again when it changes (e.g. a phone is turned).
window.addEventListener("resize", renderAll);
