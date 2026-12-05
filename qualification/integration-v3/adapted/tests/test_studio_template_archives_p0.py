"""Adaptation P0 de la fixture historique des archives de modèles (cas inchangés).

Origine : studio/tests/test_studio_template_archives.py ; seuls les répertoires de données de fixture
sont créés avant usage, comme l'exige le verrou P0 du socle.
"""
"""G2 : archives vérifiées, versions complètes, droits locaux et restauration réelle."""
import copy
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ai_studio.studio import archive, media
from ai_studio.studio.guard import import_gate
from ai_studio.studio.models import Conflict, StudioError, TICKS
from ai_studio.studio.repository import Store, EMPTY_LICENSE
from ai_studio.studio.templates.repository import Catalog
from ai_studio.studio.templates.portable import canonical
from ai_studio.studio.render.jobs import Queue
from ai_studio.studio.render.worker import run_one
import test_studio_render as base
from test_studio_templates import grant, caption


class TemplateArchiveTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.cfg=self.config("source")
        self.store=Store(self.cfg)
        self.catalog=Catalog(self.store)
        mock=patch.object(media,"probe",return_value=("audio",3*TICKS,None,None,"pcm_s16le"))
        mock.start()
        self.addCleanup(mock.stop)
        self.a=self.asset(self.store,self.cfg,b"tone-a","a.wav")
        self.b=self.asset(self.store,self.cfg,b"tone-b","b.wav")
        grant(self.store,self.a);grant(self.store,self.b)
        p=self.store.create("Source")
        doc=p["document"]
        doc["schema_version"]=2
        doc["asset_ids"]=[self.a["id"]]
        doc["tracks"]=[base.track("audio",self.a,duration=2),caption("Titre v1")]
        p=self.store.change(p["id"],1,"save",doc)
        self.first=self.catalog.capture(p["id"],2,"Première","social")
        self.tid=self.first["template_id"]
        doc=copy.deepcopy(p["document"])
        doc["asset_ids"]=[self.b["id"]]
        doc["tracks"][0]["clips"][0]["asset_id"]=self.b["id"]
        doc["tracks"][1]["clips"][0]["text"]="Titre v2"
        p=self.store.change(p["id"],2,"save",doc)
        self.second=self.catalog.capture(p["id"],3,"Deuxième","produit",self.tid,1)
        self.p=self.store.change(p["id"],3,"undo")
        self.duplicate=self.catalog.duplicate(self.tid,1,"Copie")

    def config(self,name):
        # Le socle exige un data_dir existant avant toute acquisition P0 (même barrière, pas de mock P0).
        root=self.root/name
        root.mkdir(exist_ok=True)
        return SimpleNamespace(data_dir=root,db_path=root/"studio.db",get=lambda *k,default=None:default)

    @staticmethod
    def asset(store,cfg,data,name):
        return media.import_stream(cfg,store,io.BytesIO(data),name,len(data))

    def test_backup_restores_all_versions_and_history(self):
        path=self.root/"backup.zip"
        self.assertEqual(archive.export(self.store,path),"backup")
        with archive.read_archive(path,"backup") as (_,manifest,assets):
            self.assertEqual(manifest["version"],2)
            self.assertEqual(len(manifest["templates"]),2)
            self.assertEqual(set(assets),{self.a["id"],self.b["id"]})
        dest=self.root/"restored"
        self.assertEqual(archive.restore_backup(self.cfg,path,dest),
                         {"projects":1,"assets":2,"templates":2,"template_versions":3})
        restored=Store(self.config("restored"))
        c=Catalog(restored)
        self.assertEqual(restored.get(self.p["id"]),self.p)
        self.assertEqual(restored.history(self.p["id"]),self.store.history(self.p["id"]))
        self.assertEqual(restored.media_list(),self.store.media_list())
        self.assertEqual(c.list(),self.catalog.list())
        self.assertEqual(c.get(self.tid,1),self.first)
        self.assertEqual(c.get(self.tid,2),self.second)
        self.assertEqual(c.get(self.duplicate["template_id"],1),self.duplicate)
        p=c.create_project(self.tid,2,"Restauré",{})
        self.assertEqual(p["document"]["asset_ids"],[self.b["id"]])
        self.assertEqual(restored.change(self.p["id"],4,"redo")["document"]["tracks"][1]["clips"][0]["text"],"Titre v2")
        self.assertEqual(self.store.get(self.p["id"]),self.p)
        with self.assertRaises(StudioError):
            archive.restore_backup(self.cfg,path,dest)

    def test_portable_all_versions_remap_and_keep_local_rights(self):
        path=self.root/"portable.zip"
        self.assertEqual(archive.export(self.store,path,template_id=self.tid),"template")
        cfg=self.config("target")
        target=Store(cfg)
        # Deduplication : nom différent, mêmes octets, droit local restreint.
        a=self.asset(target,cfg,b"tone-a","local.wav")
        restricted={**EMPTY_LICENSE,"status":"restricted"}
        target.set_license(a["id"],restricted,EMPTY_LICENSE)
        result=archive.import_template(cfg,target,path)
        self.assertEqual(result["versions"],2)
        self.assertNotEqual(result["template_id"],self.tid)
        self.assertEqual(len(result["license_review"]),2)
        c=Catalog(target)
        t1,t2=c.get(result["template_id"],1),c.get(result["template_id"],2)
        self.assertEqual(t1["document"]["asset_ids"],[a["id"]])
        spec=next(s for s in t1["parameters"] if s["kind"]=="media")
        self.assertEqual((spec["key"],spec["label"]),("media_"+a["id"],"local.wav"))
        b=t2["document"]["asset_ids"][0]
        self.assertNotEqual(b,self.b["id"])
        self.assertEqual(t2["document"]["tracks"][1]["clips"][0]["text"],"Titre v2")
        self.assertEqual(target.list(),[])
        self.assertEqual(len(target.media_list()),2)
        self.assertEqual(len(list(target.blobs.iterdir())),2)
        for version in (1,2):
            with self.assertRaises(StudioError):
                c.create_project(result["template_id"],version,"Interdit",{})
        target.set_license(b,{**EMPTY_LICENSE,"status":"owned"},EMPTY_LICENSE)
        self.assertEqual(c.create_project(result["template_id"],2,"Autorisé",{})["document"]["asset_ids"],[b])
        self.assertEqual(next(x for x in target.media_list() if x["id"]==a["id"])["license"],restricted)
        second=archive.import_template(cfg,target,path)
        self.assertNotEqual(second["template_id"],result["template_id"])
        self.assertEqual(len(target.media_list()),2)
        self.assertEqual(self.catalog.get(self.tid,1),self.first)
        # Une sauvegarde de la destination inclut aussi les templates importés
        # dont le projet de provenance n'existe pas localement.
        backup=self.root/"target.zip"
        archive.export(target,backup)
        archive.restore_backup(cfg,backup,self.root/"target-restored")
        self.assertEqual(Catalog(Store(self.config("target-restored"))).list(),c.list())

    def test_reject_forged_manifest_even_with_recomputed_hash(self):
        original=self.root/"portable.zip"
        archive.export(self.store,original,template_id=self.tid)
        with zipfile.ZipFile(original) as z:
            entries={i.filename:z.read(i) for i in z.infolist()}
        manifest=json.loads(entries["manifest.json"])
        for mode in ("parameter","fingerprint","version","duplicate","traversal","blob","duplicate_key","duplicate_payload_key"):
            m=copy.deepcopy(manifest)
            row=m["templates"][0]["versions"][0]
            payload=json.loads(row["payload"])
            if mode=="parameter":
                payload["parameters"][0]["key"]="command"
            elif mode=="fingerprint":
                payload["media"][self.a["id"]]["sha256"]="0"*64
            elif mode=="version":
                row["version"]=2
            elif mode=="duplicate":
                m["templates"].append(copy.deepcopy(m["templates"][0]))
            row["payload"]=canonical(payload)
            if mode=="duplicate_payload_key":
                row["payload"]='{"schema":999,'+row["payload"][1:]
            raw=canonical(m).encode()
            if mode=="duplicate_key":
                raw=b'{"version":999,'+raw[1:]
            path=self.root/(mode+".zip")
            with zipfile.ZipFile(path,"w",compression=zipfile.ZIP_STORED) as z:
                z.writestr("manifest.json",raw)
                z.writestr("manifest.sha256",hashlib.sha256(raw).hexdigest())
                for key,value in entries.items():
                    if key.startswith("assets/"):
                        z.writestr(key,b"xxxxxx" if mode=="blob" else value)
                if mode=="traversal":
                    z.writestr("../escape",b"bad")
            cfg=self.config(mode)
            target=Store(cfg)
            with self.subTest(mode=mode),self.assertRaises(StudioError):
                archive.import_template(cfg,target,path)
            self.assertEqual(target.list(),[])
            self.assertEqual(target.media_list(),[])
            self.assertEqual(Catalog(target).list(),[])
        self.assertFalse((self.root/"escape").exists())

    def test_corrupt_source_no_published_archive_and_gate(self):
        path=self.root/"failed.zip"
        with import_gate(self.store):
            with self.assertRaises(Conflict):
                archive.export(self.store,path,template_id=self.tid)
        self.assertFalse(path.exists())
        blob=self.store.blobs/(self.a["sha256"]+".wav")
        blob.write_bytes(b"bad!!!")
        with self.assertRaises(StudioError):
            archive.export(self.store,path,template_id=self.tid)
        self.assertFalse(path.exists())
        self.assertFalse(list(self.root.glob(".studio-archive-*.pending")))

    def test_large_valid_unicode_template_remains_portable(self):
        # 48 clips vidéo, noms Unicode longs : les libellés des paramètres
        # répètent les noms de pistes et dépassent l'ancien plafond de 160 ko.
        from ai_studio.studio.repository import uid
        with patch.object(media,"probe",return_value=("video",3*TICKS,64,64,"h264")):
            video=self.asset(self.store,self.cfg,b"video","v.mp4")
        grant(self.store,video)
        p=self.store.create("Unicode")
        doc=p["document"]
        doc["asset_ids"]=[video["id"]]
        for n in range(24):
            t=base.track("video",video,duration=1)
            t["name"]="🎬"*120
            other=copy.deepcopy(t["clips"][0])
            other.update(id=uid(),start=TICKS)
            t["clips"].append(other)
            doc["tracks"].append(t)
        p=self.store.change(p["id"],1,"save",doc)
        model=self.catalog.capture(p["id"],2,"Unicode","autre")
        m=archive.snapshot(self.store,template_id=model["template_id"])
        self.assertGreater(len(m["templates"][0]["versions"][0]["payload"]),160000)
        path=self.root/"unicode.zip"
        archive.export(self.store,path,template_id=model["template_id"])
        # Le simulateur audio du setUp est volontairement incompatible avec
        # la vidéo source : le contrôle de métadonnées doit refuser cet import.
        bad_cfg=self.config("unicode-incompatible")
        bad_store=Store(bad_cfg)
        with self.assertRaisesRegex(StudioError,"Métadonnées techniques incompatibles"):
            archive.import_template(bad_cfg,bad_store,path)
        self.assertEqual(bad_store.media_list(),[])
        self.assertEqual(Catalog(bad_store).list(),[])
        self.assertEqual(bad_store.list(),[])
        # Reproduire les métadonnées vidéo lors de la re-sonde d'un média fictif.
        cfg=self.config("unicode")
        store=Store(cfg)
        with patch.object(media,"probe",return_value=("video",3*TICKS,64,64,"h264")) as probe:
            result=archive.import_template(cfg,store,path)
            self.assertEqual(probe.call_count,1)
        restored=Catalog(store).get(result["template_id"],1)
        self.assertEqual(len(restored["parameters"]),len(model["parameters"]))
        self.assertEqual(restored["document"]["tracks"][0]["name"],"🎬"*120)

    def test_legacy_backup_still_restorable(self):
        cfg=self.config("legacy")
        store=Store(cfg)
        p=store.create("V1")
        path=self.root/"legacy.zip"
        archive.export(store,path)
        self.assertEqual(archive.snapshot(store)["version"],1)
        self.assertEqual(archive.restore_backup(cfg,path,self.root/"legacy-restored"),{"projects":1,"assets":0})
        restored=Store(self.config("legacy-restored"))
        self.assertEqual(restored.get(p["id"]),p)
        self.assertEqual(Catalog(restored).list(),[])


class TemplateArchiveRealTest(base.RealRenderTest):
    test_real_composition_audio_mix_and_ffprobe=None
    test_real_cancellation_does_not_publish=None
    test_real_embedded_audio_and_hidden_track=None
    test_unconfirmed_stop_blocks_queue_and_preserves_inputs=None

    def test_real_restored_and_portable_catalog_render(self):
        a=self.tone(880)
        grant(self.store,a)
        p=self.project([base.track("audio",a,duration=2)],[a])
        catalog=Catalog(self.store)
        t=catalog.capture(p["id"],2,"Son réel","autre")
        backup=self.root/"catalog.zip"
        portable=self.root/"portable.zip"
        archive.export(self.store,backup)
        archive.export(self.store,portable,template_id=t["template_id"])
        # RealRenderTest utilise self.root comme data_dir actif.
        # Vérifier le refus d'une restauration imbriquée sans créer de dossier.
        forbidden=self.root/"restored"
        with self.assertRaisesRegex(StudioError,"Destination dans les données actives"):
            archive.restore_backup(self.cfg,backup,forbidden)
        self.assertFalse(forbidden.exists())
        isolated=tempfile.TemporaryDirectory()
        self.addCleanup(isolated.cleanup)
        target_root=Path(isolated.name)
        restored_path=target_root/"restored"
        self.assertEqual(archive.restore_backup(self.cfg,backup,restored_path),
                         {"projects":1,"assets":1,"templates":1,"template_versions":1})
        restored_cfg=SimpleNamespace(data_dir=restored_path,get=self.cfg.get)
        restored=Store(restored_cfg)
        self.assertEqual(Catalog(restored).get(t["template_id"],1),t)
        self.assertEqual(restored.get(p["id"]),p)
        self.assertEqual(restored.media_list(),self.store.media_list())
        (target_root/"imported").mkdir()
        imported_cfg=SimpleNamespace(data_dir=target_root/"imported",get=self.cfg.get)
        imported=Store(imported_cfg)
        info=archive.import_template(imported_cfg,imported,portable)
        self.assertEqual(info["versions"],1)
        self.assertEqual(len(info["license_review"]),1)
        imported_asset=imported.media_list()[0]
        self.assertEqual(imported_asset["sha256"],a["sha256"])
        self.assertEqual(imported_asset["license"],EMPTY_LICENSE)
        with self.assertRaises(StudioError):
            Catalog(imported).create_project(info["template_id"],1,"Sans droits",{})
        self.assertEqual(imported.list(),[])
        grant(imported,imported_asset)
        for cfg,store,tid in ((restored_cfg,restored,t["template_id"]),
                              (imported_cfg,imported,info["template_id"])):
            project=Catalog(store).create_project(tid,1,"Rendu",{})
            queue=Queue(store)
            queue.enqueue(project["id"],1,"draft")
            result=run_one(cfg,queue)
            self.assertEqual(result["status"],"succeeded",str(result))
            output=queue.root/result["result"]["filename"]
            x,y,_=self.amplitudes(output,.5)
            self.assertLess(x,150)
            self.assertGreater(y,1000)
        self.assertEqual(self.store.get(p["id"]),p)
