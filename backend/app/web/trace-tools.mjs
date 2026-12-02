export const channels = {
  speed_kph: { label: "Speed", unit: "km/h" },
  throttle_pct: { label: "Throttle", unit: "%", maximum: 100 },
  brake_pct: { label: "Brake application", unit: "%", maximum: 100 },
  brake_active: { label: "Brake state", unit: "", maximum: 1, discrete: true },
  gear: { label: "Gear", unit: "", discrete: true },
  rpm: { label: "Engine speed", unit: "rpm" },
};

export function channelValue(sample, key) {
  const value = sample[key];
  if (key === "brake_active") return typeof value === "boolean" ? Number(value) : null;
  return Number.isFinite(value) ? value : null;
}

export function seriesSegments(samples, axis, channel) {
  const segments = [];
  let segment = [];
  let previous;
  for (const sample of samples) {
    const x = sample[axis];
    const y = channelValue(sample, channel);
    const valid = Number.isFinite(x) && y !== null;
    const gap = previous !== undefined &&
      (x <= previous || (axis === "elapsed_seconds" && x - previous > 1));
    if ((!valid || gap) && segment.length) {
      segments.push(segment);
      segment = [];
    }
    if (valid) segment.push({ x, y });
    previous = valid ? x : undefined;
  }
  if (segment.length) segments.push(segment);
  return segments;
}

export function matchesLap(lap, query) {
  const label = [lap.season, lap.race, lap.session, lap.driver, "lap", lap.lap_number]
    .join(" ").toLowerCase();
  return query.toLowerCase().trim().split(/\s+/).every(word => label.includes(word));
}

export function telemetryCsv(traces) {
  const fields = ["elapsed_seconds", "distance_m", ...Object.keys(channels)];
  return [["lap_id", ...fields].join(","), ...traces.flatMap(trace =>
    trace.samples.map(sample => [trace.lap_id, ...fields.map(field => sample[field] ?? "")].join(","))
  )].join("\r\n") + "\r\n";
}

export function driverTag(lap, source = "") {
  const name = lap.driver?.trim() || "";
  const surname = name.split(/\s+/).at(-1);
  const acronym = lap.name_acronym || surname.slice(0, 3).toUpperCase() || "Driver";
  const number = lap.driver_number ?? /^OpenF1 · session \d+ · car (\d+)$/.exec(source)?.[1];
  return number == null ? acronym : acronym + "#" + number;
}
