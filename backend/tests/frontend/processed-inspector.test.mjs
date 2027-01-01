import test from "node:test";
import assert from "node:assert/strict";
import {observedExtent,sampleAt,filteredCatalog,advanceCursor} from "../../app/web/processed-inspector.mjs";
const samples={time_s:[-.1,0,.25,2],speed_kph:[120,130,null,140],throttle_pct:[0,40,null,80],
 brake_active:[true,false,null,false],gear:[3,3,4,4],rpm:[5000,5200,5300,5500]};
test("actual observations preserve zero, false, null and negative source time",()=>{
 assert.equal(sampleAt(samples,-.1).throttle_pct,0);
 assert.equal(sampleAt(samples,0).brake_active,false);
 assert.equal(sampleAt(samples,.25).speed_kph,null);
 assert.equal(sampleAt(samples,.3).time_s,.25);
 assert.equal(sampleAt(samples,1),null);
 assert.equal(sampleAt(samples,2.01),null);
 assert.equal(sampleAt(samples,-.11),null);
});
test("extent and playback stop at original boundaries",()=>{
 assert.deepEqual(observedExtent([{samples},{samples:{time_s:[1,3]}}]),[-.1,3]);
 assert.throws(()=>observedExtent([{samples:{time_s:[1,1]}}]));
 assert.throws(()=>observedExtent([]));
 assert.equal(advanceCursor(1,500,2,3),2);
 assert.equal(advanceCursor(1,500,10,3),3);
 assert.throws(()=>advanceCursor(1,-1,2,3));
});
test("primary filter is explicitly scoped to loaded rows and preserves reference list",()=>{
 const laps=[{driver_code:"AAA",driver_number:11,lap_number:1},{driver_code:"BBB",driver_number:22,lap_number:2}];
 assert.deepEqual(filteredCatalog(laps,"aaa L1"),[laps[0]]);
 assert.deepEqual(filteredCatalog(laps,"22"),[laps[1]]);
 assert.deepEqual(filteredCatalog(laps,"AAA L2"),[]);
 assert.equal(laps.length,2);
});
