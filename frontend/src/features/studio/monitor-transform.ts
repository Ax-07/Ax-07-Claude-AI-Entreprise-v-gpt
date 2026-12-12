import type {Asset,Clip,Doc,Track} from './model.ts';
import {defaults} from './effects.ts';
export type Visual={asset:Asset;clip:Clip;track:Track};
export type Transform={x:number;y:number;scale:number;rotation:number};
export const transform=(c:Clip):Transform=>({x:c.effects?.x??0,y:c.effects?.y??0,scale:c.effects?.scale??100,rotation:c.effects?.rotation??0});
export function visuals(doc:Doc,assets:Map<string,Asset>,head:number):Visual[]{
 return doc.tracks.flatMap(track=>track.hidden?[]:track.clips.flatMap(clip=>{
  const asset=clip.asset_id&&assets.get(clip.asset_id);
  return asset&&asset.kind!=='audio'&&head>=clip.start&&head<clip.start+clip.duration?[{asset,clip,track}]:[];
 }));
}
export function geometry(w:number,h:number,asset:Asset,t:Transform){
 const aw=asset.width||w,ah=asset.height||h,rot=t.rotation===90||t.rotation===270;
 const k=Math.min(w/(rot?ah:aw),h/(rot?aw:ah))*t.scale/100;
 const dw=aw*k,dh=ah*k,cx=w*(.5+t.x/100),cy=h*(.5+t.y/100);
 return {cx,cy,dw,dh,width:rot?dh:dw,height:rot?dw:dh};
}
const clamp=(v:number,lo:number,hi:number)=>Math.max(lo,Math.min(hi,Math.round(v)));
export function moveTransform(t:Transform,dx:number,dy:number,w:number,h:number):Transform{
 return {...t,x:clamp(t.x+dx/w*100,-100,100),y:clamp(t.y+dy/h*100,-100,100)};
}
export function scaleTransform(t:Transform,cx:number,cy:number,sx:number,sy:number,x:number,y:number):Transform{
 const before=Math.hypot(sx-cx,sy-cy);
 return {...t,scale:before>0?clamp(t.scale*Math.hypot(x-cx,y-cy)/before,25,200):t.scale};
}
export function rotationTransform(t:Transform,cx:number,cy:number,sx:number,sy:number,x:number,y:number):Transform{
 const angle=(Math.atan2(y-cy,x-cx)-Math.atan2(sy-cy,sx-cx))*180/Math.PI;
 return {...t,rotation:((Math.round((t.rotation+angle)/90)*90)%360+360)%360};
}
export function transformedEffects(clip:Clip,t:Transform){
 const result={...clip.effects,...t};
 for(const k of Object.keys(t) as (keyof Transform)[])if(result[k]===defaults[k])delete result[k];
 return result;
}
