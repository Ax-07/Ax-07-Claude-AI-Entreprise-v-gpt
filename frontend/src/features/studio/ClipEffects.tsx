import {Input} from '@/components/ui/input';
import {NativeSelect,NativeSelectOption} from '@/components/ui/native-select';
import {defaults,keysFor,isFade,effectLabels,validEffects,type EffectKey} from './effects';
import {seconds,ticks} from './timeline';
import type {Asset,Clip} from './model';
export type EffectDraft=Record<EffectKey,string>;
export function toEffectDraft(c:Clip):EffectDraft{
 const e={...defaults,...c.effects};
 return Object.fromEntries(keysFor().map(k=>[k,isFade(k)?seconds(e[k]):String(e[k])])) as EffectDraft;
}
export function readEffects(d:EffectDraft,duration:number,kind:Asset['kind']){
 const result:Record<string,number>={};
 for(const k of keysFor(kind)){
  const s=d[k].trim();if(!s||(!isFade(k)&&!(/^-?\d+$/.test(s))))throw Error('Valeur entière requise : '+effectLabels[k]);
  const v=isFade(k)?ticks(s):Number(s);if(v!==defaults[k])result[k]=v;
 }
 if(!validEffects(result,duration,kind))throw Error('Effets hors limites ou fondus plus longs que le clip.');
 return result;
}
export default function ClipEffects({kind,draft,change}:{kind:Asset['kind'];draft:EffectDraft;change:(k:EffectKey,v:string)=>void}){
 return <details className="rounded-lg border p-2" open><summary className="cursor-pointer text-sm font-medium">Effets du clip</summary><div className="grid gap-2 mt-2 sm:grid-cols-2">{keysFor(kind).map(k=><label key={k} className="grid gap-1 text-xs">{effectLabels[k]}{k==='rotation'?<NativeSelect value={draft[k]} onChange={e=>change(k,e.target.value)}>{[0,90,180,270].map(n=><NativeSelectOption value={String(n)} key={n}>{n}°</NativeSelectOption>)}</NativeSelect>:<Input inputMode={isFade(k)?'decimal':'numeric'} value={draft[k]} onChange={e=>change(k,e.target.value)}/>}</label>)}</div><p className="text-xs text-muted-foreground mt-2">Volume 0–100 %, gain −24 à +12 dB, échelle 25–200 %, X/Y −100 à +100 %, opacité 0–100 %. Somme des fondus limitée à la durée du clip.</p></details>;
}
