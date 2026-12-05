/* B8 : composition du moniteur natif, sans stream générique ni rendu.
 * Les blobs ne sont valides que dans la session de prévisualisation explicite.
 * Toute relecture du contexte divergente détruit la session locale.
 */
import {Preview} from "./preview.js";
import {fetchVerifiedBlob} from "./creative-blob.js";
const MIME={image:"image/png",video:"video/mp4",audio:"audio/wav"};
const MAX=4*1024*1024,MAX_TOTAL=24*1024*1024;
function check(ok,msg){if(!ok)throw Error(msg);}
export class ScopedMonitor{
  constructor(el,head,getState,confirm){
    Object.assign(this,{el,head,getState,confirm,session:null});
    this.native=new Preview(el("monitor"),el("preview-status"),el("play"),head,
      ()=>this.session?.ready?getState():{document:null},id=>{
        const url=this.session?.urls.get(id);
        if(!url)throw Error("Média hors session");
        return url;
      });
    this.status("Aperçu explicite requis.");
  }
  status(s){this.el("preview-status").textContent=s;}
  controls(){
    const s=this.getState(),a=this.session;
    this.el("scoped-preview-open").disabled=Boolean(a)||!s.project||s.busy||s.conflict;
    this.el("scoped-preview-close").disabled=!a;
    this.el("play").disabled=!a?.ready||s.busy||s.conflict;
  }
  clear(message="Aperçu fermé ; nouvelle confirmation requise."){
    const a=this.session;this.session=null;
    if(a){a.controller.abort();clearTimeout(a.timer);clearTimeout(a.poll);}
    this.native.clear();
    if(a)for(const url of a.urls.values())URL.revokeObjectURL(url);
    this.status(message);this.controls();
  }
  pause(){this.native.pause();}
  sync(){if(this.session?.ready)this.native.sync();}
  async toggle(){
    const a=this.session;
    if(!a?.ready||a.starting)return;
    if(this.native.playing){this.clear();return;}
    a.starting=true;
    try{
      this.exact(a,await this.getState().previewContext(a.controller.signal));
      this.native.toggle();
    }catch{if(this.session===a)this.clear("Aperçu interrompu : contexte refusé ou indisponible.");}
    finally{a.starting=false;}
  }
  exact(a,value){
    const s=this.getState();
    check(this.session===a&&!a.controller.signal.aborted&&!s.busy&&!s.conflict&&
      JSON.stringify(value.project)===a.project&&JSON.stringify(value.sources)===a.sources&&
      JSON.stringify(s.project)===a.project&&JSON.stringify(s.context.sources)===a.sources,
      "Contexte d’aperçu modifié ou révoqué");
  }
  async poll(a){
    if(this.session!==a)return;
    try{
      const value=await this.getState().previewContext(a.controller.signal);
      this.exact(a,value);
      a.poll=setTimeout(()=>this.poll(a),2000);
    }catch{if(this.session===a)this.clear("Aperçu interrompu : contexte refusé ou indisponible.");}
  }
  async open(){
    if(this.session)return;
    const s=this.getState();
    if(!s.editable||!s.context)return;
    const a={controller:new AbortController(),urls:new Map(),ready:false,
      project:JSON.stringify(s.project),sources:JSON.stringify(s.context.sources)};
    this.session=a;this.controls();
    try{
      const ids=[...new Set(s.document.tracks.flatMap(t=>t.clips.map(c=>c.asset_id).filter(Boolean)))];
      check(ids.length>0&&ids.length<=6,"Aperçu limité à six médias Creative");
      const refs=ids.map(id=>{
        const x=s.context.sources.find(v=>v.asset_id===id),asset=s.assets.get(id);
        check(x&&asset&&MIME[asset.kind]&&Number.isSafeInteger(asset.size)&&asset.size>0&&asset.size<=MAX,
          "Média hors périmètre Creative");
        return {...x,size:asset.size,mime:MIME[asset.kind]};
      });
      check(refs.reduce((n,x)=>n+x.size,0)<=MAX_TOTAL,"Aperçu trop volumineux");
      const proposal={action:"aperçu local",project_id:s.id,expected_revision:s.project.revision,
        sources:refs,rights_granted:false,render_allowed:false};
      check(await this.confirm(proposal),"Aperçu non confirmé");
      this.exact(a,await s.previewContext(a.controller.signal));
      a.timer=setTimeout(()=>{if(this.session===a)this.clear("Durée d’aperçu écoulée.");},30000);
      for(const x of refs){
        const blob=await fetchVerifiedBlob({project_id:proposal.project_id,asset_id:x.asset_id,
          expected_revision:proposal.expected_revision,version:x.version,sha256:x.sha256,confirmed:true},
          x.size,x.mime,a.controller.signal);
        check(this.session===a&&!a.controller.signal.aborted,"Aperçu annulé");
        a.urls.set(x.asset_id,URL.createObjectURL(blob));
      }
      this.exact(a,await s.previewContext(a.controller.signal));
      a.ready=true;this.controls();this.native.sync();this.poll(a);
    }catch(e){if(this.session===a)this.clear(e.message);}
  }
}
