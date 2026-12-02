const MAX_SAMPLE_GAP_SECONDS = 1;
const GRID_METRES = 20;

function integrate(samples) {
  const valid = sample => Number.isFinite(sample.elapsed_seconds)
    && Number.isFinite(sample.speed_kph) && sample.speed_kph >= 0;
  if (samples.length < 2 || !valid(samples[0])) return null;
  const origin = samples[0].elapsed_seconds;
  const points = [{ distance: 0, seconds: 0 }];
  let cutoff = null;
  for (let index = 1; index < samples.length; index++) {
    const previous = samples[index - 1];
    const current = samples[index];
    const interval = current.elapsed_seconds - previous.elapsed_seconds;
    const metres = interval * (previous.speed_kph + current.speed_kph) / 7.2;
    let reason;
    if (!valid(current) || !Number.isFinite(metres)) reason = "invalid-sample";
    else if (interval <= 0) reason = "non-increasing-time";
    else if (interval > MAX_SAMPLE_GAP_SECONDS) reason = "sample-gap";
    else if (metres <= 0) reason = "no-movement";
    if (reason) {
      cutoff = {
        reason, before: previous.elapsed_seconds,
        after: Number.isFinite(current.elapsed_seconds) ? current.elapsed_seconds : null,
        interval: Number.isFinite(current.elapsed_seconds) ? interval : null,
      };
      break;
    }
    points.push({
      distance: points.at(-1).distance + metres,
      seconds: current.elapsed_seconds - origin,
    });
  }
  return { points, cutoff };
}

function interpolateTimes(points, grid) {
  let upper = 1;
  return grid.map(distance => {
    while (points[upper].distance < distance) upper++;
    const start = points[upper - 1];
    const end = points[upper];
    const proportion = (distance - start.distance) / (end.distance - start.distance);
    return start.seconds + proportion * (end.seconds - start.seconds);
  });
}

export function lapDelta(primary, comparison) {
  const first = integrate(primary);
  const second = integrate(comparison);
  if (!first || !second) return null;
  const shared = Math.min(first.points.at(-1).distance, second.points.at(-1).distance);
  const describe = trace => {
    const distance = trace.points.at(-1).distance;
    return { distance, limiting: distance === shared, cutoff: trace.cutoff };
  };
  const coverage = { primary: describe(first), comparison: describe(second) };
  const truncated = Boolean(first.cutoff || second.cutoff);
  if (shared === 0) return { truncated, coverage, points: [] };
  const step = Math.max(GRID_METRES, shared / 2000);
  const grid = [];
  for (let distance = 0; distance < shared; distance += step) grid.push(distance);
  grid.push(shared);
  const reference = interpolateTimes(first.points, grid);
  const compared = interpolateTimes(second.points, grid);
  return {
    truncated,
    coverage,
    points: grid.map((distance, index) => ({ distance, seconds: compared[index] - reference[index] })),
  };
}

export function timingRows(primary, comparison) {
  const fields = [
    ["Lap", "lap_time_seconds"],
    ...[1, 2, 3].map(number => ["Sector " + number, "sector_" + number + "_time_seconds"]),
  ];
  return fields.map(([name, key]) => {
    const first = Number.isFinite(primary[key]) ? primary[key] : null;
    const second = Number.isFinite(comparison[key]) ? comparison[key] : null;
    return [name, first, second, first === null || second === null ? null : second - first];
  });
}

export function deltaCsv(points) {
  return ["estimated_distance_m,comparison_minus_primary_seconds",
    ...points.map(point => point.distance.toFixed(3) + "," + point.seconds.toFixed(6)),
  ].join("\r\n") + "\r\n";
}
