import test from "node:test";
import assert from "node:assert/strict";
import {LiveState} from "../../app/web/live-state.mjs";
import {LiveConnection,socketURL} from "../../app/web/live-connection.mjs";
const epoch="00000000-0000-4000-8000-000000000001",source="fixture:test",stamp="2026-01-01T00:00:00Z";
const make=(type,sequence,rest={})=>({type,version:1,mode:"fixture",session_key:1,source,cursor:{epoch,sequence},...rest});
const snapshot=(status="running")=>make("snapshot",0,{status,manifest:{session:{session_key:1,source,name:"Fixture",starts_at:stamp,ends_at:"2026-01-01T00:01:00Z"},drivers:[{driver_number:11,name:"Alpha"}]},observations:[]});
function setup(maxRetries=2){
  const sockets=[], timers=new Map(), events=[];let next=0;
  const state=new LiveState(1);
  const client=new LiveConnection({state,base:"http://localhost:8000/live.html",maxRetries,
    createSocket:url=>{const s={url,close(){this.closed=true;}};sockets.push(s);return s;},
    setTimer:(cb,ms)=>{const n=++next;timers.set(n,{cb,ms});return n;},clearTimer:n=>timers.delete(n),
    onChange:e=>events.push(e)});
  const fire=()=>{const [id,t]=timers.entries().next().value;timers.delete(id);t.cb();return t.ms;};
  const send=(s,f)=>s.onmessage({data:JSON.stringify(f)});
  return {client,state,sockets,timers,events,send,fire};
}
test("same-origin websocket scheme and cursor",()=>{
  const url=socketURL("https://example.test/live.html",42,{epoch,sequence:10});
  assert.equal(url.protocol,"wss:");assert.equal(url.pathname,"/api/v1/live/sessions/42/ws");assert.equal(url.searchParams.get("after"),"10");
});
test("unexpected close resumes from acknowledged cursor; completed replay stops",()=>{
  const {client,state,sockets,timers,events,send,fire}=setup();
  client.start();const a=sockets[0];a.onopen();send(a,snapshot());
  send(a,make("heartbeat",10));a.onclose();assert.equal(fire(),500);
  const b=sockets[1];assert.equal(b.url.searchParams.get("after"),"0");assert.equal(b.url.searchParams.get("epoch"),epoch);
  b.onopen();send(b,make("resume",0,{after:0,status:"completed"}));assert.equal(client.active,true);
  send(b,make("status",0,{status:"completed"}));assert.equal(client.active,false);
  assert.equal(timers.size,0);assert.equal(state.status,"completed");assert.equal(events.at(-1).label,"Replay complete");
});
test("watchdog and backoff capped; stale callbacks ignored",()=>{
  const {client,sockets,timers,events,fire}=setup();
  client.start();assert.equal(fire(),8000);assert.equal(fire(),500);
  sockets[0].onclose();assert.equal(sockets.length,2);
  sockets[1].onopen();assert.equal(fire(),25000);assert.equal(fire(),1000);
  sockets[2].onerror();assert.equal(client.active,false);assert.equal(timers.size,0);
  assert.match(events.at(-1).label,/limit/);
});
test("manual disconnect cancels queued reconnect; invalid protocol resets cursor",()=>{
  const {client,state,sockets,timers,send,fire}=setup();
  client.start();send(sockets[0],snapshot());send(sockets[0],make("invalid",1));
  assert.equal(state.cursor,null);fire();assert.equal(sockets[1].url.searchParams.has("after"),false);
  sockets[1].onclose();client.stop();assert.equal(timers.size,0);assert.equal(client.active,false);
});
