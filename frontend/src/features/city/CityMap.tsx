import {useEffect,useRef,useState} from 'react';
import {buildArtwork} from './artwork';
import {agentsOf,poleStats,variantOf,type Meta,type MapSettings,type Mode} from './model';
import type {Agent} from '../../types/agent';
export default function CityMap({source,meta,settings,agents,mode,selected,select}:{source:string;meta:Meta;settings:MapSettings;agents:Agent[];mode:Mode;selected:string;select:(id:string)=>void}){
  const mount=useRef<HTMLDivElement>(null),[error,setError]=useState('');
  useEffect(()=>{const el=mount.current;if(!el)return;try{const svg=buildArtwork(source);el.replaceChildren(svg);setError('');}catch(e){el.replaceChildren();setError(e instanceof Error?e.message:'Illustration indisponible.');}return()=>el.replaceChildren();},[source]);
  useEffect(()=>{const el=mount.current;if(!el)return;
    const byPole=new Map(meta.poles.map(p=>[p.id,p]));
    const stats=new Map(meta.poles.map(p=>[p.id,poleStats(agentsOf(meta,p.id,agents))]));
    for(const g of el.querySelectorAll<SVGElement>('.bld,.office,.bot,.idle')){
      const id=g.getAttribute('data-pole')??'',p=byPole.get(id),s=stats.get(id);let visible=false;
      if(p&&s){if(g.classList.contains('bld'))visible=settings.view==='ville'&&g.getAttribute('data-variant')===variantOf(meta,settings,p);
      else if(g.classList.contains('office'))visible=settings.view==='bureaux';
      else if(g.classList.contains('bot'))visible=settings.view==='ville'&&Number(g.getAttribute('data-i'))<s.robots;
      else visible=settings.view==='ville'&&agents.some(a=>a.name===g.getAttribute('data-agent')&&a.state==='idle');
      g.classList.toggle('hq-city-selected',id===selected&&(g.classList.contains('bld')||g.classList.contains('office')));
      g.classList.toggle('hq-city-blocked',mode==='supervision'&&s.blocked>0);
      g.classList.toggle('hq-city-decision',mode==='supervision'&&s.blocked===0&&s.decisions>0);}
      g.setAttribute('display',visible?'inline':'none');
    }
  },[source,meta,settings,agents,mode,selected]);
  return <div className="overflow-auto rounded-lg border bg-[#091020]"><div ref={mount} className="hq-city-canvas" onClick={e=>{const target=e.target;if(target instanceof Element){const p=target.closest('.bld,.office')?.getAttribute('data-pole');if(p&&meta.poles.some(x=>x.id===p))select(p);}}}/>{error&&<p role="alert" className="text-sm p-3 text-red-300">{error} — utilise la liste des pôles.</p>}</div>;
}
