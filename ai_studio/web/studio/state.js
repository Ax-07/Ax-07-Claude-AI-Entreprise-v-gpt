export async function api(path,data,raw){
  const options={cache:"no-store"};
  if(data!==undefined||raw){options.method="POST";options.headers={"X-AI-Studio":"1","Content-Type":raw?"application/octet-stream":"application/json"};options.body=raw||JSON.stringify(data);}
  const response=await fetch("/api/studio-edit/"+path,options);
  const value=await response.json();
  if(!response.ok){const error=Error(value.error||"Requête refusée");error.status=response.status;throw error;}
  return value;
}
export class EditorState{
  constructor(id,notify){this.id=id;this.notify=notify;this.project=null;this.assets=new Map();this.busy=false;this.conflict=false;this.message="Chargement…";}
  get document(){return this.project?.document;}
  get editable(){return Boolean(this.project&&!this.busy&&!this.conflict&&!this.document.archived);}
  async run(action,{reload=false}={}){
    if(this.busy||(!reload&&this.conflict))return false;
    this.busy=true;this.message="Opération en cours…";this.notify();
    try{await action();this.message="Enregistré · Révision "+this.project.revision;return true;}
    catch(e){if(e.status===409)this.conflict=true;this.message=e.message+(this.conflict?" · Recharger le projet avant toute modification.":"");return false;}
    finally{this.busy=false;this.notify();}
  }
  load(){return this.run(async()=>{
    const [p,assets]=await Promise.all([api("projects/"+this.id),api("assets")]);this.project=p;this.assets=new Map(assets.map(a=>[a.id,a]));this.conflict=false;
  },{reload:true});}
  edit(command,selected){
    if(!this.editable)return Promise.resolve(false);
    return this.run(async()=>{
      const doc=structuredClone(this.document),selection=command(doc,this.assets);
      const project=await api("projects/"+this.id+"/save",{expected_revision:this.project.revision,document:doc});
      this.project=project;if(selected)selected(selection);
    });
  }
  history(op){if(!this.editable)return Promise.resolve(false);return this.run(async()=>{this.project=await api("projects/"+this.id+"/"+op,{expected_revision:this.project.revision});});}
  upload(file){if(!this.editable)return Promise.resolve(false);return this.run(async()=>{await api("assets/upload?name="+encodeURIComponent(file.name),undefined,file);const assets=await api("assets");this.assets=new Map(assets.map(a=>[a.id,a]));});}
}
