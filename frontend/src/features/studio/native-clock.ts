/** Horloge de lecture muette, indépendante de React et du transport. */
export type PlaybackRequest={position:number;generation:number};
export function framePosition(head:number,step:number,total:number){
 return Math.max(0,Math.min(total-1,Math.round(head/step)));
}
export function elapsedPosition(origin:number,elapsedMs:number,fpsNum:number,fpsDen:number,total:number){
 return Math.max(0,Math.min(total-1,origin+Math.floor(Math.max(0,elapsedMs)*fpsNum/(1000*fpsDen))));
}
export class NativeClock{
 private generation=0;
 private origin=0;
 private started=0;
 private wanted=0;
 private running=false;
 private painted:number|null=null;
 skipped=0;
 count=0;
 private readonly total:number;
 private readonly fpsNum:number;
 private readonly fpsDen:number;
 constructor(total:number,fpsNum:number,fpsDen:number){this.total=total;this.fpsNum=fpsNum;this.fpsDen=fpsDen;}
 update(position:number,playing:boolean,now:number){
  position=Math.max(0,Math.min(this.total-1,position));
  if(playing!==this.running||!playing&&position!==this.wanted){
   this.generation++;
   this.wanted=position;
   this.origin=position;
   this.started=now;
   if(playing){this.skipped=0;this.count=0;}
  }
  this.running=playing;
 }
 next(now:number,audioPosition?:number):PlaybackRequest|null{
  const position=this.running?(audioPosition??elapsedPosition(this.origin,now-this.started,this.fpsNum,this.fpsDen,this.total)):this.wanted;
  return position===this.painted?null:{position,generation:this.generation};
 }
 accept(request:PlaybackRequest){
  if(request.generation!==this.generation||!this.running&&request.position!==this.wanted)return false;
  if(this.running){
   this.skipped+=Math.max(0,request.position-(this.count===0?this.origin-1:(this.painted??this.origin-1))-1);
   this.count++;
  }
  this.painted=request.position;
  return true;
 }
 get playing(){return this.running;}
 get ended(){return this.running&&this.painted===this.total-1;}
 invalidate(){this.generation++;this.painted=null;}
}
