"""08E : lancement Qt local opt-in, sans shell ni secret en argv."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Lock

from .. import auth
from .models import fields, ident, integer, require, Conflict, StudioError
from .native_projects import snapshot

ROOT=Path(__file__).resolve().parents[2]
SCRIPT=ROOT/"outils"/"parcours"/"studio_native_projects.py"
LOCK=Lock()
ENV_KEYS={"PATH","SYSTEMROOT","WINDIR","TEMP","TMP","USERPROFILE","APPDATA","LOCALAPPDATA",
          "HOMEDRIVE","HOMEPATH","PROGRAMDATA","SYSTEMDRIVE","COMSPEC","PATHEXT","MSYSTEM",
          "MINGW_PREFIX","LANG","LC_ALL","USERNAME","USERDOMAIN"}


def available(server):
    return bool(getattr(server,"native_launch_enabled",False) and
                getattr(server,"_business_demo",None) is None and
                sys.platform=="win32" and SCRIPT.is_file() and
                importlib.util.find_spec("PySide6") is not None)


def running(server):
    process=getattr(server,"native_editor_process",None)
    return process is not None and process.poll() is None


def capability(server):
    with LOCK:
        return {"schema":1,"enabled":available(server),"busy":running(server)}


def launch(handler,store,data):
    fields(data,("id","expected_revision","confirm"))
    pid=ident(data["id"])
    revision=integer(data["expected_revision"],1,2**63-1)
    require(data["confirm"] is True,"Confirmation de lancement requise")
    server=handler.server
    with LOCK:
        require(available(server),"Lancement natif indisponible : serveur Windows avec --studio-natif et PySide6 requis")
        if running(server):
            raise Conflict("Un Studio natif lancé depuis React est déjà ouvert")
        current=snapshot(store,pid)
        if current["revision"]!=revision:
            raise Conflict("Projet modifié : relis le montage")
        require(not current["document"]["archived"],"Projet archivé : lancement non proposé")
        port=server.server_port
        token=auth.cookie_value(handler.headers,port)
        require(auth.browser_valid(store.cfg,token,port),"Session locale expirée")
        payload=json.dumps({"schema":1,"port":port,"token":token,"id":pid,"revision":revision},
                           ensure_ascii=True,separators=(",",":")).encode("ascii")
        # Aucune valeur client dans la commande ou le répertoire de travail.
        # Environnement minimal : ne pas transmettre les clés fournisseurs.
        env={k:v for k,v in os.environ.items() if k.upper() in ENV_KEYS}
        try:
            process=subprocess.Popen([sys.executable,"-I",str(SCRIPT),"--launch-stdin"],
                                     cwd=str(ROOT),env=env,stdin=subprocess.PIPE,
                                     stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                     shell=False,close_fds=True,
                                     creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        except OSError:
            raise StudioError("Démarrage du processus natif impossible") from None
        server.native_editor_process=process
        try:
            with process.stdin as pipe:
                pipe.write(payload)
                pipe.flush()
        except (OSError,ValueError):
            # Ne jamais annoncer une fenêtre ouverte ni renvoyer le secret.
            # Le processus reste suivi jusqu'à sa sortie.
            raise StudioError("Transfert de session non confirmé ; vérifie les fenêtres ouvertes") from None
        return {"schema":1,"id":pid,"revision":revision,"status":"started"}
