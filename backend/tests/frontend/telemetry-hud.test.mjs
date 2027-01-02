import test from "node:test";
import assert from "node:assert/strict";
import {hudValues,sampleLocation} from "../../app/web/telemetry-hud.mjs";
test("missing sample does not fabricate telemetry",()=>{
  assert.deepEqual(hudValues(null),{speed:"—",gear:"—",rpm:"—",throttle:"—",throttleLevel:null,brake:"—",brakeUnit:"recorded state",brakeLevel:null,brakeState:null});
  assert.equal(sampleLocation(null,0,0),"No recorded sample");
});
test("zero readings are valid and boolean braking stays binary",()=>{
  const values=hudValues({speed_kph:0,gear:0,rpm:0,throttle_pct:0,brake_active:false});
  assert.equal(values.speed,"0");assert.equal(values.gear,"0");assert.equal(values.throttleLevel,0);
  assert.equal(values.brake,"OFF");assert.equal(values.brakeLevel,null);assert.equal(values.brakeState,false);
  assert.equal(hudValues({brake_active:true}).brake,"ON");
});
test("actual brake percentages retain units and invalid readings stay missing",()=>{
  assert.equal(hudValues({brake_pct:37}).brake,"37");assert.equal(hudValues({brake_pct:37}).brakeUnit,"%");
  assert.equal(hudValues({brake_pct:101,throttle_pct:-1}).brakeLevel,null);
  assert.equal(hudValues({throttle_pct:NaN}).throttleLevel,null);
  assert.equal(sampleLocation({distance_m:0,elapsed_seconds:2.54},1,3),"Sample 2/3 · 0.0 m · 2.54 s");
});
