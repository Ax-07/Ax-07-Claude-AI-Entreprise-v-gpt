/* Aperçu natif non destructif. Horloge de projet, temps source = entrée + position - début. */
import {TICKS} from "./commands.js";
import {DEFAULTS,envelope,textTrack} from "./effects.js";
const MAX_AUDIO=6;
const URL_FOR=id=>"/api/studio-edit/assets/"+encodeURIComponent(id)+"/stream";
export function activeMedia(doc,assets,t){
  const visual=[],audio=[],captions=[];
  for(const track of doc.tracks){
    for(const clip of track.clips){
      if(t<clip.start||t>=clip.start+clip.duration)continue;
      if(textTrack(track)){if(!track.hidden)captions.push({track,clip});continue;}
      const asset=assets.get(clip.asset_id);if(!asset)continue;
      if(asset.kind==="audio"&&!track.muted&&!track.hidden)audio.push({track,clip,asset});
      else if(asset.kind!=="audio"&&!track.hidden)visual.push({track,clip,asset});
    }
  }
  // Ordre des pistes : dernière piste visuelle visible prioritaire.
  return {captions,visual:visual.at(-1),audio:audio.slice(0,MAX_AUDIO),truncated:audio.length>MAX_AUDIO};
}
export function endTime(doc){return Math.max(0,...doc.tracks.flatMap(t=>t.clips.map(c=>c.start+c.duration)));}
export class Preview{
  constructor(root,status,button,head,getState,urlFor=URL_FOR){
    Object.assign(this,{root,status,button,head,getState,urlFor});this.nodes=new Map();this.playing=false;this.last=null;this.raf=0;this.failed=new Set();this.bufferSince=null;
    this.placeholder=document.createElement("span");this.placeholder.className="preview-placeholder";this.captions=document.createElement("div");this.captions.className="preview-captions";root.replaceChildren(this.placeholder,this.captions);
  }
  release(key){
    const n=this.nodes.get(key);if(!n)return;
    this.nodes.delete(key);
    if(n.el instanceof HTMLMediaElement){n.el.pause();n.el.removeAttribute("src");n.el.load();}
    n.el.remove();
  }
  clear(){this.pause();for(const key of this.nodes.keys())this.release(key);this.failed.clear();this.captions.replaceChildren();}
  pause(){this.playing=false;cancelAnimationFrame(this.raf);this.last=null;this.bufferSince=null;this.button.textContent="Lire";for(const n of this.nodes.values())if(n.el instanceof HTMLMediaElement)n.el.pause();}
  toggle(){
    if(this.playing){this.pause();this.sync();return;}
    const state=this.getState();if(!state.document||state.busy)return;
    const end=endTime(state.document);if(!end)return;
    if(this.head.value>=end)this.head.set(0);
    this.playing=true;this.last=null;this.bufferSince=null;this.button.textContent="Pause";this.sync();this.raf=requestAnimationFrame(t=>this.tick(t));
  }
  fail(key,reason){
    if(!this.nodes.has(key))return;
    this.failed.add(key);this.pause();this.status.textContent=reason;
  }
  ensure(key,item){
    let n=this.nodes.get(key);if(n)return n;
    const {asset,clip}=item;
    const e=document.createElement(asset.kind==="image"?"img":asset.kind==="video"?"video":"audio");
    e.dataset.preview=asset.kind;e.dataset.asset=asset.id;
    n={el:e,item,target:0,pending:false};this.nodes.set(key,n);
    if(e instanceof HTMLMediaElement){e.preload="auto";e.playsInline=true;e.controls=false;}
    else e.alt=asset.filename;
    e.addEventListener("error",()=>{if(this.nodes.get(key)===n)this.fail(key,"Média non lisible : "+asset.filename+" (codec, fichier ou accès).");});
    for(const event of ["loadedmetadata","seeked","canplay","load"]){e.addEventListener(event,()=>{if(this.nodes.get(key)===n)this.sync();});}
    e.src=this.urlFor(asset.id);this.root.append(e);return n;
  }
  sync(){
    const state=this.getState();if(!state.document)return;
    const t=this.head.value,active=activeMedia(state.document,state.assets,t),desired=new Map();
    if(active.visual)desired.set("visual:"+active.visual.clip.id,active.visual);
    for(const item of active.audio)desired.set("audio:"+item.clip.id,item);
    for(const key of this.nodes.keys())if(!desired.has(key)){this.release(key);this.failed.delete(key);}
    let waiting=false,problem=false;
    for(const [key,item] of desired){
      const n=this.ensure(key,item),e=n.el;
      n.item=item;n.target=(item.clip.source_in+t-item.clip.start)/TICKS;
      if(this.failed.has(key)){problem=true;continue;}
      const fx={...DEFAULTS,...item.clip.effects};
      if(item.asset.kind!=="audio"){
        e.style.opacity=String(fx.opacity/100*envelope(item.clip,t,"video"));
        e.style.transform="translate("+fx.x+"%, "+fx.y+"%) rotate("+fx.rotation+"deg) scale("+fx.scale/100+")";
      }
      if(e instanceof HTMLMediaElement){
        e.muted=Boolean(item.track.muted);
        e.volume=Math.min(1,fx.volume/100*Math.pow(10,fx.gain_db/20)*envelope(item.clip,t,"audio"));
        if(e.readyState<1){waiting=true;continue;}
        const target=Math.max(0,Math.min(Number.isFinite(e.duration)?Math.max(0,e.duration-0.001):n.target,n.target));
        const tolerance=this.playing?0.12:0.004;
        if(!e.seeking&&Math.abs(e.currentTime-target)>tolerance){try{e.currentTime=target;}catch{waiting=true;}}
        if(e.seeking||e.readyState<2)waiting=true;
      }
    }
    this.captions.replaceChildren();
    for(const item of active.captions){const line=document.createElement("span");line.className=item.track.type;line.textContent=item.clip.text;this.captions.append(line);}
    this.placeholder.hidden=Boolean(active.visual||active.captions.length);
    this.placeholder.textContent=active.audio.length?"Aperçu audio · "+active.audio.length+" piste(s)":"Aucun clip à cette position";
    if(problem){this.pause();return;}
    if(waiting||!this.playing){
      for(const n of this.nodes.values())if(n.el instanceof HTMLMediaElement)n.el.pause();
    }else{
      for(const [key,n] of this.nodes){
        const e=n.el;if(!(e instanceof HTMLMediaElement)||!e.paused||n.pending)continue;
        n.pending=true;e.play().then(()=>{if(!this.playing||this.nodes.get(key)!==n)e.pause();}).catch(error=>{
          if(this.playing&&this.nodes.get(key)===n&&error.name!=="AbortError")this.fail(key,"Lecture refusée : "+n.item.asset.filename);
        }).finally(()=>{n.pending=false;});
      }
    }
    this.status.textContent=waiting?"Chargement / positionnement…":active.truncated?"Aperçu limité à six pistes audio.":this.playing?"Lecture de la timeline":"Aperçu en pause";
    return waiting;
  }
  tick(now){
    if(!this.playing)return;
    const state=this.getState();
    if(!state.document||state.busy){this.pause();this.sync();return;}
    const end=endTime(state.document);
    const waiting=this.sync();
    if(waiting){
      this.last=null;
      if(this.bufferSince===null)this.bufferSince=now;
      else if(now-this.bufferSince>10000){this.pause();this.status.textContent="Aperçu interrompu : chargement trop long.";return;}
    }else{
      this.bufferSince=null;
      if(this.last!==null){const next=Math.min(end,this.head.value+Math.round(Math.min(100,now-this.last)*TICKS/1000));this.head.set(next);}
      this.last=now;
    }
    if(this.head.value>=end){this.pause();this.sync();return;}
    if(this.playing)this.raf=requestAnimationFrame(t=>this.tick(t));
  }
}
