import {TICKS,MAX_TIME,frame,seconds,ticks,snap} from "./commands.js";
export function timecode(t){const ms=Math.floor(t*1000/TICKS);const pad=(n,w=2)=>String(n).padStart(w,"0");return pad(Math.floor(ms/3600000))+":"+pad(Math.floor(ms/60000)%60)+":"+pad(Math.floor(ms/1000)%60)+"."+pad(ms%1000,3);}
export class Playhead{
  constructor(change){this.value=0;this.change=change;}
  set(value){this.value=Math.max(0,Math.min(MAX_TIME,Math.round(value)));this.change();}
  step(doc,direction){this.set(snap(doc,this.value)+direction*frame(doc));}
  fromSeconds(value){this.set(ticks(value));}
  render(el){el("time").value=seconds(this.value);el("timecode").textContent=timecode(this.value);}
}
