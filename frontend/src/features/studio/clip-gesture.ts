import {MAX_TIME,type Asset,type Clip,type Doc,type Track} from './model.ts';
import {frame,validateClip,type Edit} from './timeline.ts';

export type GestureMode='move'|'left'|'right';
export type GesturePreview={op:Extract<Edit,{kind:'update'}>;guide:number|null;error:string;changed:boolean};
export const MAGNET_PX=8;

/** Un geste propose uniquement des valeurs ; la sauvegarde reste dans editDoc + CAS. */
export function gesturePreview(doc:Doc,assets:Map<string,Asset>,clip:Clip,source:Track,target:Track,
 mode:GestureMode,deltaTicks:number,scale:number,head:number,magnet:boolean):GesturePreview{
 const step=frame(doc),end=clip.start+clip.duration;
 const asset=clip.asset_id===null?null:assets.get(clip.asset_id);
 const timed=!!asset&&asset.kind!=='image';
 let low=-clip.start,high=MAX_TIME-end;
 if(mode==='left'){low=Math.max(low,timed?-clip.source_in:low);high=clip.duration-step;}
 if(mode==='right'){low=step-clip.duration;high=Math.min(high,timed?asset.duration_ticks-clip.source_in-clip.duration:high);}
 const min=Math.ceil(low/step)*step,max=Math.floor(high/step)*step;
 const clamp=(v:number)=>Math.max(min,Math.min(max,Math.round(v/step)*step));
 let delta=min<=max?clamp(deltaTicks):0,guide:number|null=null;
 if(magnet&&scale>0&&min<=max){
  const anchors=mode==='left'?[clip.start]:mode==='right'?[end]:[clip.start,end];
  const points=[head,0,...target.clips.filter(c=>c.id!==clip.id).flatMap(c=>[c.start,c.start+c.duration])];
  let best=MAGNET_PX+1;
  for(const anchor of anchors)for(const point of points){
   const distance=Math.abs(point-(anchor+deltaTicks))*scale;
   const candidate=point-anchor;
   // Ne pas casser la grille relative, ni franchir les limites de la source.
   if(distance<=MAGNET_PX&&distance<best&&candidate>=min&&candidate<=max&&candidate%step===0){
    best=distance;guide=point;delta=candidate;
   }
  }
 }
 const op:GesturePreview['op']={kind:'update',id:clip.id,trackId:mode==='move'?target.id:source.id,
  start:mode==='right'?clip.start:clip.start+delta,
  source_in:mode==='left'&&timed?clip.source_in+delta:clip.source_in,
  duration:mode==='left'?clip.duration-delta:mode==='right'?clip.duration+delta:clip.duration};
 let error='';
 try{
  if(doc.archived||source.locked||(mode==='move'?target:source).locked)throw Error('Piste verrouillée ou projet archivé.');
  if(min>max)throw Error('Durée hors grille de montage.');
  const dest=mode==='move'?target:source;
  if(dest.id!==source.id&&dest.clips.length>=500)throw Error('Piste pleine.');
  validateClip(dest,{...clip,start:op.start,source_in:op.source_in,duration:op.duration},assets);
 }catch(e){error=e instanceof Error?e.message:'Geste invalide.';}
 return {op,guide,error,changed:op.trackId!==source.id||op.start!==clip.start||op.duration!==clip.duration||op.source_in!==clip.source_in};
}
