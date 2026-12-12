import {validEffects,validCaption} from './effects.ts';
import {TICKS,MAX_TIME,ident,parseDoc,type Asset,type Clip,type Doc,type Track} from './model.ts';
export const trackLabels:Record<Track['type'],string>={video:'Vidéo',image:'Image',overlay:'Superposition',text:'Texte',subtitle:'Sous-titres',narration:'Narration',music:'Musique',audio:'Audio'};
const allowed:Partial<Record<Track['type'],Asset['kind'][]>>={video:['video','image'],image:['image'],overlay:['video','image'],audio:['audio'],narration:['audio'],music:['audio']};
export const compatible=(t:Track,a:Asset)=>allowed[t.type]?.includes(a.kind)===true;
export const frame=(d:Doc)=>Math.round(TICKS*d.settings.fps_den/d.settings.fps_num);
export const snap=(d:Doc,t:number)=>Math.max(0,Math.min(MAX_TIME,Math.round(t/frame(d))*frame(d)));
export const seconds=(t:number)=>String(Number((t/TICKS).toFixed(6)));
export function ticks(s:string){if(!/^\d+(?:[.,]\d{1,6})?$/.test(s.trim()))throw Error('Temps positif en secondes requis.');const n=Math.round(Number(s.replace(',','.'))*TICKS);if(!Number.isSafeInteger(n)||n>MAX_TIME)throw Error('Temps hors limites.');return n;}
export function findClip(d:Doc,id:string|null){for(const track of d.tracks){const clip=track.clips.find(c=>c.id===id);if(clip)return {track,clip};}return null;}
export const points=(d:Doc)=>[...new Set([0,...d.tracks.flatMap(t=>t.clips.flatMap(c=>[c.start,c.start+c.duration]))])].sort((a,b)=>a-b);
export function streamHref(id:string){if(!ident(id))throw Error('Média invalide.');return '/api/studio-edit/assets/'+id+'/stream';}
export function clipLabel(c:Clip,a:Map<string,Asset>){return c.asset_id===null?c.text??'Texte':a.get(c.asset_id)?.filename??'Média indisponible';}
type Op={kind:'track';type:Track['type'];id:string}|{kind:'toggle';id:string;field:'locked'|'muted'|'hidden'}|{kind:'insert';trackId:string;assetId:string;id:string;start:number}|{kind:'caption';id:string;trackId:string;start:number;duration:number;text:string}|{kind:'update';id:string;trackId:string;start:number;source_in:number;duration:number;text?:string;effects?:Record<string,number>}|{kind:'split';id:string;newId:string;position:number}|{kind:'delete';id:string}|{kind:'move-group';ids:string[];delta:number}|{kind:'delete-group';ids:string[]}|{kind:'paste';items:{trackId:string;clip:Clip}[]};
export type Edit=Op;
export const MAX_SELECTION=100;
function require(ok:unknown,msg:string):asserts ok {if(!ok)throw Error(msg);}
export const insertionDuration=(a:Asset,d:Doc)=>Math.floor((a.kind==='image'?5*TICKS:a.duration_ticks)/frame(d))*frame(d);
export function validateClip(t:Track,c:Clip,assets:Map<string,Asset>){
 const a=c.asset_id===null?null:assets.get(c.asset_id);
 require(c.asset_id===null?['text','subtitle'].includes(t.type):a&&compatible(t,a),'Média incompatible avec la piste.');
 require([c.start,c.source_in,c.duration].every(Number.isSafeInteger)&&c.start>=0&&c.source_in>=0&&c.duration>0&&c.start+c.duration<=MAX_TIME,'Temps du clip invalide.');
 require(!a||a.kind==='image'?c.source_in===0:c.source_in+c.duration<=a.duration_ticks,'Limite du média source dépassée.');
 require(c.asset_id===null?validCaption(c.text)&&c.effects===undefined:c.text===undefined&&validEffects(c.effects??{},c.duration,a?.kind),'Texte ou effets incompatibles / hors limites.');
 require(!t.clips.some(o=>o.id!==c.id&&c.start<o.start+o.duration&&o.start<c.start+c.duration),'Chevauchement sur cette piste.');
}
export function editDoc(base:Doc,assets:Map<string,Asset>,op:Edit):{document:Doc;selected:string|null}{
 require(!base.archived,'Projet archivé.');
 const d=structuredClone(base);let selected:string|null=null;
 const track=(id:string)=>{const t=d.tracks.find(t=>t.id===id);require(t,'Piste introuvable.');return t;};
 const unlocked=(t:Track)=>require(!t.locked,'Piste verrouillée.');
 const fresh=(id:string)=>require(ident(id)&&!d.tracks.some(t=>t.id===id||t.clips.some(c=>c.id===id)),'Identifiant invalide.');
 if(op.kind==='track'){
  fresh(op.id);require(Object.hasOwn(trackLabels,op.type)&&d.tracks.length<32,'Type ou nombre de pistes invalide.');
  d.tracks.push({id:op.id,type:op.type,name:trackLabels[op.type]+' '+(d.tracks.filter(t=>t.type===op.type).length+1),locked:false,muted:false,hidden:false,clips:[]});
 }else if(op.kind==='toggle'){
  require(['locked','muted','hidden'].includes(op.field),'État invalide.');const t=track(op.id);t[op.field]=!t[op.field];
 }else if(op.kind==='insert'){
  fresh(op.id);const t=track(op.trackId),a=assets.get(op.assetId);unlocked(t);require(a,'Média introuvable.');
  const c:Clip={id:op.id,asset_id:a.id,start:op.start,source_in:0,duration:insertionDuration(a,d)};
  validateClip(t,c,assets);if(!d.asset_ids.includes(a.id)){require(d.asset_ids.length<500,'Trop de médias.');d.asset_ids.push(a.id);}t.clips.push(c);selected=c.id;
 }else if(op.kind==='caption'){
  fresh(op.id);const t=track(op.trackId);unlocked(t);const c:Clip={id:op.id,asset_id:null,start:op.start,source_in:0,duration:op.duration,text:op.text};validateClip(t,c,assets);d.schema_version=2;t.clips.push(c);selected=c.id;
 }else if(op.kind==='paste'){
  require(op.items.length>0&&op.items.length<=MAX_SELECTION,'Presse-papiers hors limites.');
  for(const item of op.items){
   const t=track(item.trackId),c=structuredClone(item.clip);
   unlocked(t);fresh(c.id);require(t.clips.length<500,'Piste pleine.');
   validateClip(t,c,assets);
   if(c.asset_id!==null&&!d.asset_ids.includes(c.asset_id)){
    require(d.asset_ids.length<500,'Trop de médias.');d.asset_ids.push(c.asset_id);
   }
   if(c.asset_id===null||c.effects!==undefined)d.schema_version=2;
   t.clips.push(c);
  }
  selected=op.items[0].clip.id;
 }else if(op.kind==='move-group'||op.kind==='delete-group'){
  const ids=new Set(op.ids);
  require(ids.size>=2&&ids.size<=MAX_SELECTION&&ids.size===op.ids.length&&op.ids.every(ident),'Sélection multiple invalide.');
  const members=d.tracks.flatMap(t=>t.clips.filter(c=>ids.has(c.id)).map(c=>({track:t,clip:c})));
  require(members.length===ids.size,'Clip introuvable.');
  members.forEach(({track:t})=>unlocked(t));
  if(op.kind==='move-group')require(Number.isSafeInteger(op.delta)&&op.delta!==0&&op.delta%frame(d)===0,'Déplacement groupé hors grille.');
  // Retirer d'abord tous les membres : ils ne doivent pas entrer en collision
  // avec leur ancienne position. La validation se fait sur le clone uniquement.
  for(const t of d.tracks)t.clips=t.clips.filter(c=>!ids.has(c.id));
  if(op.kind==='move-group')for(const {track:t,clip:c} of members){
   const next={...c,start:c.start+op.delta};
   validateClip(t,next,assets);t.clips.push(next);
  }
  selected=op.kind==='move-group'?op.ids[0]:null;
 }else{
  const found=findClip(d,op.id);require(found,'Clip introuvable.');const {track:t,clip:c}=found;unlocked(t);
  if(op.kind==='delete'){t.clips=t.clips.filter(x=>x.id!==c.id);}
  else if(op.kind==='update'){
   const dest=track(op.trackId);unlocked(dest);const next={...c,start:op.start,source_in:op.source_in,duration:op.duration};if(op.text!==undefined){require(c.asset_id===null,'Clip texte requis.');next.text=op.text;}
   if(op.effects!==undefined){require(c.asset_id!==null,'Effets interdits sur le texte.');if(Object.keys(op.effects).length){next.effects={...op.effects};d.schema_version=2;}else delete next.effects;}
   validateClip(dest,next,assets);
   t.clips=t.clips.filter(x=>x.id!==c.id);dest.clips.push(next);selected=c.id;
  }else if(op.kind==='split'){
   fresh(op.newId);const delta=op.position-c.start;require(delta>0&&delta<c.duration,'Place la tête à l’intérieur du clip.');
   require(!['audio_in','audio_out','video_in','video_out'].some(k=>c.effects?.[k]),'Retire les fondus avant de scinder.');
   const a=c.asset_id===null?null:assets.get(c.asset_id);
   const left={...c,duration:delta},right={...c,id:op.newId,start:op.position,duration:c.duration-delta,source_in:c.asset_id===null||a?.kind==='image'?0:c.source_in+delta};
   t.clips=t.clips.filter(x=>x.id!==c.id);validateClip(t,left,assets);t.clips.push(left);validateClip(t,right,assets);t.clips.push(right);selected=right.id;
  }else throw Error('Commande inconnue.');
 }
 require(parseDoc(d),'Document invalide ou limite dépassée.');return {document:d,selected};
}
