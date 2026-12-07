/* File d'export : seulement mise en file / suivi / annulation, jamais de commande utilisateur. */
import {api} from "./state.js";
/* Publication (étape 3b) : un export rendu part au Centre de décisions (relecture juridique puis validation). */
async function publication(data){
  const response=await fetch("/api/studio/publication",{method:"POST",headers:{"X-AI-Studio":"1","Content-Type":"application/json"},body:JSON.stringify(data)});
  const value=await response.json();if(!response.ok)throw Error(value.error||"Requête refusée");return value;
}
const published={proposed:"En attente de décision",published:"Publiée",rejected:"Refusée",failed:"Envoi échoué",rendering:"Envoi en cours"};
const labels={queued:"En attente",running:"Rendu en cours",cancelling:"Annulation demandée",
  cancelled:"Annulé",succeeded:"Export validé",failed:"Échec",interrupted:"Interrompu"};
export class ExportPanel{
  constructor(el,getState){
    this.el=el;this.getState=getState;this.busy=false;this.timer=null;
    el("export-enqueue").onclick=()=>this.action(async()=>{
      const p=getState().project;if(!getState().editable)return;
      await api("exports",{project_id:p.id,expected_revision:p.revision,profile:el("export-profile").value});
      el("export-status").textContent="Export ajouté à la file.";
    });
    el("export-refresh").onclick=()=>this.refresh();
    this.channels=null;this.publishing=null;
    el("publish-cancel").onclick=()=>{el("publish-form").hidden=true;this.publishing=null;};
    el("publish-form").onsubmit=e=>{e.preventDefault();this.action(async()=>{
      const job=this.publishing;if(!job)return;
      const r=await publication({action:"propose",export_id:job.id,channel:el("publish-channel").value,title:el("publish-title").value,
        description:el("publish-description").value,tags:el("publish-tags").value,privacy:el("publish-privacy").value,confirm:el("publish-confirm").checked});
      el("publish-form").hidden=true;this.publishing=null;
      el("export-status").textContent="Demande #"+r.approval_id+" créée : relecture juridique, puis ta décision dans le Centre de décisions.";
    });};
    el("export-panel").addEventListener("toggle",()=>{
      this.stop();
      if(el("export-panel").open){this.refresh();this.timer=setInterval(()=>{if(!document.hidden)this.refresh();},2000);}
    });
    window.addEventListener("pagehide",()=>this.stop());
  }
  stop(){clearInterval(this.timer);this.timer=null;}
  async openPublish(job){
    const el=this.el;
    if(!this.channels){const r=await fetch("/api/studio");if(!r.ok)throw Error("Chaînes indisponibles");this.channels=(await r.json()).channels||[];}
    if(!this.channels.length)throw Error("Aucune chaîne YouTube configurée (catalogue/chaines).");
    const select=el("publish-channel");select.replaceChildren();
    for(const c of this.channels){const o=document.createElement("option");o.value=c.id;o.textContent=(c.name||c.id)+(c.active?"":" · inactive");o.dataset.privacy=c.privacy||"private";select.append(o);}
    select.onchange=()=>{el("publish-privacy").value=select.selectedOptions[0]?.dataset.privacy||"private";};select.onchange();
    this.publishing=job;el("publish-export").textContent="Export "+job.id.slice(0,8)+" · "+job.profile+" · révision "+job.revision;
    el("publish-title").value=(this.getState().document?.name||"").slice(0,100);el("publish-description").value="";el("publish-tags").value="";el("publish-confirm").checked=false;
    el("publish-form").hidden=false;el("publish-title").focus();
  }
  controls(){this.el("export-enqueue").disabled=this.busy||!this.getState().editable;this.el("export-refresh").disabled=this.busy;}
  async action(fn){
    if(this.busy)return;
    this.busy=true;this.controls();
    try{await fn();await this.load();}
    catch(e){this.el("export-status").textContent=e.message;}
    finally{this.busy=false;this.controls();}
  }
  refresh(){return this.action(async()=>{});}
  async load(){
    const project=this.getState().project;if(!project)return;
    const jobs=await api("exports?project="+encodeURIComponent(project.id));
    const done=jobs.filter(j=>j.status==="succeeded").map(j=>j.id);
    let states={};if(done.length){try{states=await publication({action:"status",exports:done});}catch{states={};}}
    const root=this.el("export-jobs");root.replaceChildren();
    for(const job of jobs){
      const row=document.createElement("li");row.dataset.exportId=job.id;
      const title=document.createElement("span");title.textContent=(labels[job.status]||job.status)+" · "+job.profile+" · Rév. "+job.revision+" · "+job.id.slice(0,8);
      const progress=document.createElement("progress");progress.max=100;progress.value=job.progress;progress.setAttribute("aria-label","Progression "+job.id.slice(0,8));
      row.append(title,progress,document.createTextNode(job.progress+" %"));
      if(job.started){
        const elapsed=Math.max(0,Math.floor((new Date(job.finished||Date.now())-new Date(job.started))/1000));
        row.append(document.createTextNode(" · "+elapsed+" s écoulées"));
      }
      if(job.error)row.append(document.createTextNode(" · "+job.error));
      if(job.result)row.append(document.createTextNode(" · exports/"+job.result.filename));
      if(job.status==="succeeded"){
        const st=states[job.id];
        if(st){const tag=document.createElement("strong");tag.className="publish-state";tag.textContent=" · "+(published[st.status]||st.status)+(st.approval_id?" (demande #"+st.approval_id+")":"");row.append(tag);}
        if(!st||["rejected","failed"].includes(st.status)){
          const send=document.createElement("button");send.type="button";send.textContent="Envoyer à la validation";send.setAttribute("aria-label","Envoyer l’export "+job.id.slice(0,8)+" à la validation");
          send.onclick=()=>this.action(async()=>this.openPublish(job));row.append(send);
        }
      }
      if(["queued","running"].includes(job.status)){
        const cancel=document.createElement("button");cancel.textContent="Annuler l’export "+job.id.slice(0,8);
        cancel.onclick=()=>this.action(async()=>{await api("exports/"+job.id+"/cancel",{});});row.append(cancel);
      }
      root.append(row);
    }
    if(!jobs.length)root.textContent="Aucun export.";
  }
}
