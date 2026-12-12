"""08F.3.6.2 : Desktop réel sur montage synthétique et profil éphémère."""
import argparse
import importlib.util
import os
from pathlib import Path
import shutil
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=18766)
    args=parser.parse_args()
    from ai_studio.studio import desktop_launch
    # Pas de .env réel, ni clés fournisseur héritées de l'environnement.
    for key in list(os.environ):
        if key.upper() not in desktop_launch.ENV_KEYS:
            os.environ.pop(key,None)
    from ai_studio.config import load_config
    from ai_studio.server import serve_in_thread
    from outils.parcours.studio_qualification_fixture import create_fixture
    if sys.platform!="win32" or importlib.util.find_spec("mlt7") is None or not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        parser.error("Python Windows UCRT64, MLT 7, FFmpeg et FFprobe requis")
    def emit(message):
        print(message,flush=True)
    def start(cfg,port,_browser):
        return serve_in_thread(cfg,port)
    def stop(server):
        try:
            server.shutdown()
        finally:
            server.server_close()
    with tempfile.TemporaryDirectory(prefix="hq-studio-qualification-") as directory:
        cfg=load_config(Path(directory))
        cfg.data["security"]["daily_review"]=False
        cfg.data["finance"]={"daily_review":False}
        desktop_launch.preflight(cfg,args.port)
        emit("Profil temporaire de qualification : génération des médias synthétiques…")
        project,_=create_fixture(cfg,motion=True)
        emit("Ouvre Studio > "+project["document"]["name"]+". Aucun projet personnel utilisé.")
        desktop_launch.run(cfg,args.port,start,stop,emit)
        emit("Session de qualification terminée ; nettoyage du profil temporaire.")

if __name__=="__main__":
    main()
