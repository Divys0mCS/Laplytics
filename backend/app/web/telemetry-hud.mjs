// Read the actual selected observation. Never turn absent telemetry into zero.
const finite = value => typeof value === "number" && Number.isFinite(value);
const percent = value => finite(value) && value >= 0 && value <= 100 ? value : null;
const display = value => finite(value) ? value.toFixed(0) : "—";
export function hudValues(sample) {
  const throttle = percent(sample?.throttle_pct), brake = percent(sample?.brake_pct);
  const binary = typeof sample?.brake_active === "boolean" ? sample.brake_active : null;
  return {speed:display(sample?.speed_kph), gear:display(sample?.gear), rpm:display(sample?.rpm),
    throttle:display(throttle), throttleLevel:throttle,
    brake:brake !== null ? display(brake) : binary === null ? "—" : binary ? "ON" : "OFF",
    brakeUnit:brake !== null ? "%" : binary !== null ? "binary state" : "recorded state",
    brakeLevel:brake, brakeState:binary};
}
export function renderHud(prefix, sample) {
  const values = hudValues(sample);
  for (const key of ["speed","gear","rpm","throttle","brake"]) {
    const el = document.getElementById(prefix+"-"+key);
    if(el.textContent !== values[key]) el.textContent = values[key];
  }
  const unit=document.getElementById(prefix+"-brake-unit");
  unit.textContent=prefix==="metric" && values.brakeLevel===null ? "binary state" : values.brakeUnit;
  const state=document.getElementById(prefix+"-brake-state");
  state.hidden=values.brakeState===null||values.brakeLevel!==null;
  if(!state.hidden)state.dataset.active=String(values.brakeState);
  for (const key of ["throttle","brake"]) {
    const meter=document.getElementById(prefix+"-"+key+"-level"), level=values[key+"Level"];
    meter.hidden=level===null;
    if(level!==null) meter.value=level;
  }
}
export function sampleLocation(sample,index,count) {
  if(!sample) return "No recorded sample";
  const info=[`Sample ${index+1}/${count}`];
  if(finite(sample.distance_m)) info.push(sample.distance_m.toFixed(1)+" m");
  if(finite(sample.elapsed_seconds)) info.push(sample.elapsed_seconds.toFixed(2)+" s");
  return info.join(" · ");
}
export function createSampleInspector() {
  const input=document.getElementById("historical-sample"), location=document.getElementById("historical-sample-location");
  let samples=[];
  const render=()=>{
    const i=Number(input.value), sample=samples[i];
    renderHud("historical",sample);
    location.textContent=sampleLocation(sample,i,samples.length);
    input.setAttribute("aria-valuetext",location.textContent);
  };
  input.addEventListener("input",render);
  return {setTrace(trace){samples=trace?.samples??[];input.max=String(Math.max(0,samples.length-1));input.value="0";input.disabled=!samples.length;render();}};
}
