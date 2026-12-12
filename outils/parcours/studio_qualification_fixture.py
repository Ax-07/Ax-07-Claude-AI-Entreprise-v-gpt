"""Médias synthétiques de qualification ; profil de test uniquement."""
import shutil
import time
from copy import deepcopy
from threading import Event

from ai_studio.studio import media
from ai_studio.studio.models import TICKS, require
from ai_studio.studio.repository import Store
from ai_studio.studio.project_proxies import run


def create_fixture(cfg, *, motion=False):
    """Créer le montage 08F.3.6 dans un profil neuf et isolé."""
    store=Store(cfg)
    require(not store.list() and not store.media_list(), "Profil de qualification non vide")
    binary=shutil.which("ffmpeg")
    require(binary and shutil.which("ffprobe"), "FFmpeg et FFprobe requis")
    root=cfg.root/"qualification-fixtures"
    root.mkdir()
    deadline=time.monotonic()+120
    cancel=Event()
    imported={}
    # Sources 720p, proxies 960x540 réels. Changement de couleur à l'image 60
    # pour contrôler la position source, et pas seulement l'identité du fichier.
    for name,first,second,with_audio in (
            ("rouge","red","yellow",True),("bleu","blue","cyan",False),
            ("vert","lime","magenta",False)):
        target=root/(name+".mp4")
        args=[binary,"-nostdin","-v","error","-n","-f","lavfi","-i",
              f"color=c={first}:s=1280x720:r=30:d=4,drawbox=x=0:y=0:w=iw:h=ih:color={second}:t=fill:enable='gte(n,60)'"]
        if motion:
            # Motif animé dans une bande haute, sans modifier la couleur centrale.
            args[-1]+="[bg];testsrc2=size=160x90:rate=30:duration=4[mark];[bg][mark]overlay=x=\x27mod(t*240,main_w-overlay_w)\x27:y=40"
        if with_audio:
            args+=["-f","lavfi","-i","sine=frequency=440:sample_rate=48000:duration=4",
                   "-map","0:v:0","-map","1:a:0","-c:a","aac","-b:a","192k","-ac","2"]
        else:
            args+=["-map","0:v:0","-an"]
        args+=["-t","4","-c:v","libx264","-preset","ultrafast","-g","30",
               "-threads","2","-pix_fmt","yuv420p",str(target)]
        run(args,cancel,deadline,target=target,limit=32*1024*1024)
        with target.open("rb") as source:
            imported[name]=media.import_stream(cfg,store,source,target.name,target.stat().st_size)
    for freq in (660,880):
        target=root/(str(freq)+".wav")
        run([binary,"-nostdin","-v","error","-n","-f","lavfi","-i",
             f"sine=frequency={freq}:sample_rate=48000:duration=4",
             "-ac","2","-c:a","pcm_s16le",str(target)],cancel,deadline,
            target=target,limit=1024*1024)
        with target.open("rb") as source:
            imported[str(freq)]=media.import_stream(cfg,store,source,target.name,target.stat().st_size)

    step=TICKS//30
    def clip(n,name,start,source,length):
        return {"id":f"{n:032x}","asset_id":imported[name]["id"],
                "start":start*step,"source_in":source*step,"duration":length*step}
    def track(n,kind,name,clips,muted=False,hidden=False):
        return {"id":f"{n:032x}","type":kind,"name":name,"locked":False,
                "muted":muted,"hidden":hidden,"clips":clips}
    p=store.create("Qualification MLT 30 images")
    doc=deepcopy(p["document"])
    doc["asset_ids"]=[a["id"] for a in imported.values()]
    doc["tracks"]=[
        track(101,"video","V1",[clip(1,"rouge",15,45,30),clip(2,"vert",120,60,45),
                                clip(3,"bleu",240,60,45)]),
        track(102,"video","V2",[clip(4,"bleu",60,0,45),clip(5,"rouge",180,0,45),
                                clip(6,"vert",300,0,45)]),
        track(103,"audio","A1",[clip(7,"660",15,15,60)]),
        track(104,"audio","A2",[clip(8,"880",30,0,60)]),
        track(105,"audio","Muette",[clip(9,"880",120,0,30)],muted=True),
        track(106,"video","Masquée",[clip(10,"rouge",120,0,30)],hidden=True)]
    p=store.change(p["id"],p["revision"],"save",doc)
    return p, imported
