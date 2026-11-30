import {EditorState} from "./state.js";
import {addTrack,toggleTrack,insert,updateClip,splitClip,findClip,snap,seconds} from "./commands.js";
import {renderLibrary} from "./library.js";
import {Timeline} from "./timeline.js";
import {Playhead} from "./playhead.js";
import {renderInspector,readInspector} from "./inspector.js";
const el=id=>document.getElementById(id);
const id=new URLSearchParams(location.search).get("project");
let selected=null;
const state=new EditorState(id,render);
const select=id=>{selected=id;render();};
const edit=(fn,choose=true)=>state.edit(fn,choose?id=>{selected=id;}:null);
const timeline=new Timeline(el("timeline-grid"),{
  seek:v=>head.set(v),select,
  toggle:(id,key)=>edit(doc=>toggleTrack(doc,id,key),false),
  drop:(data,tid,start)=>edit((doc,assets)=>data.kind==="asset"?insert(doc,assets,data.id,tid,start):updateClip(doc,assets,data.id,tid,{start}))
});
const head=new Playhead(()=>{if(state.document){head.render(el);timeline.head(head.value);renderMonitor();}});
function renderMonitor(){
  const root=el("monitor");root.replaceChildren();
  const active=state.document.tracks.filter(t=>!t.hidden&&!t.muted).flatMap(t=>t.clips.filter(c=>c.start<=head.value&&head.value<c.start+c.duration).map(c=>({t,c})));
  for(const {t,c} of active){const line=document.createElement("span");line.textContent=t.name+" · "+(state.assets.get(c.asset_id)?.filename||"Média");root.append(line);}
  if(!active.length)root.textContent="Aucun clip à cette position";
}
function renderLibraryOnly(){if(state.document)renderLibrary(el("media-list"),state,el("search").value,el("filter").value,(aid,tid)=>edit((doc,assets)=>insert(doc,assets,aid,tid,snap(doc,head.value))));}
function render(){
  el("status").textContent=state.message;el("reload").disabled=state.busy;
  if(!state.project)return;
  el("workspace").hidden=false;el("project-name").textContent=state.document.name+(state.document.archived?" · Archivé":"");
  for(const key of ["add-track","track-type","file"])el(key).disabled=!state.editable;
  el("upload").querySelector("button").disabled=!state.editable;
  el("undo").disabled=!state.editable||!state.project.can_undo;el("redo").disabled=!state.editable||!state.project.can_redo;
  if(!findClip(state.document,selected))selected=null;
  renderLibraryOnly();timeline.render(state,selected,head.value);renderInspector(el,state,selected);head.render(el);renderMonitor();
}
function error(e){el("status").textContent=e.message;}
el("reload").onclick=()=>state.load();
el("fullscreen").onclick=async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen();}catch(e){error(e);}};
document.addEventListener("fullscreenchange",()=>{el("fullscreen").textContent=document.fullscreenElement?"Quitter le plein écran":"Plein écran";});
el("search").oninput=renderLibraryOnly;el("filter").onchange=renderLibraryOnly;
el("upload").onsubmit=async e=>{e.preventDefault();const f=el("file").files[0];if(f&&await state.upload(f))el("file").value="";};
el("add-track").onclick=()=>edit(doc=>addTrack(doc,el("track-type").value),false);
el("undo").onclick=()=>state.history("undo");el("redo").onclick=()=>state.history("redo");
el("properties").onsubmit=e=>{e.preventDefault();try{const {tid,props}=readInspector(el);edit((doc,assets)=>updateClip(doc,assets,selected,tid,props));}catch(e){error(e);}};
el("split").onclick=()=>edit((doc,assets)=>splitClip(doc,assets,selected,head.value));
el("zoom").oninput=()=>{timeline.zoom=Number(el("zoom").value);el("zoom-value").textContent=timeline.zoom+" px/s";timeline.render(state,selected,head.value);};
el("time").onchange=()=>{try{head.fromSeconds(el("time").value);timeline.render(state,selected,head.value);}catch(e){error(e);}};
el("backward").onclick=()=>head.step(state.document,-1);el("forward").onclick=()=>head.step(state.document,1);
window.addEventListener("beforeunload",e=>{if(state.busy){e.preventDefault();e.returnValue="";}});
if(id&&/^[0-9a-f]{32}$/.test(id))state.load();else{el("status").textContent="Identifiant de projet invalide. Retourner aux projets.";el("reload").disabled=true;}
