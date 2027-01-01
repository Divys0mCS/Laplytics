/** Viewer display control only; never sends commands to or pauses the source. */
export const TERMINAL_STATES=new Set(["completed","stopped","failed"]);
export const VIEWER_IDLE_MS=12000;
export function retryDelay(attempt){
  return Number.isInteger(attempt)&&attempt>=0&&attempt<3?1000*2**attempt:null;
}
export class ViewerState {
  constructor(){this.clear();}
  clear(){this.latest=null;this.paused=false;}
  receive(frame){
    this.latest=frame;
    if(TERMINAL_STATES.has(frame.status))this.paused=false;
    return this.paused?null:frame;
  }
  pause(){
    if(!this.latest||TERMINAL_STATES.has(this.latest.status))return false;
    this.paused=true;return true;
  }
  resume(){this.paused=false;return this.latest;}
}
