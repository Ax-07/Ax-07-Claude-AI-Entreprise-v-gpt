import {findClip,compatible,seconds,ticks} from "./commands.js";
import {DEFAULTS,AUDIO,VISUAL,FADE_KEYS,textTrack} from "./effects.js";
export function renderInspector(el,state,id){
  const found=findClip(state.document,id);el("properties").hidden=!found;el("split").disabled=!found||!state.editable||found.track.locked;el("delete-clip").disabled=el("split").disabled;
  if(!found){el("selection").textContent="Sélectionner un clip";return;}
  const {track,clip}=found,a=state.assets.get(clip.asset_id),textual=clip.asset_id===null;
  const disabled=!state.editable||track.locked,e={...DEFAULTS,...clip.effects};
  el("selection").textContent=(textual?clip.text:a?.filename||"Média")+" · "+track.name;
  for(const [key,value] of [["start",clip.start],["in",clip.source_in],["duration",clip.duration]]){el("clip-"+key).value=seconds(value);el("clip-"+key).disabled=disabled||(key==="in"&&(textual||a?.kind==="image"));}
  const choice=el("clip-track");choice.replaceChildren();
  for(const t of state.document.tracks.filter(t=>(textual?textTrack(t):compatible(t,a))&&(!t.locked||t.id===track.id))){const opt=document.createElement("option");opt.value=t.id;opt.textContent=t.name;choice.append(opt);}
  choice.value=track.id;choice.disabled=disabled;el("apply-clip").disabled=disabled;
  el("clip-text").hidden=el("text-label").hidden=!textual;el("clip-text").disabled=!textual||disabled;el("clip-text").value=clip.text||"";
  for(const [group,keys,visible] of [["audio-effects",AUDIO,!textual&&a?.kind!=="image"],["visual-effects",VISUAL,!textual&&a?.kind!=="audio"]]){
    el(group).hidden=!visible;
    for(const k of keys){const input=el("fx-"+k);input.value=FADE_KEYS.includes(k)?seconds(e[k]):String(e[k]);input.disabled=disabled||!visible;}
  }
}
export function readInspector(el){
  const props={start:ticks(el("clip-start").value),source_in:ticks(el("clip-in").value),duration:ticks(el("clip-duration").value)};
  if(!el("clip-text").hidden)props.text=el("clip-text").value;
  else{
    const effects={};
    for(const k of [...AUDIO,...VISUAL]){
      const input=el("fx-"+k);if(input.disabled)continue;
      if(input.value.trim()==="")throw Error("Propriété requise");
      const value=FADE_KEYS.includes(k)?ticks(input.value):Number(input.value);
      if(!Number.isSafeInteger(value))throw Error("Valeur entière requise");
      if(value!==DEFAULTS[k])effects[k]=value;
    }
    props.effects=effects;
  }
  return {tid:el("clip-track").value,props};
}
