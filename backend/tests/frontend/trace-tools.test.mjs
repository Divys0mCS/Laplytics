import assert from "node:assert/strict";
import { test } from "node:test";
import { channelValue, matchesLap, seriesSegments, telemetryCsv } from "../../app/web/trace-tools.mjs";

test("a missing reading is distinct from an off brake switch", () => {
  assert.equal(channelValue({brake_active: false}, "brake_active"), 0);
  assert.equal(channelValue({brake_active: null}, "brake_active"), null);
});

test("a chart breaks at missing values and timing gaps", () => {
  const samples = [100, null, 80, 75].map((speed, i) => ({
    speed_kph: speed, elapsed_seconds: [0, 0.5, 1, 3][i],
  }));
  assert.deepEqual(seriesSegments(samples, "elapsed_seconds", "speed_kph"), [
    [{x: 0, y: 100}], [{x: 1, y: 80}], [{x: 3, y: 75}],
  ]);
});

test("search matches driver, session and lap terms regardless of case", () => {
  const lap = {driver: "Max Verstappen", session: "QUALIFYING", lap_number: 23};
  assert.ok(matchesLap(lap, "verstappen 23 QUALIFYING"));
  assert.ok(!matchesLap(lap, "verstappen race"));
});

test("raw export preserves false, zero and missing values", () => {
  const csv = telemetryCsv([{lap_id: 7, samples: [{elapsed_seconds: 0, brake_active: false}]}]);
  assert.match(csv, /7,0,,,,,false,,\r\n$/);
});
