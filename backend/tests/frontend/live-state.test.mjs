import test from "node:test";
import assert from "node:assert/strict";
import {LiveState} from "../../app/web/live-state.mjs";
export const epoch = "00000000-0000-4000-8000-000000000001";
export const source = "fixture:test";
export const stamp = "2026-01-01T00:00:00Z";
export const manifest = {session:{source,session_key:1,name:"Practice",starts_at:stamp,ends_at:"2026-01-01T00:01:00Z"},drivers:[{driver_number:11,name:"Alpha"}]};
export function frame(type,sequence,rest={}) { return {version:1,mode:"fixture",source,session_key:1,cursor:{epoch,sequence},type,...rest}; }
export function obs(sequence, time=sequence, overrides={}) {
  return frame("observation",sequence,{observation:{schema_version:1,source,session_key:1,driver_number:11,
    observed_at:new Date(Date.parse(stamp)+time*1000).toISOString(),received_at:stamp,
    channels:{kind:"car_data",speed_kph:0,throttle_pct:0,brake_active:false,gear:0},...overrides}});
}
export function fresh(limit) { const s=new LiveState(1,limit);s.apply(frame("snapshot",0,{manifest,status:"running",observations:[]}));return s; }

test("snapshot, zero/false, bounded history and late observations",()=>{
  const s=fresh(2);
  s.apply(obs(1,1)); s.apply(obs(2,3)); s.apply(obs(3,2)); s.apply(obs(4,4));
  assert.equal(s.get(11,"car_data").channels.brake_active,false);
  assert.equal(s.get(11,"car_data").channels.speed_kph,0);
  assert.equal(s.samples(11,"car_data").length,2);
  assert.equal(s.cursor.sequence,4);
});
test("resume barriers and heartbeat never incorrectly acknowledge",()=>{
  const s=fresh();
  s.apply(obs(1));s.apply(frame("heartbeat",8));
  assert.equal(s.cursor.sequence,1);
  s.apply(frame("resume",3,{after:1,status:"running"}));s.apply(obs(2));s.apply(obs(3));
  s.apply(frame("status",3,{status:"completed"}));assert.equal(s.status,"completed");
  s.apply(frame("snapshot",0,{manifest,status:"idle",observations:[]}));
  assert.equal(s.samples(11,"car_data").length,0);
});
test("invalid frames leave acknowledged cursor unchanged",()=>{
  const s=fresh();
  for(const bad of [obs(2),obs(1,1,{driver_number:22}),obs(1,1,{channels:{kind:"car_data",throttle_pct:101}}),frame("heartbeat",2,{mode:"provider"})]) {
    assert.throws(()=>s.apply(bad));assert.equal(s.cursor.sequence,0);
  }
  assert.throws(()=>s.apply(frame("snapshot",1,{manifest,status:"running",observations:[obs(1),obs(1)]})));
  assert.equal(s.cursor.sequence,0);
});
