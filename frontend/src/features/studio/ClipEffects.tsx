import {Button} from '@/components/ui/button';
import {RotateCcw} from 'lucide-react';
import {Input} from '@/components/ui/input';
import {defaults,keysFor,isFade,effectLabels,validEffects,audioKeys,visualKeys,type EffectKey} from './effects';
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
const ranges:Partial<Record<EffectKey,[number,number]>>={volume:[0,100],gain_db:[-24,12],scale:[25,200],x:[-100,100],y:[-100,100],rotation:[0,359],opacity:[0,100]};
export default function ClipEffects({kind,draft,change,group}:{kind:Asset['kind'];draft:EffectDraft;change:(k:EffectKey,v:string)=>void;group:'audio'|'visual'}){
 const allowed=keysFor(kind).filter(k=>(group==='audio'?audioKeys:visualKeys).some(v=>v===k));
 const sections=group==='audio'?[{title:'Niveaux',keys:allowed.filter(k=>!isFade(k))},{title:'Fondus audio',keys:allowed.filter(isFade)}]:[{title:'Transformation',keys:allowed.filter(k=>!isFade(k)&&k!=='opacity')},{title:'Composition',keys:allowed.filter(k=>k==='opacity'||isFade(k))}];
 return <div className="grid gap-2">{sections.filter(s=>s.keys.length).map(s=><details key={s.title} className="hq-inspector-section" open><summary>{s.title}</summary><div className="grid gap-2 p-2">{s.keys.map(k=>{
 const range=ranges[k],value=Number(draft[k]),slider=range&&draft[k].trim()&&Number.isFinite(value)?Math.max(range[0],Math.min(range[1],value)):defaults[k];
 return <div key={k} className="grid gap-1"><div className="flex items-center justify-between gap-1"><label htmlFor={'studio-fx-'+k} className="text-xs">{effectLabels[k]}</label><Button type="button" size="icon-xs" variant="ghost" title={'Réinitialiser '+effectLabels[k]} aria-label={'Réinitialiser '+effectLabels[k]} onClick={()=>change(k,isFade(k)?seconds(defaults[k]):String(defaults[k]))}><RotateCcw/></Button></div>
 <div className="hq-inspector-value">{range&&<input type="range" min={range[0]} max={range[1]} step={1} value={slider} aria-label={effectLabels[k]+' curseur'} className="min-w-0 w-full accent-primary" onChange={e=>change(k,e.target.value)}/>}<Input id={'studio-fx-'+k} className="text-right tabular-nums" inputMode={isFade(k)?'decimal':'numeric'} value={draft[k]} onChange={e=>change(k,e.target.value)}/></div></div>;
 })}</div></details>)}</div>;
}
