import {validatedCircuit,drawCircuit,mapMarkers} from "./live-map.mjs";
import {drawCharts} from "./live-charts.mjs";
import {timingRows, lapTime, gapTime} from "./live-timing.mjs";
import {summarizeCar,compareDrivers} from "./live-analytics.mjs";
import {LiveState} from "./live-state.mjs";

const $ = id => document.getElementById(id);
const SESSION_KEY = 42;
const state = new LiveState(SESSION_KEY);
let circuit = null;
const availability = $("live-availability");
const connect = $("connect-stream"), disconnect = $("disconnect-stream");
let socket = null, available = false, selected = null, reference = null, queued = false;
const value = (v, digits=0) => Number.isFinite(v) ? v.toFixed(digits) : "—";
const text = (id, v) => { $(id).textContent = v; };
const setConnection = (label, kind) => {
  text("connection-state", label); $("connection-state").dataset.state = kind;
  connect.disabled = !available || socket !== null; disconnect.disabled = socket === null;
};
function render() {
  const manifest = state.manifest, drivers = manifest?.drivers || [];
  text("session-name", manifest?.session.name ?? "Awaiting session");
  text("session-status", manifest ? state.status[0].toUpperCase() + state.status.slice(1) : "—");
  text("session-clock", state.lastObserved === null ? "—" : value((state.lastObserved - Date.parse(manifest.session.starts_at))/1000, 2) + " s");
  text("stream-sequence", state.cursor?.sequence ?? "—");
  if (!drivers.some(d => d.driver_number === selected)) selected = drivers[0]?.driver_number ?? null;
  const select = $("selected-driver"), driverSignature = drivers.map(d => d.driver_number + ":" + d.name).join("|");
  if (select.dataset.signature !== driverSignature) {
    select.replaceChildren(...drivers.map(d => new Option(d.name + " #" + d.driver_number, d.driver_number)));
    if (!drivers.length) select.add(new Option("Awaiting session"));
    select.dataset.signature = driverSignature;
  }
  select.disabled = !drivers.length;
  if (selected !== null) select.value = String(selected);
  const rows = timingRows(state).map(({driver:d,timing}) => {
    const row = document.createElement("tr"), name = document.createElement("td");
    const button = document.createElement("button"); button.type = "button"; button.className = "driver-button";
    button.textContent = (d.code || d.name) + " #" + d.driver_number;
    button.setAttribute("aria-pressed", String(d.driver_number === selected));
    button.addEventListener("click", () => { selected = d.driver_number; schedule(); });
    const rank=document.createElement("td");rank.textContent=timing?.position??"—";row.append(rank);
    name.append(button); row.append(name); row.dataset.selected = String(d.driver_number === selected);
    for (const v of [timing?.lap_number??"—",gapTime(timing?.gap_to_leader_ms),lapTime(timing?.last_lap_ms),lapTime(timing?.best_lap_ms)]) { const td = document.createElement("td"); td.textContent = v; row.append(td); }
    return row;
  });
  if (rows.length) $("driver-rows").replaceChildren(...rows);
  const observation = state.get(selected,"car_data"), car = observation?.channels;
  text("metric-speed", value(car?.speed_kph)); text("metric-throttle", value(car?.throttle_pct));
  text("metric-brake", typeof car?.brake_active === "boolean" ? (car.brake_active ? "ON" : "OFF") : "—");
  text("metric-gear", value(car?.gear)); text("metric-rpm", value(car?.rpm));
  const timing=state.get(selected,"timing")?.channels;
  text("sector-one",lapTime(timing?.sector_1_ms));text("sector-two",lapTime(timing?.sector_2_ms));text("sector-three",lapTime(timing?.sector_3_ms));
  drawCircuit($("circuit-map"),circuit,state,selected);
  const markers=mapMarkers(state,circuit);
  text("map-status", !circuit ? "Circuit geometry unavailable." : markers.length ? circuit.name + " · Latest positions, not interpolated" : circuit.name + " · Awaiting matching position samples");
  $("map-legend").replaceChildren(...markers.map(m=>{const span=document.createElement("span");span.textContent=m.label+" #"+m.driver;span.style.borderLeftColor=m.color;return span;}));
  drawCharts($("live-traces"),state,selected,Number($("chart-window").value));
  const samples=state.samples(selected,"car_data");
  text("trace-coverage", samples.length ? samples.length+" retained car samples · Source session seconds · Missing readings break traces" : "No samples received.");
  const refSelect=$("reference-driver"), refDrivers=drivers.filter(d=>d.driver_number!==selected);
  const refSignature=refDrivers.map(d=>d.driver_number+":"+d.name).join("|");
  if(!refDrivers.some(d=>d.driver_number===reference))reference=refDrivers[0]?.driver_number??null;
  if(refSelect.dataset.signature!==refSignature){
    refSelect.replaceChildren(...refDrivers.map(d=>new Option(d.name+" #"+d.driver_number,d.driver_number)));
    if(!refDrivers.length)refSelect.add(new Option("None"));
    refSelect.dataset.signature=refSignature;
  }
  refSelect.disabled=!refDrivers.length;if(reference!==null)refSelect.value=String(reference);
  const windowSeconds=Number($("chart-window").value);
  const analysis=summarizeCar(samples,state.lastObserved??0,windowSeconds);
  const comparison=compareDrivers(state,selected,reference);
  const signed=(v,digits=1)=>Number.isFinite(v)?(v>0?"+":"")+v.toFixed(digits):"—";
  text("mean-speed",value(analysis.meanSpeed,1));text("peak-speed",value(analysis.peakSpeed,1));
  text("mean-throttle",value(analysis.meanThrottle,1));text("brake-samples",value(analysis.brakeSamplePercent,1));
  text("speed-delta",signed(comparison.speedDelta));text("best-delta",signed(comparison.bestLapDeltaMs==null?null:comparison.bestLapDeltaMs/1000,3));
  text("analytics-coverage",analysis.sampleCount?windowSeconds+" s window · "+analysis.sampleCount+" car samples · "+
    analysis.speedCount+" speed / "+analysis.throttleCount+" throttle / "+analysis.brakeCount+" brake measurements":
    "No analytics coverage.");
  text("car-observed", observation ? "Source observation: " + observation.observed_at : "No car observation received.");
}
function schedule() {
  if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; render(); }); }
}
async function check() {
  $("check-availability").disabled = true;
  try {
    const response = await fetch("/api/v1/live/sessions/"+SESSION_KEY+"/health", {cache:"no-store"});
    available = response.ok && (await response.json()).mode === "fixture";
    if (available) {
      const geometry = await fetch("/api/v1/live/sessions/"+SESSION_KEY+"/circuit", {cache:"no-store"});
      if (geometry.ok) circuit=validatedCircuit(await geometry.json(),SESSION_KEY);
    }
    schedule();
    availability.textContent = available ? "Synthetic replay available. Connect to begin or join the session." :
      "Live replay is disabled on this deployment. Historical telemetry is available.";
  } catch { available = false; availability.textContent = "Could not check stream availability. Try again."; }
  finally { $("check-availability").disabled = false; connect.disabled = !available || socket !== null; }
}
function start() {
  if (socket || !available) return;
  const url = new URL("/api/v1/live/sessions/"+SESSION_KEY+"/ws", location.href);
  url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
  const current = new WebSocket(url); socket = current;
  setConnection("Connecting…","idle");
  current.onopen = () => { if (socket === current) setConnection("Connected","connected"); };
  current.onmessage = event => {
    if (socket !== current) return;
    try { state.apply(JSON.parse(event.data)); schedule(); }
    catch { socket = null; current.close(); setConnection("Protocol error","error"); }
  };
  current.onclose = () => {
    if (socket !== current) return;
    socket = null; state.interrupted();
    setConnection(state.status === "completed" ? "Replay complete" : "Disconnected","idle");
  };
  current.onerror = () => { if (socket === current) setConnection("Connection error","error"); };
}
connect.addEventListener("click",start);
disconnect.addEventListener("click", () => { const current = socket; socket = null; current?.close(); state.interrupted(); setConnection("Disconnected","idle"); });
$("check-availability").addEventListener("click",check);
$("selected-driver").addEventListener("change",e => { selected = Number(e.target.value); schedule(); });
window.addEventListener("pagehide", () => socket?.close());
const resize = new ResizeObserver(schedule);
resize.observe($("circuit-map")); resize.observe($("live-traces"));
$("chart-window").addEventListener("change",schedule);
$("reference-driver").addEventListener("change",e=>{reference=Number(e.target.value);schedule();});
render(); check();
