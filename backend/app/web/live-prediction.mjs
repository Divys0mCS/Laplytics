// Requests use only the server's current epoch and completed-lap checkpoint.
export function predictionKey(state, driver, connected) {
  const count=state.get(driver,"timing")?.channels.completed_laps;
  if(!connected||state.status!=="running"||state.resumeHead!==null||
    !state.cursor?.epoch||!Number.isSafeInteger(driver)||!Number.isSafeInteger(count)||count<1)return null;
  return {epoch:state.cursor.epoch,driver,completed_laps:count};
}
export function matches(result,key,session) {
  return result?.mode==="fixture"&&result.session_key===session&&result.epoch===key.epoch&&
    result.driver_number===key.driver&&result.completed_laps===key.completed_laps;
}
export function validForecast(result,key,session) {
  return matches(result,key,session)&&result.status==="ready"&&result.target_lap===key.completed_laps+1&&
    result.validation==="synthetic_fixture_only"&&result.model_version==="synthetic-pace-1"&&
    result.nominal_coverage===0.9&&[result.lower_ms,result.prediction_ms,result.upper_ms,result.baseline_ms]
      .every(v=>Number.isSafeInteger(v)&&v>0)&&result.lower_ms<=result.prediction_ms&&result.prediction_ms<=result.upper_ms;
}

// Bounded requests: once per unique epoch/driver/lap; abort and discard stale replies.
export class ForecastRequest {
  constructor(session, display, fetcher=globalThis.fetch.bind(globalThis)) {
    Object.assign(this,{session,display,fetcher,key:null,abort:null});
  }
  async update(key, empty="Awaiting a completed lap.") {
    const signature=key?JSON.stringify(key):null;
    if(signature===this.key){if(!key)this.display(null,empty);return;}
    this.abort?.abort();this.key=signature;
    if(!key){this.abort=null;this.display(null,empty);return;}
    const abort=new AbortController();this.abort=abort;this.display(null,"Checking synthetic forecast…");
    try {
      const query=new URLSearchParams(key);
      const response=await this.fetcher("/api/v1/live/sessions/"+this.session+"/prediction?"+query,
        {cache:"no-store",signal:abort.signal});
      if(!response.ok)throw new Error("Unavailable");
      const result=await response.json();
      if(this.abort!==abort||abort.signal.aborted)return;
      if(validForecast(result,key,this.session))this.display(result,"Synthetic estimate · next lap "+result.target_lap);
      else this.display(null,"Forecast unavailable for this checkpoint.");
    } catch {
      if(this.abort===abort&&!abort.signal.aborted)this.display(null,"Forecast unavailable.");
    }
  }
}
