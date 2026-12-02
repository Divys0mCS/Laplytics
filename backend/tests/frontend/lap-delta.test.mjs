import assert from "node:assert/strict";
import { test } from "node:test";
import { deltaCsv, lapDelta, timingRows } from "../../app/web/lap-delta.mjs";

const trace = (speed, times) => times.map(elapsed_seconds => ({ elapsed_seconds, speed_kph: speed }));

test("positive delta means the comparison took longer to reach a distance", () => {
  const result = lapDelta(trace(72, [0, 1, 2]), trace(36, [0, 1, 2]));
  assert.deepEqual(result.points, [
    { distance: 0, seconds: 0 }, { distance: 20, seconds: 1 },
  ]);
});

test("a gap ends usable coverage without extrapolation", () => {
  const result = lapDelta(trace(72, [0, 1, 5, 6]), trace(72, [0, 1, 2, 3]));
  assert.equal(result.points.at(-1).distance, 20);
  assert.equal(result.truncated, true);
});

test("rejects a trace without timed samples", () => {
  assert.equal(lapDelta([{speed_kph: 72}], trace(72, [0, 1])), null);
});

test("reports the non-grid endpoint of shared coverage", () => {
  const result = lapDelta(trace(90, [0, 1]), trace(90, [0, 1]));
  assert.deepEqual(result.points.at(-1), { distance: 25, seconds: 0 });
});

test("identifies the limiting lap and reports the boundary timestamps", () => {
  const result = lapDelta(trace(72, [0.2, 1, 5]), trace(72, [0, 1, 2, 2]));
  assert.deepEqual(result.coverage.primary, {
    distance: 16, limiting: true,
    cutoff: { reason: "sample-gap", before: 1, after: 5, interval: 4 },
  });
  assert.equal(result.coverage.comparison.limiting, false);
  assert.equal(result.coverage.comparison.cutoff.reason, "non-increasing-time");
});

test("reports a gap even when no positive distance can be compared", () => {
  const result = lapDelta(trace(72, [0, 2]), trace(72, [0, 1]));
  assert.deepEqual(result.points, []);
  assert.equal(result.coverage.primary.cutoff.reason, "sample-gap");
});

test("distinguishes invalid readings, zero movement, and clean trace endings", () => {
  const valid = trace(72, [0, 1]);
  const result = lapDelta([...valid, {elapsed_seconds: 2, speed_kph: null}], valid);
  assert.equal(result.coverage.primary.cutoff.reason, "invalid-sample");
  assert.equal(result.coverage.comparison.cutoff, null);
  assert.equal(result.coverage.comparison.limiting, true);
  assert.equal(lapDelta(trace(0, [0, 1]), valid).coverage.primary.cutoff.reason, "no-movement");
});

test("computes timing differences and leaves unavailable sectors blank", () => {
  const primary = {lap_time_seconds: 86, sector_1_time_seconds: 28};
  const comparison = {lap_time_seconds: 85.75, sector_1_time_seconds: 28.25};
  assert.deepEqual(timingRows(primary, comparison).slice(0, 3), [
    ["Lap", 86, 85.75, -0.25], ["Sector 1", 28, 28.25, 0.25],
    ["Sector 2", null, null, null],
  ]);
});

test("exports signed delta and estimated distance with stable units", () => {
  assert.equal(deltaCsv([{distance: 20, seconds: -0.125}]),
    "estimated_distance_m,comparison_minus_primary_seconds\r\n20.000,-0.125000\r\n");
});
