import { createCarViewer } from "./car-viewer.mjs";
import { createSampleInspector } from "./telemetry-hud.mjs";
import { setupHistoryPicker } from "./history-picker.mjs";
import { driverTag, channels, channelValue, matchesLap, seriesSegments, telemetryCsv } from "./trace-tools.mjs";
import { deltaCsv, lapDelta, timingRows } from "./lap-delta.mjs";

const carViewer = createCarViewer(document.querySelector("[data-car-viewer]"));
const sampleInspector = createSampleInspector();
const primary = document.querySelector("#primary");
const comparison = document.querySelector("#comparison");
const more = document.querySelector("#more");
const filter = document.querySelector("#lap-filter");
const swap = document.querySelector("#swap");
const channel = document.querySelector("#channel");
const traceSummary = document.querySelector("#trace-summary");
const requestedLaps = new URLSearchParams(location.search);
let useInitialSelection = true;
const status = document.querySelector("#status");
const chart = document.querySelector("#chart");
const heading = chart.querySelector("h2");
const canvas = document.querySelector("#plot");
const throttlePanel = document.querySelector("#throttle-panel");
const throttleCanvas = document.querySelector("#throttle-plot");
const coveragePanel = document.querySelector("#coverage-panel");
const timingResult = document.querySelector("#timing-result");
const legend = document.querySelector("#legend");
const deltaChart = document.querySelector("#delta-chart");
const deltaCanvas = document.querySelector("#delta-plot");
const deltaCoverage = document.querySelector("#delta-coverage");
const deltaSummary = document.querySelector("#delta-summary");
const timingTable = document.querySelector("#timing-table");
const timingBody = document.querySelector("#timing-rows");
const deltaTools = document.querySelector("#delta-tools");
const deltaCursor = document.querySelector("#delta-cursor");
const deltaReading = document.querySelector("#delta-reading");
const deltaExport = document.querySelector("#delta-export");
let delta;
let cursorUsed = false;
const colors = ["#ff963f", "#5cdbff"];
const options = new Map();
const onlineTraces = new Map();
let cursor = 0;
let traces = [];
let currentRequest;

async function fetchJson(path, signal) {
  const response = await fetch("/api/v1/telemetry/" + path, { signal });
  if (!response.ok) throw new Error("Request failed (" + response.status + ")");
  return response.json();
}

function lapLabel(lap) {
  return [
    lap.season + " " + lap.race, lap.session,
    lap.driver + (lap.team ? " · " + lap.team : "") + " · Lap " + lap.lap_number,
    lap.lap_time_seconds.toFixed(3) + " s",
  ].join(" / ");
}

async function loadLaps() {
  more.disabled = true;
  try {
    const laps = await fetchJson("laps?after=" + cursor + "&limit=100");
    for (const lap of laps) {
      const id = String(lap.lap_id);
      options.set(id, lap);
      cursor = lap.lap_id;
    }
    more.hidden = laps.length < 100;
    const preferred = useInitialSelection
      ? [requestedLaps.get("primary") ?? (options.has("9") ? "9" : null), requestedLaps.get("comparison")]
      : [primary.value, comparison.value];
    useInitialSelection = false;
    refreshOptions(preferred);
    if (!options.size) {
      status.textContent = "No lap traces yet. Use the import commands in README.md.";
      return;
    }
    await loadSelection();
  } catch (error) {
    status.textContent = "Unable to load laps. Check that the database is available and migrated.";
  } finally {
    more.disabled = false;
  }
}

function refreshOptions([previousPrimary, previousComparison] = [primary.value, comparison.value]) {
  const matches = [...options].filter(([, lap]) => matchesLap(lap, filter.value));
  primary.replaceChildren(...matches.map(([id, lap]) => new Option(lapLabel(lap), id)));
  comparison.replaceChildren(new Option("None", ""),
    ...matches.map(([id, lap]) => new Option(lapLabel(lap), id)));
  if (matches.some(([id]) => id === previousPrimary)) primary.value = previousPrimary;
  if (matches.some(([id]) => id === previousComparison)) comparison.value = previousComparison;
  primary.disabled = matches.length === 0;
  comparison.disabled = matches.length < 2;
}

function rememberSelection() {
  const url = new URL(location.href);
  for (const [name, value] of [["primary", primary.value], ["comparison", comparison.value]]) {
    if (value && !onlineTraces.has(value)) url.searchParams.set(name, value);
    else url.searchParams.delete(name);
  }
  history.replaceState(null, "", url);
}

function updateChannels() {
  const previous = channel.value;
  channel.replaceChildren(...Object.entries(channels)
    .filter(([key]) => traces.some(trace => trace.samples.some(sample => channelValue(sample, key) !== null)))
    .map(([key, info]) => new Option(info.label, key)));
  if ([...channel.options].some(option => option.value === previous)) channel.value = previous;
}

function lapTag(lap) {
  const trace = traces.find(item => String(item.lap_id) === String(lap.lap_id));
  return driverTag(lap, trace?.source);
}

function updateTraceSummary() {
  const info = channels[channel.value];
  traceSummary.replaceChildren(...traces.map(trace => {
    const item = document.createElement("li");
    const values = trace.samples.map(sample => channelValue(sample, channel.value))
      .filter(value => value !== null);
    const lap = options.get(String(trace.lap_id));
    item.textContent = lapTag(lap) + " · Lap " + lap.lap_number + " · " + values.length + "/" + trace.samples.length
      + " readings" + (values.length && !info.discrete
        ? " · range " + Math.min(...values).toFixed(1) + "–" + Math.max(...values).toFixed(1)
          + " " + info.unit : "");
    return item;
  }));
}

async function loadSelection() {
  currentRequest?.abort();
  const request = new AbortController();
  currentRequest = request;
  const ids = [...new Set([primary.value, comparison.value].filter(Boolean))];
  swap.disabled = ids.length !== 2;
  document.querySelector("#copy-view").disabled = ids.some(id => onlineTraces.has(id));
  document.querySelector("#copy-status").textContent = "";
  chart.hidden = true;
  traces = [];
  sampleInspector.setTrace(null);
  const lap = options.get(primary.value);
  carViewer.setIdentity({driver:lap?.driver,team:lap?.team,teamColour:lap?.team_colour});
  status.textContent = "Loading telemetry…";
  deltaChart.hidden = true;
  coveragePanel.hidden = true;
  updateTiming(ids.map(lap_id => ({ lap_id })));
  if (!ids.length) {
    status.textContent = "No loaded laps match this filter.";
    return;
  }
  rememberSelection();
  try {
    const result = await Promise.all(ids.map(id => onlineTraces.get(id) ?? fetchJson("laps/" + id, request.signal)));
    if (request.signal.aborted) return;
    traces = result;
    sampleInspector.setTrace(result.find(trace => String(trace.lap_id) === primary.value));
    updateTiming(result);
    updateChannels();
    const sampleAxes = ["distance_m", "elapsed_seconds"];
    const axis = sampleAxes.find(key =>
      result.every(trace => trace.samples.every(sample => Number.isFinite(sample[key])))
    );
    if (!axis) {
      chart.hidden = true;
      status.textContent = "These laps use different axes. Compare laps with the same coverage.";
      return;
    }
    canvas.dataset.axis = axis;
    legend.replaceChildren(...result.map((trace, index) => {
      const label = document.createElement("span");
      label.style.color = colors[index];
      label.textContent = lapTag(options.get(String(trace.lap_id)))
        + " · Lap " + options.get(String(trace.lap_id)).lap_number + " · " + trace.source;
      return label;
    }));
    status.textContent = "";
    chart.hidden = false;
    updateTraceSummary();
    draw();
    updateDelta(result);
  } catch (error) {
    if (request.signal.aborted) return;
    chart.hidden = true;
    status.textContent = "Unable to load the selected telemetry.";
  }
}

function draw() {
  if (chart.hidden || !traces.length) return;
  const axis = canvas.dataset.axis;
  const info = channels[channel.value];
  heading.textContent = info.label + (axis === "distance_m" ? " by distance" : " by elapsed lap time")
    + (info.unit ? " (" + info.unit + ")" : "");
  canvas.setAttribute("aria-label", heading.textContent);
  drawTrace(canvas, axis, channel.value);
  throttlePanel.hidden = channel.value !== "speed_kph" ||
    !traces.some(trace => trace.samples.some(sample => Number.isFinite(sample.throttle_pct)));
  if (!throttlePanel.hidden) drawTrace(throttleCanvas, axis, "throttle_pct");
}

function drawTrace(target, axis, key) {
  const ratio = window.devicePixelRatio || 1;
  const width = target.clientWidth;
  const height = target.clientHeight;
  target.width = width * ratio;
  target.height = height * ratio;
  const ctx = target.getContext("2d");
  ctx.scale(ratio, ratio);
  const bounds = { left: 48, top: 18, right: width - 16, bottom: height - 34 };
  const byDistance = axis === "distance_m";
  let extent = 1;
  const info = channels[key];
  let maximum = 1;
  for (const trace of traces) {
    for (const sample of trace.samples) {
      extent = Math.max(extent, sample[axis]);
      maximum = Math.max(maximum, channelValue(sample, key) ?? 0);
    }
  }
  maximum = info.maximum ?? maximum;
  const x = value => bounds.left + value / extent * (bounds.right - bounds.left);
  const y = value => bounds.bottom - value / maximum * (bounds.bottom - bounds.top);
  ctx.font = "12px system-ui";
  ctx.fillStyle = "#d8e5f3";
  ctx.strokeStyle = "#354b61";
  for (let step = 0; step <= 4; step++) {
    const value = step * maximum / 4;
    ctx.beginPath();
    ctx.moveTo(bounds.left, y(value));
    ctx.lineTo(bounds.right, y(value));
    ctx.stroke();
    if (key !== "brake_active" || step === 0 || step === 4) {
      const label = key === "brake_active" ? (step === 0 ? "Off" : "On") : String(Math.round(value));
      ctx.fillText(label, 5, y(value) + 4);
    }
    const position = step * extent / 4;
    ctx.textAlign = step === 4 ? "right" : "center";
    ctx.fillText(byDistance ? Math.round(position) + " m" : position.toFixed(1) + " s", x(position), height - 10);
    ctx.textAlign = "left";
  }
  traces.forEach((trace, index) => {
    ctx.beginPath();
    ctx.strokeStyle = colors[index];
    ctx.lineWidth = 2;
    for (const segment of seriesSegments(trace.samples, axis, key)) {
      segment.forEach((point, index) => {
        if (index === 0) {
          ctx.moveTo(x(point.x), y(point.y));
          if (segment.length === 1) ctx.lineTo(x(point.x) + 1, y(point.y));
        } else {
          if (info.discrete) ctx.lineTo(x(point.x), y(segment[index - 1].y));
          ctx.lineTo(x(point.x), y(point.y));
        }
      });
    }
    ctx.stroke();
  });
}

function updateTiming(result) {
  const [first, comparisonLap] = result.map(trace => options.get(String(trace.lap_id)));
  for (const [select, role] of [[primary, "Primary"], [comparison, "Comparison"]]) {
    const lap = options.get(select.value);
    select.parentElement.firstChild.textContent = lap ? lapTag(lap) + " · Lap " + lap.lap_number : role + " lap";
  }
  timingTable.hidden = !first;
  if (!first) {
    timingResult.textContent = "Choose a loaded lap or browse OpenF1 history to see recorded timings here.";
    return;
  }
  const comparable = comparisonLap && first.season === comparisonLap.season &&
    first.round_number === comparisonLap.round_number;
  const second = comparable ? comparisonLap : {};
  const headers = timingTable.tHead.rows[0].cells;
  headers[1].textContent = lapTag(first) + " · L" + first.lap_number;
  if (comparable) {
    headers[2].textContent = lapTag(second) + " · L" + second.lap_number;
    headers[3].textContent = "Δ (right − left)";
  }
  Array.from(headers).slice(2).forEach(cell => {
    cell.hidden = !comparable;
  });
  timingBody.replaceChildren(...timingRows(first, second).map(([name, ...values]) => {
    const row = document.createElement("tr");
    const heading = document.createElement("th");
    heading.scope = "row";
    heading.textContent = name;
    row.append(heading, ...values.map((value, index) => {
      const cell = document.createElement("td");
      cell.hidden = index > 0 && !comparable;
      cell.textContent = value === null ? "—" :
        (index === 2 && value > 0 ? "+" : "") + value.toFixed(3) + " s";
      return cell;
    }));
    return row;
  }));
  if (!comparable) {
    timingResult.textContent = comparisonLap
      ? "Choose two laps from the same event to compare recorded times."
      : "Select a comparison lap to see the timing difference.";
    return;
  }
  const gap = second.lap_time_seconds - first.lap_time_seconds;
  timingResult.textContent = gap === 0 ? "Recorded lap times are equal" :
    lapTag(gap < 0 ? second : first) + " · Lap " + (gap < 0 ? second : first).lap_number + " faster by " + Math.abs(gap).toFixed(3) + " s";
}

function updateReading() {
  const point = delta.points[Number(deltaCursor.value)];
  deltaReading.textContent = Math.round(point.distance) + " m · "
    + (point.seconds > 0 ? "+" : "") + point.seconds.toFixed(3) + " s";
}

function updateDelta(result) {
  if (result.length !== 2) return;
  const [first, second] = result.map(trace => options.get(String(trace.lap_id)));
  if (first.season !== second.season || first.round_number !== second.round_number
      || first.session !== second.session) return;

  delta = lapDelta(...result.map(trace => trace.samples));
  if (!delta) return;
  const end = delta.points.at(-1);
  deltaSummary.textContent = end
    ? lapTag(second) + " L" + second.lap_number + " minus " + lapTag(first) + " L" + first.lap_number + ". Positive means the first-listed lap took longer. "
      + "Distance starts at each lap’s first sample. Shared coverage: " + Math.round(end.distance) + " m."
    : "No shared distance could be compared.";
  const reasons = {
    "sample-gap": "gap exceeds the 1 s limit",
    "invalid-sample": "invalid time or speed",
    "non-increasing-time": "timestamps repeat or go backwards",
    "no-movement": "no distance covered between samples",
  };
  const seconds = value => value === null ? "unavailable" : value.toFixed(3) + " s";
  deltaCoverage.replaceChildren(...Object.values(delta.coverage).map((entry, index) => {
    const item = document.createElement("li");
    const lap = [first, second][index];
    const cutoff = entry.cutoff;
    item.textContent = lapTag(lap) + " · Lap " + lap.lap_number
      + " · " + Math.round(entry.distance) + " m" + (entry.limiting ? " (limits shared coverage)" : "")
      + (cutoff
        ? " · " + reasons[cutoff.reason] + " · lap timestamps " + seconds(cutoff.before)
          + " → " + seconds(cutoff.after)
          + (cutoff.interval === null ? "" : " (interval " + seconds(cutoff.interval) + ")")
        : " · end of recorded samples");
    return item;
  }));
  deltaCanvas.hidden = !end;
  deltaTools.hidden = !end;
  cursorUsed = false;
  if (end) {
    deltaCursor.max = delta.points.length - 1;
    deltaCursor.value = 0;
    updateReading();
  }
  deltaChart.hidden = false;
  coveragePanel.hidden = false;
  drawDelta();
}

function drawDelta() {
  if (deltaChart.hidden || deltaCanvas.hidden) return;
  const ratio = window.devicePixelRatio || 1;
  const width = deltaCanvas.clientWidth;
  const height = deltaCanvas.clientHeight;
  if (!width || !height) return;
  deltaCanvas.width = width * ratio;
  deltaCanvas.height = height * ratio;
  const ctx = deltaCanvas.getContext("2d");
  ctx.scale(ratio, ratio);
  const end = delta.points.at(-1);
  const range = Math.max(0.05, ...delta.points.map(point => Math.abs(point.seconds)));
  const x = distance => 60 + distance / end.distance * (width - 78);
  const y = seconds => 16 + (range - seconds) / (2 * range) * (height - 52);
  ctx.font = "12px system-ui";
  ctx.fillStyle = "#d8e5f3";
  for (let step = 0; step <= 4; step++) {
    const seconds = range * (1 - step / 2);
    const distance = end.distance * step / 4;
    ctx.strokeStyle = step === 2 ? "#78869f" : "#353b49";
    ctx.beginPath();
    ctx.moveTo(x(0), y(seconds));
    ctx.lineTo(x(end.distance), y(seconds));
    ctx.stroke();
    ctx.fillText(seconds.toFixed(2) + " s", 2, y(seconds) + 4);
    ctx.textAlign = step === 4 ? "right" : "center";
    ctx.fillText(Math.round(distance) + " m", x(distance), height - 10);
    ctx.textAlign = "left";
  }
  ctx.beginPath();
  ctx.strokeStyle = "#8ac4ff";
  ctx.lineWidth = 2;
  delta.points.forEach((point, index) => {
    if (index === 0) ctx.moveTo(x(point.distance), y(point.seconds));
    else ctx.lineTo(x(point.distance), y(point.seconds));
  });
  ctx.stroke();
  if (cursorUsed) {
    const point = delta.points[Number(deltaCursor.value)];
    ctx.fillStyle = "#f5f7fb";
    ctx.beginPath();
    ctx.arc(x(point.distance), y(point.seconds), 5, 0, 2 * Math.PI);
    ctx.fill();
  }
}

deltaCursor.addEventListener("input", () => {
  cursorUsed = true;
  updateReading();
  drawDelta();
});

function downloadCsv(contents, filename) {
  const url = URL.createObjectURL(new Blob([contents], { type: "text/csv" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

deltaExport.addEventListener("click", () => downloadCsv(
  deltaCsv(delta.points), "laplytics-delta-" + primary.value + "-vs-" + comparison.value + ".csv"
));
document.querySelector("#raw-export").addEventListener("click", () => downloadCsv(
  telemetryCsv(traces), "laplytics-telemetry-" + traces.map(trace => trace.lap_id).join("-") + ".csv"
));
channel.addEventListener("change", () => {
  updateTraceSummary();
  draw();
});
filter.addEventListener("input", () => {
  refreshOptions();
  loadSelection();
});
swap.addEventListener("click", () => {
  [primary.value, comparison.value] = [comparison.value, primary.value];
  loadSelection();
});

document.querySelector("#copy-view").addEventListener("click", async () => {
  const message = document.querySelector("#copy-status");
  try {
    await navigator.clipboard.writeText(location.href);
    message.textContent = "Link copied";
  } catch {
    message.textContent = "Copy the current address from your browser.";
  }
});
primary.addEventListener("change", loadSelection);
comparison.addEventListener("change", loadSelection);
more.addEventListener("click", loadLaps);
const traceObserver = new ResizeObserver(draw);
traceObserver.observe(canvas);
traceObserver.observe(throttleCanvas);
new ResizeObserver(drawDelta).observe(deltaCanvas);
loadLaps();

setupHistoryPicker(pair => {
  for (const {trace, metadata} of pair) {
    onlineTraces.set(trace.lap_id, trace);
    options.set(trace.lap_id, metadata);
  }
  filter.value = "";
  refreshOptions(pair.map(({trace}) => trace.lap_id));
  loadSelection();
});
