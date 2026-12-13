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
 const aw=asset.width||w,ah=asset.height||h;
 const a=t.rotation*Math.PI/180,c=Math.abs(Math.cos(a))<1e-12?0:Math.abs(Math.cos(a)),s=Math.abs(Math.sin(a))<1e-12?0:Math.abs(Math.sin(a));
 const bw=aw*c+ah*s,bh=aw*s+ah*c;
 const k=Math.min(w/bw,h/bh)*t.scale/100;
 const dw=aw*k,dh=ah*k,cx=w*(.5+t.x/100),cy=h*(.5+t.y/100);
 return {cx,cy,dw,dh,width:bw*k,height:bh*k};
}
const clamp=(v:number,lo:number,hi:number)=>Math.max(lo,Math.min(hi,Math.round(v)));
export function moveTransform(t:Transform,dx:number,dy:number,w:number,h:number):Transform{
 return {...t,x:clamp(t.x+dx/w*100,-100,100),y:clamp(t.y+dy/h*100,-100,100)};
}
export function scaleTransform(t:Transform,cx:number,cy:number,sx:number,sy:number,x:number,y:number):Transform{
 const before=Math.hypot(sx-cx,sy-cy);
 return {...t,scale:before>0?clamp(t.scale*Math.hypot(x-cx,y-cy)/before,25,200):t.scale};
}
export function rotationTransform(t:Transform,cx:number,cy:number,sx:number,sy:number,x:number,y:number,snap=false):Transform{
 if(Math.hypot(x-cx,y-cy)<1)return t;
 const angle=(Math.atan2(y-cy,x-cx)-Math.atan2(sy-cy,sx-cx))*180/Math.PI;
 const step=snap?15:1;
 return {...t,rotation:((Math.round((t.rotation+angle)/step)*step)%360+360)%360};
}
export function transformedEffects(clip:Clip,t:Transform){
 const result={...clip.effects,...t};
 for(const k of Object.keys(t) as (keyof Transform)[])if(result[k]===defaults[k])delete result[k];
 return result;
}

/** Même seuil écran que StudioTimelineEdit.qml : 9 pixels, bords et centre. */
export function snapAxis(raw:number,extent:number,frame:number,viewport:number,bypass=false){
 const free=clamp(raw,-100,100);
 if(bypass||viewport<=0||frame<=0)return {value:free,guide:-1};
 const targets=[(extent/frame-1)*50,0,(1-extent/frame)*50];
 let value=free,guide=-1,distance=9;
 // Prefer the center when edges coincide with it (full-frame media).
 for(const i of [1,0,2]){const target=targets[i],gap=Math.abs(raw-target)*viewport/100;if(target>=-100&&target<=100&&gap<distance){distance=gap;value=clamp(target,-100,100);guide=i;}}
 return {value,guide};
}

/** Only changes to source identity or source time invalidate browser decoders. */
export function visualMediaKey(items:Visual[],head:number){
 return JSON.stringify(items.map(i=>[i.clip.id,i.asset.id,i.asset.sha256,i.asset.kind,i.asset.kind==='video'?i.clip.source_in+head-i.clip.start:0]));
}

/** Eight handles, with opposite corners sharing the correct diagonal. */
export function resizeCursor(x:number,y:number,rotation=0):'ew-resize'|'ns-resize'|'nwse-resize'|'nesw-resize'{
 const a=Math.atan2(y,x)*180/Math.PI+rotation;
 const sector=((Math.round(a/45)%4)+4)%4;
 return (['ew-resize','nwse-resize','ns-resize','nesw-resize'] as const)[sector];
}
