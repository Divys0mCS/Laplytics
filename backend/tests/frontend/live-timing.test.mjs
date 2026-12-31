import test from "node:test";
import assert from "node:assert/strict";
import {timingRows, lapTime, gapTime} from "../../app/web/live-timing.mjs";
test("timing tower never estimates unavailable values",()=>{
  assert.equal(lapTime(null),"—");assert.equal(lapTime(62345),"1:02.345");
  assert.equal(gapTime(null),"—");assert.equal(gapTime(0),"0.000");assert.equal(gapTime(1250),"+1.250");
  const state={manifest:{drivers:[{driver_number:11},{driver_number:22},{driver_number:33}]},get:n=>n===22?{channels:{position:1}}:null};
  assert.deepEqual(timingRows(state).map(r=>r.driver.driver_number),[22,11,33]);
  assert.equal(timingRows(state)[1].timing,null);
});
