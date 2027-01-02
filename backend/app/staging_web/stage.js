import {createCarViewer} from "./car-viewer.mjs";
import {drawCharts} from "./live-charts.mjs";
import {canvasContext,DRIVER_COLORS} from "./live-map.mjs";
import {ViewerState,TERMINAL_STATES,retryDelay,VIEWER_IDLE_MS} from "./viewer-state.mjs";

const $=id=>document.getElementById(id), text=(id,value)=>{$(id).textContent=value;};
const n=(v,digits=0)=>Number.isFinite(v)?v.toFixed(digits):"—";
const ms=v=>Number.isFinite(v)?(v/1000).toFixed(3):"—";
let socket=null,manifest=null,last=null,terminal=false;
let retryTimer=null,idleTimer=null,retryCount=0,leaving=false;
const viewer=new ViewerState();
const carViewer = createCarViewer(document.querySelector("[data-car-viewer]"));
function cancelTimers(){clearTimeout(retryTimer);clearTimeout(idleTimer);retryTimer=idleTimer=null;}
function updateFreeze(){
  $("freeze-view").disabled=!viewer.latest||TERMINAL_STATES.has(viewer.latest.status);
  text("freeze-view",viewer.paused?"Resume display":"Pause display");
  $("viewer-note").hidden=!viewer.paused;
  if(viewer.paused)text("viewer-note","Display paused · shown metrics are a retained snapshot, not current. Source and recording time continue. Resume to jump to the latest viewer snapshot.");
}
function resetViewer(){viewer.clear();updateFreeze();}
function watch(ws){
  clearTimeout(idleTimer);
  idleTimer=setTimeout(()=>{if(socket===ws&&!terminal)ws.close();},VIEWER_IDLE_MS);
}
function reconnectLater(){
  const delay=retryDelay(retryCount);
  if(delay===null){connection("Viewer disconnected · reconnect manually","error");return;}
  retryCount++;
  connection("Viewer disconnected · retry "+retryCount+"/3","retry");
  retryTimer=setTimeout(()=>connect(false),delay);
}
const fields=["speed","throttle","brake","gear","rpm","mean","peak","mean-throttle","brake-share","delta","samples"];
function connection(label,kind){text("connection-state",label);$("connection-state").dataset.state=kind;}
function clear(){
  carViewer.setIdentity();
  last=null;for(const id of [...fields,"state","accepted","gaps","invalid","conflicts","stale","age","elapsed","attempts","retries","received","duplicates","stop-reason","operational"])text(id,"—");
  $("drivers").replaceChildren();text("freshness","No current viewer data");
  for(const id of ["traces","positions"])canvasContext($(id));
}
function positions(rows){
  const setup=canvasContext($("positions"));if(!setup)return;
  const {ctx,width,height}=setup;
  const points=rows.filter(r=>r.location&&Number.isFinite(r.location.channels.x)&&Number.isFinite(r.location.channels.y));
  ctx.font="12px system-ui";ctx.fillStyle="#a9bcd0";
  if(!points.length){ctx.fillText("No current location observations",12,24);return;}
  const xs=points.map(r=>r.location.channels.x),ys=points.map(r=>r.location.channels.y);
  const cx=(Math.min(...xs)+Math.max(...xs))/2,cy=(Math.min(...ys)+Math.max(...ys))/2;
  const scale=Math.min((width-70)/Math.max(1,Math.max(...xs)-Math.min(...xs)),(height-50)/Math.max(1,Math.max(...ys)-Math.min(...ys)));
  points.forEach((row,i)=>{
    const x=width/2+(row.location.channels.x-cx)*scale,y=height/2-(row.location.channels.y-cy)*scale;
    ctx.fillStyle=DRIVER_COLORS[i%DRIVER_COLORS.length];ctx.beginPath();ctx.arc(x,y,5,0,2*Math.PI);ctx.fill();
    ctx.fillText(String(row.driver.driver_number),x+7,y-6);
  });
}
function render(data){
  last=data;
  text("state",data.status);text("accepted",data.diagnostics.accepted);text("gaps",data.diagnostics.gap_count);
  const rows=[...data.drivers].sort((a,b)=>(a.position??Infinity)-(b.position??Infinity));
  $("drivers").replaceChildren(...rows.map(r=>{
    const tr=document.createElement("tr"),lap=r.last_reported_lap;
    const values=[r.position??"—",r.driver.code||r.driver.name,lap?.lap??"—",ms(lap?.duration_ms),ms(lap?.sector_1_ms),ms(lap?.sector_2_ms),ms(lap?.sector_3_ms)];
    for(const v of values){const td=document.createElement("td");td.textContent=v;tr.append(td);}
    return tr;
  }));
  const selected=rows.find(r=>r.driver.driver_number===data.selected_driver),car=selected?.car?.channels,a=data.analytics;
  carViewer.setIdentity({driver:selected?.driver ? selected.driver.name+" #"+selected.driver.driver_number : "",team:selected?.driver?.team_name,teamColour:selected?.driver?.team_colour});
  text("speed",n(car?.speed_kph));text("throttle",n(car?.throttle_pct));text("gear",n(car?.gear));text("rpm",n(car?.rpm));
  text("brake",typeof car?.brake_active==="boolean"?(car.brake_active?"ON":"OFF"):"—");
  const ended=["completed","stopped","failed"].includes(data.status);
  const replay=data.mode==="replay";
  text("freshness",ended?(replay?"Historical playback ended · retained final snapshot":"Stream ended · retained final snapshot"):a.current?(replay?"Replayed observation · archive timestamp ":"Current source observation · ")+selected.car.observed_at:"No fresh car observation · retained traces are historical");
  text("mean",n(a.mean_speed,1));text("peak",n(a.peak_speed,1));text("mean-throttle",n(a.mean_throttle,1));
  text("brake-share",n(a.brake_sample_percent,1));text("delta",n(a.aligned_speed_delta,1));text("samples",a.samples);
  text("invalid",data.diagnostics.invalid);text("conflicts",data.diagnostics.conflicts);
  text("stale",data.diagnostics.stale);text("age",data.diagnostics.last_receipt_age_ms??"—");
  const d=data.diagnostics;
  const quality=d.operational;
  text("operational",quality?(quality.ready_for_private_viewing?"Private viewing ready":"Private viewing not ready")+" · "+quality.complete_car_drivers+"/"+quality.expected_drivers+" drivers with current complete car and location observations":"Readiness unknown");
  text("elapsed",n(d.elapsed_seconds,1));text("attempts",d.attempts);text("retries",d.retries);
  text("received",d.received);text("duplicates",d.duplicates);
  const reasons={archive_integrity_failed:"Archive integrity check failed",source_exhausted:"Source finished",session_ended:"Session ended",runtime_limit:"Runtime limit reached",
    operator_cancelled:"Operator stopped the stage",transport_rejected:"Source rejected the connection or protocol",
    transport_interrupted:"Source interruption",retry_budget_exhausted:"Retry budget exhausted",
    unexpected_failure:"Unexpected stage failure"};
  text("stop-reason",reasons[d.stop_reason]??(data.status==="retrying"?"Recovering after a source discontinuity":reasons[d.last_failure]??"No source failure reported"));

  const state={manifest:data.manifest,lastObserved:data.trace.length?Date.parse(data.trace.at(-1).observed_at):null,samples:()=>data.trace};
  drawCharts($("traces"),state,data.selected_driver,15);positions(rows);
}
function connect(manual=true){
  if(!manifest||leaving)return;
  cancelTimers();if(manual)retryCount=0;
  const prev=socket;socket=null;prev?.close();resetViewer();clear();terminal=false;
  const url=new URL("/api/stage/ws",location.href);url.protocol=location.protocol==="https:"?"wss:":"ws:";
  url.searchParams.set("driver",$("driver").value);
  if($("reference").value)url.searchParams.set("reference",$("reference").value);
  const ws=new WebSocket(url);socket=ws;connection("Connecting","retry");watch(ws);
  ws.onmessage=e=>{if(socket!==ws)return;try{
    const data=JSON.parse(e.data);
    if(data.selected_driver!==Number($("driver").value)||!Array.isArray(data.drivers)||!Array.isArray(data.trace))throw Error();
    const shown=viewer.receive(data);
    if(shown)render(shown);updateFreeze();
    terminal=TERMINAL_STATES.has(data.status);retryCount=0;
    if(terminal)clearTimeout(idleTimer);else watch(ws);
    connection(terminal?data.status:"Connected · "+data.status+(viewer.paused?" · display paused":""),terminal?(data.status==="failed"?"error":"complete"):"connected");
  }catch{terminal=true;cancelTimers();resetViewer();ws.close();clear();connection("Invalid stage response","error");}};
  ws.onclose=()=>{if(socket!==ws||leaving)return;clearTimeout(idleTimer);if(!terminal){resetViewer();clear();reconnectLater();}};
  ws.onerror=()=>{if(socket===ws&&!terminal)connection("Viewer connection failed","error");};
}
async function initialize(){
  try{
    const result=await fetch("/api/stage/manifest",{cache:"no-store"});
    if(!result.ok)throw Error();
    const {mode,manifest:m}=await result.json();manifest=m;
    if(mode==="replay"){
      text("stage-title","Historical telemetry replay");
      document.title="Laplytics | Private historical replay";
      text("source","Historical replay · NOT LIVE · Local playback delivery times, not original receipt times");
      text("timing-note","Archived position only if supplied; lap and sector report availability is not established.");
      text("receipt-label","Last local playback delivery");
    }else{
      text("stage-title","Live telemetry");
      text("source",mode==="fixture"?(m.session.source==="fixture:soak-v1"?"Synthetic soak · not actual F1 data":"Synthetic replay · not actual F1 data"):(m.session.source==="signalr:live-v1"?"Authorized private SignalR stage · not for public redistribution":"Authorized private OpenF1 stage · not for public redistribution"));
    }
    text("session",manifest.session.name);
    for(const id of ["driver","reference"]){
      const select=$(id);select.replaceChildren();
      if(id==="reference")select.add(new Option("None",""));
      for(const driver of manifest.drivers)select.add(new Option(driver.name+" #"+driver.driver_number,driver.driver_number));
    }
    if(manifest.drivers.length>1)$("reference").value=manifest.drivers[1].driver_number;
    connect();
  }catch{connection("Local stage unavailable","error");}
}
$("driver").addEventListener("change",()=>connect());$("reference").addEventListener("change",()=>connect());
$("freeze-view").addEventListener("click",()=>{
  if(viewer.paused){const frame=viewer.resume();if(frame)render(frame);connection("Connected · "+frame.status,"connected");}
  else if(viewer.pause())connection("Display paused · source continues","connected");
  updateFreeze();
});
$("reconnect").addEventListener("click",()=>manifest?connect():initialize());
window.addEventListener("pagehide",()=>{leaving=true;cancelTimers();socket?.close();});new ResizeObserver(()=>{if(last)render(last);}).observe($("traces"));
initialize();
