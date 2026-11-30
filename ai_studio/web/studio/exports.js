/* File d'export : seulement mise en file / suivi / annulation, jamais de commande utilisateur. */
import {api} from "./state.js";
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
    el("export-panel").addEventListener("toggle",()=>{
      this.stop();
      if(el("export-panel").open){this.refresh();this.timer=setInterval(()=>{if(!document.hidden)this.refresh();},2000);}
    });
    window.addEventListener("pagehide",()=>this.stop());
  }
  stop(){clearInterval(this.timer);this.timer=null;}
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
      if(["queued","running"].includes(job.status)){
        const cancel=document.createElement("button");cancel.textContent="Annuler l’export "+job.id.slice(0,8);
        cancel.onclick=()=>this.action(async()=>{await api("exports/"+job.id+"/cancel",{});});row.append(cancel);
      }
      root.append(row);
    }
    if(!jobs.length)root.textContent="Aucun export.";
  }
}
