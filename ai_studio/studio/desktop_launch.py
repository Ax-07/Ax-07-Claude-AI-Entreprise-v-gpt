"""08F.2 : lancement du shell desktop avec le serveur propriétaire existant.

Le processus Python reste propriétaire du serveur. Aucun moteur agent,
aucun lancement de programme depuis le web, aucun token dans argv/env.
"""
from pathlib import Path
import os
import subprocess
import sys

from .. import auth
from .agent_local_transport import parse_link

ROOT=Path(__file__).resolve().parents[2]
EXE=ROOT/"desktop"/"bin"/"Release"/"net10.0-windows"/"CommandHQ.DesktopProbe.exe"
INDEX=ROOT/"ai_studio"/"web"/"react-preview"/"index.html"
ENV_KEYS={"PATH","SYSTEMROOT","WINDIR","TEMP","TMP","USERPROFILE","APPDATA",
          "LOCALAPPDATA","HOMEDRIVE","HOMEPATH","PROGRAMDATA","SYSTEMDRIVE",
          "COMSPEC","PATHEXT","USERNAME","USERDOMAIN","PROCESSOR_ARCHITECTURE",
          "PROGRAMFILES","PROGRAMFILES(X86)","PROGRAMW6432","COMMONPROGRAMFILES",
          "COMMONPROGRAMFILES(X86)","ALLUSERSPROFILE"}


def preflight(cfg,port):
    if sys.platform!="win32":
        raise RuntimeError("Command HQ Desktop nécessite Windows.")
    if type(port) is not int or not 1<=port<=65535:
        raise RuntimeError("Port local invalide.")
    if cfg.get("runtime","selected_text_enabled",default=False) is True:
        raise RuntimeError("Le lanceur desktop nécessite le mode serveur normal.")
    if not EXE.is_file():
        raise RuntimeError("Desktop non compilé : dotnet build desktop/CommandHQ.DesktopProbe.csproj -c Release")
    if not INDEX.is_file():
        raise RuntimeError("React non compilé : pnpm run build dans frontend.")
    return EXE


def run(cfg,port,start_dashboard,stop_dashboard,emit):
    exe=preflight(cfg,port)
    server=start_dashboard(cfg,port,False)
    try:
        server.native_monitor_enabled=True
        # Ne jamais reprendre le serveur d'un autre processus ni réutiliser un lien
        # existant. Les verrous et le profil restent gérés par le serveur normal.
        link=auth.login_url(cfg,f"http://127.0.0.1:{server.server_port}")
        actual,_=parse_link(link)
        if actual!=server.server_port:
            raise RuntimeError("Transfert de session divergent.")
        payload=link.encode("ascii")
        env={k:v for k,v in os.environ.items() if k.upper() in ENV_KEYS}
        try:
            child=subprocess.Popen([str(exe),"--launch-stdin"],cwd=str(ROOT),
                                   stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL,env=env,shell=False,close_fds=True,
                                   creationflags=getattr(subprocess,"CREATE_NEW_PROCESS_GROUP",0))
        except OSError:
            raise RuntimeError("Démarrage de Command HQ Desktop impossible.") from None
        try:
            with child.stdin as pipe:
                pipe.write(payload)
                pipe.flush()
        except (OSError,ValueError):
            raise RuntimeError("Transfert initial non confirmé ; ferme la fenêtre desktop éventuelle.") from None
        finally:
            del payload,link
        emit("Command HQ Desktop démarré ; le serveur s'arrêtera à la fermeture de la fenêtre. Aucun moteur d'agents lancé.")
        try:
            code=child.wait()
        except KeyboardInterrupt:
            emit("Arrêt demandé : la session sera révoquée. Ferme aussi la fenêtre desktop si elle reste ouverte.")
            return
        if code!=0:
            raise RuntimeError(f"Command HQ Desktop s'est arrêté (code {code}). Vérifie WebView2 et la compilation.")
    finally:
        try:
            from .native_monitor import close_server
            close_server(server)
        finally:
            stop_dashboard(server)
