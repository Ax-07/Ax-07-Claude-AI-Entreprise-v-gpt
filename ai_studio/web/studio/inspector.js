import {findClip,compatible,seconds,ticks} from "./commands.js";
export function renderInspector(el,state,id){
  const found=findClip(state.document,id);el("properties").hidden=!found;el("split").disabled=!found||!state.editable||found.track.locked;
  if(!found){el("selection").textContent="Sélectionner un clip";return;}
  const {track,clip}=found,a=state.assets.get(clip.asset_id);el("selection").textContent=(a?.filename||"Média")+" · "+track.name;
  for(const [key,value] of [["start",clip.start],["in",clip.source_in],["duration",clip.duration]]){el("clip-"+key).value=seconds(value);el("clip-"+key).disabled=!state.editable||track.locked||(key==="in"&&a?.kind==="image");}
  const choice=el("clip-track");choice.replaceChildren();
  for(const t of state.document.tracks.filter(t=>compatible(t,a)&&(!t.locked||t.id===track.id))){const opt=document.createElement("option");opt.value=t.id;opt.textContent=t.name;choice.append(opt);}
  choice.value=track.id;choice.disabled=!state.editable||track.locked;el("apply-clip").disabled=choice.disabled;
}
export function readInspector(el){return {tid:el("clip-track").value,props:{start:ticks(el("clip-start").value),source_in:ticks(el("clip-in").value),duration:ticks(el("clip-duration").value)}};}
