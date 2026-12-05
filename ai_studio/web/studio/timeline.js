import {TICKS,MAX_TIME,snap} from "./commands.js";
import {DRAG,dragData,readDrag} from "./library.js";
function node(tag,cls,text){const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n;}
export class Timeline{
  constructor(root,handlers){this.root=root;this.handlers=handlers;this.zoom=80;}
  timeAt(event,lane,doc){return snap(doc,(event.clientX-lane.getBoundingClientRect().left)/this.zoom*TICKS);}
  render(state,selected,head){
    const doc=state.document;this.root.replaceChildren();this.root.className="timeline-grid";this.root.style.setProperty("--second",this.zoom+"px");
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
      lane.ondragover=e=>{if(state.editable&&!track.locked&&Array.from(e.dataTransfer.types).includes(DRAG)){e.preventDefault();lane.classList.add("drop-target");}};
      lane.ondragleave=()=>lane.classList.remove("drop-target");
      lane.ondrop=e=>{e.preventDefault();lane.classList.remove("drop-target");if(!state.editable||track.locked)return;const d=readDrag(e);if(!d)return;const raw=(e.clientX-lane.getBoundingClientRect().left)/this.zoom*TICKS;
        const start=snap(doc,Math.max(0,raw-(d.kind==="clip"&&Number.isFinite(d.offset)?d.offset:0)));this.handlers.drop(d,track.id,start);};
      lane.onclick=e=>{if(e.target===lane)this.handlers.seek(this.timeAt(e,lane,doc));};
      for(const c of track.clips){const a=state.assets.get(c.asset_id);const title=c.text??a?.filename??"Média indisponible";const clip=node("button","clip "+(c.asset_id===null?"caption":a?.kind||""),title);clip.dataset.clip=c.id;clip.setAttribute("aria-pressed",String(c.id===selected));clip.setAttribute("aria-label",title+" · "+track.name);clip.title=title;clip.style.left=c.start/TICKS*this.zoom+"px";clip.style.width=Math.max(1,c.duration/TICKS*this.zoom)+"px";clip.draggable=state.editable&&!track.locked;
        clip.onclick=()=>this.handlers.select(c.id);clip.ondragstart=e=>{const offset=Math.max(0,Math.min(c.duration-1,(e.clientX-clip.getBoundingClientRect().left)/this.zoom*TICKS));dragData(e,{kind:"clip",id:c.id,offset});};lane.append(clip);}
      row.append(label,lane);this.root.append(row);
    }
    if(!doc.tracks.length)this.root.append(node("p","hint","Ajouter une piste pour commencer."));
    this.head(head);
  }
  head(value){for(const lane of this.root.querySelectorAll(".lane,.ruler")){let h=lane.querySelector(".playhead");if(!h){h=node("div","playhead");lane.append(h);}h.style.left=value/TICKS*this.zoom+"px";}}
}
