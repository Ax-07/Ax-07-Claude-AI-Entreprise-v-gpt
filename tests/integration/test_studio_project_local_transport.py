"""08A.1 : catalogue réel sur profil temporaire, lecture seule et session propriétaire."""
import io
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
