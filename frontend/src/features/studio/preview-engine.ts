import {duration,TICKS,type Doc,type Asset} from './model.ts';
import {activeMedia,sourceTime,type Media} from './preview-model.ts';
import {defaults,previewOpacity,previewVolume,type EffectKey} from './effects.ts';
import {streamHref} from './timeline.ts';
type Node={el:HTMLImageElement|HTMLMediaElement;item:Media;pending:boolean};
export class MontagePreview{
 private nodes=new Map<string,Node>();
 private disposed=false;
 private playing=false;
 private t=0;
 private last:number|null=null;
 private waitSince:number|null=null;
 private raf=0;
 private failure='';
 private statusText='';
 private captionsText='';
 private end:number;
 constructor(private canvas:HTMLCanvasElement,private doc:Doc,private assets:Map<string,Asset>,private onTime:(t:number)=>void,private onPlaying:(b:boolean)=>void,private onStatus:(s:string)=>void,private onCaptions:(s:string)=>void){this.end=duration(doc);}
 private status(s:string){if(s!==this.statusText){this.statusText=s;this.onStatus(s);}}
 private captions(s:string){if(s!==this.captionsText){this.captionsText=s;this.onCaptions(s);}}
 private release(key:string){
  const n=this.nodes.get(key);if(!n)return;this.nodes.delete(key);
  n.el.onerror=null;
  if(n.el instanceof HTMLMediaElement){n.el.pause();n.el.removeAttribute('src');n.el.load();}
  else n.el.removeAttribute('src');
 }
 private stop(){this.playing=false;this.last=null;this.waitSince=null;for(const n of this.nodes.values())if(n.el instanceof HTMLMediaElement)n.el.pause();}
 private fail(s:string){if(this.disposed)return;this.failure=s;this.stop();this.onPlaying(false);for(const k of [...this.nodes.keys()])this.release(k);this.status(s);cancelAnimationFrame(this.raf);this.raf=0;}
 seek(t:number){if(this.disposed||this.failure)return;this.t=Math.max(0,Math.min(this.end,t));this.last=null;this.waitSince=null;this.schedule();}
 setPlaying(v:boolean){
  if(this.disposed||this.failure){if(v)this.onPlaying(false);return;}
  if(v&&this.end>0){if(this.t>=this.end){this.t=0;this.onTime(0);}this.playing=true;this.last=null;this.waitSince=null;}
  else this.stop();
  this.schedule();
 }
 private schedule(){if(!this.disposed&&!this.raf&&!this.failure)this.raf=requestAnimationFrame(now=>{this.raf=0;this.tick(now);});}
 private ensure(key:string,item:Media){
  let n=this.nodes.get(key);if(n){n.item=item;return n;}
  const el=item.asset.kind==='image'?new Image():document.createElement(item.asset.kind==='video'?'video':'audio');
  n={el,item,pending:false};this.nodes.set(key,n);
  const own=n;
  el.onerror=()=>{if(this.nodes.get(key)===own)this.fail('Média non lisible ou accès refusé : '+item.asset.filename);};
  if(el instanceof HTMLMediaElement){el.preload='auto';if(el instanceof HTMLVideoElement)el.playsInline=true;}
  el.src=streamHref(item.asset.id);return n;
 }
 private draw(active:ReturnType<typeof activeMedia>){
  const c=this.canvas,ctx=c.getContext('2d');if(!ctx){this.fail('Canvas indisponible.');return;}
  ctx.clearRect(0,0,c.width,c.height);ctx.fillStyle='#000';ctx.fillRect(0,0,c.width,c.height);
  if(active.visual){
   const item=active.visual,n=this.nodes.get('v:'+item.clip.id),el=n?.el;
   if(el instanceof HTMLImageElement&&el.complete&&el.naturalWidth||el instanceof HTMLVideoElement&&el.readyState>=2&&el.videoWidth){
    const sw=el instanceof HTMLImageElement?el.naturalWidth:el.videoWidth,sh=el instanceof HTMLImageElement?el.naturalHeight:el.videoHeight,e:Record<EffectKey,number>={...defaults,...item.clip.effects};
    const angle=e.rotation*Math.PI/180,co=Math.abs(Math.cos(angle)),si=Math.abs(Math.sin(angle)),k=Math.min(c.width/(sw*co+sh*si),c.height/(sw*si+sh*co))*e.scale/100;
    ctx.save();ctx.globalAlpha=previewOpacity(item.clip,this.t);ctx.translate(c.width*(.5+e.x/100),c.height*(.5+e.y/100));ctx.rotate(e.rotation*Math.PI/180);ctx.drawImage(el,-sw*k/2,-sh*k/2,sw*k,sh*k);ctx.restore();
   }
  }
  this.captions(active.captions.map(x=>x.clip.text??'').join('\n'));
 }
 private tick(now:number){
  if(this.disposed||this.failure)return;
  try{
   const active=activeMedia(this.doc,this.assets,this.t),desired=new Map<string,Media>();
   if(active.missing.length){this.fail('Média référencé absent de la bibliothèque.');return;}
   if(active.visual)desired.set('v:'+active.visual.clip.id,active.visual);
   for(const a of active.audio)desired.set('a:'+a.clip.id,a);
   for(const k of [...this.nodes.keys()])if(!desired.has(k))this.release(k);
   let waiting=false;
   for(const [key,item] of desired){
    const n=this.ensure(key,item),el=n.el;
    if(el instanceof HTMLMediaElement){
     el.muted=item.track.muted;el.volume=previewVolume(item.clip,this.t);
     if(el.readyState<1){waiting=true;continue;}
     const target=Math.max(0,Math.min(Number.isFinite(el.duration)?Math.max(0,el.duration-.001):Infinity,sourceTime(item.clip,this.t)));
     if(!el.seeking&&Math.abs(el.currentTime-target)>(this.playing ? .12 : .004)){el.currentTime=target;waiting=true;}
     if(el.seeking||el.readyState<(this.playing?3:2))waiting=true;
    }else if(!el.complete||!el.naturalWidth)waiting=true;
   }
   if(waiting||!this.playing){for(const n of this.nodes.values())if(n.el instanceof HTMLMediaElement)n.el.pause();}
   else for(const [k,n] of this.nodes){
    const el=n.el;if(!(el instanceof HTMLMediaElement)||!el.paused||n.pending)continue;
    n.pending=true;el.play().then(()=>{if(!this.playing||this.nodes.get(k)!==n)el.pause();}).catch(e=>{if(this.playing&&this.nodes.get(k)===n&&e.name!=='AbortError')this.fail('Lecture refusée par le navigateur : '+n.item.asset.filename);}).finally(()=>{n.pending=false;});
   }
   this.draw(active);
   if(this.failure)return;
   if(waiting){this.last=null;this.waitSince??=now;if(now-this.waitSince>10000){this.fail('Aperçu interrompu : chargement trop long.');return;}}
   else{
    this.waitSince=null;
    if(this.playing&&this.last!==null){this.t=Math.min(this.end,this.t+Math.round(Math.min(100,now-this.last)*TICKS/1000));this.onTime(this.t);}
    this.last=this.playing?now:null;
   }
   const note=(active.truncated?' · audio limité à 6 pistes':'')+(active.visualCount>1?' · piste visuelle supérieure seule':'');
   this.status((waiting?'Chargement / positionnement…':this.playing?'Lecture du montage':'Aperçu en pause')+note);
   if(this.playing&&this.t>=this.end){this.stop();this.onPlaying(false);this.schedule();return;}
   if(this.playing||waiting)this.schedule();
  }catch{this.fail('Impossible de prévisualiser ce montage.');}
 }
 destroy(){this.disposed=true;this.stop();cancelAnimationFrame(this.raf);this.raf=0;for(const k of [...this.nodes.keys()])this.release(k);}
}
