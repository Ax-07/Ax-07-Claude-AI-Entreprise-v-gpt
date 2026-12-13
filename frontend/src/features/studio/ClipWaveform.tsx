import {useMemo} from 'react';
import {useQuery} from '@tanstack/react-query';
import {getWaveform} from '@/api/studio';
import {columns} from './waveform';
import type {Asset,Clip} from './model';
export default function ClipWaveform({asset,clip,x,y,width,height}:{asset:Asset;clip:Clip;x:number;y:number;width:number;height:number}){
 const query=useQuery({queryKey:['studio-waveform',asset.id,asset.sha256],queryFn:({signal})=>getWaveform(asset,{signal}),staleTime:Infinity,gcTime:300000,retry:(count,error)=>count<2&&'status' in error&&error.status===503,retryDelay:1500,enabled:width>=12&&asset.duration_ticks<=600*240000});
 const data=query.data;
 const path=useMemo(()=>{
  if(!data)return '';
  const c=columns(data,clip.source_in,clip.duration,width);
  return c.map((p,i)=>{
   const px=x+(i+.5)*width/c.length;
   const a=y+height*.25,b=y+height*.75,k=height*.24/32768;
   return 'M'+px.toFixed(2)+' '+(a-p[1]*k).toFixed(2)+'V'+(a-p[0]*k).toFixed(2)+'M'+px.toFixed(2)+' '+(b-p[3]*k).toFixed(2)+'V'+(b-p[2]*k).toFixed(2);
  }).join('');
 },[data,clip.source_in,clip.duration,x,y,width,height]);
 return <g pointerEvents="none" aria-hidden="true">{path?<path d={path} stroke="#b3e8dc" strokeWidth=".8" opacity=".8" fill="none"/>:width>90&&<text x={x+4} y={y+height*.7} fontSize="9" fill="#b3e8dc">{query.isError?'Onde indisponible':query.isFetching?'Analyse audio…':asset.duration_ticks>600*240000?'Onde > 10 min non prise en charge':''}</text>}</g>;
}
