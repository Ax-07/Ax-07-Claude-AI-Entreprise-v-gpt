import type {Asset,Clip,Project} from './model.ts';
import {evaluate,UNIT,validCurve,MAX_DOCUMENT_POINTS,type Curve} from './automation-curves.ts';
import type {Drafts} from './automation-drafts.ts';
export type AudioEnvelope={volume?:Curve;gain_db?:Curve};
/** Same pre-limiter gain law as the native PCM automation compiler, in clip-local ticks. */
export function waveformGain(clip:Pick<Clip,'duration'|'effects'>,offset:number,curves:AudioEnvelope={}){
 const t=Math.max(0,Math.min(clip.duration,offset)),e=clip.effects??{};
 const volume=curves.volume?evaluate(curves.volume,t)/UNIT:e.volume??100;
 const gain=curves.gain_db?evaluate(curves.gain_db,t)/UNIT:e.gain_db??0;
 const fade=Math.min(1,e.audio_in?t/e.audio_in:1,e.audio_out?(clip.duration-t)/e.audio_out:1);
 return volume/100*Math.pow(10,gain/20)*fade;
}
/** Display approximation: apply the gain at each column's center. Keep signed
 * over-range peaks for diagnostics; the renderer clips them to its channel lane. */
export function effectiveColumns(source:readonly Peak[],clip:Pick<Clip,'duration'|'effects'>,curves:AudioEnvelope):Peak[]{
 return source.map((p,i)=>{
  const gain=waveformGain(clip,(i+.5)*clip.duration/source.length,curves);
  return [p[0]*gain,p[1]*gain,p[2]*gain,p[3]*gain];
 });
}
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

export type AudioEnvelopes=Record<string,AudioEnvelope>;
export function parseAudioEnvelopes(value:unknown,base:Project,assets:Map<string,Asset>):AudioEnvelopes|null{
 const record=(v:unknown):v is Record<string,unknown>=>v!==null&&typeof v==='object'&&!Array.isArray(v);
 if(!record(value)||value.project_id!==base.id||value.revision!==base.revision||!record(value.envelopes))return null;
 const clips=new Map(base.document.tracks.flatMap(t=>t.clips).map(c=>[c.id,c]));
 const result:AudioEnvelopes={};let count=0;
 for(const [id,env] of Object.entries(value.envelopes)){
  const c=clips.get(id);
  if(!c||!c.asset_id||assets.get(c.asset_id)?.kind!=='audio'||!record(env)||!Object.keys(env).length)return null;
  const parsed:AudioEnvelope={};
  for(const [k,curve] of Object.entries(env)){
   if(k!=='volume'&&k!=='gain_db'||!validCurve(curve,c.duration,k))return null;
   count+=curve.points.length;if(count>MAX_DOCUMENT_POINTS)return null;
   parsed[k]=curve;
  }
  result[id]=parsed;
 }
 return result;
}
export function timelineEnvelopes(base:Project,saved:AudioEnvelopes,drafts:Drafts,live:{key:string;envelope:AudioEnvelope}|null):AudioEnvelopes{
 const result={...saved},prefix=base.id+':'+base.revision+':';
 for(const [key,entry] of Object.entries(drafts)){
  if(!key.startsWith(prefix))continue;
  const id=key.slice(prefix.length),c=entry.doc.tracks.flatMap(t=>t.clips).find(c=>c.id===id);
  if(c)result[id]={volume:c.automation?.volume,gain_db:c.automation?.gain_db};
 }
 if(live?.key.startsWith(prefix))result[live.key.slice(prefix.length)]=live.envelope;
 return result;
}
