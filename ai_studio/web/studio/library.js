import {TICKS,seconds,compatible} from "./commands.js";
export const DRAG="application/x-command-hq-clip";
/* Glisser en cours (le contenu de dataTransfer est illisible pendant le survol) : sert au fantôme de dépôt. */
export const dragging={current:null};
export function dragData(event,data){dragging.current=data;event.dataTransfer.setData(DRAG,JSON.stringify(data));event.dataTransfer.effectAllowed=data.kind==="asset"?"copy":"move";}
export function readDrag(event){try{const d=JSON.parse(event.dataTransfer.getData(DRAG));if(["asset","clip"].includes(d.kind)&&/^[0-9a-f]{32}$/.test(d.id))return d;}catch{}return null;}
export function renderLibrary(root,state,search,filter,add){
  root.replaceChildren();
  for(const a of state.assets.values()){
    if(filter&&a.kind!==filter||!a.filename.toLocaleLowerCase().includes(search.toLocaleLowerCase()))continue;
    const card=document.createElement("article");card.className="media-card";card.dataset.asset=a.id;card.draggable=state.editable;
    card.ondragstart=e=>dragData(e,{kind:"asset",id:a.id,duration:a.kind==="image"?5*TICKS:a.duration_ticks});card.ondragend=()=>{dragging.current=null;};
    const name=document.createElement("strong");name.textContent=a.filename;
    const meta=document.createElement("span");meta.className="meta";meta.textContent=a.kind+" · "+(a.kind==="image"?"image fixe":seconds(a.duration_ticks)+" s")+" · Licence : "+a.license.status;
    const choice=document.createElement("select");choice.setAttribute("aria-label","Piste pour "+a.filename);
    for(const t of state.document.tracks.filter(t=>!t.locked&&compatible(t,a))){const opt=document.createElement("option");opt.value=t.id;opt.textContent=t.name;choice.append(opt);}
    const button=document.createElement("button");button.textContent="Ajouter "+a.filename;button.disabled=!state.editable||!choice.options.length;choice.disabled=button.disabled;
    button.onclick=()=>add(a.id,choice.value);card.append(name,meta,choice,button);root.append(card);
  }
  if(!root.childElementCount)root.textContent="Aucun média correspondant.";
}
