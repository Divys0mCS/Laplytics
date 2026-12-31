// Descriptive, measured-sample analytics. No interpolation, forecast or
// inference of lap times from GPS/car speed; missing values stay missing.
const finite = n=>typeof n==="number"&&Number.isFinite(n);
const mean = values=>values.length?values.reduce((a,b)=>a+b,0)/values.length:null;
export function summarizeCar(samples, endMs, windowSeconds=15) {
  const window = samples.filter(s=>{
    const t=Date.parse(s.observed_at);
    return Number.isFinite(t)&&t<=endMs&&t>=endMs-windowSeconds*1000;
  });
  const speeds=window.map(s=>s.channels.speed_kph).filter(finite);
  const throttles=window.map(s=>s.channels.throttle_pct).filter(finite);
  const brakes=window.map(s=>s.channels.brake_active).filter(v=>typeof v==="boolean");
  return {sampleCount:window.length,speedCount:speeds.length,throttleCount:throttles.length,brakeCount:brakes.length,
    meanSpeed:mean(speeds),peakSpeed:speeds.length?Math.max(...speeds):null,
    meanThrottle:mean(throttles),brakeSamplePercent:brakes.length?100*brakes.filter(Boolean).length/brakes.length:null};
}
export function compareDrivers(state, driver, reference, maxSkewMs=500) {
  if(driver==null||reference==null||driver===reference)return {speedDelta:null,skewMs:null,bestLapDeltaMs:null};
  const a=state.get(driver,"car_data"), b=state.get(reference,"car_data");
  const ta=state.get(driver,"timing")?.channels, tb=state.get(reference,"timing")?.channels;
  const skewMs=a&&b?Math.abs(Date.parse(a.observed_at)-Date.parse(b.observed_at)):null;
  const latestFresh=a&&b&&state.lastObserved!==null&&
    state.lastObserved-Math.min(Date.parse(a.observed_at),Date.parse(b.observed_at))<=1000;
  const speedDelta=latestFresh&&finite(skewMs)&&skewMs<=maxSkewMs&&finite(a.channels.speed_kph)&&finite(b.channels.speed_kph)?
    a.channels.speed_kph-b.channels.speed_kph:null;
  const bestLapDeltaMs=finite(ta?.best_lap_ms)&&finite(tb?.best_lap_ms)?ta.best_lap_ms-tb.best_lap_ms:null;
  return {speedDelta,skewMs,bestLapDeltaMs};
}
