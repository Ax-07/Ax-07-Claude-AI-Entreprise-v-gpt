import type {Asset,Clip} from './model.ts';
export const defaults={volume:100,gain_db:0,audio_in:0,audio_out:0,scale:100,x:0,y:0,rotation:0,opacity:100,video_in:0,video_out:0} as const;
export type EffectKey=keyof typeof defaults;
export const audioKeys=['volume','gain_db','audio_in','audio_out'] as const;
export const visualKeys=['scale','x','y','rotation','opacity','video_in','video_out'] as const;
export const fadeKeys=['audio_in','audio_out','video_in','video_out'] as const;
export const effectLabels:Record<EffectKey,string>={volume:'Volume (%)',gain_db:'Gain (dB)',audio_in:'Fondu audio entrée (s)',audio_out:'Fondu audio sortie (s)',scale:'Échelle (%)',x:'Position X (%)',y:'Position Y (%)',rotation:'Rotation (°)',opacity:'Opacité (%)',video_in:'Fondu vidéo entrée (s)',video_out:'Fondu vidéo sortie (s)'};
export const keysFor=(kind?:Asset['kind']):EffectKey[]=>kind==='audio'?[...audioKeys]:kind==='image'?[...visualKeys]:[...audioKeys,...visualKeys];
export const isFade=(k:EffectKey)=>fadeKeys.some(f=>f===k);
export function validEffects(x:unknown,duration:number,kind?:Asset['kind']):x is Record<string,number>{
 if(x===null||typeof x!=='object'||Array.isArray(x))return false;
 const e=x as Record<string,unknown>,keys=keysFor(kind);
 const ranges:Record<EffectKey,[number,number]>={volume:[0,100],gain_db:[-24,12],audio_in:[0,duration],audio_out:[0,duration],scale:[25,200],x:[-100,100],y:[-100,100],rotation:[0,270],opacity:[0,100],video_in:[0,duration],video_out:[0,duration]};
 for(const [k,v] of Object.entries(e)){
  if(!keys.some(key=>key===k)||typeof v!=='number'||!Number.isSafeInteger(v))return false;
  const [min,max]=ranges[k as EffectKey];if(v<min||v>max||k==='rotation'&&![0,90,180,270].includes(v))return false;
 }
 const n={...defaults,...e} as Record<EffectKey,number>;
 return n.audio_in+n.audio_out<=duration&&n.video_in+n.video_out<=duration;
}
export function validCaption(x:unknown):x is string{return typeof x==='string'&&x.trim().length>0&&[...x].length<=160&&!/[\p{C}\p{Zl}\p{Zp}]/u.test(x)&&![...x].some(c=>c!==' '&&/\p{Zs}/u.test(c));}
export function envelope(c:Clip,t:number,prefix:'audio'|'video'){
 const e:Record<EffectKey,number>={...defaults,...c.effects},local=t-c.start;
 const a=e[prefix==='audio'?'audio_in':'video_in'],b=e[prefix==='audio'?'audio_out':'video_out'];
 return Math.max(0,Math.min(1,a?local/a:1,b?(c.duration-local)/b:1));
}
export function previewVolume(c:Clip,t:number){const e:Record<EffectKey,number>={...defaults,...c.effects};return Math.max(0,Math.min(1,e.volume/100*Math.pow(10,e.gain_db/20)*envelope(c,t,'audio')));}
export function previewOpacity(c:Clip,t:number){return (c.effects?.opacity??100)/100*envelope(c,t,'video');}
