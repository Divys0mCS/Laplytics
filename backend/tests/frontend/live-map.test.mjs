import test from "node:test";
import assert from "node:assert/strict";
import {projection, mapMarkers, validatedCircuit} from "../../app/web/live-map.mjs";
const circuit={session_key:42,mode:"fixture",source:"fixture:test",frame:"raw",name:"Circuit",points:[{x:-10,y:0},{x:10,y:20},{x:-10,y:0}]};
test("projection preserves aspect ratio and inverts Y",()=>{
  const p=projection(circuit.points,300,200,20);
  assert.deepEqual(p({x:0,y:10}),{x:150,y:100});
  assert.equal(p({x:10,y:20}).x-p({x:0,y:10}).x,80);
  assert.equal(p({x:0,y:10}).y-p({x:10,y:20}).y,80);
  assert.equal(projection([{x:1,y:1}],100,100),null);
});
test("unknown frame and source never appear on map",()=>{
  const state={source:circuit.source,manifest:{drivers:[{driver_number:1},{driver_number:2}]},
    get:id=>({observed_at:"t",channels:{frame:id===1?"raw":"unrelated",x:0,y:0}})};
  assert.equal(mapMarkers(state,circuit).length,1);
  assert.equal(mapMarkers({...state,source:"other"},circuit).length,0);
  assert.throws(()=>validatedCircuit({...circuit,mode:"provider"},42));
});
