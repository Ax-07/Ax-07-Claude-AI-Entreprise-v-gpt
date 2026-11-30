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
  let workflows=initial.workflows, armedPort=null;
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
  const newBtn=btn("Nouveau workflow",()=>{if(busy||!discard())return;armedPort=null;current=null;doc=fresh();dirty=true;selected="start";run=null;requestKey=null;put(historyBox);put(runSelect,h("option",{value:""},"Choisir une simulation"));runBox.dataset.runOffset="";runBox.dataset.nextRun="";renderList();render();msg("Nouveau brouillon local");},"auto-new");
  const loadBtn=btn("Ouvrir",()=>act(async()=>{if(!choice.value||!discard())return;await load(choice.value);}),"auto-load");
  const validateBtn=btn("Valider le graphe",()=>act(async()=>{const v=await api("POST",base+"/validate",{document:doc});msg("Graphe valide · "+v.order.length+" blocs · droits déclarés : "+(v.required_permissions.join(", ")||"aucun"));}),"auto-validate");
  const saveBtn=btn("Enregistrer",()=>act(async()=>{const saved=await api("POST",current?url()+"/save":base+"/workflows",current?{document:doc,expected_version:current.version}:{document:doc});accept(saved);await reloadList();render();await refreshHistory();msg("Workflow enregistré · v"+current.version);}),"auto-save");
  const duplicateBtn=btn("Dupliquer",()=>act(async()=>{const name=window.prompt("Nom de la copie",doc.name+" — copie");if(!name)return;const saved=await api("POST",url()+"/duplicate",{name,expected_version:current.version});accept(saved);await reloadList();render();await refreshHistory();msg("Workflow dupliqué · v1");}),"auto-duplicate");
  const latestBtn=btn("Recharger la dernière version",()=>act(async()=>{if(discard())await load(current.workflow_id);}),"auto-latest");
  const file=h("input",{type:"file",accept:".json,application/json","aria-label":"Importer un workflow JSON",id:"auto-file"});
  const importBtn=btn("Importer JSON",()=>act(async()=>{if(!discard()||!file.files.length)return;const f=file.files[0];if(f.size>100064)throw Error("Fichier trop grand");const response=await fetch(base+"/import",{method:"POST",headers:{"Content-Type":"application/json","X-AI-Studio":"1"},body:await f.arrayBuffer()});const data=await response.json();if(!response.ok)throw Error(data.error||"Import refusé");accept(data);await reloadList();render();await refreshHistory();msg("Importé en brouillon désactivé");}),"auto-import");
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
  bar.append(newBtn,choice,loadBtn,prev,next,validateBtn,saveBtn,duplicateBtn,latestBtn,btn("Centre de supervision",()=>{if(!busy&&discard())openAutomationSupervision();},"auto-supervision"),btn("Planificateur fictif",()=>{if(!busy&&discard())openAutomationScheduler(current?.workflow_id,current?.version);},"auto-scheduler"),btn("Agents et équipes fictifs",()=>{if(!busy&&discard())openAutomationDirectory(current?.workflow_id,current?.version);},"auto-directory"),btn("Échanges métier fictifs",()=>{if(!busy&&discard())openAutomationExchanges();},"auto-exchanges"),btn("Assistant GPT fictif",()=>{if(!busy&&discard())openAutomationDesign(current?.workflow_id,current?.version);},"auto-design"),btn("Bibliothèque de templates",()=>{if(!busy&&discard())openAutomationLibrary();},"auto-library"),btn("Connecteurs fictifs",()=>{if(!busy&&discard())openAutomationConnectors();},"auto-connectors"),btn("Précontrôle d’intégration",()=>{if(!busy&&discard())openAutomationReadiness();},"auto-readiness"));
  const exchange=h("div",{class:"auto-bar"},file,importBtn,exportBtn,h("span",{class:"muted"},initial.exchange_enabled?"Échange JSON activé localement":"Import/export désactivé par configuration locale"));
  bar.after(exchange);
  function accept(saved){armedPort=null;current=saved;doc=copy(saved.document);dirty=false;selected=doc.nodes[0].id;run=null;requestKey=null;}
  async function load(id,version){const saved=await api("GET",base+"/workflows/"+id+(version?"/versions/"+version:""));accept(saved);renderList();render();await refreshHistory();msg("Workflow ouvert · v"+current.version+(historical()?" (lecture seule)":""));}
  function input(label,value,onchange,opts={}){
    const attrs={"aria-label":label,"data-auto-edit":"1",...opts};
    const el=h("input",attrs);el.value=value;el.addEventListener(el.type==="number"?"change":"input",()=>onchange(el.type==="number"?Number(el.value):el.value));
    return h("label",{},label,el);
  }
  function select(label,values,value,onchange,editable=true){
    const el=h("select",{"aria-label":label,...(editable?{"data-auto-edit":"1"}:{})},...values.map(v=>h("option",{value:v[0]},v[1])));
    el.value=value;el.addEventListener("change",()=>onchange(el.value));return el;
  }
  function compatible(e){
    const a=byId(e.from),b=byId(e.to);
    return !!a&&!!b&&e.from!==e.to&&Object.hasOwn(spec(a).outputs,e.output)&&
      Object.hasOwn(spec(b).inputs,e.input)&&spec(a).outputs[e.output]===spec(b).inputs[e.input]&&
      !doc.edges.some(l=>l.to===e.to&&l.input===e.input);
  }
  function connectEdge(e){
    if(!canEdit())return;
    if(!compatible(e)){err(Error("Ports incompatibles ou entrée déjà reliée"));return;}
    if(doc.edges.length>=100){err(Error("Limite de connexions"));return;}
    const seen=new Set(),stack=[e.to];while(stack.length){const a=stack.pop();if(a===e.from){err(Error("Cycle refusé"));return;}if(seen.has(a))continue;seen.add(a);for(const l of doc.edges)if(l.from===a)stack.push(l.to);}
    doc.edges.push(e);armedPort=null;error.textContent="";mark();redrawGraph();redrawInspector();updateButtons();
  }
  function redrawGraph(){
    const minX=Math.min(0,...doc.nodes.map(n=>n.position.x-20)),minY=Math.min(0,...doc.nodes.map(n=>n.position.y-20));
    const width=Math.max(580,...doc.nodes.map(n=>n.position.x-minX+200)),height=Math.max(360,...doc.nodes.map(n=>n.position.y-minY+130));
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
      // Accessible two-click cable creation directly on the canvas. No untrusted HTML.
      const portGroup=h("div",{class:"auto-port-group",style:{left:(n.position.x-minX)+"px",top:(n.position.y-minY+70)+"px"}});
      for(const [name,type] of Object.entries(spec(n).inputs)){
        const compatibleNow=armedPort&&compatible({...armedPort,to:n.id,input:name});
        const port=btn("← "+name,()=>{if(!armedPort){err(Error("Sélectionnez d’abord une sortie"));return;}connectEdge({...armedPort,to:n.id,input:name});});
        port.setAttribute("class","auto-port"+(compatibleNow?" auto-port-compatible":""));
        port.setAttribute("aria-label","Entrée "+n.id+" "+name+" "+type);
        port.setAttribute("data-auto-edit","1");port.setAttribute("data-port-in",n.id+":"+name);
        portGroup.append(port);
      }
      for(const [name,type] of Object.entries(spec(n).outputs)){
        const port=btn(name+" →",()=>{if(!canEdit())return;armedPort={from:n.id,output:name};error.textContent="";redrawGraph();});
        port.setAttribute("class","auto-port"+(armedPort?.from===n.id&&armedPort.output===name?" auto-port-armed":""));
        port.setAttribute("aria-label","Sortie "+n.id+" "+name+" "+type);
        port.setAttribute("data-auto-edit","1");port.setAttribute("data-port-out",n.id+":"+name);
        portGroup.append(port);
      }
      canvas.append(portGroup);
    }
    const addSelect=select("Type de bloc",[...blocks.values()].filter(b=>b.type!=="trigger.manual").map(b=>[b.type,labels[b.type]||b.type]),"agent.task",()=>{});
    const add=btn("Ajouter un bloc",()=>{if(!canEdit()||doc.nodes.length>=50)return;const b=blocks.get(addSelect.value);const config=Object.fromEntries(Object.entries(b.fields).map(([k,f])=>[k,f.kind==="choice"?f.choices[0]:f.kind==="integer"?0:f.kind==="id"?"demo":"Texte fictif"]));const id="n"+uuid();doc.nodes.push({id,type:b.type,type_version:b.type_version,config,position:{x:240+(doc.nodes.length%3)*190,y:50+Math.floor(doc.nodes.length/3)*120}});selected=id;mark();redrawGraph();redrawInspector();updateButtons();},"auto-add");add.setAttribute("data-auto-edit","1");
    put(graphPane,title("Bibliothèque et graphe"),h("div",{class:"auto-bar"},addSelect,add),h("div",{class:"auto-scroll"},canvas),h("p",{class:"muted",id:"auto-port-status"},armedPort?"Sortie sélectionnée : "+armedPort.from+"."+armedPort.output+" — choisir une entrée compatible.":"Déplacer par souris ou clavier ; cliquer sur une sortie puis une entrée, ou utiliser l’inspecteur."),armedPort?btn("Annuler la connexion",()=>{armedPort=null;redrawGraph();}):null);
    updateButtons();
  }
  function redrawInspector(){
    const n=byId(selected)||doc.nodes[0];
    const fieldsBox=h("div",{class:"auto-panel"},title("Inspecteur du bloc"),h("p",{},labels[n.type], " · ",n.id));
    for(const [key,f] of Object.entries(spec(n).fields)){
      const change=v=>{n.config[key]=v;mark();};
      if(f.kind==="choice")fieldsBox.append(h("label",{},key,select(key,f.choices.map(c=>[c,c]),n.config[key],change)));
      else if(f.kind==="text"){const area=h("textarea",{"aria-label":key,"data-auto-edit":"1",maxlength:f.maximum},n.config[key]);area.addEventListener("input",()=>change(area.value));fieldsBox.append(h("label",{},key+" (max. "+f.maximum+")",area));}
      else fieldsBox.append(input(key,n.config[key],change,f.kind==="integer"?{type:"number",min:0,max:f.maximum,step:1}:{maxlength:f.maximum||64}));
    }
    for(const axis of ["x","y"])fieldsBox.append(input("Position "+axis,n.position[axis],v=>{if(!Number.isInteger(v)||v< -100000||v>100000){err(Error("Position invalide"));return;}n.position[axis]=v;mark();redrawGraph();},{type:"number",min:-100000,max:100000,step:1}));
    const remove=btn("Supprimer le bloc",()=>{if(!canEdit()||n.type==="trigger.manual")return;if(armedPort?.from===n.id)armedPort=null;doc.nodes=doc.nodes.filter(x=>x.id!==n.id);doc.edges=doc.edges.filter(e=>e.from!==n.id&&e.to!==n.id);selected=doc.nodes[0].id;mark();redrawGraph();redrawInspector();});if(n.type!=="trigger.manual"){remove.setAttribute("data-auto-edit","1");fieldsBox.append(remove);}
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
      const connect=btn("Connecter",()=>connectEdge({from:from.value,output:out.value,to:to.value,input:inp.value}),"auto-connect");connect.setAttribute("data-auto-edit","1");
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
  async function control(action){run=await api("POST",base+"/runs/"+run.id+"/"+action,{expected_event:run.event_revision});if(terminal())requestKey=null;drawRun();if(terminal())await refreshHistory();}
  function drawRun(){
    // The persisted run may have advanced in a distinct native worker.
    if(run){
      const option=Array.from(runSelect.options).find(o=>o.value===run.id);
      if(option)option.textContent="v"+run.version+" · "+run.state+" · "+run.id.slice(0,8);
    }
    put(runBox,title("Simulation hors ligne"),h("p",{class:"muted"},"Aucune dépense ni validation réelle. Les simulations pures n’accordent aucun droit."),h("div",{class:"auto-bar"},startBtn,runSelect,runLoad,runBox.dataset.runOffset&&Number(runBox.dataset.runOffset)>0?btn("Simulations précédentes",()=>act(()=>refreshHistory(0,Math.max(0,Number(runBox.dataset.runOffset)-50)))):null,runBox.dataset.nextRun?btn("Simulations suivantes",()=>act(()=>refreshHistory(0,Number(runBox.dataset.nextRun)))):null),h("div",{class:"auto-bar"},advanceBtn,pauseBtn,resumeBtn,cancelBtn),
      run?h("div",{id:"auto-run-state",role:"status"},"État : "+run.state+" · version "+run.version+" · "+run.simulated_cost_microusd+" micro-USD réels"):null,
      run?h("div",{id:"auto-steps"},...run.steps.map(s=>h("div",{class:"auto-panel"},h("strong",{},s.node_id+" · "+s.state),s.reason?h("p",{},s.reason):null,s.output!==null?h("pre",{class:"auto-log"},JSON.stringify(s.output,null,2)):null))):null);
    updateButtons();
  }
  renderList();render();
}

/* Global supervision of persisted pure simulations. No background execution. */
async function openAutomationSupervision(){
  const base="/api/automation",root=h("div",{class:"automation-editor",id:"auto-supervisor"});
  const errors=h("p",{class:"auto-error",role:"alert",id:"auto-super-error"});
  const stats=h("div",{class:"auto-columns",id:"auto-metrics"}), list=h("div",{class:"auto-panel",id:"auto-super-list"});
  const detail=h("div",{class:"auto-panel",id:"auto-super-detail"}), comparison=h("div",{class:"auto-panel",id:"auto-comparison"});
  const filter=h("select",{"aria-label":"État des simulations",id:"auto-super-state"},...["","queued","running","paused","succeeded","failed","cancelled"].map(x=>h("option",{value:x},x||"Tous les états")));
  const wf=h("input",{"aria-label":"Identifiant du workflow",maxlength:64,placeholder:"Tous les workflows"});
  let offset=0,data=null,run=null,events=[],nextAfter=null,left=null,right=null,busy=false;
  const btn=(name,fn,id)=>h("button",{class:"btn",type:"button",id,onclick:()=>act(fn)},name);
  const title=s=>h("h3",{},s);
  const terminal=r=>r&&["succeeded","failed","cancelled"].includes(r.state);
  async function act(fn){
    if(busy)return;
    busy=true;errors.textContent="";
    for(const el of root.querySelectorAll("button,input,select"))el.disabled=true;
    try{await fn();}catch(e){if(root.isConnected)errors.textContent=e.message||String(e);}
    finally{busy=false;if(root.isConnected){for(const el of root.querySelectorAll("button,input,select"))el.disabled=false;buttons();}}
  }
  const filters=h("div",{class:"auto-bar"},h("label",{},"État",filter),h("label",{},"Workflow",wf),
    btn("Appliquer les filtres",async()=>{offset=0;await refresh();},"auto-super-filter"),
    btn("Actualiser",async()=>{await refresh();if(run)await loadRun(run.id);},"auto-super-refresh"));
  root.append(h("p",{class:"muted"},"Supervision des simulations pures uniquement · aucun fournisseur · 0 $ réel."),filters,errors,stats,list,detail,comparison);
  modal("Supervision des simulations",root);
  function buttons(){
    const toggle=(id,on)=>{const el=root.querySelector("#"+id);if(el)el.disabled=!on;};
    toggle("auto-super-prev",offset>0);toggle("auto-super-next",data?.next_offset!==null&&data?.next_offset!==undefined);
    toggle("auto-super-more",nextAfter!==null);
    toggle("auto-super-advance",run&&["queued","running"].includes(run.state));
    toggle("auto-super-pause",run&&["queued","running"].includes(run.state));
    toggle("auto-super-resume",run?.state==="paused");toggle("auto-super-cancel",run&&!terminal(run));
    toggle("auto-super-compare",left&&right&&left.id!==right.id&&left.workflow_id===right.workflow_id);
  }
  async function refresh(){
    const params=new URLSearchParams({offset:String(offset)});
    if(filter.value)params.set("state",filter.value);
    if(wf.value.trim())params.set("workflow",wf.value.trim());
    data=await api("GET",base+"/supervision?"+params);
    put(stats,...Object.entries(data.counts).map(([state,count])=>h("div",{class:"auto-panel"},h("strong",{},count),state)),
      h("div",{class:"auto-panel"},h("strong",{},data.total),"Simulations filtrées"),
      h("div",{class:"auto-panel"},h("strong",{},Object.values(data.steps).reduce((a,b)=>a+b,0)),"Étapes · "+JSON.stringify(data.steps)));
    put(list,title("Exécutions"),...data.items.map(r=>h("div",{class:"auto-panel","data-super-run":r.id},
      h("strong",{},r.name+" · v"+r.version+" · "+r.state),h("span",{class:"muted"},r.id+" · "+r.completed+"/"+r.total+" étapes · "+r.elapsed_ms+" ms actifs"),
      h("div",{class:"auto-bar"},btn("Examiner",()=>loadRun(r.id)),btn("Filtrer ce workflow",async()=>{wf.value=r.workflow_id;offset=0;await refresh();}),
        terminal(r)?btn("Comparer A",async()=>{left=r;drawComparison();}):null,terminal(r)?btn("Comparer B",async()=>{right=r;drawComparison();}):null))),
      !data.items.length?h("p",{class:"muted"},"Aucune simulation dans ce filtre."):null,
      h("div",{class:"auto-bar"},btn("Page précédente",async()=>{offset=Math.max(0,offset-50);await refresh();},"auto-super-prev"),
        btn("Page suivante",async()=>{if(data.next_offset!==null){offset=data.next_offset;await refresh();}},"auto-super-next")));
    drawComparison();buttons();
  }
  async function loadRun(id){
    run=await api("GET",base+"/runs/"+id);
    events=[];nextAfter=null;
    await moreEvents("0");drawDetail();
  }
  async function moreEvents(after){
    const page=await api("GET",base+"/runs/"+run.id+"/events?after="+encodeURIComponent(after));
    events.push(...page.items);nextAfter=page.next_after;
  }
  async function command(action){
    try{run=await api("POST",base+"/runs/"+run.id+"/"+action,{expected_event:run.event_revision});}
    catch(e){await loadRun(run.id);throw e;}
    await loadRun(run.id);await refresh();
  }
  function drawDetail(){
    if(!run){put(detail,title("Détails"),"Sélectionnez une simulation.");return;}
    put(detail,title("Détails et chronologie"),h("p",{id:"auto-super-run-state",role:"status"},"État : "+run.state+" · v"+run.version+" · "+run.elapsed_ms+" ms actifs"),
      h("div",{class:"auto-bar"},btn("Étape suivante",()=>command("advance"),"auto-super-advance"),btn("Pause",()=>command("pause"),"auto-super-pause"),
        btn("Reprendre",()=>command("resume"),"auto-super-resume"),btn("Annuler",async()=>{if(window.confirm("Annuler cette simulation fictive ?"))await command("cancel");},"auto-super-cancel")),
      title("Étapes"),...run.steps.map(s=>h("details",{},h("summary",{},s.ordinal+" · "+s.node_id+" · "+s.state),
        h("p",{},s.finished_at||"Non terminée"),s.reason?h("p",{},s.reason):null,s.output!==null?h("pre",{class:"auto-log"},JSON.stringify(s.output,null,2)):null)),
      title("Journal persistant"),h("div",{id:"auto-timeline"},...events.map(e=>h("div",{class:"auto-panel"},h("strong",{},e.kind+" · "+e.state),
        h("span",{class:"muted"},e.at+" · #"+e.seq+(e.node_id?" · "+e.node_id:"")),e.diagnostic?h("p",{},e.diagnostic):null))),
      btn("Événements suivants",async()=>{if(nextAfter!==null){await moreEvents(nextAfter);drawDetail();}},"auto-super-more"));buttons();
  }
  function drawComparison(result=null){
    put(comparison,title("Comparer deux simulations terminées"),h("p",{},"A : "+(left?left.name+" v"+left.version+" "+left.id.slice(0,8):"non sélectionnée")),
      h("p",{},"B : "+(right?right.name+" v"+right.version+" "+right.id.slice(0,8):"non sélectionnée")),
      btn("Comparer",async()=>{const r=await api("GET",base+"/compare?"+new URLSearchParams({left:left.id,right:right.id}));drawComparison(r);},"auto-super-compare"),
      result?h("div",{id:"auto-compare-result"},h("p",{},result.changed+" étapes différentes · A "+result.left.state+" · B "+result.right.state),
        ...result.items.map(x=>h("div",{class:"auto-panel"},h("strong",{},x.node_id+" · "+(x.changed?"différent":"identique")),h("p",{},"A : "+(x.left?.state||"absent")+" · B : "+(x.right?.state||"absent")),
          h("small",{},"Empreintes : "+(x.left?.output_digest?.slice(0,12)||"—")+" / "+(x.right?.output_digest?.slice(0,12)||"—"))))):null);buttons();
  }
  drawDetail();await act(refresh);
}

/* Explicit scheduler rehearsal; never starts a worker or advances a run. */
async function openAutomationScheduler(workflowId="",version=1){
  const base="/api/automation/schedules",root=h("div",{class:"automation-editor",id:"auto-scheduler-view"});
  const errors=h("p",{class:"auto-error",role:"alert",id:"auto-schedule-error"});
  const status=h("p",{role:"status",id:"auto-schedule-status"});
  const list=h("div",{class:"auto-panel",id:"auto-schedule-list"}),detail=h("div",{class:"auto-panel",id:"auto-schedule-detail"});
  const wf=h("input",{"aria-label":"Workflow à planifier",maxlength:64,id:"auto-schedule-workflow"});
  wf.value=workflowId||"";
  const ver=h("input",{type:"number",min:1,step:1,"aria-label":"Version à planifier"});ver.value=version||1;
  const kind=h("select",{"aria-label":"Type de déclencheur",id:"auto-schedule-kind"},
    h("option",{value:"daily"},"Quotidien"),h("option",{value:"once"},"Date unique UTC"),h("option",{value:"event"},"Événement fictif"));
  const tz=h("input",{"aria-label":"Fuseau IANA",maxlength:64});tz.value="Europe/Paris";
  const hour=h("input",{type:"number",min:0,max:23,"aria-label":"Heure locale"});hour.value=9;
  const minute=h("input",{type:"number",min:0,max:59,"aria-label":"Minute locale"});minute.value=0;
  const date=h("input",{type:"datetime-local","aria-label":"Date et heure UTC"});
  const topic=h("input",{"aria-label":"Sujet fictif",maxlength:64,id:"auto-schedule-topic"});topic.value="demo";
  const fields=h("div",{class:"auto-bar"});
  let current=null,data=null,offset=0,occOffset=0,occ=null,calendar=null,busy=false,createKey=null,createBody=null;
  const label=(s,e)=>h("label",{},s,e);
  const title=s=>h("h3",{},s);
  const btn=(name,fn,id)=>h("button",{class:"btn",type:"button",id,onclick:()=>act(fn)},name);
  function uuid(){const b=new Uint8Array(16);crypto.getRandomValues(b);return Array.from(b,x=>x.toString(16).padStart(2,"0")).join("");}
  function stamp(t){return t===null?"—":new Date(t*1000).toISOString();}
  function redrawFields(){
    put(fields,...(kind.value==="daily"?[label("Fuseau IANA",tz),label("Heure",hour),label("Minute",minute)]:
      kind.value==="once"?[label("Date UTC (sans conversion locale)",date)]:[label("Sujet fictif",topic)]));
  }
  kind.onchange=redrawFields;redrawFields();
  async function act(fn){
    if(busy)return;
    busy=true;errors.textContent="";
    for(const el of root.querySelectorAll("button,input,select"))el.disabled=true;
    try{await fn();}catch(e){if(root.isConnected)errors.textContent=e.message||String(e);}
    finally{busy=false;if(root.isConnected){for(const el of root.querySelectorAll("button,input,select"))el.disabled=false;buttons();}}
  }
  function buttons(){
    const toggle=(id,on)=>{const e=root.querySelector("#"+id);if(e)e.disabled=!on;};
    toggle("auto-schedule-prev",offset>0);toggle("auto-schedule-next",data?.next_offset!=null);
    toggle("auto-schedule-resume",current?.state==="paused");
    toggle("auto-schedule-pause",current?.state==="ready");
    toggle("auto-schedule-disable",current&&current.state!=="disabled");
    toggle("auto-schedule-tick",current?.state==="ready"&&current.definition.kind!=="event");
    toggle("auto-schedule-event",current?.definition.kind==="event"&&current.state!=="disabled");
    toggle("auto-occ-prev",occOffset>0);toggle("auto-occ-next",occ?.next_offset!=null);
  }
  async function create(){
    let def;
    if(kind.value==="daily")def={kind:"daily",timezone:tz.value.trim(),hour:Number(hour.value),minute:Number(minute.value)};
    else if(kind.value==="once"){
      const due=Date.parse(date.value+"Z")/1000;
      if(!Number.isInteger(due))throw Error("Date UTC invalide");
      def={kind:"once",due_at:due};
    }else def={kind:"event",topic:topic.value.trim()};
    const body={workflow_id:wf.value.trim(),version:Number(ver.value),definition:def,mode:"simulation"};
    const signature=JSON.stringify(body);
    if(signature!==createBody||!createKey){createKey=uuid();createBody=signature;}
    current=await api("POST",base,{...body,request_key:createKey});
    createKey=null;createBody=null;offset=0;occOffset=0;
    await refresh();await load(current.id);status.textContent="Planification fictive créée en pause";
  }
  root.append(h("p",{class:"muted"},"Aucun service automatique : les échéances et événements sont évalués sur action explicite. Seule une simulation en attente peut être créée ; aucune étape n’est exécutée."),
    h("div",{class:"auto-panel"},title("Nouvelle planification"),label("Workflow (identifiant)",wf),label("Version immuable",ver),label("Déclencheur",kind),fields,
      btn("Créer en pause",create,"auto-schedule-create")),errors,status,btn("Actualiser",async()=>{await refresh();if(current)await load(current.id);},"auto-schedule-refresh"),list,detail);
  modal("Planificateur fictif",root);
  async function refresh(){
    data=await api("GET",base+"?offset="+offset);
    put(list,title("Calendrier et déclencheurs"),...data.items.map(s=>h("div",{class:"auto-panel","data-schedule":s.id},
      h("strong",{},s.definition.kind+" · "+s.state+" · v"+s.version),h("small",{},s.workflow_id+" · prochaine échéance UTC : "+stamp(s.next_due)),
      btn("Examiner",async()=>{occOffset=0;await load(s.id);}))),
      !data.items.length?h("p",{},"Aucune planification."):null,
      h("div",{class:"auto-bar"},btn("Page précédente",async()=>{offset=Math.max(0,offset-50);await refresh();},"auto-schedule-prev"),
        btn("Page suivante",async()=>{if(data.next_offset!=null){offset=data.next_offset;await refresh();}},"auto-schedule-next")));
    buttons();
  }
  async function load(id){
    [current,occ,calendar]=await Promise.all([api("GET",base+"/"+id),api("GET",base+"/"+id+"/occurrences?offset="+occOffset),api("GET",base+"/"+id+"/calendar")]);
    draw();
  }
  async function control(action){
    if(action==="disable"&&!window.confirm("Désactiver définitivement ce déclencheur fictif ?"))return;
    current=await api("POST",base+"/"+current.id+"/"+action,{expected_revision:current.revision});
    await refresh();await load(current.id);status.textContent="État : "+current.state;
  }
  async function tick(){
    const result=await api("POST",base+"/"+current.id+"/tick",{});
    status.textContent=result.occurrence?"Échéance : "+result.occurrence.state:"Aucune échéance à traiter";
    occOffset=0;await refresh();await load(current.id);
  }
  function draw(){
    const eventId=h("input",{"aria-label":"Identifiant événement fictif",maxlength:64,id:"auto-event-id"});
    put(detail,title("Détail de la planification"),h("p",{id:"auto-schedule-state",role:"status"},"État : "+current.state+" · v"+current.version+" · révision "+current.revision),
      h("pre",{class:"auto-log"},JSON.stringify(current.definition,null,2)),h("p",{},"Prochaine échéance UTC : "+stamp(current.next_due)),
      h("div",{class:"auto-bar"},btn("Armer la simulation",()=>control("resume"),"auto-schedule-resume"),
        btn("Pause",()=>control("pause"),"auto-schedule-pause"),btn("Désactiver",()=>control("disable"),"auto-schedule-disable"),
        btn("Évaluer maintenant",tick,"auto-schedule-tick")),
      current.definition.kind==="event"?h("div",{class:"auto-bar"},label("Identifiant événement fictif",eventId),btn("Injecter événement fictif",async()=>{
        const o=await api("POST",base+"/"+current.id+"/event",{topic:current.definition.topic,event_id:eventId.value.trim()});
        status.textContent="Événement : "+o.state;occOffset=0;await load(current.id);},"auto-schedule-event")):null,
      title("Aperçu des sept prochaines dates"),...calendar.items.map(d=>h("p",{},d.local+" · UTC "+d.utc)),
      title("Historique des échéances et événements"),h("div",{id:"auto-schedule-occurrences"},...occ.items.map(o=>h("div",{class:"auto-panel"},
        h("strong",{},o.occurrence_key+" · "+o.state),h("small",{},"Observé : "+stamp(o.observed_at)+" · Run : "+(o.run_id||"aucun"))))),
      h("div",{class:"auto-bar"},btn("Occurrences précédentes",async()=>{occOffset=Math.max(0,occOffset-50);await load(current.id);},"auto-occ-prev"),
        btn("Occurrences suivantes",async()=>{if(occ.next_offset!=null){occOffset=occ.next_offset;await load(current.id);}},"auto-occ-next")));
    buttons();
  }
  await act(refresh);
}

/* Fictional staffing restrictions. No agent execution, permissions or approval exposed. */
async function openAutomationDirectory(workflowId="",version=1){
  const base="/api/automation/directory",meta=await api("GET",base);
  const root=h("div",{class:"automation-editor",id:"auto-directory-view"});
  const errors=h("p",{role:"alert",class:"auto-error",id:"auto-dir-error"});
  const status=h("p",{role:"status",id:"auto-dir-status"});
  const editor=h("div",{}),historyBox=h("div",{class:"auto-panel"}),reviewsBox=h("div",{class:"auto-panel"});
  const copy=x=>JSON.parse(JSON.stringify(x));
  let snapshot=meta.snapshot,doc=copy(snapshot.document),dirty=false,busy=false,histOffset=0,reviewOffset=0,reviewKey=null,reviewSignature=null;
  const title=s=>h("h3",{},s);
  const btn=(name,fn,id)=>h("button",{class:"btn",type:"button",id,onclick:()=>act(fn)},name);
  const current=()=>snapshot.revision===snapshot.head;
  const canEdit=()=>current()&&!busy;
  function uuid(){const b=new Uint8Array(16);crypto.getRandomValues(b);return Array.from(b,x=>x.toString(16).padStart(2,"0")).join("");}
  function mark(){dirty=true;status.textContent="Modifications locales non enregistrées";buttons();}
  function discard(){return !dirty||window.confirm("Abandonner les modifications locales ?");}
  async function act(fn){
    if(busy)return;
    busy=true;errors.textContent="";buttons();
    try{await fn();}catch(e){if(root.isConnected)errors.textContent=e.message||String(e);}
    finally{busy=false;if(root.isConnected)buttons();}
  }
  function textField(label,value,change,opts={}){
    const el=h("input",{"aria-label":label,"data-dir-edit":"1",...opts});
    el.value=value;el.addEventListener("input",()=>{change(el.type==="number"?Number(el.value):el.value);mark();});
    return h("label",{},label,el);
  }
  function selectField(label,values,value,change,edit=true){
    const el=h("select",{"aria-label":label,...(edit?{"data-dir-edit":"1"}:{})},...values.map(v=>h("option",{value:v[0]},v[1])));
    el.value=value;el.addEventListener("change",()=>{change(el.value);if(edit)mark();});
    return el;
  }
  function check(label,on,change){
    const el=h("input",{type:"checkbox","data-dir-edit":"1","aria-label":label});el.checked=on;
    el.addEventListener("change",()=>{change(el.checked);mark();});
    return h("label",{class:"auto-dir-check"},el,label);
  }
  function checks(label,options,values,change){
    return h("details",{},h("summary",{},label+" ("+values.length+")"),...options.map(([id,name])=>check(name,values.includes(id),on=>{
      change(on?[...values,id]:values.filter(v=>v!==id));values=on?[...values,id]:values.filter(v=>v!==id);
    })));
  }
  function restrictions(item,prefix){
    return [textField(prefix+" — responsabilité",item.responsibility,v=>item.responsibility=v,{maxlength:1000}),
      textField(prefix+" — autonomie maximale",item.max_autonomy,v=>item.max_autonomy=v,{type:"number",min:1,max:4,step:1}),
      checks(prefix+" — capacités fictives",meta.capabilities.map(c=>[c,c]),item.capabilities,v=>item.capabilities=v)];
  }
  function removeButton(label,fn){
    const b=btn(label,async()=>{if(current()){fn();mark();render();}});b.setAttribute("data-dir-edit","1");return b;
  }
  function buttons(){
    for(const el of root.querySelectorAll("button,input,select,textarea"))el.disabled=busy||(!current()&&el.hasAttribute("data-dir-edit"));
    save.disabled=!canEdit()||!dirty;
    reviewBtn.disabled=busy||dirty||!current();
  }
  const save=btn("Enregistrer une révision",async()=>{
    snapshot=await api("POST",base+"/save",{document:doc,expected_revision:snapshot.revision,mode:"simulation"});
    doc=copy(snapshot.document);dirty=false;render();await refreshHistory();status.textContent="Annuaire enregistré · v"+snapshot.revision;
  },"auto-dir-save");
  const latest=btn("Recharger la tête",async()=>{if(!discard())return;snapshot=(await api("GET",base)).snapshot;doc=copy(snapshot.document);dirty=false;render();status.textContent="Révision "+snapshot.revision;},"auto-dir-latest");
  const reviewFields={};
  for(const [key,label,value] of [["workflow_id","Workflow à examiner",workflowId||""],["version","Version du workflow",version||1],
    ["node_id","Bloc agent.task à examiner","research"],["activity","Activité fictive","demo"],["team","Équipe fictive","demo"],["agent","Agent délégant","pdg"]]){
    const input=h("input",{"aria-label":label,...(key==="version"?{type:"number",min:1,step:1}:{maxlength:64})});input.value=value;
    reviewFields[key]=input;
  }
  const reviewResult=h("pre",{class:"auto-log",id:"auto-dir-review-result"});
  const reviewBtn=btn("Évaluer la délégation fictive",async()=>{
    const request=Object.fromEntries(Object.entries(reviewFields).map(([k,v])=>[k,k==="version"?Number(v.value):v.value.trim()]));
    request.expected_revision=snapshot.revision;
    const signature=JSON.stringify(request);
    if(!reviewKey||signature!==reviewSignature){reviewKey=uuid();reviewSignature=signature;}
    const receipt=await api("POST",base+"/review",{request:{...request,request_key:reviewKey},mode:"simulation"});
    reviewKey=null;reviewSignature=null;
    reviewResult.textContent=(receipt.result.permitted?"Intersection satisfaite (simulation)":"Refus fictif")+" — aucune exécution autorisée\n"+JSON.stringify(receipt.result,null,2);
    await refreshReviews();
  },"auto-dir-review");
  const reviewPanel=h("div",{class:"auto-panel"},title("Évaluation d'une délégation (sans exécution)"),
    ...Object.values(reviewFields).map(el=>h("label",{},el.getAttribute("aria-label"),el)),reviewBtn,reviewResult);
  root.append(h("p",{class:"muted"},"Profils fictifs liés au registre commun. Aucun agent réel, aucune modification du registre, aucune permission réelle. Une délégation évaluée n’est jamais une approbation."),
    h("div",{class:"auto-bar"},save,latest),status,errors,editor,historyBox,reviewPanel,reviewsBox);
  modal("Agents et équipes fictifs",root);
  function render(){
    const available=meta.agents.filter(a=>!doc.profiles.some(p=>p.agent_id===a.agent_id));
    const pick=selectField("Agent du registre",available.map(a=>[a.agent_id,a.title]),available[0]?.agent_id||"",()=>{},false);
    pick.setAttribute("data-dir-edit","1");
    const add=removeButton("Ajouter un profil",()=>{
      const a=available.find(x=>x.agent_id===pick.value);if(!a)return;
      doc.profiles.push({agent_id:a.agent_id,label:a.agent_id,responsibility:"Responsabilité fictive",capabilities:[],max_autonomy:1,enabled:false});
    });add.id="auto-dir-add-profile";
    const profilePanel=h("div",{class:"auto-panel"},title("Profils d'agents"),pick,add,
      ...doc.profiles.map(p=>h("div",{class:"auto-panel","data-profile":p.agent_id},h("strong",{},p.agent_id+" · "+(meta.agents.find(a=>a.agent_id===p.agent_id)?.division||"")),
        textField("Libellé "+p.agent_id,p.label,v=>p.label=v,{maxlength:100}),
        check("Profil fictif disponible "+p.agent_id,p.enabled,v=>p.enabled=v),...restrictions(p,p.agent_id),
        removeButton("Retirer le profil",()=>{doc.profiles=doc.profiles.filter(x=>x!==p);for(const t of doc.teams)t.members=t.members.filter(id=>id!==p.agent_id);
          doc.assignments=doc.assignments.filter(a=>a.agent_id!==p.agent_id);for(const a of doc.assignments)a.delegates_to=a.delegates_to.filter(id=>id!==p.agent_id);}))));
    const teamId=h("input",{"aria-label":"Identifiant nouvelle équipe","data-dir-edit":"1",maxlength:64,id:"auto-dir-team-id"});
    const addTeam=removeButton("Ajouter une équipe",()=>{const id=teamId.value.trim();if(!id||doc.teams.some(t=>t.id===id))throw Error("Identifiant d’équipe requis et unique");
      doc.teams.push({id,name:id,responsibility:"Responsabilité fictive",capabilities:[],max_autonomy:1,members:[]});});addTeam.id="auto-dir-add-team";
    const teamsPanel=h("div",{class:"auto-panel"},title("Équipes spécialisées"),teamId,addTeam,
      ...doc.teams.map(t=>h("div",{class:"auto-panel","data-team":t.id},h("strong",{},t.id),
        textField("Nom équipe "+t.id,t.name,v=>t.name=v,{maxlength:100}),...restrictions(t,t.id),
        checks("Membres "+t.id,doc.profiles.map(p=>[p.agent_id,p.agent_id]),t.members,v=>{t.members=v;
          doc.assignments=doc.assignments.filter(a=>a.team_id!==t.id||v.includes(a.agent_id));
          for(const a of doc.assignments.filter(a=>a.team_id===t.id))a.delegates_to=a.delegates_to.filter(id=>v.includes(id));render();}),
        removeButton("Retirer l'équipe",()=>{doc.teams=doc.teams.filter(x=>x!==t);doc.assignments=doc.assignments.filter(a=>a.team_id!==t.id);}))));
    const activity=h("input",{"aria-label":"Nouvelle activité","data-dir-edit":"1",maxlength:64});activity.value="demo";
    const teamPick=selectField("Équipe d'affectation",doc.teams.map(t=>[t.id,t.name]),doc.teams[0]?.id||"",()=>updateAgents(),false);
    const agentPick=h("select",{"aria-label":"Agent d'affectation","data-dir-edit":"1"});
    teamPick.setAttribute("data-dir-edit","1");
    function updateAgents(){put(agentPick,...(doc.teams.find(t=>t.id===teamPick.value)?.members||[]).map(id=>h("option",{value:id},id)));}
    updateAgents();
    const addAssignment=removeButton("Ajouter une affectation",()=>{const a={activity:activity.value.trim(),team_id:teamPick.value,agent_id:agentPick.value,responsibility:"Responsabilité fictive",capabilities:[],max_autonomy:1,delegates_to:[]};
      if(!a.activity||!a.team_id||!a.agent_id||doc.assignments.some(x=>x.activity===a.activity&&x.team_id===a.team_id&&x.agent_id===a.agent_id))throw Error("Affectation complète et unique requise");
      doc.assignments.push(a);});addAssignment.id="auto-dir-add-assignment";
    const assignmentsPanel=h("div",{class:"auto-panel"},title("Affectations et délégations"),activity,teamPick,agentPick,addAssignment,
      ...doc.assignments.map(a=>h("div",{class:"auto-panel"},h("strong",{},a.activity+" / "+a.team_id+" / "+a.agent_id),...restrictions(a,a.agent_id+" @ "+a.activity),
        checks("Délégations permises",doc.assignments.filter(x=>x.activity===a.activity&&x.team_id===a.team_id&&x.agent_id!==a.agent_id).map(x=>[x.agent_id,x.agent_id]),a.delegates_to,v=>a.delegates_to=v),
        removeButton("Retirer l'affectation",()=>{doc.assignments=doc.assignments.filter(x=>x!==a);for(const x of doc.assignments.filter(x=>x.activity===a.activity&&x.team_id===a.team_id))x.delegates_to=x.delegates_to.filter(id=>id!==a.agent_id);}))));
    put(editor,h("p",{},"Révision "+snapshot.revision+" / tête "+snapshot.head+(current()?"":" · lecture seule")),profilePanel,teamsPanel,assignmentsPanel);buttons();
  }
  async function refreshHistory(){
    const result=await api("GET",base+"/history?offset="+histOffset);
    put(historyBox,title("Historique immuable"),...result.items.map(x=>btn("Version "+x.revision+" · "+x.digest.slice(0,10),async()=>{
      if(!discard())return;snapshot=await api("GET",base+"/versions/"+x.revision);doc=copy(snapshot.document);dirty=false;render();},"auto-dir-version-"+x.revision)),
      histOffset?btn("Précédentes",async()=>{histOffset=Math.max(0,histOffset-50);await refreshHistory();}):null,
      result.next_offset!==null?btn("Suivantes",async()=>{histOffset=result.next_offset;await refreshHistory();}):null);
  }
  async function refreshReviews(){
    const result=await api("GET",base+"/reviews?offset="+reviewOffset);
    put(reviewsBox,title("Historique des évaluations (non réutilisables comme droits)"),
      ...result.items.map(x=>h("details",{},h("summary",{},x.request.agent+" → "+x.result.target+" · "+(x.result.permitted?"fictivement satisfait":"refus")+" · v"+x.result.directory_revision),
        h("pre",{class:"auto-log"},JSON.stringify(x,null,2)))),
      reviewOffset?btn("Précédentes",async()=>{reviewOffset=Math.max(0,reviewOffset-50);await refreshReviews();}):null,
      result.next_offset!==null?btn("Suivantes",async()=>{reviewOffset=result.next_offset;await refreshReviews();}):null);
  }
  render();await act(async()=>{await refreshHistory();await refreshReviews();});
}

/* Read-only references and explicit fictional receipts, no real dispatch. */
async function openAutomationExchanges(){
  const base="/api/automation",path=base+"/business-exchanges",root=h("div",{class:"automation-editor",id:"auto-exchanges-view"});
  const errors=h("p",{class:"auto-error",role:"alert"}),status=h("p",{role:"status",id:"auto-exchange-status"});
  const picker=h("select",{"aria-label":"Simulation terminée",id:"auto-exchange-run"});
  const nodePick=h("select",{"aria-label":"Étape réussie",id:"auto-exchange-node"});
  const actionPick=h("select",{"aria-label":"Contrat fictif",id:"auto-exchange-action"});
  const sourcePick=h("select",{"aria-label":"Reçu média source",id:"auto-exchange-source"});
  const records=h("div",{class:"auto-panel",id:"auto-exchange-records"});
  const detail=h("pre",{class:"auto-log",id:"auto-exchange-detail"});
  let actions=[],runs=[],run=null,revision=null,items=[],offset=0,nextOffset=null,runOffset=0,nextRunOffset=null,busy=false;
  const btn=(name,fn,id)=>h("button",{class:"btn",type:"button",id,onclick:()=>act(fn)},name);
  const label=(s,e)=>h("label",{},s,e);
  function options(select,values){put(select,...values.map(([id,text])=>h("option",{value:id},text)));}
  function controls(){
    for(const e of root.querySelectorAll("button,input,select"))e.disabled=busy;
    submit.disabled=busy||!run||!nodePick.value||!actionPick.value||(actionPick.value==="studio.media_reference"&&!sourcePick.value);
    sourcePick.disabled=busy||actionPick.value!=="studio.media_reference";
    prev.disabled=busy||offset===0;next.disabled=busy||nextOffset===null;
    prevRun.disabled=busy||runOffset===0;nextRun.disabled=busy||nextRunOffset===null;
  }
  async function act(fn){
    if(busy)return;busy=true;errors.textContent="";controls();
    try{await fn();}catch(e){if(root.isConnected)errors.textContent=e.message||String(e);}
    finally{busy=false;if(root.isConnected)controls();}
  }
  async function loadRuns(){
    const data=await api("GET",base+"/supervision?state=succeeded&offset="+runOffset);
    runs=data.items;nextRunOffset=data.next_offset;
    options(picker,runs.map(r=>[r.id,r.name+" · v"+r.version+" · "+r.id.slice(0,8)]));
    await loadRun();
  }
  async function loadRun(){
    run=null;revision=null;items=[];offset=0;detail.textContent="";
    if(picker.value){
      run=await api("GET",base+"/runs/"+picker.value);
      revision=await api("GET",base+"/workflows/"+run.workflow_id+"/versions/"+run.version);
    }
    options(nodePick,(revision?.document.nodes||[]).filter(n=>run.steps.some(s=>s.node_id===n.id&&s.state==="succeeded")&&actions.some(a=>a.block===n.type)).map(n=>[n.id,n.id+" · "+n.type]));
    await loadRecords();chooseAction();
  }
  function chooseAction(){
    const node=revision?.document.nodes.find(n=>n.id===nodePick.value);
    options(actionPick,actions.filter(a=>a.block===node?.type).map(a=>[a.action,a.action]));
    chooseSource();
  }
  function chooseSource(){
    // Source is a server-derived receipt from the same run and node, not a path.
    options(sourcePick,items.filter(x=>x.action==="cloud.generate"&&x.node_id===nodePick.value).map(x=>[x.id,x.reference.id]));
    controls();
  }
  picker.onchange=()=>act(loadRun);nodePick.onchange=chooseAction;actionPick.onchange=chooseSource;
  async function loadRecords(){
    const data=run?await api("GET",path+"?"+new URLSearchParams({run:run.id,offset:String(offset)})):{items:[],next_offset:null};
    items=data.items;nextOffset=data.next_offset;
    put(records,h("h3",{},"Reçus persistants"),...items.map(x=>h("div",{class:"auto-panel","data-exchange-receipt":x.id},
      h("strong",{},x.action+" · "+x.state),h("small",{},x.reference.id+" · "+x.created_at),
      btn("Examiner le reçu",async()=>{const result=await api("GET",path+"/"+x.id);detail.textContent=JSON.stringify(result,null,2);})) ),
      !items.length?h("p",{},"Aucun reçu fictif sur cette page."):null);
    chooseSource();
  }
  const submit=btn("Simuler l'échange",async()=>{
    const result=await api("POST",path,{schema_version:1,mode:"simulation",run_id:run.id,node_id:nodePick.value,
      action:actionPick.value,source_id:actionPick.value==="studio.media_reference"?sourcePick.value:null});
    status.textContent="Reçu fictif · "+result.action+" · aucune autorisation";
    detail.textContent=JSON.stringify(result,null,2);offset=0;await loadRecords();
  },"auto-exchange-submit");
  const prev=btn("Reçus précédents",async()=>{offset=Math.max(0,offset-50);await loadRecords();});
  const next=btn("Reçus suivants",async()=>{if(nextOffset!==null){offset=nextOffset;await loadRecords();}});
  const prevRun=btn("Simulations précédentes",async()=>{runOffset=Math.max(0,runOffset-50);await loadRuns();});
  const nextRun=btn("Simulations suivantes",async()=>{if(nextRunOffset!==null){runOffset=nextRunOffset;await loadRuns();}});
  root.append(h("p",{class:"muted"},"Échanges de contrat exclusivement fictifs. Aucun service réel, média physique, paiement, contact ou autorisation. Le Studio exige fixture_project ; le cloud fixture_video."),
    errors,status,label("Simulation terminée",picker),h("div",{class:"auto-bar"},prevRun,nextRun),
    label("Étape réussie",nodePick),label("Contrat fictif",actionPick),label("Reçu média source (si nécessaire)",sourcePick),submit,
    records,h("div",{class:"auto-bar"},prev,next),detail);
  modal("Échanges métier fictifs",root);
  await act(async()=>{actions=(await api("GET",path+"/catalogue")).actions;await loadRuns();});
}

/* Local deterministic design proposals; no GPT transport, auto-save or run. */
async function openAutomationDesign(workflowId=null,version=null){
  const base="/api/automation/design",root=h("div",{class:"automation-editor",id:"auto-design-view"});
  const errors=h("p",{class:"auto-error",role:"alert",id:"auto-design-error"});
  const status=h("p",{role:"status",id:"auto-design-status"});
  const target=h("select",{"aria-label":"Cible de conception",id:"auto-design-target"},
    h("option",{value:"new"},"Nouveau workflow"),workflowId?h("option",{value:"existing"},"Workflow sélectionné · v"+version):null);
  const instruction=h("textarea",{"aria-label":"Instruction de conception",maxlength:500,id:"auto-design-instruction"});
  instruction.value="Crée un workflow de recherche avec livrable";
  const examples=h("div",{class:"auto-panel"}),preview=h("div",{class:"auto-panel",id:"auto-design-preview"});
  const history=h("div",{class:"auto-panel",id:"auto-design-history"});
  const confirmation=h("input",{type:"checkbox",id:"auto-design-confirm","aria-label":"Je confirme cette proposition exacte"});
  let proposal=null,meta=null,busy=false,offset=0,nextOffset=null,pendingRequest=null;
  const btn=(name,fn,id)=>h("button",{class:"btn",type:"button",id,onclick:()=>act(fn)},name);
  function uuid(){const b=new Uint8Array(16);crypto.getRandomValues(b);return Array.from(b,x=>x.toString(16).padStart(2,"0")).join("");}
  function selectedTarget(){return target.value==="existing"?[workflowId,version]:[null,null];}
  function matches(){const [wid,ver]=selectedTarget();return proposal&&proposal.workflow_id===wid&&proposal.expected_version===ver;}
  function pending(){return proposal?.state==="pending"&&proposal.revision===proposal.head;}
  function controls(){
    for(const e of root.querySelectorAll("button,input,textarea,select"))e.disabled=busy;
    generate.disabled=busy||!instruction.value.trim();
    revise.disabled=busy||!pending()||!matches()||!instruction.value.trim();
    confirmation.disabled=busy||!pending();
    accept.disabled=reject.disabled=busy||!pending()||!confirmation.checked;
    prev.disabled=busy||offset===0;next.disabled=busy||nextOffset===null;
  }
  async function act(fn){
    if(busy)return;busy=true;errors.textContent="";controls();
    try{await fn();}catch(e){if(root.isConnected)errors.textContent=e.message||String(e);}
    finally{busy=false;if(root.isConnected)controls();}
  }
  async function generateProposal(revision){
    const [wid,ver]=selectedTarget();
    const signature=JSON.stringify([wid,ver,instruction.value,revision?proposal?.series_id:null,revision?proposal?.revision:0]);
    if(!pendingRequest||pendingRequest.signature!==signature){
      pendingRequest={signature,body:{schema_version:1,mode:"simulation",series_id:revision?proposal.series_id:uuid(),
        expected_revision:revision?proposal.revision:0,workflow_id:wid,expected_version:ver,instruction:instruction.value}};
    }
    proposal=await api("POST",base+"/proposals",pendingRequest.body);
    pendingRequest=null;confirmation.checked=false;
    renderPreview();offset=0;await refreshHistory();
    status.textContent="Proposition fictive · v"+proposal.revision+" · aucune sauvegarde";
  }
  function showDocument(name,doc,id){
    return h("div",{class:"auto-panel"},h("h3",{},name),
      doc?h("div",{},h("p",{},doc.name+" · "+doc.nodes.length+" blocs · désactivé"),
        ...doc.nodes.map(n=>h("div",{},n.id+" — "+n.type)),
        h("details",{},h("summary",{},"JSON intégral"),h("pre",{class:"auto-log",id},JSON.stringify(doc,null,2)))):
        h("p",{},"Aucun workflow avant la proposition."));
  }
  function renderPreview(){
    if(!proposal){put(preview,h("p",{},"Aucune proposition sélectionnée."));controls();return;}
    put(preview,h("h3",{},"Proposition v"+proposal.revision+" · "+proposal.state),
      h("p",{},"Fournisseur : "+proposal.provider+" · empreinte exacte : "+proposal.digest),
      h("p",{},proposal.explanation),
      h("div",{class:"auto-columns"},showDocument("Avant",proposal.before,"auto-design-before"),showDocument("Après",proposal.after,"auto-design-after")),
      h("h3",{},"Comparaison et permissions déclarées (aucun droit accordé)"),
      h("pre",{class:"auto-log",id:"auto-design-diff"},JSON.stringify(proposal.comparison,null,2)),
      h("p",{},"Coût fournisseur réel : 0 $. Aucune activation."),
      ...proposal.recommendations.map(t=>h("p",{class:"muted"},t)));controls();
  }
  async function decide(decision){
    if(!confirmation.checked||!pending())return;
    const result=await api("POST",base+"/proposals/"+proposal.series_id+"/"+proposal.revision+"/decision",
      {mode:"simulation",digest:proposal.digest,decision,confirmed:true});
    proposal=await api("GET",base+"/proposals/"+proposal.series_id+"/"+proposal.revision);
    confirmation.checked=false;renderPreview();await refreshHistory();
    status.textContent=decision==="accept"?"Brouillon enregistré · v"+result.workflow_version+" · "+result.workflow_id+" · désactivé":"Proposition refusée · aucune sauvegarde";
  }
  async function refreshHistory(){
    const data=await api("GET",base+"/proposals?offset="+offset);nextOffset=data.next_offset;
    put(history,h("h3",{},"Historique immuable des propositions"),...data.items.map(x=>h("div",{class:"auto-panel","data-design-revision":x.series_id+":"+x.revision},
      h("span",{},x.intent+" · v"+x.revision+" · "+x.state),
      btn("Examiner",async()=>{proposal=await api("GET",base+"/proposals/"+x.series_id+"/"+x.revision);confirmation.checked=false;renderPreview();}))),
      !data.items.length?h("p",{},"Aucune proposition."):null);
    controls();
  }
  const generate=btn("Générer une proposition",()=>generateProposal(false),"auto-design-generate");
  const revise=btn("Nouvelle révision",()=>generateProposal(true),"auto-design-revise");
  const accept=btn("Confirmer et enregistrer le brouillon",()=>decide("accept"),"auto-design-accept");
  const reject=btn("Refuser la proposition",()=>decide("reject"),"auto-design-reject");
  const prev=btn("Précédentes",async()=>{offset=Math.max(0,offset-50);await refreshHistory();});
  const next=btn("Suivantes",async()=>{if(nextOffset!==null){offset=nextOffset;await refreshHistory();}});
  instruction.oninput=controls;target.onchange=controls;confirmation.onchange=controls;
  root.append(h("p",{class:"muted"},"Assistant GPT fictif : phrases reconnues par un fournisseur déterministe local. Aucun appel GPT, aucun outil ni permission inventée. Les propositions ne sont jamais exécutées."),
    h("label",{},"Cible",target),h("label",{},"Instruction en langage naturel",instruction),examples,
    h("div",{class:"auto-bar"},generate,revise),errors,status,preview,
    h("label",{class:"auto-dir-check"},confirmation,"Je confirme la proposition affichée et son empreinte exacte."),
    h("div",{class:"auto-bar"},accept,reject),history,h("div",{class:"auto-bar"},prev,next));
  modal("Assistant GPT fictif",root);renderPreview();
  await act(async()=>{meta=await api("GET",base+"/catalogue");
    put(examples,h("h3",{},"Instructions reconnues"),...meta.instructions.map(t=>btn(t,async()=>{instruction.value=t;controls();})));
    await refreshHistory();});
}

async function openAutomationLibrary(){
  const base="/api/automation/templates",meta=await api("GET",base+"/catalogue");
  const root=h("div",{class:"automation-editor",id:"auto-library-view"});
  const errors=h("p",{role:"alert",id:"auto-library-error"}),status=h("p",{role:"status",id:"auto-library-status"});
  const list=h("div",{}),history=h("div",{}),detail=h("pre",{class:"auto-log",id:"auto-library-preview"});
  const tid=h("input",{id:"auto-library-id","aria-label":"Identifiant du template",maxlength:64});
  const recipe=h("select",{id:"auto-library-recipe","aria-label":"Recette"},...meta.recipes.map(x=>h("option",{value:x},x)));
  const name=h("input",{id:"auto-library-name","aria-label":"Nom du brouillon",maxlength:200});
  const duration=h("input",{id:"auto-library-duration","aria-label":"Durée maximale",type:"number",min:1,max:900,step:1});
  const dest=h("input",{id:"auto-library-destination","aria-label":"Identifiant de destination",maxlength:64});
  const exchange=h("textarea",{id:"auto-library-json","aria-label":"Échange JSON",maxlength:100000});
  const confirm=h("input",{id:"auto-library-confirm",type:"checkbox","aria-label":"Confirmer l'aperçu exact"});
  let selected=null,preview=null,busy=false,dirty=false,offset=0,nextOffset=null,historyOffset=0,nextHistoryOffset=null,key=null,keySignature=null;
  const btn=(title,fn,id)=>h("button",{type:"button",class:"btn",id,onclick:()=>act(fn)},title);
  const label=(title,e)=>h("label",{},title,e);
  function params(){return {name:name.value,duration_seconds:Number(duration.value)};}
  function path(){return base+"/"+selected.template_id+"/versions/"+selected.revision;}
  function current(){return selected&&selected.revision===selected.head;}
  function valid(){return !!name.value.trim()&&Number.isInteger(Number(duration.value))&&Number(duration.value)>=1&&Number(duration.value)<=900;}
  function controls(){
    for(const e of root.querySelectorAll("button,input,textarea,select"))e.disabled=busy;
    tid.disabled=busy||!!selected;recipe.disabled=busy||!!selected&&!current();
    save.disabled=busy||!tid.value.trim()||!valid()||!!selected&&(!current()||!dirty);
    duplicate.disabled=busy||!current()||!dest.value.trim()||dirty;
    previewBtn.disabled=busy||!selected||!valid()||recipe.value!==selected.document.recipe;
    confirm.disabled=busy||!preview||!current();instantiate.disabled=busy||!preview||!current()||!confirm.checked;
    exportBtn.disabled=busy||!selected||!meta.exchange_enabled;
    importBtn.disabled=busy||!meta.exchange_enabled||!dest.value.trim()||!exchange.value.trim();
    exchange.disabled=busy||!meta.exchange_enabled;
    prev.disabled=busy||offset===0;next.disabled=busy||nextOffset===null;
    prevHist.disabled=busy||!selected||historyOffset===0;nextHist.disabled=busy||!selected||nextHistoryOffset===null;
  }
  async function act(fn){if(busy)return;busy=true;errors.textContent="";controls();
    try{await fn();}catch(e){if(root.isConnected)errors.textContent=e.message||String(e);}
    finally{busy=false;if(root.isConnected)controls();}}
  function invalidate(){preview=null;confirm.checked=false;detail.textContent="";controls();}
  function reset(){selected=null;tid.value="";recipe.value=meta.recipes[0];name.value="Brouillon fictif";duration.value="300";
    dirty=false;historyOffset=0;nextHistoryOffset=null;put(history,h("p",{},"Aucun template sélectionné."));invalidate();status.textContent="Nouveau template désactivé";}
  function select(v){selected=v;tid.value=v.template_id;recipe.value=v.document.recipe;name.value=v.document.defaults.name;
    duration.value=String(v.document.defaults.duration_seconds);dirty=false;invalidate();
    status.textContent="Template "+v.template_id+" · v"+v.revision+" / "+v.head+" · désactivé";}
  function discard(){return !dirty||window.confirm("Abandonner les modifications locales ?");}
  async function loadList(){const data=await api("GET",base+"?offset="+offset);nextOffset=data.next_offset;
    put(list,h("h3",{},"Templates désactivés"),...data.items.map(v=>btn(v.template_id+" · v"+v.revision,async()=>{
      if(!discard())return;select(await api("GET",base+"/"+v.template_id+"/versions/"+v.revision));historyOffset=0;await loadHistory();
    },"auto-library-open-"+v.template_id)));controls();}
  async function loadHistory(){if(!selected)return;
    const data=await api("GET",base+"/"+selected.template_id+"/history?offset="+historyOffset);nextHistoryOffset=data.next_offset;
    put(history,h("h3",{},"Historique immuable"),...data.items.map(v=>btn("Version "+v.revision,async()=>{
      if(discard())select(await api("GET",base+"/"+v.template_id+"/versions/"+v.revision));
    },"auto-library-version-"+v.revision)));controls();}
  function mark(){dirty=true;invalidate();}
  recipe.onchange=mark;name.oninput=mark;duration.oninput=mark;tid.oninput=controls;dest.oninput=controls;exchange.oninput=controls;confirm.onchange=controls;
  const newBtn=btn("Nouveau template",async()=>{if(discard())reset();},"auto-library-new");
  const save=btn("Enregistrer le template",async()=>{
    select(await api("POST",base+"/save",{mode:"simulation",template_id:tid.value.trim(),expected_revision:selected?.revision||0,
      document:{schema_version:1,enabled:false,recipe:recipe.value,defaults:params()}}));
    offset=historyOffset=0;await loadList();await loadHistory();},"auto-library-save");
  const duplicate=btn("Dupliquer",async()=>{select(await api("POST",path()+"/duplicate",{mode:"simulation",destination:dest.value.trim()}));
    offset=historyOffset=0;await loadList();await loadHistory();},"auto-library-duplicate");
  const previewBtn=btn("Aperçu du brouillon",async()=>{preview=await api("POST",path()+"/preview",{mode:"simulation",parameters:params()});
    confirm.checked=false;detail.textContent=JSON.stringify(preview,null,2);status.textContent="Aperçu fictif · "+preview.preview_digest;},"auto-library-preview-btn");
  const instantiate=btn("Instancier le brouillon désactivé",async()=>{
    if(!preview||!confirm.checked)return;
    const signature=JSON.stringify([selected.template_id,selected.revision,preview.preview_digest,params()]);
    if(keySignature!==signature){const b=new Uint8Array(16);crypto.getRandomValues(b);key=Array.from(b,x=>x.toString(16).padStart(2,"0")).join("");keySignature=signature;}
    const result=await api("POST",path()+"/instantiate",{mode:"simulation",request_key:key,parameters:params(),preview_digest:preview.preview_digest,confirmed:true});
    status.textContent="Brouillon créé · "+result.workflow_id+" · v"+result.version+" · désactivé";detail.textContent=JSON.stringify(result,null,2);confirm.checked=false;
  },"auto-library-instantiate");
  const exportBtn=btn("Exporter JSON",async()=>{exchange.value=JSON.stringify(await api("POST",path()+"/export",{mode:"simulation"}),null,2);},"auto-library-export");
  const importBtn=btn("Importer JSON",async()=>{select(await api("POST",base+"/import",{mode:"simulation",template_id:dest.value.trim(),exchange_json:exchange.value}));
    offset=historyOffset=0;await loadList();await loadHistory();},"auto-library-import");
  const prev=btn("Templates précédents",async()=>{offset=Math.max(0,offset-50);await loadList();});
  const next=btn("Templates suivants",async()=>{if(nextOffset!==null){offset=nextOffset;await loadList();}});
  const prevHist=btn("Versions précédentes",async()=>{historyOffset=Math.max(0,historyOffset-50);await loadHistory();});
  const nextHist=btn("Versions suivantes",async()=>{if(nextHistoryOffset!==null){historyOffset=nextHistoryOffset;await loadHistory();}});
  root.append(h("p",{class:"muted"},"Recettes fermées, paramètres typés, budget nul. Aucun effet réel."),errors,status,list,h("div",{class:"auto-bar"},prev,next,newBtn),
    label("Identifiant du template",tid),label("Recette",recipe),label("Nom du brouillon",name),label("Durée maximale",duration),save,
    history,h("div",{class:"auto-bar"},prevHist,nextHist),previewBtn,detail,label("Confirmer l'aperçu exact",confirm),instantiate,
    label("Identifiant de destination",dest),duplicate,label("Échange JSON (désactivé par défaut)",exchange),h("div",{class:"auto-bar"},exportBtn,importBtn));
  modal("Bibliothèque de templates",root);reset();await act(loadList);
}

async function openAutomationConnectors(){
  const base="/api/automation",path=base+"/connectors",meta=await api("GET",path+"/catalogue"),root=h("div",{class:"automation-editor",id:"auto-connectors-view"});
  const errors=h("p",{role:"alert",id:"auto-connector-error"}),status=h("p",{role:"status",id:"auto-connector-status"});
  const choice=h("select",{id:"auto-connector-choice","aria-label":"Connecteur fictif"},...meta.connectors.map(c=>h("option",{value:c.id},c.id)));
  const source=h("select",{id:"auto-connector-source","aria-label":"Reçu métier source"});
  const contract=h("pre",{class:"auto-log",id:"auto-connector-contract"}),detail=h("pre",{class:"auto-log",id:"auto-connector-detail"});
  const records=h("div",{id:"auto-connector-records"}),confirm=h("input",{type:"checkbox",id:"auto-connector-confirm","aria-label":"Confirmer le connecteur fictif"});
  let sources=[],busy=false,offset=0,nextOffset=null,sourceOffset=0,nextSourceOffset=null;
  const btn=(title,fn,id)=>h("button",{type:"button",class:"btn",id,onclick:()=>act(fn)},title);
  const selected=()=>meta.connectors.find(c=>c.id===choice.value);
  const label=(title,e)=>h("label",{},title,e);
  function controls(){for(const e of root.querySelectorAll("button,input,select"))e.disabled=busy;
    confirm.disabled=busy||!source.value;submit.disabled=busy||!source.value||!confirm.checked||!selected();
    prev.disabled=busy||offset===0;next.disabled=busy||nextOffset===null;
    prevSource.disabled=busy||sourceOffset===0;nextSource.disabled=busy||nextSourceOffset===null;}
  async function act(fn){if(busy)return;busy=true;errors.textContent="";controls();
    try{await fn();}catch(e){if(root.isConnected)errors.textContent=e.message||String(e);}
    finally{busy=false;if(root.isConnected)controls();}}
  function select(){const c=selected();contract.textContent=c?JSON.stringify(c,null,2):"";
    put(source,...sources.filter(x=>x.action===c?.source_action).map(x=>h("option",{value:x.id},x.reference.id+" · "+x.run_id.slice(0,8))));
    confirm.checked=false;controls();}
  async function loadSources(){const data=await api("GET",base+"/business-exchanges?offset="+sourceOffset);sources=data.items;nextSourceOffset=data.next_offset;select();}
  async function loadRecords(){const data=await api("GET",path+"/receipts?offset="+offset);nextOffset=data.next_offset;
    put(records,h("h3",{},"Reçus de connecteurs"),...data.items.map(x=>h("div",{"data-connector-receipt":x.id,class:"auto-panel"},
      h("strong",{},x.connector+" · "+x.action),h("small",{},x.reference.id),
      btn("Examiner le reçu",async()=>{detail.textContent=JSON.stringify(await api("GET",path+"/receipts/"+x.id),null,2);}))));
    controls();}
  choice.onchange=select;source.onchange=()=>{confirm.checked=false;controls();};confirm.onchange=controls;
  const submit=btn("Simuler le connecteur",async()=>{const c=selected(),result=await api("POST",path+"/receipts",
    {schema_version:1,contract_version:c.contract_version,mode:"simulation",connector:c.id,action:c.action,source_id:source.value,confirmed:true});
    status.textContent="Reçu fictif · "+result.connector+" · aucun effet externe";detail.textContent=JSON.stringify(result,null,2);
    confirm.checked=false;offset=0;await loadRecords();},"auto-connector-submit");
  const prev=btn("Reçus précédents",async()=>{offset=Math.max(0,offset-50);await loadRecords();});
  const next=btn("Reçus suivants",async()=>{if(nextOffset!==null){offset=nextOffset;await loadRecords();}});
  const prevSource=btn("Sources précédentes",async()=>{sourceOffset=Math.max(0,sourceOffset-50);await loadSources();});
  const nextSource=btn("Sources suivantes",async()=>{if(nextSourceOffset!==null){sourceOffset=nextSourceOffset;await loadSources();}});
  root.append(h("p",{class:"muted"},"Contrats fictifs sans OAuth, secret, contact, dépôt, fichier, webhook ou transport."),errors,status,
    label("Connecteur fictif",choice),contract,label("Reçu métier source",source),h("div",{class:"auto-bar"},prevSource,nextSource),
    label("Confirmer le connecteur fictif",confirm),submit,records,h("div",{class:"auto-bar"},prev,next),detail);
  modal("Connecteurs fictifs",root);await act(async()=>{await loadSources();await loadRecords();});
}

/* Diagnostics only: no backup, restore, activation or repair from the browser. */
async function openAutomationReadiness(){
  const root=h("div",{class:"automation-editor",id:"auto-readiness-view"});
  const status=h("p",{role:"status",id:"auto-readiness-status"});
  const details=h("pre",{class:"auto-log",id:"auto-readiness-detail"});
  const errors=h("p",{role:"alert",id:"auto-readiness-error"});
  async function refresh(){
    reload.disabled=true;errors.textContent="";
    try{
      const data=await api("GET","/api/automation/integration-readiness");
      details.textContent=JSON.stringify(data,null,2);
      status.textContent=(data.active_runs||data.non_disabled_schedules||data.unresolved_mock_operations||data.pending_designs)?
        "État non terminal : recette hors ligne refusée":"Aucun état non terminal recensé · intégration non autorisée";
    }catch(e){errors.textContent=e.message||String(e);}
    finally{reload.disabled=false;}
  }
  const reload=h("button",{type:"button",class:"btn",id:"auto-readiness-reload",onclick:refresh},"Actualiser le diagnostic");
  root.append(h("p",{class:"muted"},"Diagnostic local uniquement. Aucun accès aux bases métier, aucune sauvegarde ou restauration déclenchée."),
    h("p",{},"La restauration globale reste interdite tant que le socle P0/P2 et le store V10 ne sont pas coordonnés par un adaptateur validé."),
    reload,status,errors,details);
  modal("Précontrôle d’intégration",root);await refresh();
}
