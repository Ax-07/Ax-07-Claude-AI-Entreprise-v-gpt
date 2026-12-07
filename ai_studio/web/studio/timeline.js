import {TICKS,MAX_TIME,snap,editPoints} from "./commands.js";
import {DRAG,dragData,readDrag,dragging} from "./library.js";
function node(tag,cls,text){const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n;}
const MAGNET_PX=8;
/* Timeline multipiste : glisser-déposer avec fantôme et aimantation (bords des clips, tête de lecture),
   poignées de coupe sur chaque bord de clip. Chaque geste aboutit à une seule commande validée par le serveur. */
export class Timeline{
  constructor(root,handlers){this.root=root;this.handlers=handlers;this.zoom=80;this.magnet=true;}
  timeAt(event,lane,doc){return snap(doc,(event.clientX-lane.getBoundingClientRect().left)/this.zoom*TICKS);}
  /* Aimante un intervalle [start, start+duration] sur le point de montage le plus proche (début ou fin). */
  attract(doc,start,duration,head,exclude){
    if(!this.magnet)return snap(doc,start);
    const limit=MAGNET_PX/this.zoom*TICKS;let best=null;
    for(const p of [...editPoints(doc,exclude),head])for(const shift of [p-start,p-start-duration])
      if(Math.abs(shift)<=limit&&(best===null||Math.abs(shift)<Math.abs(best)))best=shift;
    return snap(doc,Math.max(0,start+(best??0)));
  }
  render(state,selected,head){
    const doc=state.document;this.root.replaceChildren();this.root.className="timeline-grid";this.root.style.setProperty("--second",this.zoom+"px");
    this.state=state;this.headValue=head;
    const end=Math.max(15*TICKS,head+5*TICKS,...doc.tracks.flatMap(t=>t.clips.map(c=>c.start+c.duration+5*TICKS)));
    const duration=Math.min(MAX_TIME,end)/TICKS,width=Math.ceil(duration*this.zoom);
    const rulerRow=node("div","ruler-row"),title=node("div","track-label","Temps");const ruler=node("div","ruler");ruler.style.width=width+"px";ruler.dataset.ruler="true";
    const step=Math.max(1,Math.ceil(60/this.zoom),Math.ceil(duration/150));
    for(let s=0;s<=duration;s+=step){const tick=node("span","tick",s+" s");tick.style.left=s*this.zoom+"px";ruler.append(tick);}
    ruler.onclick=e=>this.handlers.seek(this.timeAt(e,ruler,doc));rulerRow.append(title,ruler);this.root.append(rulerRow);
    for(const track of doc.tracks){
      const row=node("div","track-row"),label=node("div","track-label");label.append(node("strong","",track.name));
      for(const [key,on,off] of [["locked","Déverrouiller","Verrouiller"],["muted","Réactiver","Muet"],["hidden","Afficher","Masquer"]]){
        const b=node("button","",track[key]?on:off);b.setAttribute("aria-label",(track[key]?on:off)+" "+track.name);b.setAttribute("aria-pressed",String(track[key]));b.disabled=!state.editable;b.onclick=()=>this.handlers.toggle(track.id,key);label.append(b);
      }
      const lane=node("div","lane"+(track.locked?" locked":""));lane.style.width=width+"px";lane.dataset.track=track.id;lane.setAttribute("aria-label","Piste "+track.name);
      const ghost=node("div","drop-ghost");ghost.hidden=true;lane.append(ghost);
      const target=e=>{
        const d=dragging.current;if(!d)return null;
        const clip=d.kind==="clip"?doc.tracks.flatMap(t=>t.clips).find(c=>c.id===d.id):null;
        const length=clip?clip.duration:(d.duration||TICKS);
        const raw=(e.clientX-lane.getBoundingClientRect().left)/this.zoom*TICKS-(d.kind==="clip"&&Number.isFinite(d.offset)?d.offset:0);
        return {start:this.attract(doc,Math.max(0,raw),length,head,d.kind==="clip"?d.id:null),length};
      };
      lane.ondragover=e=>{if(state.editable&&!track.locked&&Array.from(e.dataTransfer.types).includes(DRAG)){e.preventDefault();lane.classList.add("drop-target");
        const t=target(e);if(t){ghost.hidden=false;ghost.style.left=t.start/TICKS*this.zoom+"px";ghost.style.width=Math.max(2,t.length/TICKS*this.zoom)+"px";ghost.textContent=(t.start/TICKS).toFixed(2)+" s";}}};
      lane.ondragleave=e=>{if(!lane.contains(e.relatedTarget)){lane.classList.remove("drop-target");ghost.hidden=true;}};
      lane.ondrop=e=>{e.preventDefault();lane.classList.remove("drop-target");ghost.hidden=true;if(!state.editable||track.locked)return;const d=readDrag(e);if(!d)return;
        const t=target(e);const start=t?t.start:snap(doc,Math.max(0,(e.clientX-lane.getBoundingClientRect().left)/this.zoom*TICKS-(d.kind==="clip"&&Number.isFinite(d.offset)?d.offset:0)));
        dragging.current=null;this.handlers.drop(d,track.id,start);};
      lane.onclick=e=>{if(e.target===lane)this.handlers.seek(this.timeAt(e,lane,doc));};
      for(const c of track.clips){const a=state.assets.get(c.asset_id);const title=c.text??a?.filename??"Média indisponible";const clip=node("button","clip "+(c.asset_id===null?"caption":a?.kind||""));clip.append(node("span","clip-name",title));
        clip.dataset.clip=c.id;clip.setAttribute("aria-pressed",String(c.id===selected));clip.setAttribute("aria-label",title+" · "+track.name);clip.title=title;clip.style.left=c.start/TICKS*this.zoom+"px";clip.style.width=Math.max(1,c.duration/TICKS*this.zoom)+"px";
        const movable=state.editable&&!track.locked;clip.draggable=movable;
        clip.onclick=()=>this.handlers.select(c.id);clip.ondragstart=e=>{const offset=Math.max(0,Math.min(c.duration-1,(e.clientX-clip.getBoundingClientRect().left)/this.zoom*TICKS));dragData(e,{kind:"clip",id:c.id,offset});clip.classList.add("dragging");};
        clip.ondragend=()=>{dragging.current=null;clip.classList.remove("dragging");};
        if(movable)for(const edge of ["start","end"])clip.append(this.handle(clip,c,edge,doc,head));
        lane.append(clip);}
      row.append(label,lane);this.root.append(row);
    }
    if(!doc.tracks.length)this.root.append(node("p","hint","Ajouter une piste pour commencer."));
    this.head(head);
  }
  /* Poignée de coupe : suit le pointeur (aperçu immédiat), une seule commande au relâchement. */
  handle(clip,c,edge,doc,head){
    const h=node("span","trim "+edge);h.dataset.trim=edge;h.title=edge==="start"?"Couper le début (glisser)":"Couper la fin (glisser)";
    h.onpointerdown=e=>{
      if(e.button!==0)return;e.preventDefault();e.stopPropagation();h.setPointerCapture(e.pointerId);
      const x0=e.clientX,end=c.start+c.duration;let time=edge==="start"?c.start:end;clip.classList.add("trimming");
      const tip=node("span","trim-tip");clip.append(tip);
      h.onpointermove=m=>{
        const raw=(edge==="start"?c.start:end)+(m.clientX-x0)/this.zoom*TICKS;
        time=this.attract(doc,Math.max(0,raw),0,head,c.id);
        const s=edge==="start"?Math.min(time,end-1):c.start,en=edge==="end"?Math.max(time,c.start+1):end;
        clip.style.left=s/TICKS*this.zoom+"px";clip.style.width=Math.max(1,(en-s)/TICKS*this.zoom)+"px";
        tip.textContent=((en-s)/TICKS).toFixed(2)+" s";
      };
      h.onpointerup=()=>{h.onpointermove=h.onpointerup=h.onpointercancel=null;clip.classList.remove("trimming");tip.remove();
        if(time!==(edge==="start"?c.start:end))this.handlers.trim(c.id,edge,time);};
      h.onpointercancel=()=>{h.onpointermove=h.onpointerup=h.onpointercancel=null;clip.classList.remove("trimming");tip.remove();this.handlers.refresh?.();};
    };
    h.onclick=e=>e.stopPropagation();
    return h;
  }
  head(value){this.headValue=value;for(const lane of this.root.querySelectorAll(".lane,.ruler")){let h=lane.querySelector(".playhead");if(!h){h=node("div","playhead");lane.append(h);}h.style.left=value/TICKS*this.zoom+"px";}}
}
