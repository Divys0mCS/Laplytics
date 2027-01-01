/** Inspect actual processed samples without interpolation or forward lookahead. */
export const MAX_SAMPLE_AGE_SECONDS = 0.25;
export function observedExtent(items) {
  const arrays = items.filter(Boolean).map(item => item.samples.time_s);
  if (!arrays.length || arrays.some(a => !Array.isArray(a) || !a.length ||
      a.length > 20000 || a.some((t,i)=>!Number.isFinite(t)||(i>0&&t<=a[i-1]))))
    throw Error("Invalid processed time axis");
  return [Math.min(...arrays.map(a=>a[0])),Math.max(...arrays.map(a=>a.at(-1)))];
}
export function sampleAt(samples,time) {
  const times=samples.time_s;
  if(!Number.isFinite(time)||!Array.isArray(times)||!times.length||time<times[0]||time>times.at(-1))return null;
  let low=0,high=times.length;
  while(low<high){const mid=(low+high)>>1;if(times[mid]<=time)low=mid+1;else high=mid;}
  const i=low-1,t=times[i];
  if(i<0||time-t>MAX_SAMPLE_AGE_SECONDS)return null;
  return {time_s:t,...Object.fromEntries(["speed_kph","throttle_pct","brake_active","gear","rpm"].map(k=>[k,samples[k]?.[i]??null]))};
}
export function filteredCatalog(laps,query) {
  const tokens=query.trim().toUpperCase().split(/\s+/).filter(Boolean);
  return laps.filter(lap=>tokens.every(t=>
    [lap.driver_code,String(lap.driver_number),String(lap.lap_number),"L"+lap.lap_number]
      .some(value=>value.toUpperCase()===t)));
}
export function advanceCursor(cursor,elapsedMs,speed,end) {
  if(![cursor,elapsedMs,speed,end].every(Number.isFinite)||elapsedMs<0||![1,2,5,10].includes(speed)||cursor>end)
    throw Error("Invalid playback cursor");
  return Math.min(end,cursor+elapsedMs/1000*speed);
}
