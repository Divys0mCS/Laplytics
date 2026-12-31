import {seriesSegments} from "./trace-tools.mjs";
import {canvasContext} from "./live-map.mjs";

export const CHANNELS = [
  {key:"speed_kph",label:"Speed",unit:"km/h",color:"#5cdbff",minimum:0,maximum:320},
  {key:"throttle_pct",label:"Throttle",unit:"%",color:"#70e0a6",minimum:0,maximum:100},
  {key:"brake_active",label:"Brake",unit:"on/off",color:"#f38da1",minimum:0,maximum:1,discrete:true},
  {key:"rpm",label:"Engine speed",unit:"rpm",color:"#ffad59",minimum:0,maximum:15000},
  {key:"gear",label:"Gear",unit:"",color:"#d8afff",minimum:0,maximum:8,discrete:true},
];
export function chartSeries(observations, startMs, channel, minTime, maxTime) {
  const samples=observations.map(o=>({...o.channels,elapsed_seconds:(Date.parse(o.observed_at)-startMs)/1000}))
    .filter(s=>Number.isFinite(s.elapsed_seconds)&&s.elapsed_seconds>=minTime&&s.elapsed_seconds<=maxTime);
  return seriesSegments(samples,"elapsed_seconds",channel);
}
export function chartDomain(state, seconds=15) {
  if (!state.manifest || state.lastObserved===null) return [0,seconds];
  const elapsed=Math.max(0,(state.lastObserved-Date.parse(state.manifest.session.starts_at))/1000);
  const right=Math.max(seconds,elapsed);
  return [right-seconds,right];
}
export function drawCharts(canvas,state,driver,seconds=15) {
  const setup=canvasContext(canvas);if(!setup)return;
  const {ctx,width,height}=setup;
  const [left,right]=chartDomain(state,seconds);
  const observations=state.samples(driver,"car_data");
  const start=Date.parse(state.manifest?.session.starts_at??"");
  const marginLeft=63, marginRight=13, top=13, bottom=21, row=(height-top-bottom)/CHANNELS.length;
  const x=t=>marginLeft+(t-left)*(width-marginLeft-marginRight)/(right-left);
  ctx.font="11px system-ui";ctx.lineWidth=1;
  for(let i=0;i<CHANNELS.length;i++){
    const spec=CHANNELS[i], yStart=top+i*row+22, yEnd=top+(i+1)*row-10;
    const segments=chartSeries(observations,start,spec.key,left,right);
    const measured=segments.flat().map(p=>p.y);
    const max=Math.max(spec.maximum,...measured);
    const y=v=>yEnd-(v-spec.minimum)*(yEnd-yStart)/(max-spec.minimum);
    ctx.fillStyle=spec.color;ctx.fillText(spec.label+(spec.unit?" ("+spec.unit+")":""),8,top+i*row+10);
    ctx.strokeStyle="#2b4356";ctx.fillStyle="#a9bcd0";
    for(let j=0;j<=2;j++){
      const tick=spec.minimum+(max-spec.minimum)*j/2, py=y(tick);
      ctx.beginPath();ctx.moveTo(marginLeft,py);ctx.lineTo(width-marginRight,py);ctx.stroke();
      if(!spec.discrete||j!==1)ctx.fillText(spec.key==="brake_active"?(tick===0?"OFF":"ON"):Math.round(tick).toString(),8,py+4);
    }
    for(let j=0;j<=5;j++){
      const t=left+j*(right-left)/5,px=x(t);
      ctx.beginPath();ctx.moveTo(px,yStart);ctx.lineTo(px,yEnd);ctx.stroke();
      if(i===CHANNELS.length-1){ctx.fillStyle="#a9bcd0";ctx.textAlign=j===5?"right":j===0?"left":"center";ctx.fillText(t.toFixed(0)+" s",px,height-5);ctx.textAlign="left";}
    }
    ctx.save();ctx.beginPath();ctx.rect(marginLeft-2,yStart-3,width-marginLeft-marginRight+4,yEnd-yStart+6);ctx.clip();
    ctx.strokeStyle=spec.color;ctx.fillStyle=spec.color;ctx.lineWidth=1.7;
    for(const segment of segments){
      ctx.beginPath();
      segment.forEach((p,index)=>{
        const px=x(p.x),py=y(p.y);
        if(index===0)ctx.moveTo(px,py);
        else {if(spec.discrete)ctx.lineTo(px,y(segment[index-1].y));ctx.lineTo(px,py);}
      });ctx.stroke();
      if(segment.length===1){const p=segment[0];ctx.beginPath();ctx.arc(x(p.x),y(p.y),3,0,2*Math.PI);ctx.fill();}
    }
    ctx.restore();
    if(!measured.length){ctx.fillStyle="#a9bcd0";ctx.fillText("No samples",marginLeft+8,yStart+14);}
  }
}
