/* Catalogue G1. Tous les textes utilisateur sont affichés par textContent. */
"use strict";
let templateSelection=null,templateInputs=new Map(),templateAtHead=false,templateSearchSequence=0;
const templateMessage=s=>{el("template-status").textContent=s;};
const categoryLabels={entreprise:"Entreprise",social:"Réseaux sociaux",produit:"Produit",autre:"Autre"};
function templateControls(){
  for(const field of el("template-panel").querySelectorAll("button,input,select"))field.disabled=busy;
  el("template-append").disabled=busy||!templateAtHead;
}
function templateAction(fn){
  return run(async()=>{
    try{await save();await fn();}catch(e){templateMessage(e.message);throw e;}
  });
}
async function refreshTemplates(){
  const qs=new URLSearchParams({search:el("template-search").value,category:el("template-filter-category").value});
  const sequence=++templateSearchSequence;
  const rows=await api("templates?"+qs.toString());
  if(sequence!==templateSearchSequence)return;
  const root=el("template-list");root.replaceChildren();
  for(const t of rows){
    const li=document.createElement("li");li.dataset.templateId=t.template_id;
    const caption=document.createElement("span");caption.textContent=t.name+" · "+categoryLabels[t.category]+" · v"+t.version;
    const button=document.createElement("button");button.textContent="Sélectionner le template";
    button.onclick=()=>templateAction(()=>selectTemplate(t.template_id,t.version));
    li.append(caption,button);root.append(li);
  }
  if(!rows.length)root.textContent="Aucun template.";
  templateControls();
}
function option(select,value,text){const o=document.createElement("option");o.value=String(value);o.textContent=text;select.append(o);}
async function selectTemplate(id,version){
  const versions=await api("templates/"+id);
  const detail=await api("templates/"+id+"/"+version);
  const list=await api("assets");
  templateSelection=detail;templateInputs=new Map();
  el("template-detail").hidden=false;
  el("template-title").textContent=detail.name+" · v"+detail.version;
  el("template-name").value=detail.name;
  el("template-category").value=detail.category;
  el("template-copy-name").value=detail.name.slice(0,108)+" (copie)";
  el("template-project-name").value=detail.name.slice(0,108)+" (montage)";
  const vs=el("template-version");vs.replaceChildren();
  for(const v of versions)option(vs,v.version,"Version "+v.version+" · "+v.name);
  vs.value=String(version);
  templateAtHead=version===versions[0].version;
  const root=el("template-parameters");root.replaceChildren();
  for(const spec of detail.parameters){
    const line=document.createElement("div");line.className="template-param";
    const label=document.createElement("label");label.textContent=spec.label;label.htmlFor="param-"+spec.key;
    let input;
    if(spec.kind==="media"){
      input=document.createElement("select");
      for(const a of list.filter(a=>a.kind===spec.asset_kind)){
        option(input,a.id,a.filename+" · "+a.license.status);
      }
    }else{
      input=document.createElement("input");
      if(spec.kind==="integer"){input.type="number";input.min=String(spec.min);input.max=String(spec.max);input.step="1";}
      else{input.type="text";input.maxLength=160;}
    }
    input.id=label.htmlFor;input.required=true;input.value=String(spec.default);
    templateInputs.set(spec.key,{spec,input});line.append(label,input);root.append(line);
  }
  templateControls();templateMessage("Version "+version+" sélectionnée.");
}
function captureData(){
  if(!current)throw Error("Ouvrir d’abord un projet source.");
  return {project_id:current.id,expected_revision:current.revision,
    name:el("template-name").value,category:el("template-category").value};
}
el("template-capture").onsubmit=e=>{e.preventDefault();templateAction(async()=>{
  await save();const t=await api("templates",captureData());
  await refreshTemplates();await selectTemplate(t.template_id,t.version);templateMessage("Template créé · version 1.");
});};
el("template-filter").onsubmit=e=>{e.preventDefault();templateAction(async()=>{await refreshTemplates();templateMessage("Catalogue actualisé.");});};
el("template-version").onchange=()=>{const v=Number(el("template-version").value);templateAction(()=>selectTemplate(templateSelection.template_id,v));};
el("template-append").onclick=()=>templateAction(async()=>{
  await save();if(!templateSelection)return;
  const t=await api("templates/"+templateSelection.template_id+"/versions",{...captureData(),expected_version:templateSelection.version});
  await refreshTemplates();await selectTemplate(t.template_id,t.version);templateMessage("Nouvelle version créée.");
});
el("template-copy").onsubmit=e=>{e.preventDefault();templateAction(async()=>{
  if(!templateSelection)return;
  const t=await api("templates/"+templateSelection.template_id+"/"+templateSelection.version+"/duplicate",{name:el("template-copy-name").value});
  await refreshTemplates();await selectTemplate(t.template_id,1);templateMessage("Template dupliqué.");
});};
el("template-use").onsubmit=e=>{e.preventDefault();templateAction(async()=>{
  await save();if(!templateSelection)return;
  const parameters={};
  for(const [key,{spec,input}] of templateInputs){
    if(!input.value.trim())throw Error("Paramètre obligatoire : "+spec.label);
    const value=spec.kind==="integer"?Number(input.value):input.value;
    if(spec.kind==="integer"&&!Number.isSafeInteger(value))throw Error("Paramètre entier requis");
    if(value!==spec.default)parameters[key]=value;
  }
  const p=await api("templates/"+templateSelection.template_id+"/"+templateSelection.version+"/instantiate",
    {name:el("template-project-name").value,parameters});
  apply(p);await listProjects();await history();templateMessage("Nouveau montage créé · révision 1.");
});};
templateControls();refreshTemplates().catch(e=>templateMessage(e.message));
