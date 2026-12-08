"""Adaptation de la fixture historique au répertoire P0 existant, 11 cas inchangés."""
import hashlib
import io
import json
import sqlite3
from contextlib import closing
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ai_studio.studio import archive, media
from ai_studio.studio.guard import import_gate
from ai_studio.studio.models import Conflict, StudioError
from ai_studio.studio.repository import Store, EMPTY_LICENSE

REAL_PROBE = media.probe


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cfg = self.config("source")
        self.store = Store(self.cfg)
        mock = patch.object(media,"probe",return_value=("audio",240000,None,None,"pcm_s16le"))
        mock.start()
        self.addCleanup(mock.stop)

    def config(self, name):
        # Le socle exige un data_dir existant avant toute acquisition P0.
        # Répertoire de fixture uniquement ; même vraie barrière, pas de mock P0.
        root=self.root/name
        root.mkdir(exist_ok=True)
        return SimpleNamespace(data_dir=root, db_path=root/"studio.db", get=lambda *k, default=None: default)

    def setup_project(self):
        a = media.import_stream(self.cfg,self.store,io.BytesIO(b"fake"),"x.wav",4)
        license = {**EMPTY_LICENSE,"status":"licensed","holder":"Test","reference":"contrat"}
        self.store.set_license(a["id"],license,EMPTY_LICENSE)
        p = self.store.create("Démo")
        p["document"]["asset_ids"] = [a["id"]]
        p["document"]["tracks"] = [{"id":"1"*32,"type":"audio","name":"Son","locked":False,
            "muted":False,"hidden":False,"clips":[{"id":"2"*32,"asset_id":a["id"],"start":0,
            "source_in":0,"duration":240000}]}]
        p = self.store.change(p["id"],1,"save",p["document"])
        return p,a,license

    def test_portable_roundtrip_remaps_clips_and_preserves_license(self):
        p,a,license = self.setup_project()
        path = self.root/"project.zip"
        archive.export(self.store,path,p["id"])
        cfg = self.config("target")
        store = Store(cfg)
        result = archive.import_project(cfg,store,path)
        q = result["project"]
        self.assertNotEqual(q["id"],p["id"])
        self.assertEqual(q["revision"],1)
        self.assertEqual(q["document"]["tracks"][0]["clips"][0]["asset_id"],q["document"]["asset_ids"][0])
        self.assertNotEqual(q["document"]["asset_ids"][0],a["id"])
        self.assertEqual(store.media_list()[0]["license"],license)
        self.assertEqual(archive.import_project(cfg,store,path)["license_conflicts"],[])
        self.assertEqual(len(store.media_list()),1)
        with self.assertRaises(FileExistsError):
            archive.export(self.store,path,p["id"])

    def test_full_backup_restores_history_undo_and_unattached_asset(self):
        p,a,license = self.setup_project()
        p = self.store.change(p["id"],2,"undo")
        media.import_stream(self.cfg,self.store,io.BytesIO(b"other"),"other.wav",5)
        path = self.root/"backup.zip"
        archive.export(self.store,path)
        dest = self.root/"restored"
        self.assertEqual(archive.restore_backup(self.cfg,path,dest),{"projects":1,"assets":2})
        restored = Store(self.config("restored"))
        self.assertEqual(restored.get(p["id"]),p)
        self.assertEqual(restored.history(p["id"]),self.store.history(p["id"]))
        self.assertEqual(restored.media_list(),self.store.media_list())
        self.assertEqual(restored.change(p["id"],3,"redo")["document"]["asset_ids"],[a["id"]])
        with self.assertRaises(StudioError):
            archive.restore_backup(self.cfg,path,dest)

    def test_existing_license_conflict_does_not_overwrite(self):
        p,a,license = self.setup_project()
        path = self.root/"project.zip"
        archive.export(self.store,path,p["id"])
        self.store.set_license(a["id"],{**license,"status":"restricted"},license)
        result = archive.import_project(self.cfg,self.store,path)
        self.assertEqual(result["license_conflicts"],[a["id"]])
        self.assertEqual(self.store.media_list()[0]["license"]["status"],"restricted")

    def test_zip_tamper_and_traversal(self):
        p,a,_ = self.setup_project()
        path = self.root/"project.zip"
        archive.export(self.store,path,p["id"])
        with zipfile.ZipFile(path) as z:
            entries = {i.filename:z.read(i) for i in z.infolist()}
        for mode in ("hash","traversal","duplicate","compressed"):
            bad = self.root/(mode+".zip")
            with zipfile.ZipFile(bad,"w",compression=zipfile.ZIP_DEFLATED if mode=="compressed" else zipfile.ZIP_STORED) as z:
                for key,data in entries.items():
                    z.writestr(key,b"evil" if mode=="hash" and key.startswith("assets/") else data)
                if mode=="traversal":
                    z.writestr("../escape",b"x")
                if mode=="duplicate":
                    with self.assertWarns(UserWarning):
                        z.writestr("manifest.json",entries["manifest.json"])
            cfg = self.config(mode)
            store = Store(cfg)
            with self.assertRaises(StudioError):
                archive.import_project(cfg,store,bad)
            self.assertEqual(store.list(),[])
            self.assertEqual(store.media_list(),[])
        self.assertFalse((self.root/"escape").exists())

    def test_invalid_history_is_rejected_before_restore(self):
        p,_,_ = self.setup_project()
        m = archive.snapshot(self.store)
        m["projects"][0]["cursor"] = 99
        with self.assertRaises(StudioError):
            archive.validate_manifest(m)

    def test_gate_rejects_concurrent_import_and_recovers_staging(self):
        with import_gate(self.store):
            with self.assertRaises(Conflict):
                media.import_stream(self.cfg,Store(self.cfg),io.BytesIO(b"x"),"x.wav",1)
            orphan = self.store.staging/"upload-dead.wav"
            orphan.write_bytes(b"unfinished")
        with import_gate(self.store):
            self.assertFalse(orphan.exists())
            files = list((self.store.root/"quarantine").iterdir())
            self.assertEqual(len(files),1)
            self.assertEqual(files[0].read_bytes(),b"unfinished")

    def test_physical_quota_counts_orphans(self):
        with import_gate(self.store):
            pass
        (self.store.root/"quarantine"/"old").write_bytes(b"x"*10)
        with patch.object(media,"MAX_TOTAL",5),patch.object(media,"MAX_BYTES",5):
            with self.assertRaises(StudioError):
                media.import_stream(self.cfg,self.store,io.BytesIO(b"x"),"x.wav",1)
        self.assertEqual(self.store.media_list(),[])

    def test_migration_from_v1_is_additive(self):
        from ai_studio.studio.repository import SCHEMA
        with closing(sqlite3.connect(self.store.path)) as conn, conn:
            for ddl in SCHEMA:
                conn.execute(ddl)
            conn.execute("PRAGMA user_version=1")
        p = self.store.create("Après migration")
        self.assertEqual(self.store.get(p["id"]),p)
        with closing(sqlite3.connect(self.store.path)) as conn, conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0],2)


    def test_real_ffprobe_backup_and_restore(self):
        import wave
        from ai_studio.video import _which
        if not _which(self.cfg, "ffprobe"):
            self.skipTest("FFprobe absent")
        # Désactive le simulacre pour cette recette de bout en bout.
        raw = io.BytesIO()
        with wave.open(raw,"wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
            w.writeframes(b"\x00\x00"*8000)
        data = raw.getvalue()
        # patch.object du setUp est remplacé temporairement par la vraie implémentation.
        with patch.object(media,"probe",REAL_PROBE):
            a = media.import_stream(self.cfg,self.store,io.BytesIO(data),"tone.wav",len(data))
            self.assertEqual(a["duration_ticks"],240000)
            path = self.root/"real.zip"
            archive.export(self.store,path)
            dest = self.root/"real-restored"
            self.assertEqual(archive.restore_backup(self.cfg,path,dest)["assets"],1)
            self.assertEqual(Store(self.config("real-restored")).media_list()[0]["sha256"],hashlib.sha256(data).hexdigest())


    def test_real_complete_backup_restore_with_history_and_video(self):
        import subprocess
        import wave
        from ai_studio.video import _which
        ffmpeg = _which(self.cfg, "ffmpeg")
        if not ffmpeg or not _which(self.cfg, "ffprobe"):
            self.skipTest("FFmpeg/FFprobe absents")
        video = self.root/"synthetic.mp4"
        subprocess.run([ffmpeg,"-v","error","-f","lavfi","-i","color=c=blue:s=64x64:d=2",
                        "-c:v","libx264","-pix_fmt","yuv420p",str(video)],check=True,timeout=30)
        raw = io.BytesIO()
        with wave.open(raw,"wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
            w.writeframes(b"\x00\x00"*8000)
        audio = raw.getvalue()
        with patch.object(media,"probe",REAL_PROBE):
            with video.open("rb") as stream:
                v = media.import_stream(self.cfg,self.store,stream,video.name,video.stat().st_size)
            a = media.import_stream(self.cfg,self.store,io.BytesIO(audio),"synthetic.wav",len(audio))
            license = {**EMPTY_LICENSE,"status":"owned","holder":"Synthétique"}
            self.store.set_license(v["id"],license,EMPTY_LICENSE)
            p = self.store.create("Montage réel fictif")
            p["document"]["asset_ids"] = [v["id"],a["id"]]
            p["document"]["tracks"] = [
                {"id":"1"*32,"type":"video","name":"Vidéo","locked":False,"muted":False,"hidden":False,
                 "clips":[{"id":"2"*32,"asset_id":v["id"],"start":0,"source_in":0,"duration":240000}]},
                {"id":"3"*32,"type":"audio","name":"Audio","locked":False,"muted":False,"hidden":False,
                 "clips":[{"id":"4"*32,"asset_id":a["id"],"start":0,"source_in":0,"duration":240000}]}]
            p = self.store.change(p["id"],1,"save",p["document"])
            saved = p["document"]
            p = self.store.change(p["id"],2,"undo")
            path = self.root/"full-real.zip"
            archive.export(self.store,path)
            dest = self.root/"full-restored"
            self.assertEqual(archive.restore_backup(self.cfg,path,dest),{"projects":1,"assets":2})
            restored = Store(self.config("full-restored"))
            self.assertEqual(restored.get(p["id"]),p)
            self.assertEqual(restored.history(p["id"]),self.store.history(p["id"]))
            self.assertEqual({a["id"]:a for a in restored.media_list()},
                             {a["id"]:a for a in self.store.media_list()})
            self.assertEqual(restored.change(p["id"],3,"redo")["document"],saved)
            for file in restored.blobs.iterdir():
                self.assertEqual(hashlib.sha256(file.read_bytes()).hexdigest(),file.stem)
            self.assertEqual(self.store.get(p["id"]),p)


    def test_v2_portable_and_full_history_preserve_effects_and_text(self):
        p,a,_ = self.setup_project()
        legacy=json.loads(json.dumps(p["document"]))
        doc=p["document"]
        doc["schema_version"]=2
        doc["tracks"][0]["clips"][0]["effects"]={"volume":60,"gain_db":-3,"audio_in":24000}
        caption={"id":"4"*32,"asset_id":None,"start":0,"source_in":0,"duration":240000,
                 "text":"Test : %{literal} ' , [x]"}
        doc["tracks"].append({"id":"3"*32,"type":"subtitle","name":"Sous-titres","locked":False,
                              "muted":False,"hidden":False,"clips":[caption]})
        p=self.store.change(p["id"],2,"save",doc)
        path=self.root/"v2-portable.zip"
        archive.export(self.store,path,p["id"])
        target_cfg=self.config("v2-portable")
        imported=archive.import_project(target_cfg,Store(target_cfg),path)["project"]["document"]
        self.assertEqual(imported["schema_version"],2)
        self.assertEqual(imported["tracks"][1]["clips"][0],caption)
        self.assertEqual(imported["tracks"][0]["clips"][0]["effects"],doc["tracks"][0]["clips"][0]["effects"])
        self.assertNotEqual(imported["asset_ids"],doc["asset_ids"])
        path=self.root/"v2-backup.zip"
        archive.export(self.store,path)
        archive.restore_backup(self.cfg,path,self.root/"v2-restored")
        restored=Store(self.config("v2-restored"))
        self.assertEqual(restored.get(p["id"]),p)
        self.assertEqual(restored.change(p["id"],3,"undo")["document"],legacy)
        self.assertEqual(restored.change(p["id"],4,"redo")["document"],doc)
