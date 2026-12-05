"""Recette locale : nouveau profil fictif, serveur natif seul, aucun moteur.

Ne charge ni la configuration ni .env du checkout ou d'une installation.
Chaque lancement crée un nouveau répertoire temporaire, non réutilisé.
"""
from contextlib import closing
from pathlib import Path
import argparse
import io
import json
import os
import subprocess
import sys
import tempfile

def refuse_network(event,args):
    # Aucun appel sortant de ce processus Python, même vers un service local.
    # Ce contrôle n'est pas un pare-feu OS pour le navigateur ou FFmpeg.
    if event in ("socket.connect","socket.getaddrinfo","socket.gethostbyname","socket.gethostbyname_ex","socket.gethostbyaddr","socket.sendto"):
        raise PermissionError("Réseau sortant interdit dans la recette locale")

def new_profile_root():
    """Fresh private profile; use the qualified Distribution ACL on Windows."""
    if os.name != "nt":
        return Path(tempfile.mkdtemp(prefix="command-hq-v3-recette-"))
    import uuid
    from ai_studio.distribution_acl import create_private_root, current_sid, verify_private
    parent = Path(tempfile.gettempdir()).resolve(strict=True)
    root = parent / ("command-hq-v3-recette-" + uuid.uuid4().hex)
    # Native creation refuses an existing path; never rewrite its ACL.
    create_private_root(root)
    verify_private(root, current_sid(), root=True)
    return root


def prepare():
    from ai_studio import auth, video
    from ai_studio.config import load_config
    from ai_studio.db import DB, iso
    from ai_studio.automation.workflows import Repository as AutoRepository
    from ai_studio.automation.design import candidate
    from ai_studio.studio.repository import Store, uid
    from ai_studio.studio import media
    from ai_studio.studio.mission import bind_owner
    from ai_studio.studio.creative_transfer import transfer_creative
    from ai_studio.multimedia.repository import Repository as CloudRepository
    from ai_studio.multimedia.service import Service
    from ai_studio.multimedia.contracts import Request
    from ai_studio.multimedia.catalog import AUDIO_FORMAT
    from ai_studio.multimedia.studio_source import verified_media_reference
    from ai_studio.multimedia.source_authorization import authorize_source

    root=new_profile_root()
    # Même modèle de config que le socle, mais jamais de secrets ni d'adresse réelle.
    config={"company":{"name":"Command HQ V3 — RECETTE FICTIVE","owner_name":"Propriétaire démo",
                       "test_mode":{"enabled":True,"recipients":["demo@example.invalid"]}},
            "notifications":{"windows":False},"backup":{"enabled":False,"external_dir":""},
            "commerce":{"realtime_inbox":False},"security":{"daily_review":False},
            "finance":{"daily_review":False}}
    (root/"config.json").write_text(json.dumps(config,ensure_ascii=False),encoding="utf-8")
    cfg=load_config(root)
    tools=video.tools_status(cfg)
    for name in ("ffmpeg","ffprobe"):
        if not tools.get(name):
            raise RuntimeError("FFmpeg et FFprobe réels requis ; voir RECETTE_LOCALE.md")
        subprocess.run([tools[name],"-version"],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20)
    (cfg.workspace/"rapport-demo.txt").write_text("Données de démonstration fictives uniquement.",encoding="utf-8")
    with closing(DB(cfg.db_path).conn) as conn:
        pass
    db=DB(cfg.db_path)
    try:
        db.kv_set("last_cycle_at",iso())
        objective=db.add_objective("Préparer une vidéo et une offre fictives")
        task=db.add_task("Diagnostic fictif","data")
        db.set_task(task,status="blocked")
        db.add_approval("pdg",None,"decision",{"question":"Valider le brief fictif ?"},"Recette sans effet")
        db.log("pdg","info","Recette locale — aucun moteur lancé")
        stamp=iso()
        db.run("INSERT INTO sales(id,created_at,amount,currency,customer_email,livemode,recorded_at,stage) VALUES (?,?,?,?,?,?,?,?)",
               ("demo-order",stamp,120,"EUR","client@example.invalid",0,stamp,"a_livrer"))
        db.run("INSERT INTO inbox(from_addr,subject,body,recorded_at) VALUES (?,?,?,?)",
               ("client@example.invalid","Demande fictive","Message de démonstration",stamp))
        # Registre B3 dans le profil neuf uniquement ; aucune migration de
        # la base R09 d'une installation, ni rapprochement avec le CRM isolé.
        from ai_studio.business.suppression import install
        from ai_studio.business.demo_fixtures import seed_legacy_prospects
        db.conn.execute("BEGIN IMMEDIATE")
        try:
            install(db.conn)
            db.conn.commit()
        except BaseException:
            db.conn.rollback()
            raise
        # Même fixture que le store Business, sans copie de base ni IDs partagés.
        seed_legacy_prospects(db)
        auto=AutoRepository(cfg.data_dir/"automation.db")
        auto.create(candidate("research",None),author="owner")
        store=Store(cfg)
        # Média Studio général distinct des sources Creative réservées.
        ordinary=store.create("Montage fictif — média local")
        sample=cfg.workspace/"studio-fixture.mp4"
        subprocess.run([tools["ffmpeg"],"-nostdin","-hide_banner","-loglevel","error","-f","lavfi","-i",
                        "color=c=blue:s=320x180:r=25","-t","2","-c:v","libx264","-pix_fmt","yuv420p",
                        "-y",str(sample)],check=True,timeout=60)
        with sample.open("rb") as stream:
            asset=media.import_stream(cfg,store,stream,sample.name,sample.stat().st_size)
        # Révision native réelle, prête pour l'inspecteur et undo/redo.
        doc=ordinary["document"]
        doc["asset_ids"]=[asset["id"]]
        doc["tracks"]=[{"id":uid(),"type":"video","name":"Vidéo fictive",
                        "locked":False,"muted":False,"hidden":False,
                        "clips":[{"id":uid(),"asset_id":asset["id"],"start":0,
                                  "source_in":0,"duration":asset["duration_ticks"]}]}]
        ordinary=store.change(ordinary["id"],ordinary["revision"],"save",doc)
        # One explicit native export of the ordinary synthetic clip, BEFORE
        # any Creative media or project exists. No persistent worker, no grant.
        from ai_studio.studio.render.jobs import Queue
        from ai_studio.studio.render.worker import run_one
        queue=Queue(store)
        queued=queue.enqueue(ordinary["id"],ordinary["revision"],"draft")
        completed=run_one(cfg,queue)
        if (completed is None or completed["id"]!=queued["id"]
                or completed["status"]!="succeeded"):
            raise RuntimeError("Export Studio fictif non validé")
        result=queue.root/queued["id"]/"result.mp4"
        from hashlib import sha256
        if (not result.is_file() or result.is_symlink()
                or sha256(result.read_bytes()).hexdigest()!=completed["result"]["sha256"]):
            raise RuntimeError("Octets de l'export Studio fictif divergents")
        creative=store.create("Creative fictif — droits non accordés")
        bind_owner(cfg,store,db,creative["id"],objective,confirmed=True)
        cloud=CloudRepository(cfg.data_dir/"multimedia"/"jobs.sqlite3")
        service=Service(cloud)
        requests=(Request("demo","demo-video","text_to_video","Fixture locale",2,"16:9"),
                  Request("demo","demo-image","text_to_image","Fixture locale",1,"1:1"),
                  Request("elevenlabs","fixture-tts","text_to_speech","Fixture locale",2,AUDIO_FORMAT,"fixture-voice-a"))
        refs=[]
        for i,request in enumerate(requests):
            key="local-fixture-"+str(i)
            job=service.create(key,request)
            jid=job["id"]
            cloud.request_approval(jid)
            cloud.approve_demo(jid,job["request_hash"],"approval-"+key)
            service.submit_next(jid)
            service.poll(jid)
            if service.poll(jid)["state"]!="succeeded" or service.download(jid)["state"]!="verified":
                raise RuntimeError("Média fictif non vérifié")
            ref=verified_media_reference(cloud,jid)
            # Consentement et transfert sur données fictives uniquement, via
            # les primitives natives B ; aucun droit positif ni rendu.
            authorize_source(cfg,store,db,cloud,creative["id"],ref,expected_version=0,
                             session=auth.get_key(cfg),confirmed=True)
            imported=transfer_creative(cfg,store,db,cloud,creative["id"],ref,
                                      expected_version=1,session=auth.get_key(cfg))
            if imported["rights_granted"]:
                raise RuntimeError("Veto Creative perdu")
            refs.append(jid)
        return cfg,{"studio":ordinary["id"],"creative":creative["id"],"jobs":refs,"export":result}
    finally:
        db.conn.close()

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=0,help="0 : port local libre")
    args=parser.parse_args(argv)
    if not 0<=args.port<=65535:
        parser.error("port invalide")
    # Supprimer les variables non nécessaires AVANT les imports de l'application.
    # Aucun HOME de projet ni token fournisseur hérité.
    allowed={"PATH","SYSTEMROOT","WINDIR","COMSPEC","PATHEXT","TEMP","TMP","TMPDIR",
             "USERPROFILE","HOME","PROGRAMDATA","PROGRAMFILES","PROGRAMFILES(X86)","LOCALAPPDATA",
             "LANG","LC_ALL","PYTHONUTF8","PYTHONIOENCODING"}
    for key in list(os.environ):
        if key.upper() not in allowed:
            del os.environ[key]
    sys.addaudithook(refuse_network)
    cfg,ids=prepare()
    from ai_studio import auth
    from ai_studio.server import make_server
    srv=make_server(cfg,args.port,demo_mode=True,creative_demo=True)
    try:
        base=f"http://127.0.0.1:{srv.server_address[1]}"
        print("RECETTE FICTIVE — aucun moteur, fournisseur ou publication.",flush=True)
        print("Profil créé (conservé après arrêt) :",cfg.root,flush=True)
        print("Export Studio ordinaire fictif vérifié :",ids["export"],flush=True)
        print("Ouvrir uniquement sur ce PC :",auth.login_url(cfg,base),flush=True)
        print("Projet montage :",ids["studio"],flush=True)
        print("Projet Creative :",ids["creative"],flush=True)
        print("Jobs Creative fictifs :",", ".join(ids["jobs"]),flush=True)
        print("Ctrl+C pour arrêter. Le CRM de démonstration est temporaire.",flush=True)
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()

if __name__=="__main__":
    main()
