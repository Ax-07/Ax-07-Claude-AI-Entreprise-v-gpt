"""08A.1 : catalogue réel sur profil temporaire, lecture seule et session propriétaire."""
import io
import os
import unittest
from copy import deepcopy
from unittest.mock import patch

from ai_studio import auth
from ai_studio.studio import media, project_local_transport as transport
from ai_studio.studio.models import TICKS, StudioError
from ai_studio.studio.repository import Store
from test_server import ServerBase


class NativeProjectTransportTest(ServerBase):
    def link(self):
        return auth.login_url(self.cfg,f"http://127.0.0.1:{self.port}")

    def test_open_real_document_and_no_mutation(self):
        store=Store(self.cfg)
        with patch.object(media,"probe",return_value=("audio",6*TICKS,None,None,"pcm_s16le")):
            asset=media.import_stream(self.cfg,store,io.BytesIO(b"x"),"son.wav",1)
        p=store.create("Montage réel fictif","9:16")
        doc=deepcopy(p["document"])
        doc["asset_ids"]=[asset["id"]]
        doc["tracks"]=[{"id":"a"*32,"type":"audio","name":"Audio","locked":False,"muted":True,
                        "hidden":False,"clips":[{"id":"b"*32,"asset_id":asset["id"],
                        "start":TICKS,"source_in":TICKS,"duration":2*TICKS}]}]
        store.change(p["id"],p["revision"],"save",doc)
        before=store.get(p["id"])
        history=store.history(p["id"])
        self.assertEqual(self.req("GET",transport.PREFIX,session=False)[0],401)
        self.assertEqual(self.req("GET",transport.PREFIX+"/"+p["id"],session=False)[0],401)
        with patch("ai_studio.llm.make_llm",side_effect=AssertionError("aucun fournisseur")):
            session,page=transport.connect(self.link())
            self.assertEqual(page["projects"],[{"id":p["id"],"revision":before["revision"],
                                                "name":doc["name"],"archived":False}])
            snap=session.project(p["id"])
            self.assertEqual(snap["document"],doc)
            self.assertEqual(snap["assets"],{asset["id"]:{"kind":"audio","filename":"son.wav","duration_ticks":6*TICKS}})
            self.assertEqual(transport.timeline_rows(snap),[{"name":"Audio","type":"audio","locked":False,
                "muted":True,"hidden":False,"clips":[{"id":"b"*32,"name":"son.wav","start":TICKS,
                "duration":2*TICKS,"source_in":TICKS}]}])
            self.assertNotIn(session._cookie,repr(session))
            with self.assertRaises(transport.TransportError):
                session.project("0"*32)
            with self.assertRaises(StudioError):
                session.project("../assets")
            other,_=transport.connect(self.link())
            with self.assertRaises(transport.TransportError):
                session.projects()
            self.assertEqual(other.project(p["id"]),snap)
        self.assertEqual(store.get(p["id"]),before)
        self.assertEqual(store.history(p["id"]),history)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0],0)

    def test_page_and_latest_revision(self):
        store=Store(self.cfg)
        p=store.create("Initial")
        for i in range(50):
            store.create(f"Projet {i}")
        session,page=transport.connect(self.link())
        self.assertEqual(len(page["projects"]),50)
        self.assertTrue(page["more"])
        tail=session.projects(50)
        self.assertEqual(len(tail["projects"]),1)
        self.assertFalse(tail["more"])
        self.assertEqual(len({r["id"] for r in page["projects"]+tail["projects"]}),51)
        doc=deepcopy(p["document"])
        doc["name"]="Révision suivante"
        store.change(p["id"],p["revision"],"save",doc)
        self.assertEqual(session.project(p["id"])["document"]["name"],"Révision suivante")
        with self.assertRaises(StudioError):
            session.projects(-1)
        with self.assertRaises(transport.TransportError):
            transport._read(session,transport.PREFIX+"?offset=bad")

    def test_selected_mode_keeps_project_routes_closed(self):
        self.cfg.data["runtime"]["selected_text_enabled"]=True
        with self.assertRaisesRegex(transport.TransportError,"mode individuel"):
            transport.connect(self.link())

    def test_creative_guard_and_invalid_snapshot(self):
        store=Store(self.cfg)
        p=store.create("Projet")
        session,_=transport.connect(self.link())
        with patch("ai_studio.studio.native_projects.require_no_creative_use",
                   side_effect=StudioError("Média Creative réservé")):
            with self.assertRaises(transport.TransportError):
                session.project(p["id"])
        snap=session.project(p["id"])
        for bad in [{**snap,"id":"0"*32},{**snap,"assets":{"a"*32:{"kind":"audio","filename":"x.wav","duration_ticks":1}}},
                    {**snap,"document":{**snap["document"],"schema_version":3}}]:
            with self.assertRaises(StudioError):
                transport._snapshot(bad,p["id"])


    def media_fixture(self):
        store=Store(self.cfg)
        with patch.object(media,"probe",return_value=("audio",6*TICKS,None,None,"pcm_s16le")):
            used=media.import_stream(self.cfg,store,io.BytesIO(b"media-test"),"son.wav",10)
            unused=media.import_stream(self.cfg,store,io.BytesIO(b"unused"),"autre.wav",6)
        project=store.create("Montage")
        doc=deepcopy(project["document"])
        doc["asset_ids"]=[used["id"],unused["id"]]
        doc["tracks"]=[{"id":"a"*32,"type":"audio","name":"Audio","locked":False,"muted":False,
                        "hidden":False,"clips":[{"id":"b"*32,"asset_id":used["id"],
                        "start":0,"source_in":0,"duration":2*TICKS}]}]
        store.change(project["id"],project["revision"],"save",doc)
        session,_=transport.connect(self.link())
        return store,session,session.project(project["id"]),used,unused

    def test_revision_media_manifest_and_temporary_copy(self):
        from ai_studio.studio import project_media_transport as mt
        store,session,snap,used,unused=self.media_fixture()
        before=store.get(snap["id"])
        rev=snap["revision"]
        path=f"{transport.PREFIX}/{snap['id']}/media"
        self.assertEqual(self.req("GET",path+f"?revision={rev}",session=False)[0],401)
        self.assertEqual(session.media_manifest(snap)["media"],{
            used["id"]:{"size":10,"suffix":".wav","sha256":used["sha256"]}})
        # Accès direct propriétaire à un média non placé : la route de projet le refuse.
        import http.client
        conn=http.client.HTTPConnection("127.0.0.1",session.port,timeout=5)
        try:
            conn.request("GET",path+f"/{unused['id']}?revision={rev}",headers={"Cookie":session._cookie})
            self.assertEqual(conn.getresponse().status,404)
        finally:
            conn.close()
        with mt.prepared_media(session,snap) as paths:
            self.assertEqual(set(paths),{used["id"]})
            copied=paths[used["id"]]
            self.assertEqual(copied.name,used["id"]+".wav")
            self.assertEqual(copied.read_bytes(),b"media-test")
            folder=copied.parent
        self.assertFalse(folder.exists())
        self.assertEqual(mt.verify_media(session,snap),{"count":1,"bytes":10,"revision":rev})
        self.assertEqual(store.get(snap["id"]),before)

    def test_media_corruption_cancellation_and_stale_revision(self):
        from threading import Event
        from ai_studio.studio import project_media_transport as mt
        store,session,snap,used,_=self.media_fixture()
        cancel=Event()
        cancel.set()
        with self.assertRaisesRegex(mt.TransportError,"annulée"):
            mt.verify_media(session,snap,cancel)
        blob=store.blobs/(used["sha256"]+".wav")
        blob.write_bytes(b"0123456789")
        with self.assertRaises(mt.TransportError):
            mt.verify_media(session,snap)
        blob.write_bytes(b"media-test")
        old=deepcopy(snap["document"])
        old["name"]="Autre révision"
        store.change(snap["id"],snap["revision"],"save",old)
        with self.assertRaisesRegex(mt.TransportError,"Projet modifié"):
            mt.verify_media(session,snap)

    def test_empty_manifest_and_recheck_after_transfer(self):
        from ai_studio.studio import project_media_transport as mt
        store,session,snap,used,_=self.media_fixture()
        original=mt._download
        copies=[]
        def changed(*args,**kwargs):
            result=original(*args,**kwargs)
            copies.append(result)
            doc=deepcopy(snap["document"])
            doc["name"]="Révision concurrente"
            store.change(snap["id"],snap["revision"],"save",doc)
            return result
        with patch.object(mt,"_download",side_effect=changed):
            with self.assertRaises(mt.TransportError):
                mt.verify_media(session,snap)
        self.assertEqual(len(copies),1)
        self.assertFalse(copies[0].parent.exists())
        empty=store.create("Vide")
        self.assertEqual(mt.verify_media(session,session.project(empty["id"])),
                         {"count":0,"bytes":0,"revision":1})


    def test_native_library_import_dedup_and_no_project_mutation(self):
        from ai_studio.studio import library_local_transport as lib
        from pathlib import Path
        import tempfile
        store=Store(self.cfg)
        project=store.create("Montage")
        before=store.get(project["id"])
        history=store.history(project["id"])
        self.assertEqual(self.req("GET",lib.PREFIX+"/native-library",session=False)[0],401)
        session,_=transport.connect(self.link())
        self.assertEqual(lib.page(session)["assets"],[])
        with tempfile.TemporaryDirectory() as folder:
            original=Path(folder)/"Échantillon & test.wav"
            original.write_bytes(b"sample-data")
            with patch.object(media,"probe",return_value=("audio",2*TICKS,None,None,"pcm_s16le")):
                with self.assertRaisesRegex(StudioError,"Confirmation"):
                    lib.upload(session,original)
                self.assertEqual(lib.page(session)["assets"],[])
                first=lib.upload(session,original,confirmed=True)
                self.assertEqual(first["filename"],original.name)
                self.assertEqual(first["license_status"],"unknown")
                other=Path(folder)/"autre.wav"
                other.write_bytes(original.read_bytes())
                second=lib.upload(session,other,confirmed=True)
                self.assertEqual(first,second)
                rows=lib.page(session)["assets"]
                self.assertEqual(len(rows),1)
                self.assertEqual(rows[0],{**first,"creative_reserved":False})
                self.assertEqual(original.read_bytes(),b"sample-data")
                self.assertEqual(len(store.media_list()),1)
                rights={"status":"owned","holder":"","reference":"","notes":""}
                from ai_studio.studio.repository import EMPTY_LICENSE
                store.set_license(first["id"],rights,EMPTY_LICENSE)
                self.assertEqual(lib.page(session)["assets"][0]["license_status"],"owned")
                self.assertEqual(lib.upload(session,original,confirmed=True)["license_status"],"owned")
                new_session,_=transport.connect(self.link())
                with self.assertRaises(lib.TransportError):
                    lib.upload(session,original,confirmed=True)
                self.assertEqual(len(lib.page(new_session)["assets"]),1)
        self.assertEqual(store.get(project["id"]),before)
        self.assertEqual(store.history(project["id"]),history)

    def test_native_library_page_and_local_file_guards(self):
        from ai_studio.studio import library_local_transport as lib
        from pathlib import Path
        import tempfile
        store=Store(self.cfg)
        with patch.object(media,"probe",return_value=("audio",TICKS,None,None,"pcm_s16le")):
            for i in range(51):
                raw=str(i).encode()
                media.import_stream(self.cfg,store,io.BytesIO(raw),f"{i}.wav",len(raw))
        session,_=transport.connect(self.link())
        page=lib.page(session)
        tail=lib.page(session,50)
        self.assertEqual(len(page["assets"]),50)
        self.assertTrue(page["more"])
        self.assertFalse(tail["more"])
        self.assertEqual(len({r["id"] for r in page["assets"]+tail["assets"]}),51)
        with self.assertRaises(StudioError):
            lib.page(session,-1)
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"invalid.exe"
            path.write_bytes(b"invalid")
            with self.assertRaises(StudioError):
                lib.upload(session,path,confirmed=True)
            empty=Path(folder)/"empty.wav"
            empty.touch()
            with self.assertRaises(StudioError):
                lib.upload(session,empty,confirmed=True)
            directory=Path(folder)/"directory.wav"
            directory.mkdir()
            with self.assertRaises(StudioError):
                lib.upload(session,directory,confirmed=True)
        self.assertEqual(len(store.media_list()),51)


    def test_library_locate_old_duplicate_and_precise_error(self):
        from ai_studio.studio import library_local_transport as lib
        from pathlib import Path
        import tempfile
        store=Store(self.cfg)
        with patch.object(media,"probe",return_value=("audio",TICKS,None,None,"pcm_s16le")):
            old=media.import_stream(self.cfg,store,io.BytesIO(b"old"),"ancien.wav",3)
            for i in range(50):
                raw=str(i).encode()
                media.import_stream(self.cfg,store,io.BytesIO(raw),f"{i}.wav",len(raw))
        session,_=transport.connect(self.link())
        self.assertNotIn(old["id"],[a["id"] for a in lib.page(session)["assets"]])
        self.assertEqual(lib.page(session,locate=old["id"])["offset"],50)
        self.assertEqual(lib.page(session,locate=old["id"])["assets"][0]["id"],old["id"])
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"test.wav"
            path.write_bytes(b"old")
            with patch.object(media,"probe",return_value=("audio",TICKS,None,None,"pcm_s16le")):
                uploaded=lib.upload(session,path,confirmed=True)
            self.assertEqual(uploaded["id"],old["id"])
            self.assertEqual(lib.page(session,locate=uploaded["id"])["assets"][0]["filename"],"ancien.wav")
            with patch.object(media,"probe",side_effect=StudioError("FFprobe introuvable")):
                with self.assertRaisesRegex(lib.TransportError,"HTTP 400.*FFprobe introuvable"):
                    lib.upload(session,path,confirmed=True)
        self.assertNotIn("SECRET",lib._upload_error(400,b'{"error":"SECRET"}'))
        self.assertEqual(len(store.media_list()),51)

    def test_library_real_media_import(self):
        import os
        import shutil
        import tempfile
        import wave
        from pathlib import Path
        from ai_studio.studio import library_local_transport as lib
        if os.environ.get("STUDIO_TEST_REAL_IMPORT")!="1":
            self.skipTest("Recette FFprobe réelle activée après installation en CI")
        self.assertTrue(shutil.which("ffprobe"))
        session,_=transport.connect(self.link())
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"Recette réelle.wav"
            with wave.open(str(path),"wb") as w:
                w.setnchannels(2)
                w.setsampwidth(2)
                w.setframerate(48000)
                w.writeframes(bytes(48000*4))
            row=lib.upload(session,path,confirmed=True)
            self.assertEqual(row["duration_ticks"],TICKS)
            self.assertEqual(row["kind"],"audio")
            self.assertEqual(row["codec"],"pcm_s16le")
            self.assertEqual(lib.page(session,locate=row["id"])["assets"][0]["id"],row["id"])
            broken=Path(folder)/"cassé.wav"
            broken.write_bytes(b"not a wav")
            with self.assertRaisesRegex(lib.TransportError,"HTTP 400.*Média illisible"):
                lib.upload(session,broken,confirmed=True)
        self.assertEqual(len(Store(self.cfg).media_list()),1)

    def test_library_handle_metadata_comparisons(self):
        from types import SimpleNamespace
        import stat
        from ai_studio.studio import library_local_transport as lib
        base=dict(st_mode=stat.S_IFREG,st_dev=1,st_ino=42,st_size=10,st_mtime_ns=1,st_ctime_ns=1)
        path=SimpleNamespace(**base)
        handle=SimpleNamespace(**{**base,"st_ctime_ns":2})
        self.assertTrue(lib._same_open_file(path,handle))
        self.assertNotEqual(lib._identity(path),lib._identity(handle))
        self.assertFalse(lib._same_open_file(path,SimpleNamespace(**{**base,"st_ino":43})))
        self.assertFalse(lib._same_open_file(path,SimpleNamespace(**{**base,"st_size":11})))
        self.assertTrue(lib._same_open_file(path,SimpleNamespace(**{**base,"st_ino":0})))


    def test_native_save_and_history_real_store(self):
        from ai_studio.studio import project_save_transport as save, library_local_transport as lib
        from ai_studio.studio.project_draft import Draft
        from ai_studio.studio.models import Conflict
        store=Store(self.cfg)
        with patch.object(media,"probe",return_value=("video",6*TICKS,1920,1080,"h264")):
            asset=media.import_stream(self.cfg,store,io.BytesIO(b"video"),"plan.mp4",5)
        project=store.create("Montage natif")
        pid=project["id"]
        path=transport.PREFIX+"/"+pid+"/save"
        self.assertEqual(self.req("POST",path,{"expected_revision":1,"document":project["document"]},
                                 {"X-AI-Studio":"1"},session=False)[0],401)
        self.assertEqual(self.req("POST",path,{"expected_revision":1,"document":project["document"]},
                                 {"X-AI-Studio":"1"})[0],403)
        session,_=transport.connect(self.link())
        base=session.project(pid)
        draft=Draft(base)
        tid=draft.add_track("video")
        row=lib.page(session,locate=asset["id"])["assets"][0]
        draft.add_media(row,tid,0,60)
        candidate=draft.candidate()
        with self.assertRaisesRegex(StudioError,"Confirmation"):
            save.save(session,base,candidate)
        self.assertEqual(store.get(pid)["revision"],1)
        result=save.save(session,base,candidate,confirmed=True)
        self.assertEqual(result["revision"],2)
        self.assertEqual(result["document"],candidate["document"])
        self.assertEqual(result,session.project(pid))
        draft.accept_saved(result)
        self.assertFalse(draft.dirty)
        self.assertEqual(store.get(pid)["document"],draft.document)
        self.assertEqual(save.history(session,pid)["history"],store.history(pid))
        self.assertEqual([r["kind"] for r in save.history(session,pid)["history"]],["save","create"])
        with self.assertRaises(Conflict):
            save.save(session,base,candidate,confirmed=True)
        self.assertEqual(store.get(pid)["revision"],2)
        self.assertEqual(len(store.history(pid)),2)
        self.assertEqual(save.save(session,result,result,confirmed=True),result)
        self.assertEqual(len(store.history(pid)),2)
        self.assertEqual(session.media_manifest(result)["media"][asset["id"]]["size"],5)
        self.assertEqual(len(store.media_list()),1)

    def test_native_save_conflict_archival_and_lost_response(self):
        from ai_studio.studio import project_save_transport as save
        from ai_studio.studio.project_draft import Draft
        from ai_studio.studio.models import Conflict
        store=Store(self.cfg)
        p=store.create("Montage")
        session,_=transport.connect(self.link())
        draft=Draft(session.project(p["id"]))
        draft.add_track("video")
        with patch.object(save.http.client,"HTTPConnection",side_effect=AssertionError("pas de connexion")):
            with self.assertRaisesRegex(StudioError,"Confirmation"):
                save.save(session,draft.base,draft.candidate())
        real=save.http.client.HTTPConnection
        class LostResponse:
            def __init__(self,*args,**kwargs):
                self.connection=real(*args,**kwargs)
            def request(self,*args,**kwargs):
                return self.connection.request(*args,**kwargs)
            def getresponse(self):
                response=self.connection.getresponse()
                response.read()
                raise OSError("réponse perdue")
            def close(self):
                self.connection.close()
        with patch.object(save.http.client,"HTTPConnection",LostResponse):
            with self.assertRaises(save.SaveUnconfirmed):
                save.save(session,draft.base,draft.candidate(),confirmed=True)
        self.assertTrue(draft.dirty)
        self.assertEqual(draft.verify_current(session.project(p["id"])),"confirmed")
        self.assertFalse(draft.dirty)
        self.assertEqual(draft.base["revision"],2)
        draft.add_track("audio")
        local=draft.candidate()
        doc=deepcopy(draft.base["document"])
        doc["name"]="Modification concurrente"
        store.change(p["id"],2,"save",doc)
        with self.assertRaises(Conflict):
            save.save(session,draft.base,local,confirmed=True)
        self.assertEqual(draft.verify_current(session.project(p["id"])),"conflict")
        self.assertEqual(draft.candidate(),local)
        current=session.project(p["id"])
        forged=deepcopy(current)
        forged["document"]["archived"]=True
        with self.assertRaises(save.TransportError):
            save.save(session,current,forged,confirmed=True)
        store.change(p["id"],3,"save",forged["document"])
        archived=session.project(p["id"])
        with self.assertRaisesRegex(StudioError,"archivé"):
            save.save(session,archived,archived,confirmed=True)
        self.assertEqual(store.get(p["id"])["revision"],4)


    def test_native_rights_shared_declarations_and_project_report(self):
        from ai_studio.studio import rights_local_transport as rights
        from ai_studio.studio.models import Conflict
        from ai_studio.studio.repository import EMPTY_LICENSE
        store=Store(self.cfg)
        with patch.object(media,"probe",return_value=("audio",6*TICKS,None,None,"pcm_s16le")):
            asset=media.import_stream(self.cfg,store,io.BytesIO(b"rights"),"son.wav",6)
            unused=media.import_stream(self.cfg,store,io.BytesIO(b"unused"),"autre.wav",6)
        aid=asset["id"]
        project=store.create("Montage droits")
        doc=deepcopy(project["document"])
        doc["asset_ids"]=[aid,unused["id"]]
        doc["tracks"]=[{"id":"a"*32,"type":"audio","name":"Audio","locked":False,"hidden":True,
                        "muted":True,"clips":[{"id":"b"*32,"asset_id":aid,"start":0,
                        "source_in":0,"duration":TICKS}]}]
        store.change(project["id"],1,"save",doc)
        session,_=transport.connect(self.link())
        snap=session.project(project["id"])
        base=rights.detail(session,aid)
        self.assertEqual(base["license"],EMPTY_LICENSE)
        self.assertIsNone(base["version"])
        report=rights.report(session,snap)
        self.assertFalse(report["all_declared"])
        self.assertEqual([a["id"] for a in report["assets"]],[aid])
        value={"status":"licensed","holder":"Titulaire","reference":"Contrat test","notes":"Usage limité"}
        with self.assertRaisesRegex(StudioError,"Confirmation"):
            rights.update(session,base,value)
        self.assertEqual(rights.detail(session,aid),base)
        result=rights.update(session,base,value,confirmed=True)
        self.assertEqual(result["license"],value)
        self.assertEqual(rights.detail(session,aid),result)
        self.assertEqual(next(a for a in store.media_list() if a["id"]==aid)["license"],value)
        self.assertTrue(rights.report(session,snap)["all_declared"])
        with self.assertRaises(Conflict):
            rights.update(session,base,EMPTY_LICENSE,confirmed=True)
        store.set_license(aid,{**value,"status":"restricted"},value)
        self.assertFalse(rights.report(session,snap)["all_declared"])
        self.assertEqual(session.project(project["id"]),snap)
        self.assertEqual(len(store.history(project["id"])),2)
        path=rights.PREFIX+"/native-library/"+aid+"/license"
        self.assertEqual(self.req("GET",path,session=False)[0],401)
        body={"document":value,"expected":value,"expected_version":None}
        self.assertEqual(self.req("POST",path,body,{"X-AI-Studio":"1"},session=False)[0],401)
        self.assertEqual(self.req("POST",path,body,{"X-AI-Studio":"1"})[0],403)
        doc["name"]="Révision suivante"
        store.change(project["id"],2,"save",doc)
        with self.assertRaises(rights.TransportError):
            rights.report(session,snap)

    def test_native_rights_versioned_provenance_and_revocation(self):
        from ai_studio.studio import rights_local_transport as rights
        from ai_studio.studio import provenance
        from ai_studio.studio.repository import EMPTY_LICENSE
        from ai_studio.studio.models import Conflict
        store=Store(self.cfg)
        with patch.object(media,"probe",return_value=("image",0,16,16,"png")):
            asset=media.import_stream(self.cfg,store,io.BytesIO(b"image"),"image.png",5)
        aid=asset["id"]
        with store.transaction(True) as conn:
            provenance.attach(conn,aid,{"version":2,"kind":"socle_image","id":1,
                                       "sha256":asset["sha256"],"updated_at":"2026-12-10"})
        session,_=transport.connect(self.link())
        base=rights.detail(session,aid)
        self.assertEqual(base["version"],1)
        value={**EMPTY_LICENSE,"status":"owned","holder":"Propriétaire"}
        changed=rights.update(session,base,value,confirmed=True)
        self.assertEqual(changed["version"],2)
        self.assertEqual(rights.update(session,changed,value,confirmed=True),changed)
        store.set_license(aid,EMPTY_LICENSE,value,expected_version=2)
        # Même contenu qu'au départ, mais nouvelle version : conflit ABA.
        with self.assertRaises(Conflict):
            rights.update(session,base,value,confirmed=True)
        store.set_license(aid,{**EMPTY_LICENSE,"status":"restricted","reference":provenance.REVOKED_REFERENCE},
                          EMPTY_LICENSE,expected_version=3)
        revoked=rights.detail(session,aid)
        self.assertTrue(revoked["revoked"])
        self.assertEqual(revoked["version"],4)
        with self.assertRaises(StudioError):
            rights.update(session,revoked,value,confirmed=True)
        path=rights.PREFIX+"/native-library/"+aid+"/license"
        headers={"X-AI-Studio":"1","Origin":f"http://127.0.0.1:{self.port}"}
        # Réutiliser la session existante : owner_cookie() créerait un nouveau
        # bootstrap et invaliderait celle que le test doit encore vérifier.
        headers["Cookie"]=session._cookie
        self.assertEqual(self.req("POST",path,{"document":value,"expected":revoked["license"],
                                              "expected_version":4},headers,session=False)[0],400)
        self.assertEqual(rights.detail(session,aid),revoked)


    def test_native_launch_opt_in_and_session_handoff(self):
        import json
        from ai_studio.studio import native_launch as launcher
        from ai_studio.studio import project_local_transport as local
        store=Store(self.cfg)
        p=store.create("Montage depuis React")
        path="/api/studio-edit/native-launch"
        session,_=transport.connect(self.link())
        headers={"Cookie":session._cookie,"Origin":f"http://127.0.0.1:{self.port}","X-AI-Studio":"1"}
        body={"id":p["id"],"expected_revision":1,"confirm":True}
        self.assertEqual(self.req("GET",path,session=False)[0],401)
        self.assertEqual(self.req("GET",path,headers=headers,session=False)[:2],
                         (200,{"schema":1,"enabled":False,"busy":False}))
        with patch.object(launcher.subprocess,"Popen",side_effect=AssertionError("lancement interdit")):
            self.assertEqual(self.req("POST",path,body,headers,session=False)[0],400)
            self.assertEqual(self.req("POST",path,body,{"Cookie":session._cookie,"X-AI-Studio":"1"},session=False)[0],403)
        captures=[]
        class Pipe:
            def __enter__(self):
                return self
            def __exit__(self,*_):
                pass
            def write(self,data):
                captures.append(data)
                return len(data)
            def flush(self):
                pass
        class Process:
            stdin=Pipe()
            def poll(self):
                return None
        with patch.object(launcher,"available",return_value=True),patch.object(launcher.subprocess,"Popen",return_value=Process()) as spawn:
            self.assertEqual(self.req("POST",path,{**body,"confirm":False},headers,session=False)[0],400)
            self.assertEqual(self.req("POST",path,{**body,"expected_revision":2},headers,session=False)[0],409)
            self.assertEqual(self.req("POST",path,{**body,"command":"bad"},headers,session=False)[0],400)
            spawn.assert_not_called()
            self.assertEqual(self.req("POST",path,body,headers,session=False)[:2],
                             (202,{"schema":1,"id":p["id"],"revision":1,"status":"started"}))
            self.assertEqual(self.req("POST",path,body,headers,session=False)[0],409)
            spawn.assert_called_once()
            args,kwargs=spawn.call_args
            self.assertEqual(args[0],[launcher.sys.executable,"-I",str(launcher.SCRIPT),"--launch-stdin"])
            self.assertFalse(kwargs["shell"])
            self.assertNotIn(session._cookie.split("=",1)[1],str(args)+str(kwargs))
            self.assertNotIn("OPENAI_API_KEY",kwargs["env"])
            self.assertEqual(len(captures),1)
            native,page,snap=local.connect_handoff(captures[0])
            self.assertEqual(snap,session.project(p["id"]))
            self.assertEqual(native._cookie,session._cookie)
            self.assertEqual(native.project(p["id"]),snap)
            self.assertEqual(len(store.history(p["id"])),1)
            wrong=json.loads(captures[0])
            wrong["revision"]=2
            with self.assertRaisesRegex(StudioError,"Projet modifié"):
                local.connect_handoff(json.dumps(wrong).encode())
            with self.assertRaises(local.TransportError):
                local.connect_handoff(b"x"*1025)
            self.assertEqual(self.req("GET",path,headers=headers,session=False)[1]["busy"],True)


    def test_native_monitor_revision_and_owner_boundary(self):
        import time
        import http.client
        import json
        from ai_studio.studio import native_monitor as monitor
        store=Store(self.cfg)
        with patch.object(media,"probe",return_value=("video",6*TICKS,1920,1080,"h264")):
            asset=media.import_stream(self.cfg,store,io.BytesIO(b"x"),"video.mp4",1)
        p=store.create("Montage MLT")
        doc=deepcopy(p["document"])
        doc["asset_ids"]=[asset["id"]]
        doc["tracks"]=[{"id":"a"*32,"type":"video","name":"V1","locked":False,"muted":False,
                        "hidden":False,"clips":[{"id":"b"*32,"asset_id":asset["id"],
                        "start":0,"source_in":0,"duration":TICKS}]}]
        p=store.change(p["id"],p["revision"],"save",doc)
        session,_=transport.connect(self.link())
        headers={"Cookie":session._cookie,"Origin":f"http://127.0.0.1:{self.port}","X-AI-Studio":"1"}
        path="/api/studio-edit/native-monitor"
        body={"project_id":p["id"],"expected_revision":p["revision"],"confirm":True}
        def get():
            return self.req("GET",path,headers=headers,session=False)[1]
        def post(suffix,data):
            return self.req("POST",path+suffix,data,headers,session=False)[:2]
        def await_state(predicate):
            deadline=time.monotonic()+3
            while time.monotonic()<deadline:
                result=get()
                if predicate(result):
                    return result
                time.sleep(.02)
            self.fail("Etat du moniteur non atteint")
        def fake_worker(box,sources):
            box.ready({"width":960,"height":540,"fps_num":30,"fps_den":1,"total":30,"audio":[{}]},b"\x01\x00\xff\xff"*48000)
            while not box.stop.wait(.005):
                request=box.take()
                if request:
                    box.deliver(request,bytes((255,request[2],0))*(960*540),(100,20))
            box.finish("closed")
        self.addCleanup(monitor.close_server,self.srv)
        self.assertEqual(self.req("GET",path,session=False)[0],401)
        self.assertEqual(get(),{"schema":1,"enabled":False,"busy":False,"session":None})
        self.assertEqual(post("/open",body)[0],400)
        with patch.object(monitor,"available",return_value=True),patch.object(monitor.player,"worker",side_effect=fake_worker):
            self.assertEqual(self.req("POST",path+"/open",body,{"Cookie":session._cookie,"X-AI-Studio":"1"},session=False)[0],403)
            self.assertEqual(post("/open",{**body,"confirm":False})[0],400)
            self.assertEqual(post("/open",{**body,"expected_revision":1})[0],409)
            self.assertEqual(post("/open",{**body,"path":"x"})[0],400)
            code,result=post("/open",body)
            self.assertEqual(code,202)
            sid=result["session"]["id"]
            self.assertEqual(post("/open",body)[0],409)
            await_state(lambda r:r["session"]["state"]=="ready")
            def fetch_audio(revision,extra=None):
                conn=http.client.HTTPConnection("127.0.0.1",self.port,timeout=10)
                try:
                    conn.request("GET",path+"/"+sid+"/audio/"+str(revision),headers={**headers,**(extra or {})})
                    response=conn.getresponse()
                    return response.status,dict(response.getheaders()),response.read()
                finally:
                    conn.close()
            code,meta,raw=fetch_audio(p["revision"])
            self.assertEqual(code,200)
            self.assertEqual(meta["X-Studio-Samples"],"48000")
            self.assertEqual(meta["X-Studio-Rate"],"48000")
            self.assertEqual(meta["X-Studio-Channels"],"2")
            self.assertEqual(meta["X-Studio-PCM"],"s16le")
            self.assertEqual(meta["X-Studio-Revision"],str(p["revision"]))
            self.assertEqual(meta["X-Studio-Session"],sid)
            self.assertEqual(meta["X-Studio-Project"],p["id"])
            self.assertEqual(meta["Content-Length"],"192000")
            self.assertIn("no-store",meta["Cache-Control"])
            self.assertEqual(raw,b"\x01\x00\xff\xff"*48000)
            self.assertEqual(fetch_audio(p["revision"]+1)[0],409)
            self.assertEqual(fetch_audio(p["revision"],{"Cookie":""})[0],401)
            self.assertEqual(fetch_audio(p["revision"],{"Sec-Fetch-Site":"cross-site"})[0],403)
            self.assertEqual(post("/"+sid+"/seek",{"position":30})[0],400)
            self.assertEqual(post("/"+sid+"/seek",{"position":True})[0],400)
            self.assertEqual(post("/"+sid+"/seek",{"position":12})[0],202)
            frame=await_state(lambda r:r["session"]["delivered"]==12)
            self.assertNotIn("rgb",frame["session"])
            self.assertNotIn(session._cookie,str(frame))
            self.assertEqual(frame["session"]["target"],12)
            def fetch_frame(serial,extra=None):
                conn=http.client.HTTPConnection("127.0.0.1",self.port,timeout=10)
                try:
                    conn.request("GET",path+"/"+sid+"/frame/"+str(serial),headers={**headers,**(extra or {})})
                    response=conn.getresponse()
                    return response.status,dict(response.getheaders()),response.read()
                finally:
                    conn.close()
            serial=frame["session"]["frame_serial"]
            code,meta,raw=fetch_frame(serial)
            self.assertEqual(code,200)
            self.assertEqual(meta["Content-Type"],"application/octet-stream")
            self.assertEqual(meta["Content-Length"],str(960*540*3))
            self.assertEqual(meta["X-Studio-Session"],sid)
            self.assertEqual(meta["X-Studio-Project"],p["id"])
            self.assertEqual(meta["X-Studio-Revision"],str(p["revision"]))
            self.assertEqual(meta["X-Studio-Serial"],str(serial))
            self.assertEqual(meta["X-Studio-Position"],"12")
            self.assertEqual(meta["X-Studio-Width"],"960")
            self.assertEqual(meta["X-Studio-Height"],"540")
            self.assertIn("no-store",meta["Cache-Control"])
            self.assertEqual(raw,bytes((255,12,0))*(960*540))
            self.assertEqual(fetch_frame(serial,{"Sec-Fetch-Site":"cross-site"})[0],403)
            self.assertEqual(fetch_frame(serial,{"Cookie":""})[0],401)
            self.assertEqual(fetch_frame(serial+1)[0],409)
            self.assertEqual(post("/"+sid+"/seek",{"position":12})[0],202)
            frame=await_state(lambda r:r["session"]["frame_serial"] is not None and r["session"]["frame_serial"]>serial)
            self.assertEqual(fetch_frame(serial)[0],409)
            serial=frame["session"]["frame_serial"]
            def sample_frame(data,extra=None):
                conn=http.client.HTTPConnection("127.0.0.1",self.port,timeout=15)
                try:
                    conn.request("POST",path+"/"+sid+"/sample",json.dumps(data),
                                 {**headers,"Content-Type":"application/json",**(extra or {})})
                    response=conn.getresponse()
                    return response.status,dict(response.getheaders()),response.read()
                finally:
                    conn.close()
            sample_body={"position":20,"expected_revision":p["revision"]}
            self.assertEqual(sample_frame({**sample_body,"position":30})[0],400)
            self.assertEqual(sample_frame({**sample_body,"expected_revision":p["revision"]+1})[0],409)
            self.assertEqual(sample_frame(sample_body,{"Origin":"http://example.invalid"})[0],403)
            self.assertEqual(sample_frame(sample_body,{"Cookie":""})[0],401)
            self.assertEqual(sample_frame(sample_body,{"X-AI-Studio":""})[0],403)
            self.assertTrue(monitor.FRAME_SLOT.acquire(blocking=False))
            try:
                self.assertEqual(sample_frame(sample_body)[0],503)
            finally:
                monitor.FRAME_SLOT.release()
            code,meta,raw=sample_frame(sample_body)
            self.assertEqual(code,200)
            self.assertEqual(meta["X-Studio-Position"],"20")
            self.assertEqual(meta["X-Studio-Decode-Us"],"100")
            self.assertEqual(meta["X-Studio-IPC-Us"],"20")
            self.assertGreaterEqual(int(meta["X-Studio-Server-Us"]),120)
            self.assertEqual(meta["X-Studio-Revision"],str(p["revision"]))
            self.assertGreater(int(meta["X-Studio-Serial"]),serial)
            self.assertEqual(raw,bytes((255,20,0))*(960*540))
            self.assertEqual(fetch_frame(serial)[0],409)
            serial=int(meta["X-Studio-Serial"])
            self.assertEqual(store.get(p["id"]),p)
            changed=deepcopy(doc)
            changed["name"]="Révision suivante"
            updated=store.change(p["id"],p["revision"],"save",changed)
            self.assertEqual(get()["session"]["state"],"stale")
            self.assertEqual(fetch_audio(p["revision"])[0],409)
            self.assertEqual(fetch_frame(serial)[0],409)
            self.assertEqual(sample_frame(sample_body)[0],409)
            self.assertEqual(post("/"+sid+"/seek",{"position":0})[0],409)
            await_state(lambda r:not r["busy"])
            code,result=post("/open",{**body,"expected_revision":updated["revision"]})
            self.assertEqual(code,202)
            other_sid=result["session"]["id"]
            other,_=transport.connect(self.link())
            self.assertEqual(self.req("GET",path,headers=headers,session=False)[0],401)
            headers["Cookie"]=other._cookie
            self.assertIsNone(get()["session"])
            self.assertEqual(post("/"+other_sid+"/close",{})[0],400)
            await_state(lambda r:not r["busy"])
            self.assertEqual(store.get(p["id"]),updated)
            self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0],0)


    @unittest.skipUnless(os.environ.get("HQ_REAL_MLT_CHECK")=="1",
                         "Recette MLT réelle opt-in, Windows UCRT64")
    def test_native_monitor_real_qualification(self):
        """08F.3.6.1 : serveur HTTP, vrais médias/proxies/PCM/MLT/IPC, profil isolé."""
        from array import array
        import http.client
        import json
        import math
        import shutil
        from statistics import median
        import sys
        from threading import Event
        import time
        from ai_studio.studio import native_monitor as monitor
        from ai_studio.studio.project_proxies import run

        self.srv.native_monitor_enabled=True
        self.addCleanup(monitor.close_server,self.srv)
        self.assertTrue(monitor.available(self.srv),
                        "Lancer cette recette dans Python UCRT64 avec MLT 7, FFmpeg et FFprobe")
        binary=shutil.which("ffmpeg")
        root=self.dir/"qualification-fixtures"
        root.mkdir()
        deadline=time.monotonic()+120
        cancel=Event()
        store=Store(self.cfg)
        imported={}
        # Sources 720p, proxies 960x540 réels. Changement de couleur à l'image 60
        # pour contrôler la position source, et pas seulement l'identité du fichier.
        for name,first,second,with_audio in (
                ("rouge","red","yellow",True),("bleu","blue","cyan",False),
                ("vert","lime","magenta",False)):
            target=root/(name+".mp4")
            args=[binary,"-nostdin","-v","error","-n","-f","lavfi","-i",
                  f"color=c={first}:s=1280x720:r=30:d=4,drawbox=x=0:y=0:w=iw:h=ih:color={second}:t=fill:enable='gte(n,60)'"]
            if with_audio:
                args+=["-f","lavfi","-i","sine=frequency=440:sample_rate=48000:duration=4",
                       "-map","0:v:0","-map","1:a:0","-c:a","aac","-b:a","192k","-ac","2"]
            else:
                args+=["-map","0:v:0","-an"]
            args+=["-t","4","-c:v","libx264","-preset","ultrafast","-g","30",
                   "-threads","2","-pix_fmt","yuv420p",str(target)]
            run(args,cancel,deadline,target=target,limit=32*1024*1024)
            with target.open("rb") as source:
                imported[name]=media.import_stream(self.cfg,store,source,target.name,target.stat().st_size)
        for freq in (660,880):
            target=root/(str(freq)+".wav")
            run([binary,"-nostdin","-v","error","-n","-f","lavfi","-i",
                 f"sine=frequency={freq}:sample_rate=48000:duration=4",
                 "-ac","2","-c:a","pcm_s16le",str(target)],cancel,deadline,
                target=target,limit=1024*1024)
            with target.open("rb") as source:
                imported[str(freq)]=media.import_stream(self.cfg,store,source,target.name,target.stat().st_size)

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
        session,_=transport.connect(self.link())
        headers={"Cookie":session._cookie,"Origin":f"http://127.0.0.1:{self.port}",
                 "X-AI-Studio":"1"}
        base="/api/studio-edit"
        prefix=base+"/native-monitor"
        project_path=base+"/projects/"+p["id"]

        def status():
            code,body,_=self.req("GET",prefix,headers=headers,session=False)
            self.assertEqual(code,200)
            return body

        def post(path,body,expected=200):
            code,result,_=self.req("POST",path,body,headers,session=False)
            self.assertEqual(code,expected,str(result))
            return result

        def await_status(predicate,timeout=180):
            until=time.monotonic()+timeout
            while time.monotonic()<until:
                state=status()
                if predicate(state):
                    return state
                s=state["session"]
                if s and (s["state"]=="error" or s["blocked"]):
                    self.fail(s["message"] or "Moteur MLT arrêté")
                time.sleep(.1)
            self.fail("Délai de qualification du moniteur")

        def binary_request(method,path,payload=None):
            conn=http.client.HTTPConnection("127.0.0.1",self.port,timeout=25)
            try:
                h=dict(headers)
                if payload is not None:
                    h["Content-Type"]="application/json"
                conn.request(method,path,body=json.dumps(payload) if payload is not None else None,headers=h)
                response=conn.getresponse()
                return response.status,dict(response.getheaders()),response.read()
            finally:
                conn.close()

        preparations=[]
        def start(project):
            before=time.monotonic()
            s=post(prefix+"/open",{"project_id":project["id"],
                   "expected_revision":project["revision"],"confirm":True},202)["session"]
            sid=s["id"]
            ready=await_status(lambda r:r["session"] and r["session"]["id"]==sid
                               and r["session"]["state"]=="ready")["session"]
            self.assertEqual(ready["layout"],{"width":960,"height":540,"fps_num":30,
                                              "fps_den":1,"total":345})
            self.assertEqual(ready["revision"],project["revision"])
            preparations.append(round((time.monotonic()-before)*1000,1))
            return sid

        colors={"black":(0,0,0),"red":(255,0,0),"yellow":(255,255,0),
                "blue":(0,0,255),"cyan":(0,255,255),"lime":(0,255,0),
                "magenta":(255,0,255)}
        def expected_color(pos,shift=0):
            for left,right,name in ((15+shift,30+shift,"red"),(30+shift,45+shift,"yellow"),
                                    (60,105,"blue"),(120,165,"magenta"),(180,225,"red"),
                                    (240,285,"cyan"),(300,345,"lime")):
                if left<=pos<right:
                    return name
            return "black"

        timings=[]
        def sample(sid,revision,pos,shift=0,measure=False):
            before=time.monotonic_ns()
            code,meta,raw=binary_request("POST",prefix+"/"+sid+"/sample",
                                         {"position":pos,"expected_revision":revision})
            elapsed=(time.monotonic_ns()-before)/1e6
            self.assertEqual(code,200,raw[:200] if code!=200 else "")
            self.assertEqual(len(raw),960*540*3)
            for k,v in (("Session",sid),("Project",p["id"]),("Revision",str(revision)),
                        ("Position",str(pos)),("Width","960"),("Height","540")):
                self.assertEqual(meta["X-Studio-"+k],v)
            i=(270*960+480)*3
            rgb=raw[i:i+3]
            expected=colors[expected_color(pos,shift)]
            self.assertTrue(all(abs(a-b)<=55 for a,b in zip(rgb,expected)),
                            f"Image {pos}, RGB {tuple(rgb)}, attendu {expected}")
            if measure:
                decode=int(meta["X-Studio-Decode-Us"])/1000
                ipc=int(meta["X-Studio-IPC-Us"])/1000
                server=int(meta["X-Studio-Server-Us"])/1000
                self.assertGreaterEqual(server+.001,decode+ipc)
                timings.append((decode,ipc,server,elapsed))

        def check_audio(sid,revision,windows):
            code,meta,raw=binary_request("GET",prefix+"/"+sid+"/audio/"+str(revision))
            self.assertEqual(code,200)
            self.assertEqual(meta["X-Studio-Revision"],str(revision))
            self.assertEqual(meta["X-Studio-Session"],sid)
            self.assertEqual(meta["X-Studio-Rate"],"48000")
            self.assertEqual(meta["X-Studio-Channels"],"2")
            self.assertEqual(meta["X-Studio-Samples"],str(345*1600))
            self.assertEqual(len(raw),345*1600*4)
            pcm=array("h",raw)
            if sys.byteorder!="little":
                pcm.byteswap()
            checks=0
            for pos,expected in windows:
                offset=pos*1600
                for channel in (0,1):
                    values=pcm[offset*2+channel:(offset+4800)*2:2]
                    self.assertEqual(len(values),4800)
                    for freq in (440,660,880):
                        amp=abs(sum(v*complex(math.cos(2*math.pi*freq*i/48000),
                                               math.sin(2*math.pi*freq*i/48000))
                                    for i,v in enumerate(values)))/len(values)
                        self.assertTrue(amp>400 if freq in expected else amp<100,
                                        f"PCM image {pos}, canal {channel}, {freq} Hz : {amp:.1f}")
                        checks+=1
            return checks

        sid=start(p)
        original=p["revision"]
        audio_checks=check_audio(sid,original,[
            (5,()),(20,(440,660)),(35,(440,660,880)),(50,(660,880)),
            (80,(880,)),(100,()),(130,()),(190,(440,)),(230,())])
        before=time.monotonic()
        for pos in range(345):
            sample(sid,original,pos,measure=True)
        sweep_seconds=time.monotonic()-before
        for pos in (344,0,164,14,30,29,60,104,225,120):
            sample(sid,original,pos)
        self.assertEqual(store.get(p["id"]),p)
        self.assertEqual(len(store.history(p["id"])),2)

        # Édition HTTP réelle, invalidation de l'ancienne capacité, reconstruction
        # de l'image et du PCM, puis undo et redo avec de nouvelles révisions.
        changed=deepcopy(doc)
        changed["tracks"][0]["clips"][0]["start"]+=5*step
        current=p
        revision_checks=0
        for action,payload,shift in (("save",{"document":changed},5),("undo",{},0),("redo",{},5)):
            old_sid=sid
            old_revision=current["revision"]
            current=post(project_path+"/"+action,{"expected_revision":old_revision,**payload})
            self.assertEqual(current["revision"],old_revision+1)
            self.assertEqual(current["document"],changed if shift else doc)
            # Une ancienne session ne doit plus servir ni image ni PCM.
            self.assertEqual(binary_request("POST",prefix+"/"+old_sid+"/sample",
                             {"position":30,"expected_revision":old_revision})[0],409)
            self.assertEqual(binary_request("GET",prefix+"/"+old_sid+"/audio/"+str(old_revision))[0],409)
            await_status(lambda r:not r["busy"],45)
            sid=start(current)
            self.assertNotEqual(sid,old_sid)
            for pos in (14,15,19,20,29,30,34,35,44,45,49,50):
                sample(sid,current["revision"],pos,shift=shift)
                revision_checks+=1
            audio_checks+=check_audio(sid,current["revision"],[
                (15,(660,) if shift else (440,660)),(35,(440,660,880)),
                (45,(440,660,880) if shift else (660,880))])
        post(prefix+"/"+sid+"/close",{},202)
        stopped=await_status(lambda r:not r["busy"],45)["session"]
        self.assertFalse(stopped["active"])
        self.assertFalse(stopped["blocked"])
        self.assertFalse(self.srv.native_monitor.alive())
        self.assertEqual(store.get(p["id"]),current)
        self.assertEqual(len(store.history(p["id"])),5)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0],0)
        report={"status":"ok","scope":"real FFmpeg + MLT + HTTP RGB/PCM; no WebView/audio device",
                "width":960,"height":540,"fps":30,"media":len(imported),"tracks":len(doc["tracks"]),
                "clips":sum(len(t["clips"]) for t in doc["tracks"]),
                "sequential_frames":len(timings),"seek_frames":10,"revision_frames":revision_checks,
                "pcm_checks":audio_checks,"revisions":4,"preparation_ms":preparations,
                "sequential_http_fps":round(len(timings)/sweep_seconds,2)}
        for col,name in enumerate(("decode","ipc","server","http")):
            values=sorted(t[col] for t in timings)
            report[name+"_median_ms"]=round(median(values),3)
            report[name+"_p95_ms"]=round(values[(95*len(values)+99)//100-1],3)
        print("\nMLT_QUALIFICATION "+json.dumps(report,ensure_ascii=True),flush=True)
