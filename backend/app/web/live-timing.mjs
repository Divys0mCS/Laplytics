// A timing tower uses only explicit timing reports. Speed and GPS are not
// timing sources, and different lap counts may have no comparable gap.
export function lapTime(ms) {
  if(!Number.isSafeInteger(ms)||ms<=0)return "—";
  const minutes=Math.floor(ms/60000), seconds=Math.floor(ms/1000)%60;
  return minutes+":"+String(seconds).padStart(2,"0")+"."+String(ms%1000).padStart(3,"0");
}
export function gapTime(ms) {
  if(!Number.isSafeInteger(ms)||ms<0)return "—";
  return ms===0?"0.000":"+"+(ms/1000).toFixed(3);
}
export function timingRows(state) {
  return (state.manifest?.drivers||[]).map(driver=>({driver,timing:state.get(driver.driver_number,"timing")?.channels??null}))
    .sort((a,b)=>(a.timing?.position??Infinity)-(b.timing?.position??Infinity)||a.driver.driver_number-b.driver.driver_number);
}
