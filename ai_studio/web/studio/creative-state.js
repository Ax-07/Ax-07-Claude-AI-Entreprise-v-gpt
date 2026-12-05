/* Même éditeur, seules ses opérations de persistance sont raccordées au
 * contrat propriétaire Creative. Pas d'URL générique ni d'autre moteur. */
import {EditorState} from "./state.js";

async function post(action,data,signal){
  const response=await fetch("/api/studio-creative/"+action,{method:"POST",
    credentials:"same-origin",cache:"no-store",signal,
    headers:{"Content-Type":"application/json","X-AI-Studio":"1"},body:JSON.stringify(data)});
  if(!response.ok){const error=Error("Opération Creative refusée (HTTP "+response.status+")");error.status=response.status;throw error;}
  const value=await response.json();
  if(value.rights_granted!==false||value.render_allowed!==false)throw Error("Contrat de brouillon divergent");
  return value;
}

export class CreativeEditorState extends EditorState{
  constructor(id,job,notify,confirm){super(id,notify);this.job=job;this.context=null;this.confirm=confirm;}
  clearContext(){this.project=null;this.context=null;this.assets=new Map();}
  async refresh(){
    this.clearContext();
    const value=await post("editor-context",{project_id:this.id,job_id:this.job});
    if(value.project?.id!==this.id||!Array.isArray(value.assets)||!Array.isArray(value.sources))throw Error("Contexte invalide");
    this.context=value;this.project=value.project;this.assets=new Map(value.assets.map(a=>[a.id,a]));
    this.conflict=false;
  }
  load(){return this.run(async()=>{await this.refresh();},{reload:true});}
  // Relecture sans mutation de l'état éditorial ; aucune nouvelle autorité.
  previewContext(signal){return post("editor-context",{project_id:this.id,job_id:this.job},signal);}
  async apply(action,proposal){
    if(!await this.confirm(proposal))throw Error("Modification non confirmée ; aucune écriture");
    const result=await post(action,{...proposal,confirmed:true});
    // L'effet a pu réussir même si un événement concurrent empêche de
    // relire la nouvelle révision. Ne jamais présenter une vue obsolète.
    try{
      await this.refresh();
      if(this.project.revision!==result.project.revision)throw Error("Révision modifiée après l'enregistrement");
    }catch{
      this.clearContext();this.conflict=true;
      throw Error("Écriture acceptée ; contexte modifié ou indisponible. Recharger avant toute autre action.");
    }
  }
  edit(command,selected){
    if(!this.editable||!this.context)return Promise.resolve(false);
    return this.run(async()=>{
      const doc=structuredClone(this.document),selection=command(doc,this.assets);
      if(!doc.asset_ids.every(id=>this.assets.has(id)))throw Error("Média hors contexte");
      const sources=this.context.sources.filter(s=>doc.asset_ids.includes(s.asset_id));
      if(!sources.length)throw Error("Associer explicitement un média Creative depuis le panneau avant d'éditer");
      await this.apply("draft",{project_id:this.id,expected_revision:this.project.revision,document:doc,sources});
      if(selected)selected(selection);
    });
  }
  history(op){
    if(!this.editable||!this.context)return Promise.resolve(false);
    return this.run(async()=>{
      const target=this.context.history_targets?.[op];
      if(!target)throw Error("Cible historique indisponible");
      await this.apply("history",{project_id:this.id,expected_revision:this.project.revision,action:op,
        target_revision:target.target_revision,document_sha256:target.document_sha256,sources:target.sources});
    });
  }
  upload(){return Promise.resolve(false);}
}
