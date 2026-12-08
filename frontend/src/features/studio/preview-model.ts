import type {Asset,Clip,Doc,Track} from './model.ts';
import {TICKS} from './model.ts';
export type Media={asset:Asset;clip:Clip;track:Track};
export function activeMedia(doc:Doc,assets:Map<string,Asset>,t:number){
 const visual:Media[]=[],audio:Media[]=[],captions:{track:Track;clip:Clip}[]=[],missing:string[]=[];
 for(const track of doc.tracks){
  if(track.hidden)continue;
  for(const clip of track.clips){
   if(t<clip.start||t>=clip.start+clip.duration)continue;
   if(clip.asset_id===null){captions.push({track,clip});continue;}
   const asset=assets.get(clip.asset_id);if(!asset){missing.push(clip.asset_id);continue;}
   if(asset.kind==='audio'){if(!track.muted)audio.push({asset,clip,track});}
   else visual.push({asset,clip,track});
  }
 }
 return {visual:visual.at(-1),audio:audio.slice(0,6),captions,missing,truncated:audio.length>6,visualCount:visual.length};
}
export const sourceTime=(c:Clip,t:number)=>(c.source_in+t-c.start)/TICKS;
export function monitorSize(w:number,h:number){const scale=Math.min(1,960/Math.max(w,h));return {width:Math.max(1,Math.round(w*scale)),height:Math.max(1,Math.round(h*scale))};}
