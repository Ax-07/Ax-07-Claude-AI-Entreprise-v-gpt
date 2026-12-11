import {MAX_TIME,type Asset,type Clip,type Doc,type Track} from './model.ts';
import {MAX_SELECTION,frame,validateClip,type Edit} from './timeline.ts';
import {MAGNET_PX} from './clip-gesture.ts';

export type GroupPreview={op:Extract<Edit,{kind:'move-group'}>;items:{clip:Clip;trackId:string;start:number}[];guide:number|null;error:string;changed:boolean};
export function selectClips(current:string[],id:string,extend:boolean):string[]{
 if(!extend)return current.includes(id)?current:[id];
 if(current.includes(id))return current.filter(x=>x!==id);
 return current.length<MAX_SELECTION?[...current,id]:current;
}
export function groupPreview(doc:Doc,assets:Map<string,Asset>,ids:string[],deltaTicks:number,scale:number,head:number,magnet:boolean):GroupPreview{
 const chosen=new Set(ids),members=doc.tracks.flatMap(t=>t.clips.filter(c=>chosen.has(c.id)).map(c=>({track:t,clip:c})));
 const step=frame(doc);
 const min=Math.ceil(-Math.min(...members.map(({clip:c})=>c.start))/step)*step;
 const max=Math.floor((MAX_TIME-Math.max(...members.map(({clip:c})=>c.start+c.duration)))/step)*step;
 let delta=members.length?Math.max(min,Math.min(max,Math.round(deltaTicks/step)*step)):0;
 let guide:number|null=null,best=MAGNET_PX+1;
 const others=new Map<string,Track>(doc.tracks.map(t=>[t.id,{...t,clips:t.clips.filter(c=>!chosen.has(c.id))}]));
 if(magnet&&scale>0)for(const {track,clip} of members){
  const points=[head,0,...others.get(track.id)!.clips.flatMap(c=>[c.start,c.start+c.duration])];
  for(const edge of [clip.start,clip.start+clip.duration])for(const point of points){
   const candidate=point-edge,dist=Math.abs(candidate-deltaTicks)*scale;
   if(dist<=MAGNET_PX&&dist<best&&candidate>=min&&candidate<=max&&candidate%step===0){
    delta=candidate;guide=point;best=dist;
   }
  }
 }
 let error='';
 try{
  if(chosen.size<2||chosen.size>MAX_SELECTION||chosen.size!==ids.length||members.length!==ids.length)throw Error('Sélection multiple invalide.');
  if(doc.archived||members.some(({track:t})=>t.locked))throw Error('Piste verrouillée ou projet archivé.');
  for(const {track,clip} of members)validateClip(others.get(track.id)!,{...clip,start:clip.start+delta},assets);
 }catch(e){error=e instanceof Error?e.message:'Déplacement invalide.';}
 if(delta===0)delta=0; // normaliser -0 à la borne gauche
 return {op:{kind:'move-group',ids:[...ids],delta},items:members.map(({track,clip})=>({clip,trackId:track.id,start:clip.start+delta})),guide,error,changed:delta!==0};
}
