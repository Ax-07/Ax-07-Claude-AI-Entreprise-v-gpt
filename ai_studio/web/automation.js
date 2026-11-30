/* Automation Center: local definitions and pure simulation only. No external dispatch. */
"use strict";
async function openAutomation(){
  const initial=await viewApi("/api/automation");
  const base="/api/automation";
  const blocks=new Map(initial.blocks.map(b=>[b.type,b]));
  const labels={"trigger.manual":"Déclencheur manuel","agent.task":"Agent fictif","logic.condition":"Condition",
    "control.approval":"Validation fictive","control.budget":"Budget fictif","internal.deliverable":"Livrable",
    "internal.notification":"Notification fictive","studio.render":"Rendu fictif","cloud.generate":"Génération fictive"};
  const root=h("div",{class:"automation-editor",id:"automation-editor"});
  const status=h("p",{role:"status",id:"auto-status"},"Brouillons désactivés · simulation sans effet réel");
  const error=h("p",{role:"alert",class:"auto-error",id:"auto-error"});
  const bar=h("div",{class:"auto-bar"}), content=h("div",{}), historyBox=h("div",{class:"auto-panel"}), runBox=h("div",{class:"auto-panel"});
  root.append(h("p",{class:"muted"},"Aucune automatisation réelle. Les agents, médias et validations de simulation sont fictifs. L’éditeur utilise la session propriétaire locale."),bar,status,error,content,historyBox,runBox);
  modal("Automation Center",root);
  let current=null, doc=null, dirty=false, busy=false, selected=null, run=null, requestKey=null, requestVersion=null, offset=0;
  let workflows=initial.workflows;
  const btn=(name,fn,id)=>h("button",{class:"btn",type:"button",id,onclick:fn},name);
  const title=(s)=>h("h3",{},s);
  const copy=x=>JSON.parse(JSON.stringify(x));
  const spec=n=>blocks.get(n.type);
  const byId=id=>doc.nodes.find(n=>n.id===id);
  const url=()=>base+"/workflows/"+current.workflow_id;
  const historical=()=>!!current&&current.version!==current.head;
  const canEdit=()=>!!doc&&!historical()&&!busy;
  const msg=s=>{status.textContent=s;status.className="auto-ok";};
  const err=e=>{error.textContent=e.message||String(e);};
  function mark(){dirty=true;status.textContent="Modifications locales non enregistrées";status.className="muted";updateButtons();}
  function uuid(){const b=new Uint8Array(16);crypto.getRandomValues(b);return Array.from(b,x=>x.toString(16).padStart(2,"0")).join("");}
  function fresh(){
    return {schema_version:1,name:"Nouveau workflow",description:"",autonomy:3,enabled:false,
      nodes:[{id:"start",type:"trigger.manual",type_version:1,config:{},position:{x:30,y:50}}],edges:[],
      budget:{currency:"USD",max_step_microusd:0,max_run_microusd:0,max_day_microusd:0,max_month_microusd:0},
      limits:{max_steps:50,max_iterations:0,max_parallel_steps:1,max_duration_seconds:300,max_retries:0}};
  }
  async function act(fn){
    if(busy)return;
    busy=true;error.textContent="";updateButtons();
    try{await fn();}catch(e){if(root.isConnected)err(e);}
    finally{busy=false;if(root.isConnected)updateButtons();}
  }
  function discard(){return !dirty||window.confirm("Abandonner les modifications locales non enregistrées ?");}
  const choice=h("select",{"aria-label":"Workflow enregistré",id:"auto-workflow"});
  const next=btn("Page suivante",()=>act(async()=>{offset=workflows.next_offset;workflows=(await api("GET",base+"?offset="+offset)).workflows;renderList();}));
  const prev=btn("Page précédente",()=>act(async()=>{offset=Math.max(0,offset-50);workflows=(await api("GET",base+"?offset="+offset)).workflows;renderList();}));
  function renderList(){put(choice,h("option",{value:""},"Choisir un workflow"),...workflows.items.map(w=>h("option",{value:w.id},w.name+" · v"+w.version)));choice.value=current?.workflow_id||"";updateButtons();}
  async function reloadList(){offset=0;workflows=(await api("GET",base)).workflows;renderList();}
  const newBtn=btn("Nouveau workflow",()=>{if(busy||!discard())return;current=null;doc=fresh();dirty=true;selected="start";run=null;requestKey=null;put(historyBox);put(runSelect,h("option",{value:""},"Choisir une simulation"));runBox.dataset.runOffset="";runBox.dataset.nextRun="";renderList();render();msg("Nouveau brouillon local");},"auto-new");
  const loadBtn=btn("Ouvrir",()=>act(async()=>{if(!choice.value||!discard())return;await load(choice.value);}),"auto-load");
  const validateBtn=btn("Valider le graphe",()=>act(async()=>{const v=await api("POST",base+"/validate",{document:doc});msg("Graphe valide · "+v.order.length+" blocs · droits déclarés : "+(v.required_permissions.join(", ")||"aucun"));}),"auto-validate");
  const saveBtn=btn("Enregistrer",()=>act(async()=>{const saved=await api("POST",current?url()+"/save":base+"/workflows",current?{document:doc,expected_version:current.version}:{document:doc});accept(saved);await reloadList();render();await refreshHistory();msg("Workflow enregistré · v"+current.version);}),"auto-save");
  const duplicateBtn=btn("Dupliquer",()=>act(async()=>{const name=window.prompt("Nom de la copie",doc.name+" — copie");if(!name)return;const saved=await api("POST",url()+"/duplicate",{name,expected_version:current.version});accept(saved);await reloadList();render();await refreshHistory();msg("Workflow dupliqué · v1");}),"auto-duplicate");
  const latestBtn=btn("Recharger la dernière version",()=>act(async()=>{if(discard())await load(current.workflow_id);}),"auto-latest");
  const file=h("input",{type:"file",accept:".json,application/json","aria-label":"Importer un workflow JSON",id:"auto-file"});
  const importBtn=btn("Importer JSON",()=>act(async()=>{if(!discard()||!file.files.length)return;const f=file.files[0];if(f.size>100064)throw Error("Fichier trop grand");const response=await fetch(base+"/import",{method:"POST",headers:{"Content-Type":"application/json","X-AI-Studio":"1"},body:await f.text()});const data=await response.json();if(!response.ok)throw Error(data.error||"Import refusé");accept(data);await reloadList();render();await refreshHistory();msg("Importé en brouillon désactivé");}),"auto-import");
  const exportBtn=btn("Exporter JSON",()=>act(async()=>{const v=await api("POST",url()+"/export",{version:current.version});const blob=new Blob([JSON.stringify(v)],{type:"application/json"});const ref=URL.createObjectURL(blob);const a=h("a",{href:ref,download:"workflow.json"});root.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(ref),1000);msg("Définition exportée ; vérifier les textes confidentiels.");}),"auto-export");
  const startBtn=btn("Démarrer la simulation",()=>act(async()=>{if(!requestKey||requestVersion!==current.version){requestKey=uuid();requestVersion=current.version;}run=await api("POST",url()+"/simulate",{version:current.version,request_key:requestKey,mode:"simulation"});drawRun();await refreshHistory();msg("Simulation créée · 0 $ réel");}),"auto-simulate");
  const advanceBtn=btn("Étape suivante",()=>act(()=>control("advance")),"auto-advance");
  const pauseBtn=btn("Pause",()=>act(()=>control("pause")),"auto-pause");
  const resumeBtn=btn("Reprendre",()=>act(()=>control("resume")),"auto-resume");
  const cancelBtn=btn("Annuler la simulation",()=>act(()=>control("cancel")),"auto-cancel");
  const runSelect=h("select",{"aria-label":"Simulation enregistrée",id:"auto-runs"});
  const runLoad=btn("Ouvrir la simulation",()=>act(async()=>{if(!runSelect.value)return;run=await api("GET",base+"/runs/"+runSelect.value);requestKey=null;drawRun();}));
  const graphPane=h("div",{class:"auto-panel"}), inspector=h("div",{class:"auto-panel"});
  const terminal=()=>run&&["succeeded","failed","cancelled"].includes(run.state);
  function updateButtons(){
    newBtn.disabled=busy;loadBtn.disabled=busy||!choice.value;choice.disabled=busy;
    next.disabled=busy||workflows.next_offset===null;prev.disabled=busy||offset===0;
    validateBtn.disabled=busy||!doc;saveBtn.disabled=!canEdit();
    duplicateBtn.disabled=busy||!current||dirty||historical();latestBtn.disabled=busy||!current;
    file.disabled=busy||!initial.exchange_enabled;importBtn.disabled=busy||!initial.exchange_enabled;
    exportBtn.disabled=busy||!initial.exchange_enabled||!current||dirty;
    startBtn.disabled=busy||!current||dirty||!!(run&&!terminal());
    advanceBtn.disabled=busy||!run||!["queued","running"].includes(run.state);
    pauseBtn.disabled=advanceBtn.disabled;resumeBtn.disabled=busy||!run||run.state!=="paused";
    cancelBtn.disabled=busy||!run||terminal();runLoad.disabled=busy||!runSelect.value;
    for(const el of content.querySelectorAll("[data-auto-edit]"))el.disabled=!canEdit();
  }
  choice.onchange=updateButtons;runSelect.onchange=updateButtons;
  bar.append(newBtn,choice,loadBtn,prev,next,validateBtn,saveBtn,duplicateBtn,latestBtn);
  const exchange=h("div",{class:"auto-bar"},file,importBtn,exportBtn,h("span",{class:"muted"},initial.exchange_enabled?"Échange JSON activé localement":"Import/export désactivé par configuration locale"));
  bar.after(exchange);
  function accept(saved){current=saved;doc=copy(saved.document);dirty=false;selected=doc.nodes[0].id;run=null;requestKey=null;}
  async function load(id,version){const saved=await api("GET",base+"/workflows/"+id+(version?"/versions/"+version:""));accept(saved);renderList();render();await refreshHistory();msg("Workflow ouvert · v"+current.version+(historical()?" (lecture seule)":""));}
  function input(label,value,onchange,opts={}){
    const attrs={"aria-label":label,"data-auto-edit":"1",...opts};
    const el=h("input",attrs);el.value=value;el.addEventListener("change",()=>onchange(el.type==="number"?Number(el.value):el.value));
    return h("label",{},label,el);
  }
  function select(label,values,value,onchange,editable=true){
    const el=h("select",{"aria-label":label,...(editable?{"data-auto-edit":"1"}:{})},...values.map(v=>h("option",{value:v[0]},v[1])));
    el.value=value;el.addEventListener("change",()=>onchange(el.value));return el;
  }
  function redrawGraph(){
    const minX=Math.min(0,...doc.nodes.map(n=>n.position.x-20)),minY=Math.min(0,...doc.nodes.map(n=>n.position.y-20));
    const width=Math.max(580,...doc.nodes.map(n=>n.position.x-minX+200)),height=Math.max(360,...doc.nodes.map(n=>n.position.y-minY+100));
    const canvas=h("div",{class:"auto-canvas",id:"auto-canvas",style:{width:width+"px",height:height+"px"}});
    const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg");svg.setAttribute("class","auto-edges");svg.setAttribute("width",width);svg.setAttribute("height",height);svg.setAttribute("aria-hidden","true");
    for(const edge of doc.edges){const a=byId(edge.from),b=byId(edge.to);if(!a||!b)continue;const line=document.createElementNS(ns,"path");const x=a.position.x-minX+168,y=a.position.y-minY+34,X=b.position.x-minX,Y=b.position.y-minY+34;line.setAttribute("d","M"+x+" "+y+" C"+(x+45)+" "+y+" "+(X-45)+" "+Y+" "+X+" "+Y);line.setAttribute("stroke","#67e8f9");line.setAttribute("stroke-width","2");line.setAttribute("fill","none");svg.append(line);}
    canvas.append(svg);
    for(const n of doc.nodes){
      const b=h("button",{type:"button",class:"auto-node","data-node":n.id,"aria-label":"Bloc "+n.id,"aria-pressed":String(n.id===selected),style:{left:(n.position.x-minX)+"px",top:(n.position.y-minY)+"px"}},labels[n.type]||n.type,h("small",{},n.id),h("small",{},Object.values(spec(n).inputs).join(", ")+" → "+Object.values(spec(n).outputs).join(", ")));
      b.onclick=()=>{selected=n.id;redrawInspector();for(const el of canvas.querySelectorAll(".auto-node"))el.setAttribute("aria-pressed",String(el.dataset.node===selected));updateButtons();};
      b.addEventListener("pointerdown",ev=>{if(!canEdit()||ev.button!==0)return;const x=ev.clientX,y=ev.clientY,old={...n.position};b.setPointerCapture(ev.pointerId);
        const move=e=>{b.style.left=(old.x-minX+e.clientX-x)+"px";b.style.top=(old.y-minY+e.clientY-y)+"px";};
        const end=e=>{b.removeEventListener("pointermove",move);b.removeEventListener("pointerup",end);b.removeEventListener("pointercancel",cancel);if(e.clientX!==x||e.clientY!==y){n.position={x:Math.max(-100000,Math.min(100000,old.x+Math.round(e.clientX-x))),y:Math.max(-100000,Math.min(100000,old.y+Math.round(e.clientY-y)))};selected=n.id;mark();redrawGraph();redrawInspector();updateButtons();}};
        const cancel=()=>{b.removeEventListener("pointermove",move);b.removeEventListener("pointerup",end);b.removeEventListener("pointercancel",cancel);redrawGraph();};
        b.addEventListener("pointermove",move);b.addEventListener("pointerup",end);b.addEventListener("pointercancel",cancel);
      });
      b.addEventListener("keydown",ev=>{const delta={ArrowLeft:[-10,0],ArrowRight:[10,0],ArrowUp:[0,-10],ArrowDown:[0,10]}[ev.key];if(!delta||!canEdit())return;ev.preventDefault();n.position.x=Math.max(-100000,Math.min(100000,n.position.x+delta[0]));n.position.y=Math.max(-100000,Math.min(100000,n.position.y+delta[1]));selected=n.id;mark();redrawGraph();redrawInspector();graphPane.querySelector('[data-node="'+n.id+'"]')?.focus();});
      canvas.append(b);
    }
    const addSelect=select("Type de bloc",[...blocks.values()].filter(b=>b.type!=="trigger.manual").map(b=>[b.type,labels[b.type]||b.type]),"agent.task",()=>{});
    const add=btn("Ajouter un bloc",()=>{if(!canEdit()||doc.nodes.length>=50)return;const b=blocks.get(addSelect.value);const config=Object.fromEntries(Object.entries(b.fields).map(([k,f])=>[k,f.kind==="choice"?f.choices[0]:f.kind==="integer"?0:f.kind==="id"?"demo":"Texte fictif"]));const id="n"+uuid();doc.nodes.push({id,type:b.type,type_version:b.type_version,config,position:{x:240+(doc.nodes.length%3)*190,y:50+Math.floor(doc.nodes.length/3)*85}});selected=id;mark();redrawGraph();redrawInspector();updateButtons();},"auto-add");add.setAttribute("data-auto-edit","1");
    put(graphPane,title("Bibliothèque et graphe"),h("div",{class:"auto-bar"},addSelect,add),h("div",{class:"auto-scroll"},canvas),h("p",{class:"muted"},"Déplacer par glisser-déposer ou avec les flèches du clavier. Les liens sont créés dans l’inspecteur."));
    updateButtons();
  }
  function redrawInspector(){
    const n=byId(selected)||doc.nodes[0];
    const fieldsBox=h("div",{class:"auto-panel"},title("Inspecteur du bloc"),h("p",{},labels[n.type], " · ",n.id));
    for(const [key,f] of Object.entries(spec(n).fields)){
      const change=v=>{n.config[key]=v;mark();};
      if(f.kind==="choice")fieldsBox.append(h("label",{},key,select(key,f.choices.map(c=>[c,c]),n.config[key],change)));
      else fieldsBox.append(input(key,n.config[key],change,f.kind==="integer"?{type:"number",min:0,max:f.maximum,step:1}:{maxlength:f.maximum||64}));
    }
    for(const axis of ["x","y"])fieldsBox.append(input("Position "+axis,n.position[axis],v=>{if(!Number.isInteger(v)||v< -100000||v>100000){err(Error("Position invalide"));return;}n.position[axis]=v;mark();redrawGraph();},{type:"number",min:-100000,max:100000,step:1}));
    const remove=btn("Supprimer le bloc",()=>{if(!canEdit()||n.type==="trigger.manual")return;doc.nodes=doc.nodes.filter(x=>x.id!==n.id);doc.edges=doc.edges.filter(e=>e.from!==n.id&&e.to!==n.id);selected=doc.nodes[0].id;mark();redrawGraph();redrawInspector();});if(n.type!=="trigger.manual"){remove.setAttribute("data-auto-edit","1");fieldsBox.append(remove);}
    const connection=h("div",{class:"auto-panel"},title("Connexions typées"));
    const sources=doc.nodes.filter(a=>Object.keys(spec(a).outputs).length);
    const targets=doc.nodes.filter(a=>Object.keys(spec(a).inputs).length);
    if(sources.length&&targets.length){
      const from=select("Source",sources.map(a=>[a.id,labels[a.type]+" · "+a.id]),sources[0].id,()=>refreshPorts());
      const out=select("Sortie",[],"",()=>refreshTargets());
      const to=select("Destination",targets.map(a=>[a.id,labels[a.type]+" · "+a.id]),targets[0].id,()=>refreshTargets());
      const inp=select("Entrée",[],"",()=>{});
      function refreshTargets(){const typ=spec(byId(from.value)).outputs[out.value];const target=byId(to.value);put(inp,...Object.entries(spec(target).inputs).filter(([k,v])=>v===typ&&from.value!==to.value&&!doc.edges.some(e=>e.to===to.value&&e.input===k)).map(([k,v])=>h("option",{value:k},k+" · "+v)));}
      function refreshPorts(){put(out,...Object.entries(spec(byId(from.value)).outputs).map(([k,v])=>h("option",{value:k},k+" · "+v)));refreshTargets();}
      refreshPorts();
      const connect=btn("Connecter",()=>{if(!canEdit()||!inp.value)return;if(doc.edges.length>=100){err(Error("Limite de connexions"));return;}const e={from:from.value,output:out.value,to:to.value,input:inp.value};const trial=copy(doc);trial.edges.push(e);
        // Reject cycles immediately; incomplete drafts may still be repaired.
        const seen=new Set(),stack=[e.to];while(stack.length){const a=stack.pop();if(a===e.from){err(Error("Cycle refusé"));return;}if(seen.has(a))continue;seen.add(a);for(const l of trial.edges)if(l.from===a)stack.push(l.to);}
        doc.edges.push(e);mark();redrawGraph();redrawInspector();updateButtons();},"auto-connect");connect.setAttribute("data-auto-edit","1");
      connection.append(h("label",{},"Source",from),h("label",{},"Sortie",out),h("label",{},"Destination",to),h("label",{},"Entrée compatible",inp),connect);
    }
    doc.edges.forEach((e,i)=>{const b=btn("Retirer",()=>{if(!canEdit())return;doc.edges.splice(i,1);mark();redrawGraph();redrawInspector();});b.setAttribute("data-auto-edit","1");connection.append(h("div",{class:"auto-edge-row"},e.from+"."+e.output+" → "+e.to+"."+e.input,b));});
    put(inspector,fieldsBox,connection);updateButtons();
  }
  function render(){
    if(!doc){put(content,h("p",{class:"muted"},"Créer ou ouvrir un workflow."));drawRun();updateButtons();return;}
    const meta=h("div",{class:"auto-panel"},title("Définition"),input("Nom du workflow",doc.name,v=>{doc.name=v;mark();},{maxlength:200}),
      input("Description",doc.description,v=>{doc.description=v;mark();},{maxlength:2000}),
      h("label",{},"Autonomie déclarative",select("Autonomie déclarative",[1,2,3,4].map(v=>[String(v),String(v)]),String(doc.autonomy),v=>{doc.autonomy=Number(v);mark();})),
      h("p",{class:"muted"},"Toujours désactivé · "+(current?"v"+current.version+" / tête v"+current.head:"brouillon local")));
    const budget=h("details",{},h("summary",{},"Limites et budget déclaratifs"),...Object.keys(doc.budget).filter(k=>k!=="currency").map(k=>input(k,doc.budget[k],v=>{doc.budget[k]=v;mark();},{type:"number",min:0,max:1000000000,step:1})),input("Durée maximale (s)",doc.limits.max_duration_seconds,v=>{doc.limits.max_duration_seconds=v;mark();},{type:"number",min:1,max:900,step:1}),input("Étapes maximales",doc.limits.max_steps,v=>{doc.limits.max_steps=v;mark();},{type:"number",min:1,max:100,step:1}));
    meta.append(budget);put(content,meta,h("div",{class:"auto-layout"},graphPane,inspector));redrawGraph();redrawInspector();drawRun();updateButtons();
  }
  async function refreshHistory(histOffset=0,runOffset=0){
    if(!current){put(historyBox);return;}
    const id=current.workflow_id;
    const [hist,rs]=await Promise.all([api("GET",url()+"/history?offset="+histOffset),api("GET",url()+"/runs?offset="+runOffset)]);
    if(!root.isConnected||current?.workflow_id!==id)return;
    const items=hist.items.map(v=>btn("Version "+v.version+" · "+v.digest.slice(0,10),()=>act(async()=>{if(discard())await load(id,v.version);}),"auto-version-"+v.version));
    const pages=h("div",{class:"auto-bar"},histOffset?btn("Versions précédentes",()=>act(()=>refreshHistory(Math.max(0,histOffset-50),runOffset))):null,hist.next_offset!==null?btn("Versions suivantes",()=>act(()=>refreshHistory(hist.next_offset,runOffset))):null);
    put(historyBox,title("Historique des versions"),h("div",{class:"auto-bar"},items),pages);
    put(runSelect,h("option",{value:""},"Choisir une simulation"),...rs.items.map(r=>h("option",{value:r.id},"v"+r.version+" · "+r.state+" · "+r.id.slice(0,8))));
    if(run)runSelect.value=run.id;
    runBox.dataset.runOffset=String(runOffset);runBox.dataset.nextRun=rs.next_offset===null?"":String(rs.next_offset);drawRun();
  }
  async function control(action){run=await api("POST",base+"/runs/"+run.id+"/"+action,{});if(terminal())requestKey=null;drawRun();if(terminal())await refreshHistory();}
  function drawRun(){
    put(runBox,title("Simulation hors ligne"),h("p",{class:"muted"},"Aucune dépense ni validation réelle. Les simulations pures n’accordent aucun droit."),h("div",{class:"auto-bar"},startBtn,runSelect,runLoad,runBox.dataset.runOffset&&Number(runBox.dataset.runOffset)>0?btn("Simulations précédentes",()=>act(()=>refreshHistory(0,Math.max(0,Number(runBox.dataset.runOffset)-50)))):null,runBox.dataset.nextRun?btn("Simulations suivantes",()=>act(()=>refreshHistory(0,Number(runBox.dataset.nextRun)))):null),h("div",{class:"auto-bar"},advanceBtn,pauseBtn,resumeBtn,cancelBtn),
      run?h("div",{id:"auto-run-state",role:"status"},"État : "+run.state+" · version "+run.version+" · "+run.simulated_cost_microusd+" micro-USD réels"):null,
      run?h("div",{id:"auto-steps"},...run.steps.map(s=>h("div",{class:"auto-panel"},h("strong",{},s.node_id+" · "+s.state),s.reason?h("p",{},s.reason):null,s.output!==null?h("pre",{class:"auto-log"},JSON.stringify(s.output,null,2)):null))):null);
    updateButtons();
  }
  renderList();render();
}
