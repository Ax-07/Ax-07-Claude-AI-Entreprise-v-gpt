"""First-run acknowledgement for the isolated development launcher.

No configuration of providers, secrets, business data, engines or budgets.
Called under the existing private profile's single-instance lock.
"""
import os
import secrets
import threading

SETUP_FILE = "setup-state.json"
SETUP_REQUEST = b'{"version":1,"profile":"development-read-only","acknowledged":true}'
_RECORD = b'{"version":1,"profile":"development-read-only","completed":true}\n'


class SetupState:
    def __init__(self, root, regular_file):
        self.root = root
        self.path = root / SETUP_FILE
        self.regular_file = regular_file
        self.lock = threading.Lock()

    def _completed(self):
        try:
            self.path.lstat()
        except FileNotFoundError:
            return False
        self.regular_file(self.path)
        with self.path.open("rb") as stream:
            if stream.read(len(_RECORD) + 1) != _RECORD:
                raise ValueError("Unknown setup record; retained")
        return True

    @staticmethod
    def _status(completed):
        return {"version": 1, "profile": "development-read-only", "completed": completed}

    def status(self):
        with self.lock:
            return self._status(self._completed())

    def confirm(self):
        with self.lock:
            if self._completed():
                return self._status(True)
            temporary = self.root / (".setup-state-" + secrets.token_hex(16) + ".tmp")
            fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY |
                         getattr(os, "O_BINARY", 0), 0o600)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(_RECORD)
                    stream.flush()
                    os.fsync(stream.fileno())
                self.regular_file(temporary)
                # Preserve an unexpected record, even if it appeared after the first read.
                if not self._completed():
                    os.replace(temporary, self.path)
            finally:
                if temporary.exists():
                    temporary.unlink()
            return self._status(True)


SETUP_PAGE = """<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Command HQ — Assistant de première configuration</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#111827;color:#f8fafc;font:16px system-ui,sans-serif}
main{max-width:740px;margin:5vh auto;padding:20px}article{background:#1f2937;border:1px solid #475569;border-radius:12px;padding:24px}
h1{font-size:clamp(23px,5vw,30px);margin-top:0}h2{font-size:20px}p,dd,label{line-height:1.55}.muted{color:#cbd5e1}
[hidden]{display:none!important}.actions{display:flex;flex-wrap:wrap;gap:12px;margin-top:22px;align-items:center}
button,a{font:inherit;border:1px solid #94a3b8;border-radius:8px;padding:11px 15px;cursor:pointer}
button{background:#e2e8f0;color:#111827}button:disabled{opacity:.5;cursor:default}a{color:#f8fafc;text-decoration:none}
button:focus-visible,a:focus-visible,input:focus-visible{outline:3px solid #a5b4fc;outline-offset:3px}
#setup-status{border:1px solid #64748b;border-radius:8px;padding:12px}dt{font-weight:600;margin-top:12px}dd{margin-left:0}
</style></head><body><main><article>
<p class="muted">DÉVELOPPEMENT · DONNÉES FICTIVES</p><h1>Assistant de première configuration</h1>
<p id="setup-status" role="status" aria-live="polite">Vérification du profil local…</p>
<p id="setup-progress" class="muted" aria-live="polite" hidden></p>
<section id="setup-step-0" hidden><h2>1. Profil local</h2><p>Votre dossier privé est séparé du programme. Le profil de démonstration isolé permet de consulter des données fictives sans démarrer le moteur métier.</p><p>Le choix d’un dossier différent se fait au lancement par l’option locale prévue à cet effet. Aucune migration de données existantes n’est réalisée ici.</p></section>
<section id="setup-step-1" hidden><h2>2. Diagnostic local</h2><dl><dt>Système</dt><dd id="setup-os"></dd><dt>Processeurs logiques</dt><dd id="setup-cpu"></dd><dt>Mémoire détectée</dt><dd id="setup-memory"></dd><dt>Espace disponible</dt><dd id="setup-disk"></dd><dt>FFmpeg / FFprobe</dt><dd id="setup-media"></dd></dl><p class="muted">Ces dépendances sont facultatives dans ce profil. Aucun téléchargement, test matériel GPU ou appel externe n’est effectué.</p></section>
<section id="setup-step-2" hidden><h2>3. Vérifier et confirmer</h2><p>Profil : développement en lecture seule. Budget API : zéro. Fournisseurs, IA locale, intégrations, opérations métier et activation commerciale : désactivés.</p><label><input id="setup-ack" type="checkbox"> Je confirme ce profil de démonstration sans activation ni dépense.</label></section>
<section id="setup-completed" hidden><h2>Configuration confirmée</h2><p>Votre confirmation locale est enregistrée. Aucune clé, donnée métier ou configuration de fournisseur n’a été modifiée.</p></section>
<div class="actions"><button id="setup-back" hidden>Précédent</button><button id="setup-next" hidden>Suivant</button><button id="setup-confirm" hidden disabled>Confirmer le profil</button><a id="setup-return" href="/desktop">Retour au lanceur</a></div>
</article></main><script>
const byId=id=>document.getElementById(id);
const setupStatus=byId('setup-status'), progress=byId('setup-progress'), back=byId('setup-back'), next=byId('setup-next'), confirmBtn=byId('setup-confirm'), ack=byId('setup-ack');
let step=0, ready=false, busy=false, completed=false;
function controls(){
 for(let i=0;i<3;i++)byId('setup-step-'+i).hidden=!ready||completed||step!==i;
 byId('setup-completed').hidden=!completed;
 progress.hidden=!ready||completed;
 progress.textContent='Étape '+(step+1)+' sur 3';
 back.hidden=!ready||completed||step===0;
 next.hidden=!ready||completed||step===2;
 confirmBtn.hidden=!ready||completed||step!==2;
 back.disabled=busy;next.disabled=busy;confirmBtn.disabled=busy||!ack.checked;
}
function showCompleted(){completed=true;ready=true;setupStatus.dataset.state='completed';setupStatus.textContent='Profil local confirmé. Mode sans dépense maintenu.';controls();}
function fail(){ready=false;busy=false;setupStatus.dataset.state='unavailable';setupStatus.textContent='Configuration indisponible ou session expirée. Aucun réglage inconnu n’a été remplacé. Rouvrez le lanceur si nécessaire.';controls();}
const gib=value=>Number.isFinite(value)&&value>=0?(value/1073741824).toFixed(1)+' Gio':'Non détecté';
async function load(){
 try{
  const [sr,dr]=await Promise.all([fetch('/api/distribution/setup',{cache:'no-store'}),fetch('/api/distribution/diagnostic',{cache:'no-store'})]);
  if(!sr.ok||!dr.ok)throw Error('refused');
  const s=await sr.json(),d=await dr.json();
  if(s.version!==1||s.profile!=='development-read-only'||typeof s.completed!=='boolean'||d.mode!=='development-read-only'||d.external_operations_enabled!==false||d.local_ai_enabled!==false)throw Error('policy');
  byId('setup-os').textContent=d.os+' · '+d.architecture;
  byId('setup-cpu').textContent=d.cpu_count??'Non détecté';
  byId('setup-memory').textContent=gib(d.memory_bytes);
  byId('setup-disk').textContent=gib(d.disk_free_bytes);
  byId('setup-media').textContent=d.ffmpeg_present&&d.ffprobe_present?'Détectés localement':'Paire non détectée (facultative)';
  if(s.completed){showCompleted();return;}
  ready=true;setupStatus.dataset.state='ready';setupStatus.textContent='Profil privé vérifié. Aucun service externe actif.';controls();
 }catch(_){fail();}
}
back.addEventListener('click',()=>{if(ready&&!busy&&!completed&&step>0){step--;controls();}});
next.addEventListener('click',()=>{if(ready&&!busy&&!completed&&step<2){step++;controls();}});
ack.addEventListener('change',controls);
confirmBtn.addEventListener('click',async()=>{
 if(!ready||busy||completed||step!==2||!ack.checked)return;
 busy=true;controls();
 try{
  const r=await fetch('/api/distribution/setup',{method:'POST',headers:{'Content-Type':'application/json','X-CommandHQ-Control':'setup-confirm'},body:JSON.stringify({version:1,profile:'development-read-only',acknowledged:true})});
  if(!r.ok)throw Error('refused');const s=await r.json();if(s.version!==1||s.profile!=='development-read-only'||s.completed!==true)throw Error('policy');
  busy=false;showCompleted();
 }catch(_){fail();}
});
controls();load();
</script></body></html>""".encode("utf-8")
