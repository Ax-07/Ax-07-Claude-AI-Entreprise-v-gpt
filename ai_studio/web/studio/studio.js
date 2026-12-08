"use strict";
const el = id => document.getElementById(id);
let current = null, assets = [], timer = null, busy = false, dirty = false, selectedLicense = null;
const status = message => { el("status").textContent = message; };
async function api(path, data, raw) {
  const options = {};
  if (data !== undefined || raw) {
    options.method = "POST";
    options.headers = {"X-AI-Studio":"1","Content-Type":raw?"application/octet-stream":"application/json"};
    options.body = raw || JSON.stringify(data);
  }
  const response = await fetch("/api/studio-edit/" + path, options);
  const result = await response.json();
  if (!response.ok) throw Error(result.error || "Requête refusée");
  return result;
}
function item(list, text, action, title) {
  const li = document.createElement("li");
  li.textContent = text;
  if (action) {
    const button = document.createElement("button");
    button.textContent = title;
    button.addEventListener("click", () => run(action));
    li.append(" ",button);
  }
  list.append(li);
}
function controls() {
  for (const id of ["montage","save","duplicate","archive","reload","name"]) el(id).disabled = busy;
  el("undo").disabled = busy || !current?.can_undo;
  el("redo").disabled = busy || !current?.can_redo;
  if(typeof templateControls==="function")templateControls();
}
async function run(action) {
  if (busy) return;
  clearTimeout(timer);
  busy = true; controls();
  try { await action(); }
  catch (err) { status(err.message + (dirty ? " · Modification non enregistrée." : "")); }
  finally { busy = false; controls(); }
}
let projectRows = [], projectFilter = "";
function ratio(d) {
  const w=d.settings.width,h=d.settings.height;
  return w===h?"1:1":w>h?"16:9":"9:16";
}
function renderProjects() {
  const q=(el("home-search")?.value||"").trim().toLocaleLowerCase(), archived=el("show-archived")?.checked;
  el("projects").replaceChildren();
  for (const p of projectRows) {
    const d=p.document, format=ratio(d);
    if ((d.archived&&!archived&&current?.id!==p.id)||(projectFilter&&format!==projectFilter)||(q&&!d.name.toLocaleLowerCase().includes(q))) continue;
    const li=document.createElement("li");li.className="project-card"+(current?.id===p.id?" active":"");li.dataset.project=p.id;
    const thumb=document.createElement("div");thumb.className="thumb f"+format.replace(":","x");thumb.textContent=format;
    const name=document.createElement("strong");name.textContent=d.name+(d.archived?" · Archivé":"");
    const clips=d.tracks.reduce((n,t)=>n+t.clips.length,0);
    const meta=document.createElement("span");meta.className="meta";
    meta.textContent=d.settings.width+"×"+d.settings.height+" · "+clips+" clip"+(clips>1?"s":"")+" · "+String(p.updated||"").slice(0,10);
    const actions=document.createElement("div");actions.className="actions";
    const openBtn=document.createElement("button");openBtn.textContent="Ouvrir";openBtn.addEventListener("click",()=>run(async()=>{await save();await open(p.id);}));
    const editBtn=document.createElement("a");editBtn.className="button";editBtn.textContent="Monter";editBtn.href="/studio/montage.html?project="+encodeURIComponent(p.id);
    actions.append(openBtn,editBtn);li.append(thumb,name,meta,actions);el("projects").append(li);
  }
  if(!el("projects").childElementCount){const li=document.createElement("li");li.className="empty";li.textContent=projectRows.length?"Aucun projet ne correspond.":"Aucun projet pour l’instant : crée le premier à droite.";el("projects").append(li);}
}
async function listProjects() { projectRows = await api("projects"); renderProjects(); }
el("home-search")?.addEventListener("input",renderProjects);
el("show-archived")?.addEventListener("change",renderProjects);
for (const b of document.querySelectorAll("[data-format]")) b.addEventListener("click",()=>{
  projectFilter=b.dataset.format;
  for (const o of document.querySelectorAll("[data-format]")) o.setAttribute("aria-pressed",String(o===b));
  renderProjects();
});
el("home-new")?.addEventListener("click",()=>{el("new-name").focus();el("sec-new").scrollIntoView({block:"nearest"});});
function apply(p) {
  current = p; dirty = false;
  for (const li of el("projects").querySelectorAll("[data-project]")) li.classList.toggle("active",li.dataset.project===p.id);
  el("editor").hidden = false; el("name").value = p.document.name;
  el("details").textContent = p.document.settings.width+" × "+p.document.settings.height+" · Révision "+p.revision;
  el("archive").textContent = p.document.archived?"Désarchiver":"Archiver";
  renderAssets();
  controls(); status("Enregistré · Révision "+p.revision);
}
async function history() {
  const rows = await api("projects/"+current.id+"/history");
  el("history").replaceChildren();
  for (const r of rows) item(el("history"),"#"+r.revision+" · "+r.kind,async()=>{
    await save(); await change("restore",{revision:r.revision});
  },"Restaurer");
}
async function open(id) { apply(await api("projects/"+id)); await history(); }
async function change(op, extra={}) {
  apply(await api("projects/"+current.id+"/"+op,{expected_revision:current.revision,...extra}));
  await listProjects(); await history();
}
async function save() {
  if (!current || !dirty) return;
  const document = {...current.document,name:el("name").value.trim()};
  if (!document.name) throw Error("Le nom est obligatoire");
  await change("save",{document});
}
function renderAssets() {
  el("assets").replaceChildren(); el("attached").replaceChildren();
  for (const a of assets) {
    const attached = current?.document.asset_ids.includes(a.id);
    item(el("assets"),a.filename+" · "+a.kind+" · "+Math.ceil(a.size/1024)+" Kio",
      current && !attached ? async()=>{
        await save();
        await change("save",{document:{...current.document,asset_ids:[...current.document.asset_ids,a.id]}});
      }:null,"Associer");
    item(el("assets"),"Licence : "+a.license.status,async()=>editLicense(a),"Modifier la licence");
    if (attached) item(el("attached"),a.filename);
  }
}
async function listAssets() { assets=await api("assets");renderAssets(); }
window.addEventListener("studio-assets-changed",()=>{listAssets().catch(()=>{});});
function editLicense(a) {
  selectedLicense = a; el("license").hidden = false; el("license-name").textContent = a.filename;
  for (const k of ["status","holder","reference","notes"]) el("license-"+k).value = a.license[k];
}
el("license").addEventListener("submit", e=>{e.preventDefault();run(async()=>{
  await save(); if(!selectedLicense)return;
  const document = Object.fromEntries(["status","holder","reference","notes"].map(k=>[k,el("license-"+k).value]));
  await api("assets/"+selectedLicense.id+"/license",{document,expected:selectedLicense.license});
  selectedLicense=null;el("license").hidden=true;await listAssets();status("Licence enregistrée");
});});
el("name").addEventListener("input",()=>{
  dirty=true;status("Sauvegarde en attente…");clearTimeout(timer);
  timer=setTimeout(()=>run(save),450);
});
window.addEventListener("beforeunload",e=>{if(dirty||busy){e.preventDefault();e.returnValue="";}});
el("save").onclick=()=>run(save);
el("montage").onclick=async()=>{if(busy)return;let target=null;await run(async()=>{await save();target="/studio/montage.html?project="+encodeURIComponent(current.id);});if(target)window.location.assign(target);};
el("reload").onclick=()=>run(async()=>{if(!dirty||confirm("Abandonner les modifications non enregistrées ?"))await open(current.id);});
el("undo").onclick=()=>run(async()=>{await save();await change("undo");});
el("redo").onclick=()=>run(async()=>{await save();await change("redo");});
el("archive").onclick=()=>run(async()=>{await save();await change("save",{document:{...current.document,archived:!current.document.archived}});});
el("duplicate").onclick=()=>run(async()=>{
  await save();
  const name=prompt("Nom de la copie",current.document.name+" (copie)");
  if(name){apply(await api("projects/"+current.id+"/duplicate",{expected_revision:current.revision,name}));await listProjects();await history();}
});
el("new").addEventListener("submit",e=>{e.preventDefault();run(async()=>{
  await save();apply(await api("projects",{name:el("new-name").value,preset:el("preset").value}));
  el("new-name").value="";await listProjects();await history();
});});
el("upload").addEventListener("submit",e=>{e.preventDefault();run(async()=>{
  await save();const file=el("file").files[0];if(!file)return;
  status("Import en cours…");await api("assets/upload?name="+encodeURIComponent(file.name),undefined,file);
  el("file").value="";await listAssets();status("Média importé");
});});
run(async()=>{await listProjects();await listAssets();status("Créer ou ouvrir un projet");});
