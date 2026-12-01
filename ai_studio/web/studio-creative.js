"use strict";
import {addTrack,insert,updateClip,ticks,snap} from "/studio/commands.js";
const $=id=>document.getElementById(id);
let state=null,busy=false,objectUrl=null;
const operations=["authorize","transfer","draft","place","revoke","reconcile","preview"];
function clearPreview(){
  $("media").replaceChildren();
  if(objectUrl){URL.revokeObjectURL(objectUrl);objectUrl=null;}
}
function render(){
  const s=state,c=s?.consent,i=s?.imported;
  const ready=!busy&&s&&$("confirm").checked;
  $("inspect").disabled=busy;
  $("project").disabled=$("job").disabled=busy;
  $("authorize").disabled=!(ready&&!c);
  $("transfer").disabled=!(ready&&c?.state==="authorized");
  $("draft").disabled=!(ready&&c?.state==="authorized"&&i&&!s.project.document.asset_ids.includes(i.asset_id));
  $("place").disabled=!(ready&&c?.state==="authorized"&&i);
  for(const id of ["clip-start","clip-in","clip-duration"])$(id).disabled=busy||!s;
  $("timeline-summary").textContent=s?s.project.document.tracks.length+" piste(s), "+
    s.project.document.tracks.reduce((n,t)=>n+t.clips.length,0)+" clip(s), révision "+s.project.revision:"";
  $("preview").disabled=!(ready&&c?.state==="authorized"&&i&&s.project.document.asset_ids.includes(i.asset_id));
  $("revoke").disabled=!(ready&&c?.state==="authorized");
  $("reconcile").disabled=!(ready&&c?.state==="revoked"&&i&&i.license_version===1);
  $("details").textContent=s?JSON.stringify({projet:s.project.id,revision:s.project.revision,reference:s.reference.id,
    type:s.reference.mime,sha256:s.reference.sha256,consentement:c?.state||"absent",media:i?.asset_id||"non importé",
    associe:!!(i&&s.project.document.asset_ids.includes(i.asset_id)),droits:"non accordés"},null,2):"";
}
async function request(action,data){
  const r=await fetch("/api/studio-creative/"+action,{method:"POST",credentials:"same-origin",
    headers:{"Content-Type":"application/json","X-AI-Studio":"1"},cache:"no-store",body:JSON.stringify(data)});
  if(!r.ok)throw Error("Refus HTTP "+r.status);
  return action==="preview"?r.blob():r.json();
}
async function inspect(){
  state=await request("inspect",{project_id:$("project").value.trim(),job_id:$("job").value.trim()});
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
    }else if(name==="place"){
      const doc=JSON.parse(JSON.stringify(s.project.document));
      const asset={id:i.asset_id,kind:i.kind,duration_ticks:i.duration_ticks};
      const assets=new Map([[i.asset_id,asset]]);
      const tid=addTrack(doc,asset.kind==="audio"?"audio":"video");
      const start=snap(doc,ticks($("clip-start").value));
      const clip=insert(doc,assets,i.asset_id,tid,start);
      updateClip(doc,assets,clip,tid,{start,source_in:ticks($("clip-in").value),
        duration:ticks($("clip-duration").value)});
      const sources=s.sources.some(x=>x.asset_id===i.asset_id)?s.sources:
        [...s.sources,{asset_id:i.asset_id,version:1,sha256:i.sha256}];
      await request("draft",{project_id:s.project.id,expected_revision:s.project.revision,
        document:doc,sources,confirmed:true});
    }else if(name==="preview"){
      const blob=await request("preview",{project_id:s.project.id,asset_id:i.asset_id,
        expected_revision:s.project.revision,version:1,sha256:i.sha256,confirmed:true});
      if(!["image/png","video/mp4","audio/wav"].includes(blob.type))throw Error("Type refusé");
      objectUrl=URL.createObjectURL(blob);
      const el=document.createElement(blob.type==="image/png"?"img":blob.type==="video/mp4"?"video":"audio");
      el.src=objectUrl;el.controls=true;el.alt="Aperçu du média autorisé";
      $("media").append(el);$("status").textContent="Aperçu local chargé";return;
    }
    await inspect();$("status").textContent="Opération confirmée";
  }catch(e){state=null;clearPreview();$("status").textContent=String(e.message||"Opération refusée");}
  finally{busy=false;render();}
}
for(const name of ["inspect",...operations])$(name).addEventListener("click",()=>action(name));
for(const id of ["project","job"])$(id).addEventListener("input",()=>{state=null;$("confirm").checked=false;clearPreview();render();});
$("confirm").addEventListener("change",render);
$("clear").addEventListener("click",clearPreview);
window.addEventListener("pagehide",clearPreview);
render();