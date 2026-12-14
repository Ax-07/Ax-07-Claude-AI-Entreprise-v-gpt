import {memo,useMemo} from 'react';
import {useQuery} from '@tanstack/react-query';
import {getWaveform} from '@/api/studio';
import {columns,effectiveColumns,type AudioEnvelope} from './waveform';
import type {Asset,Clip} from './model';
function ClipWaveform({asset,clip,x,y,width,height,envelope,compact=false}:{asset:Asset;clip:Clip;x:number;y:number;width:number;height:number;envelope?:AudioEnvelope;compact?:boolean}){
 const query=useQuery({queryKey:['studio-waveform',asset.id,asset.sha256],queryFn:({signal})=>getWaveform(asset,{signal}),staleTime:Infinity,gcTime:300000,retry:(count,error)=>count<2&&'status' in error&&error.status===503,retryDelay:1500,enabled:width>=12&&asset.duration_ticks<=600*240000});
 const data=query.data;
 const source=useMemo(()=>data?columns(data,clip.source_in,clip.duration,width):[],[data,clip.source_in,clip.duration,width]);
 const peaks=useMemo(()=>envelope?effectiveColumns(source,clip,envelope):source,[source,clip.duration,clip.effects,envelope]);
 const path=useMemo(()=>{
  return peaks.map((raw,i)=>{
   const p=raw.map(v=>Math.max(-32768,Math.min(32767,v)));
   const px=x+(i+.5)*width/peaks.length;
   const a=y+height*.25,b=y+height*.75,k=height*.24/32768;
   const segment=(center:number,lo:number,hi:number)=>lo===hi?'M'+(px-.35).toFixed(2)+' '+(center-lo*k).toFixed(2)+'h.7':'M'+px.toFixed(2)+' '+(center-hi*k).toFixed(2)+'V'+(center-lo*k).toFixed(2);
   return segment(a,p[0],p[1])+segment(b,p[2],p[3]);
  }).join('');
 },[peaks,x,y,width,height]);
 return <g pointerEvents="none" aria-hidden="true">{path?<><path d={path} stroke="#b3e8dc" strokeWidth=".8" opacity=".8" fill="none"/>{!compact&&envelope&&peaks.some(p=>p.some(v=>v>32767||v< -32768))&&<text x={x+width-6} y={y+12} textAnchor="end" fill="#fbbf24" fontSize="10">Niveau source amplifié hors échelle</text>}</>:width>90&&<text x={x+4} y={y+height*.7} fontSize="9" fill="#b3e8dc">{query.isError?'Onde indisponible':query.isFetching?'Analyse audio…':asset.duration_ticks>600*240000?'Onde > 10 min non prise en charge':''}</text>}</g>;
}

export default memo(ClipWaveform);
