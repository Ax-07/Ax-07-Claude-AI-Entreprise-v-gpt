"use strict";
import {addTrack,insert,updateClip,splitClip,findClip,compatible,ticks,snap,seconds} from "/studio/commands.js";
const $=id=>document.getElementById(id);
let state=null,recovered=null,busy=false,objectUrl=null,previewController=null;
const operations=["authorize","transfer","draft","place","trim","split","undo","redo","revoke","reconcile","preview"];
const CHUNK=128*1024,MAX_CREATIVE=4*1024*1024;
function clearPreview(){
  if(previewController){previewController.abort();previewController=null;}
  $("media").replaceChildren();
  if(objectUrl){URL.revokeObjectURL(objectUrl);objectUrl=null;}
}
function fillSelect(id,items,placeholder){
  const node=$(id),old=node.value;node.replaceChildren(new Option(placeholder,""));
  for(const [value,name] of items)node.append(new Option(name,value));
  if(Array.from(node.options).some(o=>o.value===old))node.value=old;
}
function render(){
  const s=state,c=s?.consent,i=s?.imported;
  const ready=!busy&&s&&$("confirm").checked;
  $("inspect").disabled=$("recover-consent").disabled=busy;
  fillSelect("target-track",(s?.project.document.tracks||[]).filter(t=>i&&!t.locked&&compatible(t,i)).map(t=>[t.id,t.name]),"Nouvelle piste");
  fillSelect("target-clip",(s?.project.document.tracks||[]).flatMap(t=>t.clips.filter(x=>i&&!t.locked&&x.asset_id===i.asset_id).map(x=>[x.id,t.name+" — "+seconds(x.start)+" s"])),"Aucun");
  const selected=$("target-clip").value;
  $("trim").disabled=$("split").disabled=!(ready&&c?.state==="authorized"&&i&&selected);
  $("target-track").disabled=$("target-clip").disabled=$("split-at").disabled=busy||!s;
  $("project").disabled=$("job").disabled=busy;
  $("authorize").disabled=!(ready&&!c);
  $("transfer").disabled=!(ready&&c?.state==="authorized");
  $("draft").disabled=!(ready&&c?.state==="authorized"&&i&&!s.project.document.asset_ids.includes(i.asset_id));
  $("place").disabled=!(ready&&c?.state==="authorized"&&i);
  for(const name of ["undo","redo"])$(name).disabled=!(ready&&s.history_targets?.[name]);
  for(const id of ["clip-start","clip-in","clip-duration"])$(id).disabled=busy||!s;
  $("timeline-summary").textContent=s?s.project.document.tracks.length+" piste(s), "+
    s.project.document.tracks.reduce((n,t)=>n+t.clips.length,0)+" clip(s), révision "+s.project.revision:"";
  $("preview").disabled=!(ready&&c?.state==="authorized"&&i&&s.project.document.asset_ids.includes(i.asset_id));
  const editor=$("native-editor");
  editor.hidden=!(s&&!busy&&c?.state==="authorized"&&i&&s.project.document.asset_ids.includes(i.asset_id));
  if(!editor.hidden)editor.href="/studio/montage.html?"+new URLSearchParams({creative:"1",project:s.project.id,job:s.reference.id});
  else editor.removeAttribute("href");
  $("revoke").disabled=!(!busy&&$("confirm").checked&&(c?.state==="authorized"||recovered?.consent.state==="authorized"));
  $("reconcile").disabled=!(ready&&c?.state==="revoked"&&i&&i.license_version===1);
  $("details").textContent=s?JSON.stringify({projet:s.project.id,revision:s.project.revision,reference:s.reference.id,
    type:s.reference.mime,sha256:s.reference.sha256,consentement:c?.state||"absent",media:i?.asset_id||"non importé",
    associe:!!(i&&s.project.document.asset_ids.includes(i.asset_id)),
    historique:s.history_targets,droits:"non accordés"},null,2):
    recovered?JSON.stringify({historique_seulement:true,projet:recovered.consent.project_id,
      reference:recovered.consent.reference.id,sha256:recovered.consent.reference.sha256,
      consentement:recovered.consent.state,droits:"non accordés"},null,2):"";
}
async function request(action,data){
  const r=await fetch("/api/studio-creative/"+action,{method:"POST",credentials:"same-origin",
    headers:{"Content-Type":"application/json","X-AI-Studio":"1"},cache:"no-store",body:JSON.stringify(data)});
  if(!r.ok)throw Error("Refus HTTP "+r.status);
  return action==="preview"?r.blob():r.json();
}
async function inspect(){
  state=await request("inspect",{project_id:$("project").value.trim(),job_id:$("job").value.trim()});
  recovered=null;
}
async function recover(){
  state=null;
  recovered=await request("recover-consent",{project_id:$("project").value.trim(),job_id:$("job").value.trim()});
  if(recovered.historical_only!==true||recovered.rights_granted!==false||recovered.render_allowed!==false)throw Error("Contrat historique invalide");
}
async function previewBlob(s,i){
  const body={project_id:s.project.id,asset_id:i.asset_id,
    expected_revision:s.project.revision,version:1,sha256:i.sha256,confirmed:true};
  const size=s.reference.size_bytes,mime=s.reference.mime;
  if(!Number.isSafeInteger(size)||size<=0||size>MAX_CREATIVE||!["image/png","video/mp4","audio/wav"].includes(mime))throw Error("Référence hors limites");
  const controller=new AbortController();previewController=controller;
  const signal=controller.signal;
  const bytes=new Uint8Array(size);
  const ranged=size>CHUNK;
  for(let start=0;start<size;start+=CHUNK){
    const end=Math.min(start+CHUNK,size)-1;
    const headers={"Content-Type":"application/json","X-AI-Studio":"1"};
    if(ranged)headers.Range="bytes="+start+"-"+end;
    const r=await fetch("/api/studio-creative/"+(ranged?"preview-range":"preview"),{method:"POST",
      credentials:"same-origin",headers,cache:"no-store",body:JSON.stringify(body),signal});
    if(r.status!==(ranged?206:200)||r.headers.get("Content-Type")!==mime||
       r.headers.get("Content-Length")!==String(end-start+1)||
       (ranged&&r.headers.get("Content-Range")!=="bytes "+start+"-"+end+"/"+size))throw Error("Aperçu refusé ou incomplet");
    // Pas de lecture non bornée, même si le serveur déclare une taille différente.
    const reader=r.body.getReader();
    let pos=start;
    try{
      while(true){
        const {done,value}=await reader.read();
        if(done)break;
        if(pos+value.length>end+1)throw Error("Plage excédentaire");
        bytes.set(value,pos);pos+=value.length;
      }
    }finally{await reader.cancel();reader.releaseLock();}
    if(pos!==end+1||signal.aborted)throw Error("Plage incomplète ou annulée");
  }
  const hash=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),x=>x.toString(16).padStart(2,"0")).join("");
  if(hash!==i.sha256||signal.aborted)throw Error("Empreinte d'aperçu divergente ou annulée");
  if(previewController!==controller)throw Error("Aperçu annulé");
  previewController=null;
  return new Blob([bytes],{type:mime});
}
async function action(name){
  if(busy)return;
  clearPreview();
  busy=true;
  const s=state,confirmed=$("confirm").checked;
  $("confirm").checked=false;
  render();
  try{
    if(name==="inspect"){await inspect();$("status").textContent="Références chargées";return;}
    if(name==="recover-consent"){await recover();$("status").textContent="Consentement historique chargé";return;}
    if(name==="revoke"&&recovered){
      if(!confirmed||recovered.consent.state!=="authorized")throw Error("Confirmation requise");
      await request("revoke",{reference:recovered.consent.reference,expected_version:recovered.consent.version,confirmed:true});
      await recover();$("status").textContent="Consentement historique révoqué";return;
    }
    if(!s||!confirmed)throw Error("Confirmation requise");
    const i=s.imported,base={project_id:s.project.id,reference:s.reference,confirmed:true};
    if(name==="authorize"||name==="transfer"){
      await request(name,{...base,expected_version:name==="authorize"?0:1});
    }else if(name==="revoke"){
      await request(name,{reference:s.reference,expected_version:1,confirmed:true});
    }else if(name==="reconcile"){
      await request(name,{asset_id:i.asset_id,expected_version:i.license_version,confirmed:true});
    }else if(name==="draft"){
      const doc=JSON.parse(JSON.stringify(s.project.document));
      doc.asset_ids.push(i.asset_id);
      await request("draft",{project_id:s.project.id,expected_revision:s.project.revision,document:doc,
        sources:[...s.sources,{asset_id:i.asset_id,version:1,sha256:i.sha256}],confirmed:true});
    }else if(["place","trim","split"].includes(name)){
      const doc=JSON.parse(JSON.stringify(s.project.document));
      const asset={id:i.asset_id,kind:i.kind,duration_ticks:i.duration_ticks};
      const assets=new Map([[i.asset_id,asset]]);
      if(name==="split"){
        const clip=findClip(doc,$("target-clip").value);
        if(!clip||clip.clip.asset_id!==i.asset_id)throw Error("Clip hors média sélectionné");
        splitClip(doc,assets,clip.clip.id,snap(doc,ticks($("split-at").value)));
      }else{
        const start=snap(doc,ticks($("clip-start").value));
        const props={start,source_in:ticks($("clip-in").value),duration:ticks($("clip-duration").value)};
        if(name==="place"){
          const existing=$("target-track").value;
          // Native insert uses full source duration. Place first on an empty
          // track, then trim/move using updateClip before the only server CAS.
          const temp=addTrack(doc,asset.kind==="audio"?"audio":"video");
          const clip=insert(doc,assets,i.asset_id,temp,0);
          updateClip(doc,assets,clip,existing||temp,props);
          if(existing)doc.tracks=doc.tracks.filter(t=>t.id!==temp);
        }else{
          const clip=findClip(doc,$("target-clip").value);
          if(!clip||clip.clip.asset_id!==i.asset_id)throw Error("Clip hors média sélectionné");
          updateClip(doc,assets,clip.clip.id,$("target-track").value||clip.track.id,props);
        }
      }
      const sources=s.sources.some(x=>x.asset_id===i.asset_id)?s.sources:
        [...s.sources,{asset_id:i.asset_id,version:1,sha256:i.sha256}];
      await request("draft",{project_id:s.project.id,expected_revision:s.project.revision,
        document:doc,sources,confirmed:true});
    }else if(name==="undo"||name==="redo"){
      const target=s.history_targets?.[name];
      if(!target)throw Error("Cible historique indisponible");
      await request("history",{project_id:s.project.id,expected_revision:s.project.revision,action:name,
        target_revision:target.target_revision,document_sha256:target.document_sha256,
        sources:target.sources,confirmed:true});
    }else if(name==="preview"){
      const blob=await previewBlob(s,i);
      if(!["image/png","video/mp4","audio/wav"].includes(blob.type))throw Error("Type refusé");
      objectUrl=URL.createObjectURL(blob);
      const el=document.createElement(blob.type==="image/png"?"img":blob.type==="video/mp4"?"video":"audio");
      el.src=objectUrl;el.controls=true;el.alt="Aperçu du média autorisé";
      $("media").append(el);$("status").textContent="Aperçu local chargé";return;
    }
    await inspect();$("status").textContent="Opération confirmée";
  }catch(e){state=null;recovered=null;clearPreview();$("status").textContent=String(e.message||"Opération refusée");}
  finally{busy=false;render();}
}
for(const name of ["inspect","recover-consent",...operations])$(name).addEventListener("click",()=>action(name));
for(const id of ["project","job"])$(id).addEventListener("input",()=>{state=null;recovered=null;$("confirm").checked=false;clearPreview();render();});
$("target-clip").addEventListener("change",()=>{
  const found=state&&findClip(state.project.document,$("target-clip").value);
  if(found){$("target-track").value=found.track.id;
    $("clip-start").value=seconds(found.clip.start);$("clip-in").value=seconds(found.clip.source_in);
    $("clip-duration").value=seconds(found.clip.duration);}
  $("confirm").checked=false;render();
});
$("confirm").addEventListener("change",render);
$("target-track").addEventListener("change",()=>{$("confirm").checked=false;render();});
for(const id of ["clip-start","clip-in","clip-duration","split-at"])$(id).addEventListener("input",()=>{$("confirm").checked=false;render();});
$("clear").addEventListener("click",clearPreview);
window.addEventListener("pagehide",clearPreview);
render();