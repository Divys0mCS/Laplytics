/** Plot only the processed values supplied by the source. */
export const CHANNELS = {
  speed_kph:{label:"Speed",unit:"km/h",domain:[0,400]},
  throttle_pct:{label:"Throttle",unit:"%",domain:[0,100]},
  brake_active:{label:"Brake state",unit:"0 / 1",domain:[0,1]},
  gear:{label:"Gear",unit:"gear",domain:[0,8]},
  rpm:{label:"RPM",unit:"rpm",domain:[0,20000]},
};
export const GAP_SECONDS=1;
export function segments(samples, channel) {
  if(!Object.hasOwn(CHANNELS,channel)) throw new Error("Unknown channel");
  const times=samples.time_s, values=samples[channel];
  if(!Array.isArray(times)||!Array.isArray(values)||times.length!==values.length||times.length>20000)
    throw new Error("Invalid trace dimensions");
  const result=[];
  let current=[], previous=null;
  for(let i=0;i<times.length;i++){
    const t=times[i], raw=values[i];
    if(!Number.isFinite(t)||(i>0&&t<=times[i-1]))throw new Error("Invalid relative time axis");
    if(raw===null){if(current.length)result.push(current);current=[];previous=null;continue;}
    const value=channel==="brake_active"?(typeof raw==="boolean"?Number(raw):NaN):raw;
    const [lo,hi]=CHANNELS[channel].domain;
    if(!Number.isFinite(value)||value<lo||value>hi)throw new Error("Invalid processed value");
    if(previous!==null&&t-previous>GAP_SECONDS){result.push(current);current=[];}
    current.push([t,value]);previous=t;
  }
  if(current.length)result.push(current);
  return result;
}
export function traceBounds(series,channel){
  let xmin=Infinity,xmax=-Infinity,ymin=Infinity,ymax=-Infinity,n=0;
  for(const s of series)for(const segment of s.segments)for(const [x,y]of segment){
    xmin=Math.min(xmin,x);xmax=Math.max(xmax,x);ymin=Math.min(ymin,y);ymax=Math.max(ymax,y);n++;
  }
  if(!n)return null;
  if(xmin===xmax){xmin-=.5;xmax+=.5;}
  if(channel==="brake_active"){ymin=0;ymax=1;}
  else if(ymin===ymax){ymin-=1;ymax+=1;}
  return {xmin,xmax,ymin,ymax,n};
}
