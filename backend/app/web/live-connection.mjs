// Browser transport lifecycle. Buffered state/cursor belongs only to this
// unfiltered session. Backoff is bounded and terminal sessions never retry.
export function socketURL(base, sessionKey, cursor) {
  const url = new URL("/api/v1/live/sessions/"+sessionKey+"/ws",base);
  if(!["http:","https:"].includes(url.protocol))throw new Error("Unsupported page scheme");
  url.protocol=url.protocol==="https:"?"wss:":"ws:";
  if(cursor){url.searchParams.set("epoch",cursor.epoch);url.searchParams.set("after",String(cursor.sequence));}
  return url;
}

export class LiveConnection {
  constructor({state,base,createSocket=url=>new WebSocket(url),setTimer=(callback,ms)=>globalThis.setTimeout(callback,ms),
    clearTimer=handle=>globalThis.clearTimeout(handle),
    onChange=()=>{},onFrame=()=>{},maxRetries=5,connectTimeout=8000,heartbeatTimeout=25000}) {
    Object.assign(this,{state,base,createSocket,setTimer,clearTimer,onChange,onFrame,maxRetries,connectTimeout,heartbeatTimeout});
    this.socket=null;this.timer=null;this.active=false;this.attempt=0;
  }
  emit(label,kind){this.onChange({label,kind,active:this.active});}
  clear(){if(this.timer!==null){this.clearTimer(this.timer);this.timer=null;}}
  detach(){
    this.clear();const current=this.socket;this.socket=null;
    if(current)try{current.close();}catch{}
    this.state.interrupted();
  }
  stop(label="Disconnected",kind="idle"){
    this.active=false;this.detach();this.emit(label,kind);
  }
  start(){
    if(this.active)return;
    this.active=true;this.attempt=0;this.open();
  }
  retry(){
    if(!this.active)return;
    this.detach();
    if(this.attempt>=this.maxRetries){this.stop("Reconnect limit reached · data frozen","error");return;}
    const delay=Math.min(8000,500*2**this.attempt);
    this.attempt+=1;this.emit("Reconnecting ("+this.attempt+"/"+this.maxRetries+") · data frozen","retry");
    this.timer=this.setTimer(()=>{this.timer=null;if(this.active)this.open();},delay);
  }
  deadline(current,ms){
    this.clear();this.timer=this.setTimer(()=>{
      this.timer=null;if(this.socket===current&&this.active)this.retry();
    },ms);
  }
  open(){
    this.emit(this.attempt?"Reconnecting…":"Connecting…","retry");
    let current;
    try{ current=this.createSocket(socketURL(this.base,this.state.sessionKey,this.state.cursor)); }
    catch{this.retry();return;}
    this.socket=current;this.deadline(current,this.connectTimeout);
    current.onopen=()=>{
      if(this.socket!==current)return;
      this.emit("Synchronizing…","retry");this.deadline(current,this.heartbeatTimeout);
    };
    current.onmessage=event=>{
      if(this.socket!==current)return;
      let frame;
      try{
        if(typeof event.data!=="string"||event.data.length>1_000_000)throw new Error("Invalid message");
        frame=JSON.parse(event.data);this.state.apply(frame);
      }catch{
        // A sequence gap needs an authoritative snapshot; do not attempt to
        // resume from potentially invalid state. Retry still has a hard cap.
        this.state.reset();this.onFrame();this.retry();return;
      }
      this.onFrame();
      if(frame.type!=="resume"&&this.state.resumeHead===null&&["completed","failed"].includes(this.state.status)){
        this.stop(this.state.status==="completed"?"Replay complete":"Replay failed",
          this.state.status==="completed"?"complete":"error");return;
      }
      this.emit(this.state.resumeHead===null?"Connected":"Resynchronizing…",this.state.resumeHead===null?"connected":"retry");
      this.deadline(current,this.heartbeatTimeout);
    };
    current.onerror=()=>{if(this.socket===current)this.retry();};
    current.onclose=()=>{if(this.socket===current)this.retry();};
  }
}
