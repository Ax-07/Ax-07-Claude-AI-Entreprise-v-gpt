import type {Clip,Doc} from './model.ts';
import {MAX_SELECTION,snap,type Edit} from './timeline.ts';

export type ClipClipboard={projectId:string;items:{trackId:string;clip:Clip}[]};
export function copyClips(projectId:string,doc:Doc,ids:string[]):ClipClipboard{
 const chosen=new Set(ids);
 if(!ids.length||ids.length>MAX_SELECTION||chosen.size!==ids.length)throw Error('Sélection invalide.');
 const items=doc.tracks.flatMap(t=>t.clips.filter(c=>chosen.has(c.id)).map(c=>({trackId:t.id,clip:structuredClone(c)})));
 if(items.length!==ids.length)throw Error('Clip introuvable.');
 return {projectId,items};
}
export function pasteClips(clipboard:ClipClipboard,projectId:string,doc:Doc,head:number,uid:()=>string):Extract<Edit,{kind:'paste'}>{
 if(clipboard.projectId!==projectId||!clipboard.items.length||clipboard.items.length>MAX_SELECTION)throw Error('Presse-papiers incompatible.');
 const origin=Math.min(...clipboard.items.map(i=>i.clip.start)),start=snap(doc,head);
 return {kind:'paste',items:clipboard.items.map(i=>({trackId:i.trackId,clip:{...structuredClone(i.clip),id:uid(),start:start+i.clip.start-origin}}))};
}
/** Dernière image, et non le bord exclusif de la timeline. */
export function lastFrame(end:number,step:number){return Math.max(0,Math.ceil(end/step)-1)*step;}
