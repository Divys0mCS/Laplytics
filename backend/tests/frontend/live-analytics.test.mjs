import test from "node:test";
import assert from "node:assert/strict";
import {summarizeCar,compareDrivers} from "../../app/web/live-analytics.mjs";
const sample=(t,speed,throttle,brake)=>({observed_at:new Date(t).toISOString(),channels:{speed_kph:speed,throttle_pct:throttle,brake_active:brake}});
test("windowed real measurements, zero and false preserved",()=>{
  const s=summarizeCar([sample(0,999,10,true),sample(10000,0,0,false),sample(11000,100,null,true),sample(12000,null,100,null)],12000,3);
  assert.deepEqual(s,{sampleCount:3,speedCount:2,throttleCount:2,brakeCount:2,meanSpeed:50,peakSpeed:100,meanThrottle:50,brakeSamplePercent:50});
  assert.equal(summarizeCar([],100,10).meanSpeed,null);
});
test("comparison rejects stale and unaligned speed, uses explicit lap timing",()=>{
  const a=sample(1000,100,10,false), b=sample(1250,90,20,false);
  const state={lastObserved:1250,get:(d,t)=>t==="timing"?{channels:{best_lap_ms:d===1?18000:19000}}:d===1?a:b};
  assert.deepEqual(compareDrivers(state,1,2),{speedDelta:10,skewMs:250,bestLapDeltaMs:-1000});
  assert.equal(compareDrivers({...state,lastObserved:5000},1,2).speedDelta,null);
  assert.equal(compareDrivers(state,1,2,100).speedDelta,null);
  assert.equal(compareDrivers(state,1,1).bestLapDeltaMs,null);
});
