// Descriptive calculations only. Missing measurements never become zeros.
export const valid = v => Number.isFinite(v);
export function eligibleLap(row) {
  return valid(row.lap_time_seconds) && row.accurate === true &&
    row.deleted === false && row.generated === false;
}
export function filteredLaps(rows, onlyAccurate) {
  return rows.filter(row => !onlyAccurate || eligibleLap(row));
}
export function duration(v) {
  if (!valid(v)) return "—";
  const millis = Math.round(v*1000);
  return Math.floor(millis/60000)+":"+String(Math.floor(millis/1000)%60).padStart(2,"0")+"."+String(millis%1000).padStart(3,"0");
}
export function observedRange(rows, key) {
  const values = rows.map(r=>r[key]).filter(valid);
  return values.length ? [Math.min(...values), Math.max(...values)] : null;
}
export function points(rows, x, y) {
  return rows.map(r=>valid(r[x])&&valid(r[y])?[r[x],r[y]]:null);
}
export function quality(row) {
  if (row.deleted===true) return "Deleted";
  if (row.generated===true) return "Generated";
  if (row.accurate===true && row.deleted===false && row.generated===false) return "Accurate (reported)";
  return row.accurate===false ? "Not accurate" : "Unverified";
}
