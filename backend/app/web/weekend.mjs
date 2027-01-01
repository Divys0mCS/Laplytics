import {valid, filteredLaps, duration, observedRange, points, quality} from "./weekend-data.mjs";

import {refreshCoverage} from "./weekend-coverage.mjs";

const $ = id => document.getElementById(id);
const api = "/api/v1/weekend-history/sessions";
const colors = ["#ff963f","#5cdbff"];
let sessions = [], offset = null, selected = null, data = null, request = 0, controller = null, appliedFilters = new URLSearchParams();
const text = (id,value) => { $(id).textContent = value; };
const status = message => text("weekend-status",message);
function startRequest() {
  controller?.abort();
  controller = new AbortController();
  return {key:++request, signal:controller.signal};
}
async function fetchJson(url, signal) {
  const response = await fetch(url,{cache:"no-store",signal});
  if (!response.ok) throw new Error(response.status===404?"Private weekend history is unavailable. Enable it only on a private local deployment.":"Unable to load historical data.");
  return response.json();
}
function reset() {
  selected=null;data=null;$("analysis").hidden=true;$("session").disabled=true;
  $("session").replaceChildren(new Option("Choose session",""));
}
function renderCatalog() {
  const old=String(selected??"");
  $("session").replaceChildren(new Option("Choose session",""),...sessions.map(s=>new Option(s.season+" · "+s.event+" · "+s.session,String(s.id))));
  $("session").disabled=!sessions.length;
  if (old) $("session").value=old;
  $("more-sessions").hidden=offset===null;
}
async function loadCatalog(append=false) {
  if (append&&offset===null) return;
  const {key,signal}=startRequest();
  if (!append) {
    sessions=[];offset=null;reset();
    appliedFilters=new URLSearchParams();
    for(const [id,field] of [["season","season"],["event-filter","event"],["session-filter","session"]]){
      const value=$(id).value.trim();
      if(value)appliedFilters.set(field,value);
    }
    refreshCoverage(new URLSearchParams(appliedFilters));
  }
  $("more-sessions").hidden=true;
  status("Loading imported sessions…");
  const query=new URLSearchParams(appliedFilters);
  if (append) query.set("offset",String(offset));
  try{
    const result=await fetchJson(api+"?"+query,signal);
    if (key!==request) return;
    sessions.push(...result.sessions);offset=result.next_offset;renderCatalog();
    status(sessions.length?"Choose an imported session.":"No imported sessions found. Import paired lap and weather CSVs locally.");
  }catch(e){if(key===request&&e.name!=="AbortError"){status(e.message);$("more-sessions").hidden=offset===null;}}
}
function setOptions(drivers) {
  const options=drivers.map(d=>new Option(d.driver_code+" · #"+d.driver_number+" · "+d.teams.join(" / "),d.driver_code));
  $("driver").replaceChildren(...options);
  $("reference").replaceChildren(new Option("No reference",""),...drivers.map(d=>new Option(d.driver_code+" · #"+d.driver_number,d.driver_code)));
  $("reference").value=drivers[1]?.driver_code??"";
}
async function loadSession(id, initial) {
  if(!id){reset();renderCatalog();return;}
  const {key,signal}=startRequest();
  $("more-sessions").hidden=offset===null;
  selected=id;status("Loading session…");
  if(initial) {$("analysis").hidden=true; data=null;}
  try{
    const query=new URLSearchParams();
    if(!initial){if($("driver").value)query.set("driver",$("driver").value);if($("reference").value)query.set("reference",$("reference").value);}
    const response=await fetchJson(api+"/"+id+"?"+query,signal);
    if(key!==request)return;
    if(initial){setOptions(response.drivers);return loadSession(id,false);}
    data=response;render();status("");
  }catch(e){if(key===request&&e.name!=="AbortError"){data=null;$("analysis").hidden=true;status(e.message);}}
}
function plot(canvas,series,xLabel,yLabel){
  const rect=canvas.getBoundingClientRect(), w=Math.max(160,rect.width),h=Math.max(140,rect.height);
  const scale=Math.min(window.devicePixelRatio||1,2);canvas.width=w*scale;canvas.height=h*scale;
  const ctx=canvas.getContext("2d");ctx.scale(scale,scale);ctx.clearRect(0,0,w,h);
  const all=series.flatMap(s=>s.values.filter(Boolean));
  ctx.fillStyle="#b9cadd";ctx.font="12px system-ui";
  if(!all.length){ctx.fillText("No recorded values",18,35);return;}
  let xmin=Math.min(...all.map(p=>p[0])),xmax=Math.max(...all.map(p=>p[0])),ymin=Math.min(...all.map(p=>p[1])),ymax=Math.max(...all.map(p=>p[1]));
  if(xmin===xmax){xmin-=.5;xmax+=.5;}if(ymin===ymax){ymin-=.5;ymax+=.5;}
  const a=52,b=w-16,c=16,d=h-36,px=x=>a+(x-xmin)/(xmax-xmin)*(b-a),py=y=>d-(y-ymin)/(ymax-ymin)*(d-c);
  for(let i=0;i<=4;i++){const y=c+i*(d-c)/4;ctx.strokeStyle="#24364a";ctx.beginPath();ctx.moveTo(a,y);ctx.lineTo(b,y);ctx.stroke();ctx.fillText((ymax-i*(ymax-ymin)/4).toFixed(1),4,y+4);}
  ctx.fillText(yLabel,5,h-9);ctx.textAlign="right";ctx.fillText(xLabel,b,h-9);ctx.textAlign="left";
  for(let i=0;i<=4;i++){const x=a+i*(b-a)/4;ctx.fillText((xmin+i*(xmax-xmin)/4).toFixed(xLabel==="Lap"?0:1),Math.min(x,b-24),d+15);}
  for(const s of series){ctx.strokeStyle=s.color;ctx.fillStyle=s.color;ctx.lineWidth=2;ctx.beginPath();let previous=null;
    for(const p of s.values){if(!p){previous=null;continue;}if(previous&&(!s.lap||p[0]===previous[0]+1))ctx.lineTo(px(p[0]),py(p[1]));else ctx.moveTo(px(p[0]),py(p[1]));previous=p;}
    ctx.stroke();for(const p of s.values.filter(Boolean)){ctx.beginPath();ctx.arc(px(p[0]),py(p[1]),2,0,2*Math.PI);ctx.fill();}}
}
function addLegend(node,label,index){const span=document.createElement("span"),swatch=document.createElement("i");swatch.className=index===0?"orange":"blue";span.append(swatch,label);node.append(span);}
function render(){
  if(!data)return;const s=data.summary;
  $("analysis").hidden=false;
  text("session-title",s.season+" "+s.event+" · "+s.session);text("session-source",s.source+" · No raw telemetry trace");
  text("lap-count",s.lap_rows);text("timed-count",s.timed_laps);text("driver-count",s.driver_count);text("weather-count",s.weather_rows);
  const chosen=[...new Set([$("driver").value,$("reference").value].filter(Boolean))];
  const rows=filteredLaps(data.laps,$("reliable-only").checked);
  const legend=$("lap-legend");legend.replaceChildren();
  chosen.forEach((driver,i)=>addLegend(legend,driver,i));
  plot($("lap-chart"),chosen.map((driver,i)=>({color:colors[i],lap:true,values:points(rows.filter(r=>r.driver_code===driver),"lap_number","lap_time_seconds")})),"Lap","Seconds");
  text("lap-coverage",rows.length+" selected lap records · "+rows.filter(r=>valid(r.lap_time_seconds)).length+" timed · "+(data.laps.length-rows.length)+" excluded by filter");
  $("lap-rows").replaceChildren(...rows.map(r=>{const tr=document.createElement("tr");for(const v of [r.driver_code,r.lap_number,duration(r.lap_time_seconds),duration(r.sector_1_seconds),duration(r.sector_2_seconds),duration(r.sector_3_seconds),valid(r.speed_trap_kph)?r.speed_trap_kph.toFixed(0):"—",r.compound??"—",quality(r)]){const td=document.createElement("td");td.textContent=v;tr.append(td);}return tr;}));
  const weather=data.weather.map(r=>({...r,minutes:r.session_elapsed_seconds/60}));
  plot($("weather-chart"),[{color:colors[0],values:points(weather,"minutes","track_temp_c")},{color:colors[1],values:points(weather,"minutes","air_temp_c")}],"Minutes","°C");
  for(const [id,k] of [["track-range","track_temp_c"],["air-range","air_temp_c"]]){
    const range=observedRange(weather,k);text(id,range?range.map(v=>v.toFixed(1)).join(" – ")+" °C":"—");
  }
  text("rain-count",weather.filter(r=>r.rainfall===true).length+" of "+weather.filter(r=>typeof r.rainfall==="boolean").length+" known");
}
$("weekend-form").addEventListener("submit",event=>{event.preventDefault();loadCatalog();});
$("more-sessions").addEventListener("click",()=>loadCatalog(true));
$("session").addEventListener("change",()=>loadSession($("session").value,true));
for(const id of ["driver","reference"])$(id).addEventListener("change",()=>{if(selected)loadSession(selected,false);});
$("reliable-only").addEventListener("change",render);
window.addEventListener("resize",render);
loadCatalog();
