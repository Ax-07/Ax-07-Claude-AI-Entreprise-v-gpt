import {MAX_TIME,type Asset,type Doc,type Track} from './model.ts';
import {frame,insertionDuration,validateClip} from './timeline.ts';
import {MAGNET_PX} from './clip-gesture.ts';

export const MEDIA_DRAG_TYPE='application/x-commandhq-studio-media';
export type MediaDrag={assetId:string;projectId:string;revision:number;token:string};
export type DropPreview={trackId:string;assetId:string;start:number;duration:number;guide:number|null;error:string};
export function matchesMediaDrag(payload:string,drag:MediaDrag|null,projectId:string,revision:number):boolean{
 return !!drag&&drag.projectId===projectId&&drag.revision===revision&&payload===drag.token;
}
/** Proposer une insertion sans modifier le projet ni charger de fichiers externes. */
export function mediaDropPreview(doc:Doc,assets:Map<string,Asset>,assetId:string,track:Track,rawStart:number,scale:number,head:number,magnet:boolean):DropPreview|null{
 const a=assets.get(assetId);
 if(!a||!Number.isFinite(rawStart)||!Number.isFinite(scale)||scale<=0)return null;
 const duration=insertionDuration(a,doc),step=frame(doc),max=Math.floor((MAX_TIME-duration)/step)*step;
 let start=Math.max(0,Math.min(max,Math.round(rawStart/step)*step)),guide:number|null=null,best=MAGNET_PX+1;
 if(magnet&&max>=0){
  for(const point of [0,head,...track.clips.flatMap(c=>[c.start,c.start+c.duration])]){
   for(const offset of [0,duration]){
    const candidate=point-offset,dist=Math.abs(candidate-rawStart)*scale;
    if(candidate>=0&&candidate<=max&&candidate%step===0&&dist<=MAGNET_PX&&dist<best){
     start=candidate;guide=point;best=dist;
    }
   }
  }
 }
 let error='';
 try{
  if(doc.archived||track.locked)throw Error('Piste verrouillée ou projet archivé.');
  if(track.clips.length>=500)throw Error('Piste pleine.');
  if(!doc.asset_ids.includes(assetId)&&doc.asset_ids.length>=500)throw Error('Trop de médias.');
  if(max<0)throw Error('Durée hors limites.');
  validateClip(track,{id:'',asset_id:assetId,start,source_in:0,duration},assets);
 }catch(e){error=e instanceof Error?e.message:'Insertion invalide.';}
 return {trackId:track.id,assetId,start,duration,guide,error};
}
