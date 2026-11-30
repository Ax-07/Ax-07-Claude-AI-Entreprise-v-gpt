"""Lifecycle state and local browser controls for the isolated development launcher.

Called only under the existing per-profile instance lock. No business data,
credentials, session tokens, port, PID or external notifications are persisted.
"""
import json
import os
import secrets
import threading
import time

STATE_FILE = "desktop-state.json"
REOPEN_FILE = "desktop-reopen.lock"


class ReopenChannel:
    """Coalescing local signal, protected by the private profile and OS lock.

    The first byte belongs to the lock implementation; the second is only
    disabled/ready/pending. Never store a port, token, URL, PID or command.
    """
    def __init__(self, root, lock, busy):
        self.root, self.lock, self.busy = root, lock, busy

    def _change(self, operation, wait):
        deadline = time.monotonic() + wait
        while True:
            try:
                with self.lock(self.root, name=REOPEN_FILE) as stream:
                    stream.seek(0, os.SEEK_END)
                    if stream.tell() not in (1, 2):
                        raise ValueError("Unknown reopen channel; retained")
                    stream.seek(1)
                    old = stream.read(1)
                    if old not in (b"", b"0", b"1", b"2"):
                        raise ValueError("Unknown reopen signal; retained")
                    new, result = operation(old)
                    if new is not None and new != old:
                        stream.seek(1)
                        stream.write(new)
                        os.fsync(stream.fileno())
                    return result
            except self.busy:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.02)

    def reset(self, enabled):
        # A stale request from a crashed instance is not replayed.
        return self._change(lambda _: (b"1" if enabled else b"0", None), 2)

    def request(self):
        # Do not create a request file for a diagnostic-only holder.
        if not (self.root / REOPEN_FILE).is_file():
            return False
        return self._change(lambda old: (b"2", True) if old in (b"1", b"2")
                            else (None, False), 2)

    def consume(self):
        try:
            return self._change(lambda old: (b"1", True) if old == b"2"
                                else (None, False), 0)
        except self.busy:
            return False


class DesktopLifecycle:
    def __init__(self, root, regular_file):
        self.root = root
        self.path = root / STATE_FILE
        self.regular_file = regular_file
        self.stop_requested = threading.Event()
        self.recovered = False
        if self.path.exists() or self.path.is_symlink():
            regular_file(self.path)
            if self.path.stat().st_size > 256:
                raise ValueError("Invalid desktop state; retained")
            try:
                previous = json.loads(self.path.read_text(encoding="ascii"))
            except (UnicodeError, ValueError):
                raise ValueError("Invalid desktop state; retained") from None
            if (not isinstance(previous, dict) or set(previous) != {"version", "state"}
                    or type(previous["version"]) is not int or previous["version"] != 1
                    or previous["state"] not in ("running", "stopped")):
                raise ValueError("Unknown desktop state; retained")
            self.recovered = previous["state"] == "running"

    def record(self, state):
        if state not in ("running", "stopped"):
            raise ValueError("Invalid lifecycle transition")
        if self.path.exists() or self.path.is_symlink():
            self.regular_file(self.path)
        temporary = self.root / (".desktop-state-" + secrets.token_hex(16) + ".tmp")
        content = json.dumps({"version": 1, "state": state}, separators=(",", ":")).encode("ascii")
        fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        finally:
            # Only the temporary file created by this invocation is removed.
            if temporary.exists():
                temporary.unlink()

    def status(self):
        return {"state": "stopping" if self.stop_requested.is_set() else "running",
                "recovered": self.recovered, "mode": "development-read-only"}


DESKTOP_PAGE = """<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Command HQ — Lanceur local</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='5' fill='%23111827'/%3E%3Cpath d='M6 7v18m9-18v18M6 16h9m4-8h8v15h-8zM24 21l5 6' stroke='white' stroke-width='2.5' fill='none'/%3E%3C/svg%3E">
<style>
*{box-sizing:border-box}body{margin:0;background:#111827;color:#f8fafc;font:16px system-ui,sans-serif}
main{max-width:680px;margin:9vh auto;padding:24px}section{border:1px solid #475569;background:#1f2937;border-radius:12px;padding:24px}
h1{font-size:28px;margin:8px 0 16px}p{line-height:1.55}.muted{color:#cbd5e1}.notice{padding:14px;border:1px solid #64748b;border-radius:8px}
.actions{display:flex;flex-wrap:wrap;gap:12px;margin:22px 0}a,button{font:inherit;border:1px solid #94a3b8;border-radius:8px;padding:12px 16px;cursor:pointer}
a{background:#e2e8f0;color:#111827;text-decoration:none}button{background:#1f2937;color:#f8fafc}button:disabled{opacity:.5;cursor:default}
</style></head><body><main><section><p class="muted">DÉVELOPPEMENT · DONNÉES FICTIVES</p>
<h1>Command HQ — Lanceur local</h1><p>Interface locale sécurisée, en lecture seule. Aucun moteur IA, fournisseur ou service payant actif.</p>
<p id="desktop-notice" class="notice" role="status" aria-live="polite">Vérification de la session locale…</p>
<p id="setup-notice" class="notice" role="status" aria-live="polite" data-state="checking">Vérification de la première configuration…</p>
<p id="license-notice" class="notice" role="status" aria-live="polite" data-state="checking">Vérification de la licence fictive…</p>
<details><summary>Gérer une licence de démonstration hors ligne</summary><p>Arrêtez Command HQ avant toute modification. Le lanceur local propose <code>--license-action inspect</code>, puis <code>install</code> ou <code>remove</code> avec dossier explicite, empreinte attendue et confirmation. Seules les licences fictives signées sont acceptées ; aucun module ni droit métier n’est activé. Aucun serveur de licence n’est contacté.</p></details>
<div class="actions"><a href="/" id="open-dashboard" target="_blank" rel="noopener">Ouvrir le tableau de bord</a>
<details><summary>Vérifier une mise à jour de démonstration</summary><p>Le lanceur propose <code>--update-check</code> (manifeste signé local) et <code>--update-payload</code> (fichier local). Vérification seulement : aucun téléchargement, installation, extraction ni changement des données. Une preuve valide ne donne aucun droit d’installation.</p></details>
<a href="/setup" id="setup-link">Assistant de configuration</a>
<a href="/support" id="support-link">Démonstration et assistance</a>
<a href="/api/distribution/export" download="commandhq-export-developpement.json" id="export-link">Exporter le tableau de bord</a>
<button id="fullscreen-desktop">Plein écran</button>
<button id="stop-desktop" disabled>Arrêter Command HQ</button></div>
<p class="muted">Fermer le navigateur ne termine pas le programme. Utilisez le bouton Arrêter ou Ctrl+C dans le lanceur. Vous pouvez rouvrir le lanceur depuis son raccourci ou, sous Windows lorsque disponible, l'icône de la zone de notification.</p>
</section></main>
<script>
const notice=document.querySelector('#desktop-notice'), stop=document.querySelector('#stop-desktop'), dashboard=document.querySelector('#open-dashboard');
const setupNotice=document.querySelector('#setup-notice'), setupLink=document.querySelector('#setup-link');
const licenseNotice=document.querySelector('#license-notice'), exportLink=document.querySelector('#export-link');
let stopping=false, refreshingSetup=false, refreshingLicense=false;
const licenceLabels={missing:'Aucune licence fictive',invalid:'Licence fictive invalide',unavailable:'Vérification de licence indisponible',not_yet_valid:'Licence fictive pas encore valable',expired:'Licence fictive expirée',revoked:'Licence fictive révoquée par la politique signée',clock_untrusted:'Horloge locale non fiable — licence suspendue',active_fixture:'Licence fictive signée valide'};
async function refreshLicense(){
 if(stopping||refreshingLicense)return;
 refreshingLicense=true;
 try{
  const r=await fetch('/api/distribution/license',{cache:'no-store'});
  if(!r.ok)throw Error('refused');
  const s=await r.json();
  if(s.version!==1||!Object.hasOwn(licenceLabels,s.state)||s.mode!=='development-read-only'||s.commercial_activation!==false||s.authorizations_granted!==false||s.export_license_gate!==false||!Array.isArray(s.effective_modules)||s.effective_modules.length!==0)throw Error('policy');
  if(stopping)return;
  licenseNotice.dataset.state=s.state;
  const edition=typeof s.edition==='string'&&['demo-essential','demo-studio','demo-complete'].includes(s.edition)?' · '+s.edition:'';
  licenseNotice.textContent=licenceLabels[s.state]+edition+'. Aucun module activé. Export du tableau de bord indépendant de la licence.';
 }catch(_){
  if(!stopping){licenseNotice.dataset.state='unavailable';licenseNotice.textContent='État de licence indisponible. Aucun module activé.';}
 }finally{refreshingLicense=false;}
}
async function refreshSetup(){
 if(stopping||refreshingSetup)return;
 refreshingSetup=true;
 try{
  const r=await fetch('/api/distribution/setup',{cache:'no-store'});
  if(!r.ok)throw Error('refused');
  const s=await r.json();
  if(s.version!==1||s.profile!=='development-read-only'||typeof s.completed!=='boolean')throw Error('policy');
  if(stopping)return;
  setupNotice.dataset.state=s.completed?'completed':'pending';
  setupNotice.textContent=s.completed?'Première configuration confirmée. Mode sans dépense maintenu.':'Première configuration à terminer : vérifiez votre profil de démonstration. Vous pouvez aussi consulter le tableau de bord sans confirmer.';
  setupLink.textContent=s.completed?'Consulter la configuration':'Commencer la configuration';
 }catch(_){
  if(!stopping){
   setupNotice.dataset.state='unavailable';
   setupNotice.textContent='État de configuration indisponible. Aucun réglage inconnu ne sera remplacé.';
   setupLink.textContent='Vérifier la configuration';
  }
 }finally{refreshingSetup=false;}
}
document.querySelector('#fullscreen-desktop').addEventListener('click',async()=>{
 try {
  if(document.fullscreenElement)await document.exitFullscreen();
  else await document.documentElement.requestFullscreen();
 }catch(_){notice.textContent='Plein écran indisponible dans ce navigateur.';}
});
async function refresh(){
 if(stopping)return;
 try{
  const response=await fetch('/api/distribution/lifecycle',{cache:'no-store'});
  if(!response.ok)throw new Error('session');
  const status=await response.json();
  if(status.state!=='running')throw new Error('stopping');
  notice.textContent=status.recovered?'Reprise après arrêt inattendu : profil vérifié, aucune opération rejouée.':'Command HQ est démarré. Instance locale prête.';
  notice.dataset.state=status.recovered?'recovered':'running';
  stop.disabled=false;
 }catch(_){notice.textContent='Instance indisponible ou session expirée. Rouvrez le lanceur depuis son raccourci.';notice.dataset.state='unavailable';stop.disabled=true;}
}
stop.addEventListener('click',async()=>{
 if(stopping)return;
 stopping=true;stop.disabled=true;
 try{
  const r=await fetch('/api/distribution/stop',{method:'POST',headers:{'X-CommandHQ-Control':'stop'},body:''});
  if(!r.ok)throw new Error('refused');
  notice.textContent='Arrêt demandé. Le lanceur va fermer le serveur local.';notice.dataset.state='stopping';
  dashboard.removeAttribute('href');
  setupLink.removeAttribute('href');
  document.querySelector('#support-link').removeAttribute('href');
  exportLink.removeAttribute('href');
  licenseNotice.dataset.state='stopping';
  licenseNotice.textContent='Instance en cours d’arrêt.';
  setupNotice.dataset.state='stopping';
  setupNotice.textContent='Instance en cours d’arrêt.';
 }catch(_){stopping=false;notice.textContent='Arrêt non confirmé. Vérifiez le lanceur.';notice.dataset.state='unavailable';}
});
refresh();setInterval(refresh,2000);
refreshSetup();setInterval(refreshSetup,2000);
refreshLicense();setInterval(refreshLicense,2000);
</script></body></html>""".encode("utf-8")
