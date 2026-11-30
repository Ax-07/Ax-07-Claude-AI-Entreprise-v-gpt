import {api} from "./state.js";
import {seconds,TICKS} from "./commands.js";
import {Preview} from "./preview.js";
import {Playhead} from "./playhead.js";

const rights=new Set(["owned","licensed","public_domain"]);
const labels={pending:"En attente d’approbation",approved:"Approuvée",rejected:"Rejetée",applied:"Appliquée"};
function option(select,value,text){const o=document.createElement("option");o.value=value;o.textContent=text;select.append(o);}
const duration=doc=>Math.max(0,...doc.tracks.flatMap(t=>t.clips.map(c=>c.start+c.duration)));

export class ArrangementPanel{
  constructor(el,getState){
    this.el=el;this.getState=getState;this.current=null;this.signature="";
    this.readers={};
    for(const side of ["before","after"]){
      const seek=el("arrangement-seek-"+side),button=el("arrangement-play-"+side);
      let reader;
      const head=new Playhead(()=>{seek.value=String(head.value/TICKS);reader.sync();});
      reader=new Preview(el("arrangement-video-"+side),el("arrangement-preview-"+side),button,head,()=>({document:this.current?.[side],assets:getState().assets,busy:getState().busy}));
      this.readers[side]=reader;
      seek.oninput=()=>{reader.pause();head.set(Number(seek.value)*TICKS);};
      button.onclick=()=>{this.readers[side==="before"?"after":"before"].pause();el("play").textContent==="Pause"&&el("play").click();reader.toggle();};
    }
    el("arrangement-panel").addEventListener("toggle",()=>{if(!el("arrangement-panel").open)this.pause();});
    window.addEventListener("pagehide",()=>this.clearReaders());
    document.addEventListener("visibilitychange",()=>{if(document.hidden)this.pause();});
    el("play").addEventListener("click",()=>this.pause());
    el("arrangement-audit-refresh").onclick=()=>this.action(()=>this.audit());
    el("arrangement-form").onsubmit=e=>{e.preventDefault();this.generate();};
    el("arrangement-refresh").onclick=()=>this.action(async()=>{await this.refresh();this.message("Historique actualisé.");});
    el("arrangement-list").onchange=()=>{
      const id=el("arrangement-list").value;
      if(id)this.action(async()=>this.show(await api(this.path()+"/"+id)));
      else this.show(null);
    };
    el("arrangement-adjust").onsubmit=e=>{e.preventDefault();this.revise();};
    el("arrangement-adjust-op").onchange=()=>this.adjustValue();
    el("arrangement-adjust-clip").onchange=()=>this.adjustValue();
    el("arrangement-confirm").onchange=()=>this.controls();
    for(const op of ["approve","apply","reject"])el("arrangement-"+op).onclick=()=>this.decide(op);
  }
  pause(){for(const reader of Object.values(this.readers))reader.pause();}
  clearReaders(){for(const reader of Object.values(this.readers))reader.clear();}
  async audit(){
    const rows=await api(this.path()+"/audit"),root=this.el("arrangement-audit");root.replaceChildren();
    for(const r of rows){const li=document.createElement("li");li.textContent=labels[r.status]+" · r"+r.revision+" · "+r.created+" · "+r.digest;root.append(li);}
    if(!rows.length)root.textContent="Aucun historique.";
  }
  path(){return "arrangements/"+this.getState().id;}
  message(s){this.el("arrangement-status").textContent=s;}
  action(fn){
    const state=this.getState();
    return state.run(async()=>{
      try{await fn();}catch(e){this.message(e.message);throw e;}
    });
  }
  controls(){
    const e=this.el,s=this.getState(),p=this.current,editable=s.editable;
    const assets=Array.from(s.assets.values()).filter(a=>rights.has(a.license.status));
    const signature=JSON.stringify(assets.map(a=>[a.id,a.filename,a.license.status]));
    if(signature!==this.signature){
      this.signature=signature;
      const select=e("arrangement-media"),selected=new Set(Array.from(select.selectedOptions,o=>o.value));
      select.replaceChildren();
      for(const a of assets){option(select,a.id,a.filename+" · "+a.kind);select.lastChild.selected=selected.has(a.id);}
    }
    for(const input of e("arrangement-form").elements)input.disabled=!editable;
    e("arrangement-generate").disabled=!editable||!assets.length;
    e("arrangement-refresh").disabled=s.busy||!s.project||s.conflict;
    e("arrangement-list").disabled=s.busy||!s.project||s.conflict;
    e("arrangement-audit-refresh").disabled=s.busy||!s.project;
    if(s.busy)this.pause();
    for(const side of ["before","after"]){const disabled=s.busy||!p||!duration(p[side]);e("arrangement-play-"+side).disabled=disabled;e("arrangement-seek-"+side).disabled=disabled;}
    const fresh=editable&&p?.revision===s.project?.revision;
    e("arrangement-confirm").disabled=!(fresh&&p.status==="pending");
    e("arrangement-approve").disabled=!(fresh&&p.status==="pending"&&e("arrangement-confirm").checked);
    e("arrangement-apply").disabled=!(fresh&&p.status==="approved");
    e("arrangement-reject").disabled=!editable||!p||!["pending","approved"].includes(p.status);
    const adjust=Boolean(p?.analysis?.some(a=>a.technical)&&["pending","approved"].includes(p.status));
    e("arrangement-adjust").hidden=!adjust;
    for(const input of e("arrangement-adjust").elements)input.disabled=!(adjust&&fresh);
    if(p)e("arrangement-heading").textContent=labels[p.status]+" · Révision source "+p.revision+
      (p.revision!==s.project?.revision&&["pending","approved"].includes(p.status)?" · Obsolète":"");
  }
  async refresh(){
    const e=this.el,rows=await api(this.path()),select=e("arrangement-list");
    select.replaceChildren();option(select,"","Sélectionner");
    for(const row of rows)option(select,row.id,labels[row.status]+" · r"+row.revision+" · "+row.created);
    if(this.current&&rows.some(r=>r.id===this.current.id)){
      select.value=this.current.id;this.show(await api(this.path()+"/"+this.current.id));
    }else this.show(null);
  }
  comparison(root,doc,limit){
    root.replaceChildren();
    const total=document.createElement("p");total.textContent=doc.tracks.length+" piste(s) · "+seconds(duration(doc))+" s";root.append(total);
    const assets=this.getState().assets;
    for(const t of doc.tracks){
      const section=document.createElement("div");section.className="arrangement-track";
      const title=document.createElement("strong");title.textContent=t.name+" · "+t.type+(t.locked?" · Verrouillée":"");section.append(title);
      const bar=document.createElement("div");bar.className="arrangement-bar";section.append(bar);
      const list=document.createElement("ul");
      for(const c of t.clips){
        const name=c.asset_id===null?c.text:assets.get(c.asset_id)?.filename||c.asset_id;
        const block=document.createElement("span");block.style.left=(100*c.start/limit)+"%";block.style.width=(100*c.duration/limit)+"%";block.title=name;bar.append(block);
        const item=document.createElement("li");item.textContent=name+" · "+seconds(c.start)+" s · entrée "+seconds(c.source_in)+" s · durée "+seconds(c.duration)+" s";list.append(item);
      }
      section.append(list);root.append(section);
    }
  }
  adjustValue(){
    const e=this.el,p=this.current;
    const clip=p?.before.tracks.flatMap(t=>t.clips).find(c=>c.id===e("arrangement-adjust-clip").value);
    const split=e("arrangement-adjust-op").value==="split";
    e("arrangement-adjust-label").textContent=split?"Décalage intérieur (s)":"Nouvelle position (s)";
    e("arrangement-adjust-time").value=clip?seconds(split?Math.floor(clip.duration/2):clip.start):"";
  }
  show(p){
    this.clearReaders();this.current=p;const e=this.el;e("arrangement-detail").hidden=!p;e("arrangement-confirm").checked=false;
    if(p){
      e("arrangement-digest").textContent="Empreinte : "+p.digest;
      e("arrangement-analysis").textContent=p.analysis.length+" média(s) analysé(s), métadonnées et intégrité vérifiées lors de la proposition. "+p.brief;
      const limit=Math.max(1,duration(p.before),duration(p.after));
      this.comparison(e("arrangement-before"),p.before,limit);this.comparison(e("arrangement-after"),p.after,limit);
      for(const side of ["before","after"]){e("arrangement-seek-"+side).max=String(duration(p[side])/TICKS);this.readers[side].head.set(0);}
      const metrics=p.analysis.filter(a=>a.technical).map(a=>{const t=a.technical;return (this.getState().assets.get(a.id)?.filename||a.id)+" : "+(t.video?.scene_ticks.length??0)+" changement(s), RMS "+(t.audio?.rms??"—")+", "+(t.audio?.silences.length??0)+" silence(s)";});
      if(metrics.length)e("arrangement-analysis").textContent+=" · "+metrics.join(" ; ");
      const select=e("arrangement-adjust-clip"),selected=new Set(p.analysis.map(a=>a.id));select.replaceChildren();
      if(metrics.length)for(const track of p.before.tracks)if(!track.locked)for(const clip of track.clips)if(selected.has(clip.asset_id)){
        option(select,clip.id,track.name+" · "+(this.getState().assets.get(clip.asset_id)?.filename||clip.asset_id)+" · "+seconds(clip.start)+" s");
      }
      e("arrangement-adjust-op").value="move";this.adjustValue();
    }
    this.controls();
  }
  generate(){
    const e=this.el,s=this.getState();
    if(!s.editable)return;
    const ids=Array.from(e("arrangement-media").selectedOptions,o=>o.value);
    const duration=Number(e("arrangement-duration").value);
    if(!Number.isInteger(duration)||duration<1||duration>600||ids.length<1||ids.length>12){this.message("Choisir 1 à 12 médias et une durée de 1 à 600 s.");return;}
    const data={expected_revision:s.project.revision,brief:e("arrangement-brief").value,duration_ticks:duration*240000,asset_ids:ids,mode:e("arrangement-mode").value};
    return this.action(async()=>{
      this.show(await api(this.path(),data));await this.refresh();this.message("Proposition créée · montage inchangé.");
    });
  }
  revise(){
    const e=this.el,p=this.current,s=this.getState();
    if(!p||!s.editable||p.revision!==s.project.revision||!["pending","approved"].includes(p.status))return;
    const raw=e("arrangement-adjust-time").value,op=e("arrangement-adjust-op").value;
    const value=Math.round(Number(raw)*TICKS);
    if(raw===""||!Number.isSafeInteger(value)||value<0||!["move","split"].includes(op)){this.message("Valeur d’ajustement invalide.");return;}
    const operation={op,clip_id:e("arrangement-adjust-clip").value,[op==="move"?"start":"offset"]:value};
    return this.action(async()=>{
      const next=await api(this.path()+"/"+p.id+"/revise",{expected_revision:p.revision,digest:p.digest,plan:{schema:2,operations:[operation]}});
      this.show(next);await this.refresh();this.message("Proposition ajustée · ancienne proposition rejetée · montage inchangé.");
    });
  }
  decide(op){
    const p=this.current,s=this.getState();
    if(!p||!s.editable||op==="approve"&&!this.el("arrangement-confirm").checked)return;
    return this.action(async()=>{
      const result=await api(this.path()+"/"+p.id+"/"+op,{expected_revision:p.revision,digest:p.digest});
      if(op==="apply"){s.project=result.project;this.show(result.proposal);}
      else this.show(result);
      await this.refresh();
      this.message(op==="apply"?"Proposition appliquée · nouvelle révision.":op==="approve"?"Approbation enregistrée · montage inchangé.":"Proposition rejetée.");
    });
  }
}
