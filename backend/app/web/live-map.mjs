export const DRIVER_COLORS = ["#5cdbff", "#ffad59", "#d8afff", "#70e0a6", "#f38da1", "#f5d66a"];
const finitePoint = p => p && Number.isFinite(p.x) && Number.isFinite(p.y);
export function validatedCircuit(value, sessionKey) {
  if (value?.mode !== "fixture" || value.session_key !== sessionKey ||
      typeof value.source !== "string" || !value.source.startsWith("fixture:") ||
      typeof value.frame !== "string" || typeof value.name !== "string" ||
      !Array.isArray(value.points) || value.points.length < 3 || value.points.length > 2000 ||
      !value.points.every(finitePoint)) throw new Error("Invalid circuit geometry");
  return value;
}
export function projection(points, width, height, padding=30) {
  if (width <= 2*padding || height <= 2*padding || !points.length || !points.every(finitePoint)) return null;
  const xs=points.map(p=>p.x), ys=points.map(p=>p.y);
  const minX=Math.min(...xs), maxX=Math.max(...xs), minY=Math.min(...ys), maxY=Math.max(...ys);
  if (maxX===minX || maxY===minY) return null;
  const scale=Math.min((width-2*padding)/(maxX-minX),(height-2*padding)/(maxY-minY));
  return p=>({x:width/2+(p.x-(minX+maxX)/2)*scale,y:height/2-(p.y-(minY+maxY)/2)*scale});
}
export function mapMarkers(state, circuit) {
  if (!circuit || state.source !== circuit.source) return [];
  return (state.manifest?.drivers || []).flatMap((d,i)=>{
    const obs=state.get(d.driver_number,"location"), channels=obs?.channels;
    return channels?.frame===circuit.frame && finitePoint(channels) ?
      [{...channels,driver:d.driver_number,label:d.code || String(d.driver_number),color:DRIVER_COLORS[i%DRIVER_COLORS.length],
        observedAt:obs.observed_at}] : [];
  });
}
export function canvasContext(canvas) {
  const width=canvas.clientWidth, height=canvas.clientHeight, ratio=Math.min(2,globalThis.devicePixelRatio||1);
  if(width<1||height<1)return null;
  if(canvas.width!==Math.round(width*ratio)||canvas.height!==Math.round(height*ratio)){
    canvas.width=Math.round(width*ratio);canvas.height=Math.round(height*ratio);
  }
  const ctx=canvas.getContext("2d");if(!ctx)return null;
  ctx.setTransform(ratio,0,0,ratio,0,0);ctx.clearRect(0,0,width,height);
  return {ctx,width,height};
}
export function drawCircuit(canvas, circuit, state, selected) {
  const setup=canvasContext(canvas);if(!setup)return;
  const {ctx,width,height}=setup, project=circuit&&projection(circuit.points,width,height,36);
  if(!project)return;
  ctx.lineJoin="round";ctx.lineCap="round";
  const path=()=>{ctx.beginPath();circuit.points.forEach((p,i)=>{const v=project(p);i?ctx.lineTo(v.x,v.y):ctx.moveTo(v.x,v.y);});};
  path();ctx.lineWidth=18;ctx.strokeStyle="#29485a";ctx.stroke();
  path();ctx.lineWidth=11;ctx.strokeStyle="#7896aa";ctx.stroke();
  path();ctx.lineWidth=1;ctx.setLineDash([5,6]);ctx.strokeStyle="#d4e4f2";ctx.stroke();ctx.setLineDash([]);
  const finish=project(circuit.points[0]);ctx.fillStyle="#fff";ctx.fillRect(finish.x-3,finish.y-11,6,22);
  const markers=mapMarkers(state,circuit);
  // Render selected last; labels are independently listed below for accessibility.
  markers.sort((a,b)=>Number(a.driver===selected)-Number(b.driver===selected));
  for(const m of markers){
    const p=project(m);ctx.beginPath();ctx.arc(p.x,p.y,m.driver===selected?8:6,0,Math.PI*2);
    ctx.fillStyle=m.color;ctx.fill();ctx.strokeStyle="#08111a";ctx.lineWidth=2;ctx.stroke();
    ctx.font="600 11px system-ui";ctx.fillStyle="#eef5fc";ctx.fillText(m.label,p.x+10,p.y-9);
  }
}
