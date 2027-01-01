import {CHANNELS,segments,traceBounds} from "./processed-plot.mjs";
import {observedExtent,sampleAt,filteredCatalog,advanceCursor} from "./processed-inspector.mjs";

const $=id=>document.getElementById(id);
const api="/api/v1/processed-traces";
const colors=["#ff963f","#5cdbff"];
let catalog=[],next=null,filters=new URLSearchParams(),data=null;
let listAbort=null,readAbort=null,listEpoch=0,readEpoch=0;
let scopeAbort=null,scopeEpoch=0,scopePage=null,scopes=[],scopeSeason="";
let extent=null,cursor=null,animation=null,lastFrame=null,lastPaint=0;
const cursorInput=$("processed-cursor");
function stopPlaying(){
  if(animation!==null)cancelAnimationFrame(animation);
  animation=null;lastFrame=null;lastPaint=0;$("processed-play").textContent="Play samples";
}
function resetInspection(){
  stopPlaying();extent=null;cursor=null;cursorInput.disabled=true;
  $("processed-play").disabled=true;$("processed-reset").disabled=true;
  $("processed-marker").hidden=true;$("processed-inspection").replaceChildren();
  $("processed-time").textContent="—";
}
function items(){return [data?.primary,data?.reference].filter(Boolean);}
function reading(value){return value===null||value===undefined?"—":typeof value==="boolean"?(value?"ON":"OFF"):String(value);}
function inspect(){
  if(!data||!extent)return;
  cursorInput.value=String(cursor);$("processed-time").textContent=cursor.toFixed(3)+" s";
  const chart=$("processed-chart"),marker=$("processed-marker"),[start,end]=extent;
  const w=chart.getBoundingClientRect().width;
  const fraction=end===start ? .5 : (cursor-start)/(end-start);
  marker.style.left=(53+Math.max(0,w-69)*fraction)+"px";
  marker.hidden=chart.dataset.hasValues!=="true";
  $("processed-inspection").replaceChildren(...items().map(item=>{
    const sample=sampleAt(item.samples,cursor),tr=document.createElement("tr");
    for(const v of [item.summary.driver_code+" L"+item.summary.lap_number,
      sample?sample.time_s.toFixed(3):"—",sample?.speed_kph,sample?.throttle_pct,
      sample?.brake_active,sample?.gear,sample?.rpm]){
      const td=document.createElement("td");td.textContent=reading(v);tr.append(td);
    }
    return tr;
  }));
}
function initInspection(){
  resetInspection();extent=observedExtent(items());cursor=extent[0];
  cursorInput.min=String(extent[0]);cursorInput.max=String(extent[1]);
  cursorInput.disabled=extent[0]===extent[1];$("processed-play").disabled=cursorInput.disabled;
  $("processed-reset").disabled=false;
}
function tick(now){
  if(lastFrame===null)lastFrame=now;
  cursor=advanceCursor(cursor,now-lastFrame,Number($("processed-play-speed").value),extent[1]);
  lastFrame=now;
  if(now-lastPaint>=100||cursor===extent[1]){inspect();lastPaint=now;}
  if(cursor>=extent[1]){stopPlaying();return;}
  animation=requestAnimationFrame(tick);
}
function play(){
  if(!extent||extent[0]===extent[1])return;
  if(animation!==null){stopPlaying();return;}
  if(cursor>=extent[1]){cursor=extent[0];inspect();}
  $("processed-play").textContent="Pause samples";animation=requestAnimationFrame(tick);
}
async function loadScopes(append=false){
  if(append&&scopePage===null)return;
  scopeAbort?.abort();scopeAbort=new AbortController();const key=++scopeEpoch;
  if(!append){scopes=[];scopePage=null;scopeSeason=$("processed-season").value;}
  const query=new URLSearchParams();if(scopeSeason)query.set("season",scopeSeason);
  if(append)query.set("offset",String(scopePage));
  $("processed-more-scopes").hidden=true;
  $("processed-scope-status").textContent="Loading session inventory…";
  try{
    const result=await get("/sessions",query,scopeAbort.signal);if(key!==scopeEpoch)return;
    if(!Array.isArray(result.sessions))throw Error("Invalid session inventory.");
    const known=new Set(scopes.map(s=>s.provider_session_key));
    scopes.push(...result.sessions.filter(s=>!known.has(s.provider_session_key)));
    scopePage=result.next_offset;
    const select=$("processed-scope"),wanted=$("processed-session-key").value;
    select.replaceChildren(new Option("All imported sessions",""),...scopes.map(s=>
      new Option(s.season+" · "+s.event+" · "+s.session+" ("+s.lap_count+" laps)",String(s.provider_session_key))));
    select.disabled=!scopes.length;
    if(scopes.some(s=>String(s.provider_session_key)===wanted))select.value=wanted;
    $("processed-scope-status").textContent=scopes.length?scopes.length+" imported session scopes loaded.":"No imported session scopes.";
  }catch(e){if(key===scopeEpoch&&e.name!=="AbortError"){$("processed-scope-status").textContent=e.message;if(!append){$("processed-scope").disabled=true;$("processed-scope").replaceChildren(new Option("All imported sessions",""));}}}
  finally{if(key===scopeEpoch)$("processed-more-scopes").hidden=scopePage===null;}
}
const label=lap=>lap.season+" "+lap.event+" · "+lap.session+" · "+lap.driver_code+" L"+lap.lap_number;
const sameScope=(a,b)=>["season","event","session","provider_session_key","provider_meeting_key","provider_circuit_key"].every(k=>a[k]===b[k]);
const privateError="Private history is unavailable. Enable private history only on a local authorized installation.";
async function get(path,query,signal){
  const response=await fetch(api+path+"?"+query,{cache:"no-store",signal});
  if(!response.ok)throw new Error(response.status===404?privateError:"Unable to load imported traces.");
  const result=await response.json();
  if(result.classification!=="processed_lap_trace"||result.raw_telemetry_available!==false)
    throw new Error("Invalid processed trace response.");
  return result;
}
function clearTrace(message){
  readAbort?.abort();readEpoch++;data=null;resetInspection();$("processed-content").hidden=true;
  $("processed-analysis-status").textContent=message;
}
function references(old=""){
  const p=catalog.find(l=>String(l.id)===$("processed-primary").value);
  const refs=p?catalog.filter(l=>l.id!==p.id&&sameScope(l,p)):[];
  $("processed-reference").replaceChildren(new Option("No reference",""),...refs.map(l=>new Option(label(l),String(l.id))));
  $("processed-reference").disabled=!refs.length;
  if(refs.some(l=>String(l.id)===old))$("processed-reference").value=old;
}
function renderOptions(){
  const previous=$("processed-primary").value,ref=$("processed-reference").value;
  const matches=filteredCatalog(catalog,$("processed-driver-filter").value);
  $("processed-primary").replaceChildren(new Option("Choose lap",""),...matches.map(l=>new Option(label(l),String(l.id))));
  $("processed-primary").disabled=!matches.length;
  if(matches.some(l=>String(l.id)===previous))$("processed-primary").value=previous;
  references(ref);
}
async function loadCatalog(append=false){
  if(append&&next===null)return;
  listAbort?.abort();listAbort=new AbortController();const key=++listEpoch;
  if(!append){
    filters=new URLSearchParams();
    if($("processed-season").value)filters.set("season",$("processed-season").value);
    if($("processed-session-key").value)filters.set("provider_session_key",$("processed-session-key").value);
    catalog=[];next=null;renderOptions();clearTrace("Choose an imported lap.");
  }
  $("processed-more").hidden=true;
  $("processed-catalog-status").textContent="Loading imported traces…";
  const query=new URLSearchParams(filters);if(append)query.set("offset",String(next));
  try{
    const result=await get("/laps",query,listAbort.signal);if(key!==listEpoch)return;
    if(!Array.isArray(result.laps))throw new Error("Invalid catalog.");
    const ids=new Set(catalog.map(l=>l.id));catalog.push(...result.laps.filter(l=>!ids.has(l.id)));
    next=result.next_offset;renderOptions();
    $("processed-catalog-status").textContent=catalog.length?catalog.length+" imported laps loaded"+(next!==null?" · more available":"")+".":"No processed laps imported for this scope.";
  }catch(e){if(key===listEpoch&&e.name!=="AbortError")$("processed-catalog-status").textContent=e.message;}
  finally{if(key===listEpoch)$("processed-more").hidden=next===null;}
}
async function loadTrace(){
  clearTrace("Choose an imported lap.");
  const primary=$("processed-primary").value,reference=$("processed-reference").value;
  if(!primary)return;
  readAbort=new AbortController();const key=++readEpoch;
  $("processed-analysis-status").textContent="Loading selected traces…";
  const query=new URLSearchParams({primary_id:primary});if(reference)query.set("reference_id",reference);
  try{
    const result=await get("/compare",query,readAbort.signal);if(key!==readEpoch)return;
    if(result.alignment!=="source_relative_time_seconds")throw new Error("Invalid trace time axis.");
    data=result;initInspection();render();
  }catch(e){if(key===readEpoch&&e.name!=="AbortError")clearTrace(e.message);}
}
function render(){
  if(!data)return;
  const channel=$("processed-channel").value,meta=CHANNELS[channel];
  const series=[data.primary,data.reference].filter(Boolean).map((item,i)=>({item,color:colors[i],segments:segments(item.samples,channel)}));
  $("processed-content").hidden=false;
  $("processed-analysis-status").textContent="Processed car channels · "+meta.label;
  $("processed-legend").replaceChildren(...series.map(s=>{const node=document.createElement("span");node.textContent=label(s.item.summary);return node;}));
  $("processed-rows").replaceChildren(...series.map(s=>{
    const tr=document.createElement("tr"),info=s.item.summary;
    const vals=[info.driver_code+" L"+info.lap_number,info.sample_count,info.missing[channel],
      info.first_time_s.toFixed(3)+" – "+info.last_time_s.toFixed(3),info.max_gap_s.toFixed(3)];
    for(const value of vals){const td=document.createElement("td");td.textContent=value;tr.append(td);}
    return tr;
  }));
  const canvas=$("processed-chart"),rect=canvas.getBoundingClientRect();
  const w=Math.max(180,rect.width),h=Math.max(200,rect.height),dpr=Math.min(window.devicePixelRatio||1,2);
  canvas.width=w*dpr;canvas.height=h*dpr;
  const ctx=canvas.getContext("2d");ctx.scale(dpr,dpr);ctx.clearRect(0,0,w,h);ctx.font="12px system-ui";ctx.fillStyle="#bacdde";
  const bound=traceBounds(series,channel);canvas.dataset.hasValues=String(Boolean(bound));
  if(!bound){ctx.fillText("No recorded values for this channel",15,28);inspect();return;}
  if(extent[0]!==extent[1]){bound.xmin=extent[0];bound.xmax=extent[1];}
  const left=53,right=w-16,top=16,bottom=h-40;
  const x=v=>left+(v-bound.xmin)/(bound.xmax-bound.xmin)*(right-left);
  const y=v=>bottom-(v-bound.ymin)/(bound.ymax-bound.ymin)*(bottom-top);
  for(let i=0;i<=4;i++){
    const p=i/4,yy=top+p*(bottom-top),xx=left+p*(right-left);
    ctx.strokeStyle="#263b51";ctx.beginPath();ctx.moveTo(left,yy);ctx.lineTo(right,yy);ctx.stroke();
    ctx.fillText((bound.ymax-p*(bound.ymax-bound.ymin)).toFixed(channel==="brake_active"?2:1),3,yy+4);
    ctx.fillText((bound.xmin+p*(bound.xmax-bound.xmin)).toFixed(1),Math.min(xx,right-30),bottom+17);
  }
  ctx.fillText(meta.unit,5,h-8);ctx.textAlign="right";ctx.fillText("Source-relative seconds",right,h-8);ctx.textAlign="left";
  for(const s of series){
    ctx.strokeStyle=s.color;ctx.fillStyle=s.color;ctx.lineWidth=1.6;
    for(const segment of s.segments){
      ctx.beginPath();segment.forEach(([t,v],i)=>i?ctx.lineTo(x(t),y(v)):ctx.moveTo(x(t),y(v)));
      if(segment.length>1)ctx.stroke();else{const [t,v]=segment[0];ctx.beginPath();ctx.arc(x(t),y(v),2,0,Math.PI*2);ctx.fill();}
    }
  }
  inspect();
}
$("processed-form").addEventListener("submit",event=>{event.preventDefault();loadScopes();loadCatalog();});
$("processed-more-scopes").addEventListener("click",()=>loadScopes(true));
$("processed-scope").addEventListener("change",()=>{$("processed-session-key").value=$("processed-scope").value;loadCatalog();});
$("processed-session-key").addEventListener("input",()=>{$("processed-scope").value=$("processed-session-key").value;});
$("processed-driver-filter").addEventListener("input",()=>{const old=$("processed-primary").value;renderOptions();if(old!==$("processed-primary").value)loadTrace();});
$("processed-play").addEventListener("click",play);
$("processed-reset").addEventListener("click",()=>{stopPlaying();if(extent){cursor=extent[0];inspect();}});
cursorInput.addEventListener("input",()=>{stopPlaying();cursor=Number(cursorInput.value);inspect();});
document.addEventListener("visibilitychange",()=>{if(document.hidden)stopPlaying();});
window.addEventListener("pagehide",()=>{stopPlaying();listAbort?.abort();readAbort?.abort();scopeAbort?.abort();});
$("processed-more").addEventListener("click",()=>loadCatalog(true));
$("processed-primary").addEventListener("change",()=>{references();loadTrace();});
$("processed-reference").addEventListener("change",loadTrace);
$("processed-channel").addEventListener("change",()=>{try{render();}catch{clearTrace("Invalid processed trace data.");}});
window.addEventListener("resize",()=>{if(data)render();});
loadScopes();loadCatalog();
