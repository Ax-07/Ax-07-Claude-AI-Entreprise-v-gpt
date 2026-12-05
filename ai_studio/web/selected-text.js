"use strict";
const $ = id => document.getElementById(id);
let selected = null, busy = false;
function message(s) { $("message").textContent = s; }
function lock(v) {
  busy = v;
  for (const id of ["create-button", "refresh", "open", "execute-button", "logout", "tasks", "agent", "title", "description", "budget", "consent"]) $(id).disabled = v;
}
async function request(path, body) {
  const options = {credentials:"same-origin", cache:"no-store", redirect:"error"};
  if (body !== undefined) Object.assign(options, {method:"POST", headers:{"Content-Type":"application/json","X-AI-Studio":"1"}, body:JSON.stringify(body)});
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.error === "string" ? data.error : "Requête refusée");
  return data;
}
function option(select, value, label) {
  const node = document.createElement("option"); node.value = String(value); node.textContent = label; select.append(node);
}
async function refresh() {
  const rows = await request("/api/tasks?limit=200");
  const target = $("tasks"), previous = target.value;
  target.replaceChildren();
  for (const t of rows) option(target, t.id, "#" + t.id + " — " + t.title + " (" + t.status + ")");
  if (rows.some(t => String(t.id) === previous)) target.value = previous;
}
function render(t) {
  selected = t; $("detail").hidden = false; $("task-title").textContent = "#" + t.id + " — " + t.title;
  $("task-state").textContent = t.status + (t.outcome ? " / " + t.outcome : "") + " — coût enregistré : " + (t.cost_usd || 0) + " USD";
  $("task-description").textContent = t.description || "—"; $("task-result").textContent = t.result || "—";
  const p = t.selected_text_preview || {};
  $("plan").textContent = p.eligible ? ["Fournisseur : " + (p.provider || "non reconnu"), "Modèle déclaré : " + (p.model || "non qualifié"),
    "Estimation locale : " + (p.estimated_usd ?? "indisponible") + " USD", "Plafond de tâche : " + (p.task_cap_usd ?? "indisponible") + " USD",
    "Clé : " + (p.credential_present ? "présente, non validée" : "absente"), "Tarifs et modèle déclarés, facture réelle non garantie."].join(" · ") : "Tâche non éligible à l’exécution individuelle.";
  $("execute").hidden = p.execution_enabled !== true || typeof p.confirmation_digest !== "string";
  $("consent").checked = false; $("budget").value = "";
}
async function open() {
  if (!/^[0-9]+$/.test($("tasks").value)) { selected = null; $("detail").hidden = true; return; }
  render(await request("/api/tasks/" + $("tasks").value));
}
async function action(fn, uncertain = false) {
  if (busy) return;
  lock(true); message("");
  try { await fn(); } catch (e) {
    selected = null; $("execute").hidden = true;
    message(uncertain ? "Exécution non confirmée par le navigateur : consulter la tâche et les dépenses avant toute nouvelle décision. Aucun rejeu automatique. " + e.message : e.message);
  } finally { lock(false); }
}
$("create").addEventListener("submit", e => {
  e.preventDefault(); action(async () => {
    const t = await request("/api/tasks", {agent:$("agent").value, title:$("title").value, description:$("description").value});
    $("title").value = ""; $("description").value = ""; render(t); await refresh(); $("tasks").value = String(t.id);
    message("Tâche enregistrée localement.");
  });
});
$("refresh").addEventListener("click", () => action(async () => { await refresh(); await open(); }));
$("open").addEventListener("click", () => action(open));
$("tasks").addEventListener("change", () => { selected = null; $("detail").hidden = true; });
$("execute").addEventListener("submit", e => {
  e.preventDefault();
  if (busy || !selected || $("execute").hidden || !$("consent").checked) return;
  const raw = $("budget").value.trim().replace(",", ".");
  if (!/^\d{1,4}(\.\d{1,6})?$/.test(raw)) { message("Plafond invalide."); return; }
  const [whole, fraction = ""] = raw.split(".");
  const micros = Number(whole) * 1000000 + Number(fraction.padEnd(6, "0"));
  if (!Number.isSafeInteger(micros) || micros < 1 || micros > 1000000000) { message("Plafond invalide."); return; }
  const id = selected.id, digest = selected.selected_text_preview.confirmation_digest;
  action(async () => {
    const result = await request("/api/tasks/" + id + "/execute-text", {confirm:true, digest, max_micros:micros});
    render(result.task); message("État enregistré : " + result.status);
    // Un échec de lecture après la réponse confirmée ne rend pas le transport incertain.
    try { await refresh(); } catch (_) {
      message("État enregistré : " + result.status + ". Liste non actualisée ; consulter la tâche.");
    }
  }, true);
});
$("logout").addEventListener("click", () => action(async () => {
  const response = await fetch("/session/revoke", {method:"POST", headers:{"X-AI-Studio":"1"}, credentials:"same-origin"});
  if (response.status !== 204) throw new Error("Fermeture de session non confirmée.");
  location.replace("/");
}));
action(async () => {
  const agents = await request("/api/agents");
  for (const agent of agents) option($("agent"), agent.name, agent.title);
  await refresh();
});
