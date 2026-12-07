import {DEFAULTS,FADE_KEYS,textTrack} from "./effects.js";
/* Commandes pures : seules les révisions validées par le serveur sont affichées. */
export const TICKS = 240000;
export const MAX_TIME = 21600*TICKS;
export const labels = {video:"Vidéo",image:"Image",overlay:"Superposition",audio:"Audio",narration:"Narration",music:"Musique",text:"Texte",subtitle:"Sous-titres"};
const allowed = {video:["video","image"],image:["image"],overlay:["video","image"],audio:["audio"],narration:["audio"],music:["audio"]};
function require(ok,msg){if(!ok)throw Error(msg);}
export function uid(){return crypto.randomUUID().replaceAll("-","");}
export function frame(doc){return Math.round(TICKS*doc.settings.fps_den/doc.settings.fps_num);}
export function seconds(ticks){return String(Number((ticks/TICKS).toFixed(6)));}
export function ticks(value){require(String(value).trim()!=="","Temps requis");const n=Number(value);require(Number.isFinite(n)&&n>=0&&n<=21600,"Temps hors limites");return Math.round(n*TICKS);}
export function snap(doc,time){const f=frame(doc);return Math.max(0,Math.min(MAX_TIME,Math.round(time/f)*f));}
export function compatible(track,asset){return Boolean(track&&asset&&allowed[track.type]?.includes(asset.kind));}
export function findClip(doc,id){for(const track of doc.tracks){const clip=track.clips.find(c=>c.id===id);if(clip)return {track,clip};}return null;}
export function trackById(doc,id){const t=doc.tracks.find(t=>t.id===id);require(t,"Piste introuvable");return t;}
function editable(t){require(!t.locked,"Piste verrouillée");}
function checkClip(t,c,a){
  require(c.asset_id===null?textTrack(t):compatible(t,a),"Média incompatible avec la piste");
  require([c.start,c.source_in,c.duration].every(Number.isSafeInteger)&&c.start>=0&&c.source_in>=0&&c.duration>0&&c.start+c.duration<=MAX_TIME,"Durée ou position invalide");
  require(c.asset_id===null||a.kind==="image"?c.source_in===0:c.source_in+c.duration<=a.duration_ticks,"Limite du média source dépassée");
  const e={...DEFAULTS,...c.effects};
  require(e.audio_in+e.audio_out<=c.duration&&e.video_in+e.video_out<=c.duration,"Fondus plus longs que le clip");
  require(!t.clips.some(other=>other.id!==c.id&&c.start<other.start+other.duration&&other.start<c.start+c.duration),"Chevauchement sur cette piste");
}
export function addTrack(doc,type){
  require((allowed[type]||["text","subtitle"].includes(type))&&doc.tracks.length<32,"Type ou nombre de pistes invalide");
  const t={id:uid(),type,name:labels[type]+" "+(doc.tracks.filter(t=>t.type===type).length+1),locked:false,muted:false,hidden:false,clips:[]};
  doc.tracks.push(t);return t.id;
}
export function toggleTrack(doc,id,key){require(["locked","muted","hidden"].includes(key),"État inconnu");const t=trackById(doc,id);t[key]=!t[key];}
export function insert(doc,assets,aid,tid,start){
  const a=assets.get(aid),t=trackById(doc,tid);editable(t);require(compatible(t,a),"Média incompatible avec la piste");
  const c={id:uid(),asset_id:aid,start,source_in:0,duration:a.kind==="image"?5*TICKS:a.duration_ticks};
  checkClip(t,c,a);
  if(!doc.asset_ids.includes(aid))doc.asset_ids.push(aid);
  t.clips.push(c);return c.id;
}
export function insertText(doc,tid,start,text,duration){
  const t=trackById(doc,tid);editable(t);require(textTrack(t),"Piste texte requise");
  const c={id:uid(),asset_id:null,start,source_in:0,duration,text};checkClip(t,c,null);
  doc.schema_version=2;t.clips.push(c);return c.id;
}
export function updateClip(doc,assets,id,tid,props){
  const found=findClip(doc,id);require(found,"Clip introuvable");const t=trackById(doc,tid);editable(found.track);editable(t);
  const c={...found.clip,...props};
  if(c.asset_id===null||Object.keys(c.effects||{}).length)doc.schema_version=2;
  if(c.effects&&!Object.keys(c.effects).length)delete c.effects;
  checkClip(t,c,assets.get(c.asset_id));
  found.track.clips=found.track.clips.filter(x=>x.id!==id);t.clips.push(c);return c.id;
}
export function splitClip(doc,assets,id,position){
  const found=findClip(doc,id);require(found,"Sélectionner un clip");const {track,clip}=found;editable(track);
  const delta=position-clip.start;require(delta>0&&delta<clip.duration,"La tête doit être à l’intérieur du clip");
  require(!FADE_KEYS.some(k=>clip.effects?.[k]),"Retirer les fondus avant de scinder ce clip");
  const a=assets.get(clip.asset_id);const left={...clip,duration:delta};
  const right={...clip,id:uid(),start:position,source_in:clip.asset_id===null||a.kind==="image"?0:clip.source_in+delta,duration:clip.duration-delta};
  track.clips=track.clips.filter(x=>x.id!==id);checkClip(track,left,a);track.clips.push(left);checkClip(track,right,a);track.clips.push(right);
  return right.id;
}
/* Coupe par un bord (poignées de la timeline, raccourcis [ et ]) : le bord est calé sur une image,
   borné par le média source, les clips voisins et une durée minimale d'une image. */
export function trimClip(doc,assets,id,edge,time){
  const found=findClip(doc,id);require(found,"Clip introuvable");const {track,clip}=found;editable(track);
  const a=assets.get(clip.asset_id),f=frame(doc),fixed=clip.asset_id===null||a?.kind==="image",end=clip.start+clip.duration;
  const others=track.clips.filter(x=>x.id!==id);let c;
  if(edge==="start"){
    const floor=Math.max(fixed?0:clip.start-clip.source_in,...others.map(x=>x.start+x.duration).filter(e=>e<=clip.start));
    const start=Math.max(floor,Math.min(end-f,snap(doc,time)));
    c={...clip,start,duration:end-start,source_in:fixed?0:clip.source_in+(start-clip.start)};
  }else if(edge==="end"){
    const ceil=Math.min(fixed?MAX_TIME:clip.start+a.duration_ticks-clip.source_in,...others.map(x=>x.start).filter(s=>s>=end));
    c={...clip,duration:Math.max(clip.start+f,Math.min(ceil,snap(doc,time)))-clip.start};
  }else throw Error("Bord inconnu");
  require(c.duration>0,"Clip trop court");
  checkClip(track,c,a);track.clips=track.clips.map(x=>x.id===id?c:x);return id;
}
export function deleteClip(doc,id){
  const found=findClip(doc,id);require(found,"Sélectionner un clip");editable(found.track);
  found.track.clips=found.track.clips.filter(x=>x.id!==id);return null;
}
/* Points de montage (débuts et fins de clips) pour la navigation ↑/↓ et l'aimantation. */
export function editPoints(doc,exclude=null){
  const s=new Set([0]);for(const t of doc.tracks)for(const c of t.clips)if(c.id!==exclude){s.add(c.start);s.add(c.start+c.duration);}
  return [...s].sort((x,y)=>x-y);
}
