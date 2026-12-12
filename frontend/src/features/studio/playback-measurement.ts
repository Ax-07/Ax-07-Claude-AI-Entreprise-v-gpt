/** Mesures locales et bornées : appels canvas, pas présentation physique. */
const LIMIT=20000;
export function latency(values:number[]){
 if(!values.length)return null;
 const sorted=[...values].sort((a,b)=>a-b),n=sorted.length;
 const round=(v:number)=>Math.round(v*1000)/1000;
 return {samples:n,median_ms:round((sorted[Math.floor((n-1)/2)]+sorted[Math.floor(n/2)])/2),p95_ms:round(sorted[Math.ceil(.95*n)-1]),max_ms:round(sorted[n-1])};
}
type FrameSample={position:number;httpMs:number;paintMs:number;audioPosition?:number};
export class PlaybackMeasurement{
 private readonly started:number;
 private readonly origin:number;
 private last:number;
 private count=0;
 private skipped=0;
 private http:number[]=[];
 private paint:number[]=[];
 private total:number[]=[];
 private lagMin:number|null=null;
 private lagMax:number|null=null;
 constructor(origin:number,alreadyPainted:boolean,now:number){
  this.started=now;this.origin=origin;this.last=origin-(alreadyPainted?0:1);
 }
 record(s:FrameSample){
  if(s.position<=this.last)return;
  this.skipped+=s.position-this.last-1;this.last=s.position;this.count++;
  if(this.http.length<LIMIT){this.http.push(s.httpMs);this.paint.push(s.paintMs);this.total.push(s.httpMs+s.paintMs);}
  if(s.audioPosition!==undefined){
   const lag=s.audioPosition-s.position;
   this.lagMin=this.lagMin===null?lag:Math.min(this.lagMin,lag);
   this.lagMax=this.lagMax===null?lag:Math.max(this.lagMax,lag);
  }
 }
 finish(now:number,reason:'end'|'pause'|'error'){
  const elapsed=Math.max(1,now-this.started);
  return {reason,origin_frame:this.origin,last_frame:Math.max(this.origin,this.last),elapsed_ms:Math.round(elapsed),
   newly_drawn_frames:this.count,skipped_frames:this.skipped,canvas_updates_per_second:Math.round(this.count*10000/elapsed)/10,
   http:latency(this.http),canvas:latency(this.paint),request_plus_canvas:latency(this.total),
   audio_render_lag_min_frames:this.lagMin,audio_render_lag_max_frames:this.lagMax};
 }
}
export type PlaybackReport=ReturnType<PlaybackMeasurement['finish']>;
export class ScrubMeasurement{
 private pending:{position:number;at:number}|null=null;
 private values:number[]=[];
 release(position:number,painted:number|null,now:number){
  this.pending=null;
  if(position===painted)this.add(0);
  else this.pending={position,at:now};
 }
 painted(position:number,now:number){
  if(this.pending?.position!==position)return false;
  this.add(Math.max(0,now-this.pending.at));this.pending=null;return true;
 }
 cancel(){this.pending=null;}
 private add(value:number){if(this.values.length<200)this.values.push(value);}
 report(){return latency(this.values);}
 reset(){this.pending=null;this.values=[];}
}
