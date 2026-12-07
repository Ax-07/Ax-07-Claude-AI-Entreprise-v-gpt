import {EditorState} from "./state.js";
import {CreativeEditorState} from "./creative-state.js";
import {addTrack,toggleTrack,insert,insertText,updateClip,splitClip,trimClip,deleteClip,findClip,snap,seconds,ticks,editPoints,TICKS,MAX_TIME} from "./commands.js";
import {renderLibrary} from "./library.js";
import {Timeline} from "./timeline.js";
import {Playhead} from "./playhead.js";
import {Preview,endTime} from "./preview.js";
import {ScopedMonitor} from "./creative-monitor.js";
import {ExportPanel} from "./exports.js";
import {ArrangementPanel} from "./arrangement.js";
import {renderInspector,readInspector} from "./inspector.js";
import {textTrack} from "./effects.js";
const el=id=>document.getElementById(id);
const params=new URLSearchParams(location.search),id=params.get("project"),scoped=params.get("creative")==="1";
let selected=null;
function confirmExact(proposal){
  const dialog=el("scoped-confirm-dialog");
  el("scoped-proposal").textContent=JSON.stringify(proposal,null,2);
  dialog.returnValue="refused";
  return new Promise(resolve=>{
    dialog.addEventListener("close",()=>{const accepted=dialog.returnValue==="accepted";
      el("scoped-proposal").textContent="";resolve(accepted);},{once:true});
    dialog.showModal();
  });
}
el("scoped-accept").onclick=()=>el("scoped-confirm-dialog").close("accepted");
el("scoped-reject").onclick=()=>el("scoped-confirm-dialog").close("refused");
const state=scoped?new CreativeEditorState(id,params.get("job"),render,confirmExact):new EditorState(id,render);
const select=id=>{selected=id;render();};
const edit=(fn,choose=true)=>state.edit(fn,choose?id=>{selected=id;}:null);
const timeline=new Timeline(el("timeline-grid"),{
  seek:v=>{preview.pause();head.set(v);},select,
  toggle:(id,key)=>edit(doc=>toggleTrack(doc,id,key),false),
  drop:(data,tid,start)=>edit((doc,assets)=>data.kind==="asset"?insert(doc,assets,data.id,tid,start):updateClip(doc,assets,data.id,tid,{start})),
  trim:(cid,edge,time)=>edit((doc,assets)=>trimClip(doc,assets,cid,edge,time)),
  refresh:()=>render()
});
const head=new Playhead(()=>{if(state.document){head.render(el);timeline.head(head.value);preview.sync();}});
// L'éditeur Creative réutilise la timeline/inspection native mais ne
// doit jamais appeler le stream générique (même automatiquement).
const preview=scoped?new ScopedMonitor(el,head,()=>state,confirmExact):
  new Preview(el("monitor"),el("preview-status"),el("play"),head,()=>state);
const exportsPanel=scoped?null:new ExportPanel(el,()=>state);
const arrangementPanel=scoped?null:new ArrangementPanel(el,()=>state);
if(scoped){
  el("editor-home").href="/studio-creative";el("editor-home").textContent="← Studio / Creative";
  el("scoped-editor-note").hidden=false;
  el("upload").hidden=el("export-panel").hidden=el("arrangement-panel").hidden=el("assistant-open").hidden=true;
  el("scoped-preview-controls").hidden=false;
  el("scoped-preview-open").onclick=()=>preview.open();
  el("scoped-preview-close").onclick=()=>preview.clear();
}
function renderLibraryOnly(){if(state.document)renderLibrary(el("media-list"),state,el("search").value,el("filter").value,(aid,tid)=>edit((doc,assets)=>insert(doc,assets,aid,tid,snap(doc,head.value))));}
/* Format du projet : proportions du moniteur et dimensions réelles de chaque qualité d'export (profiles.py). */
const PROFILES={draft:["Brouillon",854,480],standard:["Standard",1280,720],high:["Haute",1920,1080],uhd:["UHD",3840,2160]};
function formatView(s){
  const w=s.width,h=s.height,ws=el("workspace");ws.style.setProperty("--rw",w);ws.style.setProperty("--rh",h);ws.classList.toggle("vertical",h>w);
  for(const o of el("export-profile").options){const p=PROFILES[o.value];if(!p)continue;const k=Math.min(1,p[1]/Math.max(w,h),p[2]/Math.min(w,h));
    o.textContent=p[0]+" · "+(Math.max(2,Math.floor(w*k/2)*2))+"×"+(Math.max(2,Math.floor(h*k/2)*2));}
  el("project-format").textContent=w===h?"1:1":w>h?"16:9":"9:16";
}
function render(){
  el("status").textContent=state.message;el("reload").disabled=state.busy;
  if(state.busy){if(scoped)preview.clear();else preview.pause();}
  if(scoped)preview.controls();else el("play").disabled=state.busy;
  exportsPanel?.controls();arrangementPanel?.controls();
  if(!state.project){el("workspace").hidden=true;return;}
  el("workspace").hidden=false;formatView(state.document.settings);el("project-name").textContent=state.document.name+(state.document.archived?" · Archivé":"");
  for(const key of ["add-track","track-type"])el(key).disabled=!state.editable;
  el("file").disabled=el("upload").querySelector("button").disabled=scoped||!state.editable;
  el("undo").disabled=!state.editable||!state.project.can_undo;el("redo").disabled=!state.editable||!state.project.can_redo;
  if(!findClip(state.document,selected))selected=null;
  const target=el("caption-track"),old=target.value;target.replaceChildren();
  for(const t of state.document.tracks.filter(t=>textTrack(t)&&!t.locked)){const opt=document.createElement("option");opt.value=t.id;opt.textContent=t.name;target.append(opt);}
  if(Array.from(target.options).some(o=>o.value===old))target.value=old;
  for(const input of el("add-caption").elements)input.disabled=!state.editable||!target.options.length;
  renderLibraryOnly();timeline.render(state,selected,head.value);renderInspector(el,state,selected);head.render(el);preview.sync();
}
function error(e){el("status").textContent=e.message;}
el("reload").onclick=()=>{preview.clear();state.load();};
el("assistant-open").onclick=()=>{const p=el("arrangement-panel");p.open=true;p.scrollIntoView({block:"start",behavior:"smooth"});el("arrangement-brief").focus({preventScroll:true});};
el("play").onclick=()=>preview.toggle();
el("fullscreen").onclick=async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen();}catch(e){error(e);}};
document.addEventListener("fullscreenchange",()=>{el("fullscreen").textContent=document.fullscreenElement?"Quitter le plein écran":"Plein écran";});
el("search").oninput=renderLibraryOnly;el("filter").onchange=renderLibraryOnly;
el("upload").onsubmit=async e=>{e.preventDefault();const f=el("file").files[0];if(f&&await state.upload(f))el("file").value="";};
el("add-track").onclick=()=>edit(doc=>addTrack(doc,el("track-type").value),false);
el("undo").onclick=()=>state.history("undo");el("redo").onclick=()=>state.history("redo");
el("properties").onsubmit=e=>{e.preventDefault();try{const {tid,props}=readInspector(el);edit((doc,assets)=>updateClip(doc,assets,selected,tid,props));}catch(e){error(e);}};
el("add-caption").onsubmit=e=>{e.preventDefault();try{const tid=el("caption-track").value,text=el("caption-text").value,duration=ticks(el("caption-duration").value);edit(doc=>insertText(doc,tid,snap(doc,head.value),text,duration));}catch(e){error(e);}};
el("split").onclick=()=>edit((doc,assets)=>splitClip(doc,assets,selected,head.value));
el("delete-clip").onclick=()=>edit(doc=>deleteClip(doc,selected));
el("magnet").onchange=()=>{timeline.magnet=el("magnet").checked;};
/* Raccourcis clavier (actifs hors des champs de saisie et de la boîte de confirmation). */
function setZoom(v){el("zoom").value=String(Math.max(10,Math.min(160,v)));el("zoom").dispatchEvent(new Event("input"));}
function seek(v){preview.pause();head.set(Math.max(0,Math.min(MAX_TIME,v)));timeline.render(state,selected,head.value);}
const press=id=>{const b=el(id);if(b&&!b.disabled&&!b.closest("[hidden]"))b.click();};
document.addEventListener("keydown",e=>{
  if(!state.document||e.altKey||el("scoped-confirm-dialog").open)return;
  const t=e.target,tag=t?.tagName;
  if(["INPUT","SELECT","TEXTAREA"].includes(tag)||t?.isContentEditable)return;
  const mod=e.ctrlKey||e.metaKey,k=e.key;
  const onClip=t?.closest?.("#timeline-grid")||t===document.body||t===document.documentElement;
  if(tag==="BUTTON"&&!onClip&&(k===" "||k==="Enter"))return;
  let done=true;
  if(mod&&(k==="z"||k==="Z")&&!e.shiftKey)press("undo");
  else if(mod&&((k==="z"||k==="Z")&&e.shiftKey||k==="y"||k==="Y"))press("redo");
  else if(mod)done=false;
  else if(k===" ")press("play");
  else if(k==="ArrowLeft"||k==="ArrowRight"){const d=k==="ArrowLeft"?-1:1;if(e.shiftKey)seek(snap(state.document,head.value+d*TICKS));else{preview.pause();head.step(state.document,d);}}
  else if(k==="ArrowUp"||k==="ArrowDown"){const pts=editPoints(state.document);const v=k==="ArrowUp"?pts.filter(p=>p<head.value).at(-1):pts.find(p=>p>head.value);if(v!==undefined)seek(v);}
  else if(k==="Home")seek(0);
  else if(k==="End")seek(endTime(state.document));
  else if(k==="s"||k==="S")press("split");
  else if(k==="Delete"||k==="Backspace")press("delete-clip");
  else if((k==="["||k==="]")&&selected&&state.editable)edit((doc,assets)=>trimClip(doc,assets,selected,k==="["?"start":"end",head.value));
  else if(k==="+"||k==="=")setZoom(timeline.zoom+10);
  else if(k==="-"||k==="_")setZoom(timeline.zoom-10);
  else if(k==="Escape"&&selected){selected=null;render();}
  else done=false;
  if(done)e.preventDefault();
});
el("zoom").oninput=()=>{timeline.zoom=Number(el("zoom").value);el("zoom-value").textContent=timeline.zoom+" px/s";timeline.render(state,selected,head.value);};
el("time").onchange=()=>{try{preview.pause();head.fromSeconds(el("time").value);timeline.render(state,selected,head.value);}catch(e){error(e);}};
el("backward").onclick=()=>{preview.pause();head.step(state.document,-1);};el("forward").onclick=()=>{preview.pause();head.step(state.document,1);};
window.addEventListener("pagehide",()=>preview.clear());
document.addEventListener("visibilitychange",()=>{if(document.hidden){if(scoped)preview.clear();else preview.pause();}});
window.addEventListener("beforeunload",e=>{if(state.busy){e.preventDefault();e.returnValue="";}});
if(id&&/^[0-9a-f]{32}$/.test(id)&&(!scoped||/^[0-9a-f]{32}$/.test(params.get("job")||"")))state.load();else{el("status").textContent="Identifiant de projet invalide. Retourner aux projets.";el("reload").disabled=true;}
