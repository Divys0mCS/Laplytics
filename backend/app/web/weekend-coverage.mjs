/** Exact stored scopes, never a claim of broadcast or calendar coverage. */
const $=id=>document.getElementById(id);
const fields={
  "coverage-seasons":"imported_seasons", "coverage-events":"imported_events",
  "coverage-sessions":"imported_sessions", "coverage-laps":"lap_rows",
  "coverage-timed":"timed_laps", "coverage-missing":"missing_lap_times",
  "coverage-accurate":"reported_accurate_laps", "coverage-weather":"weather_rows"
};
let controller=null, generation=0;
const format=n=>n.toLocaleString("en-US");
export async function refreshCoverage(query) {
  controller?.abort();
  controller=new AbortController();
  const signal=controller.signal, token=++generation;
  $("coverage-results").hidden=true;
  $("coverage-status").textContent="Checking imported records…";
  try {
    const response=await fetch("/api/v1/weekend-history/coverage?"+query,{cache:"no-store",signal});
    if (token!==generation) return;
    if (!response.ok) {
      $("coverage-status").textContent=response.status===404?"Private history is not enabled.":response.status===422?"Coverage unavailable for this filter. Check the event name or narrow the selected scope.":"Coverage metadata is unavailable.";
      return;
    }
    const result=await response.json();
    if (token!==generation) return;
    if (result.classification!=="processed_lap_weather" || result.raw_telemetry_available!==false ||
        result.calendar_coverage_verified!==false || !Array.isArray(result.events) ||
        !Object.values(fields).every(key=>Number.isSafeInteger(result.totals?.[key])&&result.totals[key]>=0)) {
      throw new Error("Invalid coverage report");
    }
    for (const [id,key] of Object.entries(fields)) $(id).textContent=format(result.totals[key]);
    const groups=result.events.slice(0,100);
    $("coverage-rows").replaceChildren(...groups.map(group=>{
      const row=document.createElement("tr");
      for (const value of [group.season,group.event,group.sessions.join(", "),
          format(group.totals.timed_laps)+" / "+format(group.totals.lap_rows),format(group.totals.weather_rows)]) {
        const cell=document.createElement("td");cell.textContent=String(value);row.append(cell);
      }
      return row;
    }));
    $("coverage-table-note").textContent=groups.length<result.events.length
      ?"Showing the first "+groups.length+" of "+result.events.length+" imported events. Narrow filters to inspect additional events."
      :groups.length?groups.length+" imported event scopes.":"No imports match this scope.";
    if (!query.has("event")) {
      const names=[...new Set(result.events.map(group=>group.event))].sort();
      $("known-events").replaceChildren(...names.map(name=>new Option(name,name)));
    }
    $("coverage-status").textContent=result.totals.imported_sessions
      ?"Totals include all stored sessions matching the applied filters, not just the loaded page."
      :"No imported sessions match these filters.";
    $("coverage-results").hidden=false;
  } catch(error) {
    if (token===generation&&error.name!=="AbortError") $("coverage-status").textContent="Coverage metadata is unavailable.";
  }
}
