import {memo,useEffect,useMemo,useRef,useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import type {Asset,Clip} from './model';
import {thumbnailTiles} from './timeline-thumbnails';
// A small shared scheduler prevents a row of clips from saturating the thumbnail endpoint.
let active=0;
const waiting:Array<()=>void>=[];
async function slot(signal:AbortSignal){
 if(signal.aborted)throw new DOMException('Aborted','AbortError');
 if(active>=2)await new Promise<void>((resolve,reject)=>{
  const resume=()=>{signal.removeEventListener('abort',cancel);active++;resolve();};
  const cancel=()=>{const i=waiting.indexOf(resume);if(i>=0)waiting.splice(i,1);reject(new DOMException('Aborted','AbortError'));};
  waiting.push(resume);signal.addEventListener('abort',cancel,{once:true});
 });
 else active++;
 return ()=>{active--;waiting.shift()?.();};
}
async function load(asset:Asset,tick:number,signal:AbortSignal){
 const release=await slot(signal);
 try{
  const path='/api/studio-edit/assets/'+asset.id+'/thumbnail'+(asset.kind==='video'?'?tick='+tick:'');
  const r=await fetch(path,{signal,credentials:'same-origin',cache:'no-store',redirect:'error'});
  if(!r.ok)throw Object.assign(Error('Vignette indisponible'),{status:r.status});
  const blob=await r.blob();
  if(blob.type!=='image/jpeg'||blob.size<4||blob.size>128*1024)throw Error('Vignette invalide');
  return blob;
 }finally{release();}
}
function Tile({asset,tick,x,y,width,height,visible}:{asset:Asset;tick:number;x:number;y:number;width:number;height:number;visible:boolean}){
 const q=useQuery({queryKey:['studio-timeline-thumbnail',asset.id,asset.sha256,tick],queryFn:({signal})=>load(asset,tick,signal),enabled:visible,staleTime:60000,gcTime:30000,retry:(n,e)=>n<2&&'status' in e&&e.status===503,retryDelay:1200,refetchOnWindowFocus:false});
 const [url,setUrl]=useState<string|null>(null);
 useEffect(()=>{if(!visible||!q.data){setUrl(null);return;}const next=URL.createObjectURL(q.data);setUrl(next);return()=>URL.revokeObjectURL(next);},[q.data,visible]);
 return url?<image href={url} x={x} y={y} width={width} height={height} preserveAspectRatio="xMidYMid slice" pointerEvents="none"/>:null;
}
export default memo(function ClipThumbnails({asset,clip,x,y,width,height}:{asset:Asset;clip:Clip;x:number;y:number;width:number;height:number}){
 const ref=useRef<SVGGElement>(null),[visible,setVisible]=useState(false);
 const [settledWidth,setSettledWidth]=useState(width);
 useEffect(()=>{const timer=window.setTimeout(()=>setSettledWidth(width),180);return()=>window.clearTimeout(timer);},[width]);
 useEffect(()=>{const node=ref.current;if(!node)return;if(typeof IntersectionObserver==='undefined'){setVisible(true);return;}const observer=new IntersectionObserver(entries=>setVisible(entries[0]?.isIntersecting??false));observer.observe(node);return()=>observer.disconnect();},[]);
 const tiles=useMemo(()=>thumbnailTiles(asset,clip,settledWidth,height),[asset,clip.source_in,clip.duration,settledWidth,height]);
 return <g ref={ref} pointerEvents="none" aria-hidden="true">
  <rect x={x} y={y} width={width} height={height} fill="#172334" opacity=".65"/>
  {visible&&tiles.map((tile,i)=><Tile key={asset.sha256+':'+tile.tick+':'+i} asset={asset} tick={tile.tick} x={x+tile.x*width/settledWidth} y={y} width={tile.width*width/settledWidth-.5} height={height} visible={visible}/>)}
 </g>;
});
