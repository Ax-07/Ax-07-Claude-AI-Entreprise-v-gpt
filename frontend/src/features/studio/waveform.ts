import type {Asset} from './model.ts';
export type Peak=[number,number,number,number];
export type Waveform={schema:1;asset_id:string;sha256:string;duration_ticks:number;peaks:Peak[]};
export function parseWaveform(x:unknown,asset:Asset):Waveform|null{
 if(!x||typeof x!=='object')return null;
 const v=x as Record<string,unknown>;
 if(v.schema!==1||v.asset_id!==asset.id||v.sha256!==asset.sha256||v.duration_ticks!==asset.duration_ticks||!Array.isArray(v.peaks)||v.peaks.length<1||v.peaks.length>8192)return null;
 if(!v.peaks.every(p=>Array.isArray(p)&&p.length===4&&p.every(n=>Number.isInteger(n)&&n>=-32768&&n<=32767)&&p[0]<=p[1]&&p[2]<=p[3]))return null;
 return v as unknown as Waveform;
}
/** Aggregate source buckets intersecting each display column, never stretch whole media after trim. */
export function columns(w:Waveform,start:number,duration:number,width:number):Peak[]{
 if(!Number.isFinite(width)||width<1||!Number.isSafeInteger(start)||!Number.isSafeInteger(duration)||start<0||duration<=0||start+duration>w.duration_ticks)return [];
 const count=Math.max(1,Math.min(4096,Math.floor(width))),n=w.peaks.length;
 return Array.from({length:count},(_,i)=>{
  const a=Math.min(n-1,Math.floor((start+duration*i/count)*n/w.duration_ticks));
  const b=Math.min(n,Math.max(a+1,Math.ceil((start+duration*(i+1)/count)*n/w.duration_ticks)));
  let lo=32767,hi=-32768,rl=32767,rh=-32768;
  for(let j=a;j<b;j++){const p=w.peaks[j];lo=Math.min(lo,p[0]);hi=Math.max(hi,p[1]);rl=Math.min(rl,p[2]);rh=Math.max(rh,p[3]);}
  return [lo,hi,rl,rh];
 });
}
