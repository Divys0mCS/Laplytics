import {validatedCircuit,drawCircuit,mapMarkers} from "./live-map.mjs";
import {drawCharts} from "./live-charts.mjs";
import {timingRows, lapTime, gapTime} from "./live-timing.mjs";
import {summarizeCar,compareDrivers} from "./live-analytics.mjs";
import {LiveConnection} from "./live-connection.mjs";
import {ForecastRequest,predictionKey} from "./live-prediction.mjs";
import {LiveState} from "./live-state.mjs";

const $ = id => document.getElementById(id);
const SESSION_KEY = 42;
const state = new LiveState(SESSION_KEY);
let circuit = null;
const availability = $("live-availability");
const connect = $("connect-stream"), disconnect = $("disconnect-stream");
let available = false, selected = null, reference = null, queued = false;
const driverRows = new Map();
const value = (v, digits=0) => Number.isFinite(v) ? v.toFixed(digits) : "—";
const text = (id, v) => { $(id).textContent = v; };
const prediction = new ForecastRequest(SESSION_KEY,(result,label)=>{
  text("forecast-status",label);
  text("forecast-value",lapTime(result?.prediction_ms));
  text("forecast-baseline",lapTime(result?.baseline_ms));
  text("forecast-range",result?lapTime(result.lower_ms)+" – "+lapTime(result.upper_ms):"—");
});
let connected=false;
const controller = new LiveConnection({state,base:location.href,onFrame:schedule,onChange:({label,kind,active})=>{
  text("connection-state",label);$("connection-state").dataset.state=kind;
  connect.disabled=!available||active;disconnect.disabled=!active;connected=kind==="connected";schedule();
}});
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
  const table=$("driver-rows"), entries=timingRows(state), currentIds=new Set(drivers.map(d=>d.driver_number));
  for(const [id,row] of driverRows)if(!currentIds.has(id)){row.remove();driverRows.delete(id);}
  if(!entries.length){
    if(!table.querySelector("[data-placeholder]")){
      const row=table.insertRow(),cell=row.insertCell();cell.colSpan=6;cell.textContent="Awaiting telemetry";row.dataset.placeholder="true";
      table.replaceChildren(row);
    }
  } else {
    table.querySelector("[data-placeholder]")?.remove();
    // Remove the initial HTML placeholder before adding rows.
    for(const row of [...table.rows])if(!row.dataset.driver)row.remove();
    const focused=document.activeElement;
    entries.forEach(({driver:d,timing},index)=>{
      let row=driverRows.get(d.driver_number);
      if(!row){
        row=document.createElement("tr");row.dataset.driver=String(d.driver_number);
        for(let i=0;i<6;i++)row.insertCell();
        const button=document.createElement("button");button.type="button";button.className="driver-button";
        button.addEventListener("click",()=>{selected=d.driver_number;schedule();});
        row.cells[1].append(button);driverRows.set(d.driver_number,row);
      }
      const button=row.cells[1].firstElementChild;
      button.textContent=(d.code||d.name)+" #"+d.driver_number;
      button.setAttribute("aria-pressed",String(d.driver_number===selected));
      row.dataset.selected=String(d.driver_number===selected);
      const cells=[timing?.position??"—",timing?.lap_number??"—",gapTime(timing?.gap_to_leader_ms),lapTime(timing?.last_lap_ms),lapTime(timing?.best_lap_ms)];
      [0,2,3,4,5].forEach((col,i)=>{if(row.cells[col].textContent!==String(cells[i]))row.cells[col].textContent=cells[i];});
      if(table.rows[index]!==row)table.insertBefore(row,table.rows[index]||null);
    });
    if(focused?.classList.contains("driver-button")&&focused.isConnected&&document.activeElement!==focused)focused.focus({preventScroll:true});
  }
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
  prediction.update(predictionKey(state,selected,connected&&available),
    !available?"Synthetic inference disabled or unavailable.":state.status==="completed"?"Replay complete · no next-lap forecast.":
    !connected?"Connect replay to request a forecast.":"Awaiting a completed lap.");
  text("car-observed", observation ? "Source observation: " + observation.observed_at : "No car observation received.");
}
function schedule() {
  if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; render(); }); }
}
async function check() {
  $("check-availability").disabled = true;
  try {
    const response = await fetch("/api/v1/live/sessions/"+SESSION_KEY+"/health", {cache:"no-store"});
    if (!response.ok && response.status!==404) throw new Error("Unavailable");
    available = response.ok && (await response.json()).mode === "fixture";
    if (available) {
      const geometry = await fetch("/api/v1/live/sessions/"+SESSION_KEY+"/circuit", {cache:"no-store"});
      if (geometry.ok) circuit=validatedCircuit(await geometry.json(),SESSION_KEY);
    }
    schedule();
    availability.textContent = available ? "Synthetic replay available. Connect to begin or join the session." :
      "Live replay is disabled on this deployment. Historical telemetry is available.";
  } catch { available = false; availability.textContent = "Could not check stream availability. Try again."; }
  finally { schedule(); $("check-availability").disabled = false; connect.disabled = !available || controller.active; }
}
connect.addEventListener("click",()=>{if(available)controller.start();});
disconnect.addEventListener("click",()=>controller.stop());
$("check-availability").addEventListener("click",check);
$("selected-driver").addEventListener("change",e => { selected = Number(e.target.value); schedule(); });
window.addEventListener("pagehide", () => controller.stop());
const resize = new ResizeObserver(schedule);
resize.observe($("circuit-map")); resize.observe($("live-traces"));
$("chart-window").addEventListener("change",schedule);
$("reference-driver").addEventListener("change",e=>{reference=Number(e.target.value);schedule();});
render(); check();
