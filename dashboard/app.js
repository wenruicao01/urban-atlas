"use strict";

const LAYOUTS = [
  { value: "flat:1", label: "1-bed flat", type: "flat", bedrooms: 1 },
  { value: "flat:2", label: "2-bed flat", type: "flat", bedrooms: 2 },
  { value: "flat:3", label: "3-bed flat", type: "flat", bedrooms: 3 },
  { value: "house:2", label: "2-bed house", type: "house", bedrooms: 2 },
  { value: "house:3", label: "3-bed house", type: "house", bedrooms: 3 },
  { value: "house:4", label: "4-bed house", type: "house", bedrooms: 4 }
];
const PAGE_SIZE = 10;
const integerFormatter = new Intl.NumberFormat("en-AU", { maximumFractionDigits: 0 });
const rentFormatter = new Intl.NumberFormat("en-AU", { maximumFractionDigits: 2 });
const reportMonthFormatter = new Intl.DateTimeFormat("en-AU", { month: "short", year: "numeric", timeZone: "UTC" });
const state = {
  records: [], quarters: [], areas: [], regions: [],
  region: "", area: "Clayton", layout: "flat:2", quarter: "",
  window: 20, compare: true, sort: "median_rent", descending: true,
  query: "", page: 1, loadedAt: null,
  favourites: loadSavedList("urban-atlas-favourites"),
  compareAreas: loadSavedList("urban-atlas-compare")
};
const commuteState = { area: null, requestId: 0 };
const element = (id) => document.getElementById(id);
const available = (value) => value !== null && Number.isFinite(value);
const money = (value) => available(value) ? "$" + rentFormatter.format(value) : "Not published";
const percent = (value) => available(value) ? (value > 0 ? "+" : "") + value.toFixed(2) + "%" : "Unavailable";
const layoutDefinition = () => LAYOUTS.find((layout) => layout.value === state.layout);
const quarterLabel = (value) => value.slice(0, 4) + " Q" + Math.ceil(Number(value.slice(5, 7)) / 3);
const monthLabel = (value) => reportMonthFormatter.format(new Date(value));
const setText = (id, value) => { element(id).textContent = value; };

function optionsFor(select, options, value) {
  select.replaceChildren(...options.map((item) => new Option(item.label, item.value)));
  select.value = value;
}

function setMetric(id, text, value) {
  const node = element(id);
  node.textContent = text;
  node.classList.toggle("unavailable", !available(value));
}

function directionClass(node, value) {
  node.classList.remove("rising", "falling", "neutral");
  node.classList.add(!available(value) || value === 0 ? "neutral" : value > 0 ? "rising" : "falling");
}

function visibleAreas() {
  return state.areas.filter((area) => !state.region || area.region === state.region);
}

function updateAreaOptions() {
  const areas = visibleAreas();
  if (!areas.some((area) => area.name === state.area)) {
    state.area = areas[0] ? areas[0].name : "";
  }
  optionsFor(element("area-select"), areas.map((area) => ({ value: area.name, label: area.name })), state.area);
}

function updateUrl() {
  const params = new URLSearchParams();
  if (state.region) params.set("region", state.region);
  params.set("area", state.area);
  params.set("layout", state.layout);
  params.set("quarter", state.quarter);
  history.replaceState(null, "", "/?" + params.toString() + location.hash);
}

function restoreFilters() {
  const params = new URLSearchParams(location.search);
  const region = params.get("region");
  const area = params.get("area");
  const layout = params.get("layout");
  const quarter = params.get("quarter");
  state.region = state.regions.includes(region) ? region : "";
  state.area = state.areas.some((item) => item.name === area) ? area : "Clayton";
  state.layout = LAYOUTS.some((item) => item.value === layout) ? layout : "flat:2";
  state.quarter = state.quarters.includes(quarter) ? quarter : state.quarters.at(-1);
}

async function loadData(preserveFilters = false) {
  const refresh = element("refresh-button");
  refresh.disabled = true;
  setText("refresh-label", "Refreshing…");
  element("error-notice").hidden = true;
  if (!state.records.length) element("loading-panel").hidden = false;
  setText("snapshot-status", "Loading data…");
  try {
    const response = await fetch("/api/data", { cache: "no-store" });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Could not load rental data. Please try again.");
    if (!Array.isArray(payload.rows) || !payload.rows.length || !Array.isArray(payload.columns)) {
      throw new Error("No rental data is available. Run the local data pipeline first.");
    }
    const required = ["rental_area", "rental_region", "property_type", "bedrooms", "quarter", "lease_count", "median_rent", "previous_year_rent", "yoy_change_pct"];
    if (required.some((key) => !payload.columns.includes(key))) throw new Error("The rental data is missing required fields. Update the dbt models first.");
    state.records = payload.rows.map((row) => Object.fromEntries(payload.columns.map((key, index) => [key, row[index]])));
    state.loadedAt = payload.loaded_at;
    state.quarters = [...new Set(state.records.map((row) => row.quarter))].sort();
    state.regions = [...new Set(state.records.map((row) => row.rental_region))].sort();
    state.areas = [...new Map(state.records.map((row) => [row.rental_area, { name: row.rental_area, region: row.rental_region }])).values()].sort((a, b) => a.name.localeCompare(b.name, "en"));
    if (!preserveFilters) restoreFilters();
    if (!state.quarters.includes(state.quarter)) state.quarter = state.quarters.at(-1);
    if (!state.regions.includes(state.region)) state.region = "";
    optionsFor(element("region-select"), [{ value: "", label: "All regions" }, ...state.regions.map((region) => ({ value: region, label: region }))], state.region);
    optionsFor(element("layout-select"), LAYOUTS, state.layout);
    optionsFor(element("quarter-select"), [...state.quarters].reverse().map((quarter) => ({ value: quarter, label: quarterLabel(quarter) + " · " + monthLabel(quarter) })), state.quarter);
    updateAreaOptions();
    setText("dataset-description", "Compare weekly rents, check local amenities and plan your commute.");
    setText("dataset-period", monthLabel(state.quarters[0]) + " — " + monthLabel(state.quarters.at(-1)));
    setText("snapshot-status", `${integerFormatter.format(state.records.length)} records loaded`);
    const loadedAt = new Date(state.loadedAt).toLocaleTimeString("en-AU", { hour: "numeric", minute: "2-digit" });
    setText("footer-snapshot", `Data loaded at ${loadedAt}`);
    element("dashboard-content").hidden = false;
    render();
  } catch (error) {
    setText("error-notice", error.message);
    element("error-notice").hidden = false;
    setText("snapshot-status", state.records.length ? "Refresh failed. Showing the last loaded data." : "Could not load data");
    if (!state.records.length) setText("dataset-description", "Check the local database and data pipeline, then select Refresh data.");
  } finally {
    element("loading-panel").hidden = true;
    refresh.disabled = false;
    setText("refresh-label", "Refresh data");
  }
}

function sameLayout(row) {
  const layout = layoutDefinition();
  return row.property_type === layout.type && row.bedrooms === layout.bedrooms;
}

function comparisonRows() {
  return state.records.filter((row) => sameLayout(row) && row.quarter === state.quarter && (!state.region || row.rental_region === state.region));
}

function rentalRanks(rows) {
  const published = rows.filter((row) => available(row.median_rent)).sort((a, b) => b.median_rent - a.median_rent || a.rental_area.localeCompare(b.rental_area, "en"));
  const ranks = new Map();
  let previous = null;
  let rank = 0;
  published.forEach((row, index) => {
    if (row.median_rent !== previous) rank = index + 1;
    ranks.set(row.rental_area, rank);
    previous = row.median_rent;
  });
  return { ranks, total: published.length };
}

function renderMetrics(selected, rows) {
  setText("selected-area", state.area);
  const area = state.areas.find((item) => item.name === state.area);
  setText("selection-description", `${area?.region ?? ""} · ${layoutDefinition().label} · Rolling annual figures`);
  setText("selection-quarter", quarterLabel(state.quarter));
  const rent = selected ? selected.median_rent : null;
  const yoy = selected ? selected.yoy_change_pct : null;
  const leases = selected ? selected.lease_count : null;
  const previous = selected ? selected.previous_year_rent : null;
  setMetric("rent-value", money(rent), rent);
  setText("map-area-name", state.area);
  setText("map-price", available(rent) ? money(rent) + " / week" : "Rent not published");
  setText("rent-note", available(rent) ? "Rolling annual median" : "Value missing or suppressed in the source");
  setMetric("yoy-value", percent(yoy), yoy);
  directionClass(element("yoy-value"), yoy);
  const previousYear = Number(state.quarter.slice(0, 4)) - 1;
  setText("yoy-note", available(yoy) ? `Compared with the same quarter in ${previousYear}` : "Comparable rent figures are unavailable");
  setMetric("leases-value", available(leases) ? integerFormatter.format(leases) : "Not published", leases);
  const { ranks, total } = rentalRanks(rows);
  const rank = ranks.get(state.area);
  const rankNode = element("rank-value");
  rankNode.replaceChildren();
  if (rank) {
    rankNode.append(String(rank));
    const denominator = document.createElement("span");
    denominator.className = "rank-denominator";
    denominator.textContent = " / " + total;
    rankNode.append(denominator);
  } else {
    rankNode.textContent = "Unranked";
  }
  rankNode.classList.toggle("unavailable", !rank);
  setText("rank-note", rank ? "Highest rent first, with ties sharing a rank" : "Only published rents are ranked");
  setText("comparison-period", `Same quarter in ${previousYear}`);
  setText("previous-rent-value", money(previous));
  const difference = available(rent) && available(previous) ? rent - previous : null;
  const changeLabel = difference > 0 ? "higher" : "lower";
  const comparison = difference === 0 ? "Unchanged from last year" : `${money(Math.abs(difference))} ${changeLabel} than last year`;
  setText("rent-difference", available(difference) ? comparison : "Same-quarter comparison unavailable");
  setText("coverage-fraction", `${total} of ${rows.length} areas`);
  element("coverage-fill").setAttribute("width", rows.length ? String(300 * total / rows.length) : "0");
  const unpublished = rows.length - total;
  setText("coverage-note", `${state.region || "All regions"} · ${unpublished} ${unpublished === 1 ? "area" : "areas"} without a published rent this quarter.`);
}

function svgNode(tag, attributes, textValue) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attributes || {})) node.setAttribute(key, String(value));
  if (textValue !== undefined) node.textContent = textValue;
  return node;
}

function pathFor(rows, field, x, y) {
  let path = "";
  let penDown = false;
  rows.forEach((row, index) => {
    if (!available(row[field])) {
      penDown = false;
      return;
    }
    path += (penDown ? " L " : " M ") + x(index).toFixed(2) + " " + y(row[field]).toFixed(2);
    penDown = true;
  });
  return path;
}

function renderChart() {
  const series = state.records.filter((row) => row.rental_area === state.area && sameLayout(row) && row.quarter <= state.quarter).sort((a, b) => a.quarter.localeCompare(b.quarter)).slice(-state.window);
  const svg = element("trend-chart");
  svg.replaceChildren();
  svg.setAttribute("aria-label", `Rent trends for ${layoutDefinition().label} in ${state.area} across ${series.length} reporting quarters. Gaps indicate missing values.`);
  const width = 440, height = 204, left = 45, right = 16, top = 16, bottom = 30;
  const values = series.flatMap((row) => [row.median_rent, ...(state.compare ? [row.previous_year_rent] : [])]).filter(available);
  if (!values.length) {
    svg.append(svgNode("text", { x: width / 2, y: height / 2, "text-anchor": "middle", class: "chart-empty-text" }, "No published rents in this period"));
    setText("chart-readout", "The comparison table marks unpublished values.");
    return;
  }
  const minimum = Math.min(...values), maximum = Math.max(...values);
  const padding = Math.max(20, (maximum - minimum) * .2);
  const yMin = Math.max(0, Math.floor((minimum - padding) / 25) * 25);
  const yMax = Math.ceil((maximum + padding) / 25) * 25;
  const x = (index) => left + index * (width - left - right) / Math.max(1, series.length - 1);
  const y = (value) => top + (yMax - value) / Math.max(1, yMax - yMin) * (height - top - bottom);
  for (let index = 0; index <= 4; index++) {
    const value = yMin + (yMax - yMin) * index / 4;
    const position = y(value);
    svg.append(svgNode("line", { x1: left, y1: position, x2: width - right, y2: position, class: "chart-grid-line" }));
    svg.append(svgNode("text", { x: left - 12, y: position + 4, "text-anchor": "end", class: "chart-axis-text" }, "$" + Math.round(value)));
  }
  const labelIndexes = new Set([0, Math.floor((series.length - 1) / 3), Math.floor((series.length - 1) * 2 / 3), series.length - 1]);
  labelIndexes.forEach((index) => {
    if (series[index]) svg.append(svgNode("text", { x: x(index), y: height - 12, "text-anchor": index === 0 ? "start" : index === series.length - 1 ? "end" : "middle", class: "chart-axis-text" }, quarterLabel(series[index].quarter)));
  });
  // Close each contiguous area separately, so missing quarters remain gaps.
  let segment = [];
  function appendArea() {
    if (segment.length > 1) {
      const first = segment[0], last = segment.at(-1);
      const commands = segment.map((item, index) => (index ? "L " : "M ") + x(item.index) + " " + y(item.value)).join(" ");
      svg.append(svgNode("path", { d: commands + " L " + x(last.index) + " " + (height - bottom) + " L " + x(first.index) + " " + (height - bottom) + " Z", class: "trend-area" }));
    }
    segment = [];
  }
  series.forEach((row, index) => {
    if (available(row.median_rent)) segment.push({ index, value: row.median_rent });
    else appendArea();
  });
  appendArea();
  if (state.compare) svg.append(svgNode("path", { d: pathFor(series, "previous_year_rent", x, y), class: "previous-line" }));
  svg.append(svgNode("path", { d: pathFor(series, "median_rent", x, y), class: "trend-line" }));
  const selectedIndex = series.findIndex((row) => row.quarter === state.quarter);
  if (selectedIndex >= 0) svg.append(svgNode("line", { x1: x(selectedIndex), y1: top, x2: x(selectedIndex), y2: height - bottom, class: "selected-guide" }));
  function showReadout(row) {
    setText("chart-readout", `${quarterLabel(row.quarter)} · ${money(row.median_rent)} · Same quarter last year ${money(row.previous_year_rent)} · Annual change ${percent(row.yoy_change_pct)}`);
  }
  series.forEach((row, index) => {
    if (!available(row.median_rent)) return;
    const circle = svgNode("circle", { cx: x(index), cy: y(row.median_rent), r: index === selectedIndex ? 5 : 3, class: "trend-dot" + (index === selectedIndex ? " selected" : ""), tabindex: 0, "aria-label": `${quarterLabel(row.quarter)} median rent ${money(row.median_rent)}` });
    circle.append(svgNode("title", {}, quarterLabel(row.quarter) + ": " + money(row.median_rent)));
    circle.addEventListener("pointerenter", () => showReadout(row));
    circle.addEventListener("focus", () => showReadout(row));
    svg.append(circle);
  });
  if (series.length) showReadout(series.at(-1));
}

function sortedTableRows() {
  return comparisonRows().filter((row) => row.rental_area.toLocaleLowerCase().includes(state.query.toLocaleLowerCase())).sort((a, b) => {
    const aValue = a[state.sort], bValue = b[state.sort];
    if (!available(aValue) && !available(bValue)) return a.rental_area.localeCompare(b.rental_area, "en");
    if (!available(aValue)) return 1;
    if (!available(bValue)) return -1;
    return (state.descending ? bValue - aValue : aValue - bValue) || a.rental_area.localeCompare(b.rental_area, "en");
  });
}

function textCell(text, className) {
  const cell = document.createElement("td");
  cell.textContent = text;
  if (className) cell.className = className;
  return cell;
}

function renderTable() {
  const rows = sortedTableRows();
  const allRows = comparisonRows();
  const { ranks } = rentalRanks(allRows);
  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  state.page = Math.min(state.page, pages);
  const offset = (state.page - 1) * PAGE_SIZE;
  const body = element("ranking-body");
  body.replaceChildren();
  if (!rows.length) {
    const row = document.createElement("tr");
    const cell = textCell("No matching areas. Try another name.", "no-results");
    cell.colSpan = 6;
    row.append(cell);
    body.append(row);
  }
  rows.slice(offset, offset + PAGE_SIZE).forEach((record) => {
    const row = document.createElement("tr");
    if (record.rental_area === state.area) row.className = "table-row-selected";
    row.append(textCell(ranks.get(record.rental_area) || "—"));
    const areaCell = document.createElement("td");
    areaCell.className = "area-name-cell";
    const areaButton = document.createElement("button");
    areaButton.className = "area-name-button";
    areaButton.type = "button";
    areaButton.textContent = record.rental_area;
    areaButton.setAttribute("aria-label", `View rent trends for ${record.rental_area}`);
    areaButton.addEventListener("click", () => {
      state.area = record.rental_area;
      element("area-select").value = state.area;
      render();
      location.hash = "trend-heading";
    });
    const star = document.createElement("button");
    star.type = "button";
    star.className = "star-button" + (state.favourites.includes(record.rental_area) ? " saved" : "");
    star.innerHTML = '<svg class="ui-icon" viewBox="0 0 24 24" aria-hidden="true"><use href="#save-heart"></use></svg>';
    star.setAttribute("aria-label", (state.favourites.includes(record.rental_area) ? "Remove " : "Save ") + record.rental_area + " as a favourite");
    star.setAttribute("aria-pressed", String(state.favourites.includes(record.rental_area)));
    star.addEventListener("click", () => toggleFavourite(record.rental_area));
    areaCell.append(star, areaButton);
    row.append(areaCell, textCell(record.rental_region, "region-cell"));
    row.append(textCell(money(record.median_rent), "numeric" + (!available(record.median_rent) ? " missing-cell" : "")));
    const yoyCell = textCell(available(record.yoy_change_pct) ? percent(record.yoy_change_pct) : "—", "numeric");
    directionClass(yoyCell, record.yoy_change_pct);
    row.append(yoyCell, textCell(available(record.lease_count) ? integerFormatter.format(record.lease_count) : "Not published", "numeric" + (!available(record.lease_count) ? " missing-cell" : "")));
    body.append(row);
  });
  setText("ranking-description", `${state.region || "All regions"} · ${layoutDefinition().label} · ${quarterLabel(state.quarter)} · Equal rents share a rank`);
  setText("table-summary", rows.length ? `Showing ${offset + 1}–${Math.min(offset + PAGE_SIZE, rows.length)} of ${rows.length} ${rows.length === 1 ? "area" : "areas"}` : "No matching areas");
  setText("page-label", state.page + " / " + pages);
  element("previous-page").disabled = state.page <= 1;
  element("next-page").disabled = state.page >= pages;
  document.querySelectorAll("[data-sort]").forEach((button) => {
    const active = button.dataset.sort === state.sort;
    button.closest("th").setAttribute("aria-sort", active ? (state.descending ? "descending" : "ascending") : "none");
    button.querySelector(".sort-mark").textContent = active ? (state.descending ? "↓" : "↑") : "";
  });
}

function exportCsv() {
  // Export every matching row, not just the current table page. NULL = empty.
  const fields = ["rental_area", "rental_region", "property_type", "bedrooms", "quarter", "median_rent", "previous_year_rent", "yoy_change_pct", "lease_count"];
  function escapeCell(value) {
    if (value === null || value === undefined) return "";
    let string = String(value);
    if (typeof value === "string" && /^[=+@\-]/.test(string)) string = "'" + string;
    return '"' + string.replaceAll('"', '""') + '"';
  }
  const lines = [fields.join(","), ...sortedTableRows().map((row) => fields.map((field) => escapeCell(row[field])).join(","))];
  const blob = new Blob(["\ufeff" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = "urban-atlas-" + state.layout.replace(":", "-") + "-" + state.quarter + ".csv";
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function updateCommute(options = {}) {
  const area = state.area;
  const requestId = ++commuteState.requestId;
  commuteState.area = area;
  const parameters = new URLSearchParams({ area });
  if (!options.resetOrigin) {
    const origin = element("commute-origin").value.trim();
    if (!origin) {
      setText("commute-status", "Enter a starting station or address.");
      element("commute-origin").focus();
      return null;
    }
    parameters.set("origin", origin);
  }
  if (options.destination) parameters.set("destination", options.destination);
  element("commute-origin-update").disabled = true;
  setText("commute-status", "Preparing route links…");
  if (options.resetOrigin) {
    element("commute-cards").replaceChildren();
    setText("commute-origin-note", `Selected rental area: ${area}`);
  }
  try {
    const response = await fetch("/api/commute?" + parameters.toString(), { cache: "no-store" });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Could not prepare commute directions.");
    if (requestId !== commuteState.requestId || state.area !== area) return null;
    element("commute-origin").value = payload.origin;
    setText("commute-origin-note", `Rental area: ${payload.area}. ${payload.notice}`);
    const cards = payload.routes.map((route) => {
      const card = document.createElement("article");
      card.className = "commute-card";
      const title = document.createElement("h4");
      title.textContent = route.title;
      const subtitle = document.createElement("p");
      subtitle.className = "commute-subtitle";
      subtitle.textContent = route.subtitle;
      const detail = document.createElement("p");
      detail.className = "commute-detail";
      detail.textContent = route.detail;
      const link = document.createElement("a");
      link.className = "commute-route-link";
      link.href = route.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = "Public transport";
      link.setAttribute("aria-label", route.title + "：" + link.textContent);
      const walking = document.createElement("a");
      walking.className = "commute-walking-link";
      walking.href = route.walking_url;
      walking.target = "_blank";
      walking.rel = "noopener noreferrer";
      walking.textContent = "Walking";
      const ptv = document.createElement("button");
      ptv.type = "button";
      ptv.className = "ptv-copy-button";
      ptv.dataset.journeyCopy = "true";
      ptv.textContent = "Copy trip and open PTV";
      ptv.addEventListener("click", async () => {
        window.open(route.ptv_url, "_blank", "noopener,noreferrer");
        try {
          await navigator.clipboard.writeText(route.journey_text);
          setText("commute-status", "Trip copied. Paste the starting point and destination into the From and To fields in PTV.");
        } catch {
          setText("commute-status", `Enter ${payload.origin} in From and ${route.subtitle} in To in PTV.`);
        }
      });
      card.append(title, subtitle, detail, link, walking, ptv);
      return card;
    });
    element("commute-cards").replaceChildren(...cards);
    setText("commute-status", "Check live travel times in the route planner. Set your actual starting point for door-to-door directions.");
    return payload;
  } catch (error) {
    if (requestId === commuteState.requestId) setText("commute-status", error.message + " You can also open the PTV Journey Planner above.");
    return null;
  } finally {
    if (requestId === commuteState.requestId) element("commute-origin-update").disabled = false;
  }
}

async function openCustomJourney() {
  const destination = element("commute-destination").value.trim();
  if (!destination) {
    setText("commute-status", "Enter a destination.");
    element("commute-destination").focus();
    return;
  }
  const destinationTab = window.open("about:blank", "_blank");
  if (destinationTab) destinationTab.opener = null;
  const payload = await updateCommute({ destination });
  if (!payload) {
    if (destinationTab) destinationTab.close();
    return;
  }
  if (destinationTab) {
    destinationTab.location.replace(payload.custom_url);
    return;
  }
  // If the browser blocks a new tab, keep an explicit usable link in the page.
  setText("commute-status", "Your route is ready. ");
  const link = document.createElement("a");
  link.href = payload.custom_url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  link.textContent = "Open Google Maps to confirm the locations and view directions";
  element("commute-status").append(link);
}


function loadSavedList(key) {
  try {
    const value = JSON.parse(localStorage.getItem(key) || "[]");
    return Array.isArray(value) ? value.filter((item) => typeof item === "string") : [];
  } catch {
    return [];
  }
}

function saveSavedList(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* private mode */ }
}

const COMPARE_COLORS = ["#159878", "#b3541e", "#315fa8", "#7a4fa3"];

function toggleFavourite(area) {
  const index = state.favourites.indexOf(area);
  if (index >= 0) {
    state.favourites.splice(index, 1);
    state.compareAreas = state.compareAreas.filter((item) => item !== area);
  } else {
    state.favourites.push(area);
  }
  saveSavedList("urban-atlas-favourites", state.favourites);
  saveSavedList("urban-atlas-compare", state.compareAreas);
  renderFavourites();
  renderTable();
  updateFavouriteButton();
}

function toggleCompare(area) {
  const index = state.compareAreas.indexOf(area);
  if (index >= 0) state.compareAreas.splice(index, 1);
  else if (state.compareAreas.length >= 4) {
    setText("compare-hint", "You can compare up to four areas. Remove one first.");
    return;
  } else state.compareAreas.push(area);
  saveSavedList("urban-atlas-compare", state.compareAreas);
  renderFavourites();
}

function updateFavouriteButton() {
  const saved = state.favourites.includes(state.area);
  const button = element("favourite-toggle");
  button.setAttribute("aria-pressed", String(saved));
  button.classList.toggle("saved", saved);
  button.querySelector("span").textContent = saved ? "Saved" : "Save";
  element("map-save").setAttribute("aria-pressed", String(saved));
  element("map-save").setAttribute("aria-label", (saved ? "Unsave " : "Save ") + state.area);
  const badge = element("favourites-count");
  badge.textContent = String(state.favourites.length);
  badge.hidden = !state.favourites.length;
  element("add-compare-button").textContent =
    state.compareAreas.includes(state.area) ? "In comparison" : "Compare";
}

function areaRow(area) {
  return state.records.find((row) =>
    row.rental_area === area && sameLayout(row) && row.quarter === state.quarter);
}

function renderFavourites() {
  updateFavouriteButton();
  const grid = element("favourites-grid");
  grid.replaceChildren();
  if (!state.favourites.length) {
    const empty = document.createElement("p");
    empty.className = "favourites-empty";
    empty.textContent = "No saved areas yet. Open an area and select Save, or tap the heart in Area Comparison.";
    grid.append(empty);
  }
  const allRows = state.records.filter((row) => sameLayout(row) && row.quarter === state.quarter);
  const { ranks, total } = rentalRanks(allRows);
  for (const area of state.favourites) {
    const record = areaRow(area);
    const info = state.areas.find((item) => item.name === area);
    const card = document.createElement("article");
    card.className = "favourite-card";
    const title = document.createElement("h4");
    title.textContent = area;
    const region = document.createElement("p");
    region.className = "favourite-region";
    region.textContent = info ? info.region : "";
    const rent = document.createElement("p");
    rent.className = "favourite-rent";
    rent.textContent = record ? money(record.median_rent) : "Not published";
    const detail = document.createElement("p");
    detail.className = "favourite-detail";
    detail.textContent = record
      ? `${percent(record.yoy_change_pct)} a year · ${available(record.lease_count) ? integerFormatter.format(record.lease_count) : "—"} leases · Rank ${ranks.get(area) || "—"}/${total}`
      : "No data for this selection";
    const actions = document.createElement("div");
    actions.className = "favourite-actions";
    const view = document.createElement("button");
    view.type = "button";
    view.className = "outline-button";
    view.textContent = "View";
    view.addEventListener("click", () => {
      state.region = "";
      element("region-select").value = "";
      state.area = area;
      updateAreaOptions();
      render();
      location.hash = "neighbourhood-heading";
    });
    const compare = document.createElement("button");
    compare.type = "button";
    compare.className = "outline-button compare-toggle-button";
    const inCompare = state.compareAreas.includes(area);
    compare.textContent = inCompare ? "Comparing" : "Compare";
    compare.setAttribute("aria-pressed", String(inCompare));
    compare.classList.toggle("active", inCompare);
    compare.addEventListener("click", () => toggleCompare(area));
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "reset-button";
    remove.textContent = "Remove";
    remove.addEventListener("click", () => toggleFavourite(area));
    actions.append(view, compare, remove);
    card.append(title, region, rent, detail, actions);
    grid.append(card);
  }
  renderCompare();
}

function renderCompare() {
  const areas = state.compareAreas.filter((area) => state.favourites.includes(area));
  const chart = element("compare-chart");
  const table = element("compare-table");
  const legend = element("compare-legend");
  legend.replaceChildren();
  if (areas.length < 2) {
    chart.hidden = true;
    table.hidden = true;
    setText("compare-hint", "Select “Compare” on at least two saved areas.");
    return;
  }
  setText("compare-hint", `${layoutDefinition().label} · ${quarterLabel(state.quarter)} · Rolling annual figures`);
  areas.forEach((area, index) => {
    const item = document.createElement("span");
    const swatch = document.createElement("i");
    swatch.style.background = COMPARE_COLORS[index];
    item.append(swatch, document.createTextNode(area));
    legend.append(item);
  });
  // Metrics table
  const allRows = state.records.filter((row) => sameLayout(row) && row.quarter === state.quarter);
  const { ranks, total } = rentalRanks(allRows);
  const metrics = [
    ["Median weekly rent", (row) => row ? money(row.median_rent) : "—"],
    ["Annual change", (row) => row ? percent(row.yoy_change_pct) : "—"],
    ["Same quarter last year", (row) => row ? money(row.previous_year_rent) : "—"],
    ["New leases (year)", (row) => row && available(row.lease_count) ? integerFormatter.format(row.lease_count) : "—"],
    ["Rent rank", (row, area) => ranks.get(area) ? `${ranks.get(area)} / ${total}` : "Unranked"]
  ];
  table.replaceChildren();
  const head = document.createElement("tr");
  head.append(document.createElement("th"));
  areas.forEach((area) => {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = area;
    head.append(th);
  });
  table.append(head);
  metrics.forEach(([label, format]) => {
    const row = document.createElement("tr");
    const th = document.createElement("th");
    th.scope = "row";
    th.textContent = label;
    row.append(th);
    areas.forEach((area) => row.append(textCell(format(areaRow(area), area), "numeric")));
    table.append(row);
  });
  table.hidden = false;
  // Trend chart, one line per area
  const quarters = state.quarters.filter((quarter) => quarter <= state.quarter).slice(-20);
  const series = areas.map((area) => quarters.map((quarter) =>
    state.records.find((row) => row.rental_area === area && sameLayout(row) && row.quarter === quarter)?.median_rent ?? null));
  const values = series.flat().filter(available);
  chart.replaceChildren();
  if (!values.length) { chart.hidden = true; return; }
  const width = 720, height = 260, left = 52, right = 16, top = 14, bottom = 30;
  const minimum = Math.min(...values), maximum = Math.max(...values);
  const padding = Math.max(20, (maximum - minimum) * .15);
  const yMin = Math.max(0, Math.floor((minimum - padding) / 25) * 25);
  const yMax = Math.ceil((maximum + padding) / 25) * 25;
  const x = (index) => left + index * (width - left - right) / Math.max(1, quarters.length - 1);
  const y = (value) => top + (yMax - value) / Math.max(1, yMax - yMin) * (height - top - bottom);
  for (let index = 0; index <= 4; index++) {
    const value = yMin + (yMax - yMin) * index / 4;
    chart.append(svgNode("line", { x1: left, y1: y(value), x2: width - right, y2: y(value), class: "chart-grid-line" }));
    chart.append(svgNode("text", { x: left - 10, y: y(value) + 4, "text-anchor": "end", class: "chart-axis-text" }, "$" + Math.round(value)));
  }
  [0, Math.floor((quarters.length - 1) / 2), quarters.length - 1].forEach((index) => {
    chart.append(svgNode("text", { x: x(index), y: height - 10, "text-anchor": index === 0 ? "start" : index === quarters.length - 1 ? "end" : "middle", class: "chart-axis-text" }, quarterLabel(quarters[index])));
  });
  series.forEach((valuesForArea, areaIndex) => {
    let path = "";
    let penDown = false;
    valuesForArea.forEach((value, index) => {
      if (!available(value)) { penDown = false; return; }
      path += (penDown ? " L " : " M ") + x(index).toFixed(2) + " " + y(value).toFixed(2);
      penDown = true;
    });
    const line = svgNode("path", { d: path, class: "compare-line", stroke: COMPARE_COLORS[areaIndex], fill: "none", "stroke-width": 3 });
    chart.append(line);
    const lastIndex = valuesForArea.map((value, index) => available(value) ? index : -1).filter((index) => index >= 0).at(-1);
    if (lastIndex !== undefined) {
      const dot = svgNode("circle", { cx: x(lastIndex), cy: y(valuesForArea[lastIndex]), r: 5, class: "compare-dot", fill: COMPARE_COLORS[areaIndex] });
      chart.append(dot);
    }
  });
  chart.removeAttribute("hidden");
}

function render() {
  const rows = comparisonRows();
  const selected = rows.find((row) => row.rental_area === state.area);
  renderMetrics(selected, rows);
  renderChart();
  renderTable();
  renderFavourites();
  renderAreaCards(rows);
  updateListingLinks();
  updateUrl();
  if (commuteState.area !== state.area) updateCommute({ resetOrigin: true });
  document.dispatchEvent(new CustomEvent("urban-atlas-area-change", { detail: { area: state.area } }));
  document.dispatchEvent(new Event("urban-atlas-preview-rents"));
}

element("region-select").addEventListener("change", (event) => {
  state.region = event.target.value;
  state.page = 1;
  updateAreaOptions();
  render();
});
element("area-select").addEventListener("change", (event) => { state.area = event.target.value; render(); });
element("layout-select").addEventListener("change", (event) => { state.layout = event.target.value; state.page = 1; render(); });
element("quarter-select").addEventListener("change", (event) => { state.quarter = event.target.value; state.page = 1; render(); });
element("ranking-search").addEventListener("input", (event) => { state.query = event.target.value.trim(); state.page = 1; renderTable(); });
element("compare-toggle").addEventListener("change", (event) => { state.compare = event.target.checked; renderChart(); });
element("refresh-button").addEventListener("click", () => loadData(true));
element("favourite-toggle").addEventListener("click", () => toggleFavourite(state.area));
element("add-compare-button").addEventListener("click", () => {
  if (!state.favourites.includes(state.area)) toggleFavourite(state.area);
  if (!state.compareAreas.includes(state.area)) toggleCompare(state.area);
  location.hash = "favourites-heading";
});
element("export-button").addEventListener("click", exportCsv);
element("previous-page").addEventListener("click", () => { state.page -= 1; renderTable(); });
element("next-page").addEventListener("click", () => { state.page += 1; renderTable(); });
element("commute-origin-update").addEventListener("click", () => updateCommute());
element("commute-origin-reset").addEventListener("click", () => {
  document.dispatchEvent(new CustomEvent("urban-atlas-area-reset", { detail: { area: state.area } }));
});
element("commute-custom-button").addEventListener("click", openCustomJourney);
element("commute-origin").addEventListener("keydown", (event) => {
  if (event.key === "Enter") updateCommute();
});
element("commute-origin").addEventListener("input", () => {
  // Never leave a clickable route pointing at an origin that is no longer
  // what the user sees in the editable field.
  element("commute-cards").querySelectorAll("a").forEach((link) => {
    link.removeAttribute("href");
    link.setAttribute("aria-disabled", "true");
    link.textContent = "Update the starting point first";
  });
  element("commute-cards").querySelectorAll("[data-journey-copy]").forEach(button => { button.disabled = true; });
  setText("commute-status", "Starting point edited. Select Update start before choosing a destination.");
});
element("commute-destination").addEventListener("keydown", (event) => {
  if (event.key === "Enter") openCustomJourney();
});
document.querySelectorAll("[data-window]").forEach((button) => {
  button.addEventListener("click", () => {
    state.window = Number(button.dataset.window);
    document.querySelectorAll("[data-window]").forEach((item) => {
      const active = item === button;
      item.classList.toggle("active", active);
      item.setAttribute("aria-pressed", String(active));
    });
    renderChart();
  });
});
document.querySelectorAll("[data-sort]").forEach((button) => {
  button.addEventListener("click", () => {
    state.descending = state.sort === button.dataset.sort ? !state.descending : true;
    state.sort = button.dataset.sort;
    state.page = 1;
    renderTable();
  });
});
element("reset-button").addEventListener("click", () => {
  state.region = "";
  state.area = "Clayton";
  state.layout = "flat:2";
  state.quarter = state.quarters.at(-1);
  state.query = "";
  state.sort = "median_rent";
  state.descending = true;
  state.page = 1;
  state.window = 20;
  state.compare = true;
  element("region-select").value = state.region;
  element("layout-select").value = state.layout;
  element("quarter-select").value = state.quarter;
  element("ranking-search").value = "";
  element("compare-toggle").checked = true;
  document.querySelectorAll("[data-window]").forEach((button) => {
    const active = Number(button.dataset.window) === state.window;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  });
  updateAreaOptions();
  render();
});
document.addEventListener("urban-atlas-origin", (event) => {
  const { lat, lon } = event.detail;
  element("commute-origin").value = lat.toFixed(6) + "," + lon.toFixed(6);
  updateCommute();
});
loadData();


function renderAreaCards(rows) {
  const container = element("area-cards");
  if (!container) return;
  const top = rows.filter((row) => available(row.median_rent))
    .sort((a, b) => (b.lease_count || 0) - (a.lease_count || 0)).slice(0, 8);
  container.replaceChildren(...top.map((row) => {
    const card = document.createElement("button");
    card.type = "button";
    card.className = "area-card" + (row.rental_area === state.area ? " selected" : "");
    const yoy = available(row.yoy_change_pct)
      ? `${row.yoy_change_pct > 0 ? "+" : ""}${row.yoy_change_pct.toFixed(1)}% vs last year` : "Change not published";
    card.innerHTML = `<strong></strong><span class="area-card-region"></span>` +
      `<span class="area-card-rent">${money(row.median_rent)} <small>/ week</small></span>` +
      `<span class="area-card-meta">${yoy} · ${(row.lease_count || 0).toLocaleString()} new leases</span>`;
    card.querySelector("strong").textContent = row.rental_area;
    card.querySelector(".area-card-region").textContent = row.rental_region;
    card.addEventListener("click", () => {
      state.area = row.rental_area;
      element("area-select").value = row.rental_area;
      render();
      location.hash = "neighbourhood-heading";
    });
    return card;
  }));
}


function updateListingLinks() {
  const suburb = state.area.split("-")[0].trim().toLowerCase().replace(/\s+/g, "-");
  const re = element("realestate-link");
  const dm = element("domain-link");
  if (re) re.href = `https://www.realestate.com.au/rent/in-${suburb},+vic/list-1`;
  if (dm) dm.href = `https://www.domain.com.au/rent/${suburb}-vic/`;
}
