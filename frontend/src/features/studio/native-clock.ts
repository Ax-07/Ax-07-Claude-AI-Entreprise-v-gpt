/** Horloge de lecture et scrubbing, indépendante de React et du transport. */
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
 private dragging=false;
 private direction=0;
 private painted:number|null=null;
 skipped=0;
 count=0;
 private readonly total:number;
 private readonly fpsNum:number;
 private readonly fpsDen:number;
 constructor(total:number,fpsNum:number,fpsDen:number){this.total=total;this.fpsNum=fpsNum;this.fpsDen=fpsDen;}
 update(position:number,playing:boolean,now:number,scrubbing=false){
  position=Math.max(0,Math.min(this.total-1,position));
  const dragging=!playing&&scrubbing;
  const delta=Math.sign(position-this.wanted);
  const reversal=dragging&&this.dragging&&delta!==0&&this.direction!==0&&delta!==this.direction;
  const transition=playing!==this.running||dragging!==this.dragging;
  if(transition||reversal||!playing&&!dragging&&position!==this.wanted){
   this.generation++;
   this.origin=position;
   this.started=now;
   if(playing){this.skipped=0;this.count=0;}
  }
  // Pendant le geste, conserver la génération tant que le sens ne change pas.
  // Une image intermédiaire peut être peinte, sans déplacer la tête utilisateur.
  if(!playing)this.wanted=position;
  if(dragging){if(transition)this.direction=0;if(delta)this.direction=delta;}
  else this.direction=0;
  this.running=playing;
  this.dragging=dragging;
 }
 next(now:number,audioPosition?:number):PlaybackRequest|null{
  const position=this.running?(audioPosition??elapsedPosition(this.origin,now-this.started,this.fpsNum,this.fpsDen,this.total)):this.wanted;
  return position===this.painted?null:{position,generation:this.generation};
 }
 accept(request:PlaybackRequest){
  if(request.generation!==this.generation||!this.running&&!this.dragging&&request.position!==this.wanted)return false;
  if(this.running){
   this.skipped+=Math.max(0,request.position-(this.count===0?(this.painted===this.origin?this.origin:this.origin-1):(this.painted??this.origin-1))-1);
   this.count++;
  }
  this.painted=request.position;
  return true;
 }
 get playing(){return this.running;}
 get ended(){return this.running&&this.painted===this.total-1;}
 invalidate(){this.generation++;this.painted=null;}
}
