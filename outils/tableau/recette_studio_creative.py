"""Preuve native Cloud H : aucune importation ni mutation des sources."""
from ai_studio import module_native_backup as native
from ai_studio.db import DB
from ai_studio.module_maintenance import CoordinationError
from ai_studio.studio.repository import Store
from ai_studio.studio.integration import inspect_creative_bundle,transfer_media
from ai_studio.studio.mission import bind_owner
from ai_studio.studio.models import StudioError
from ai_studio.multimedia.repository import Repository
from ai_studio.multimedia.service import Service
from ai_studio.multimedia.contracts import Request,Conflict,InvalidRequest
from ai_studio.multimedia.catalog import AUDIO_FORMAT
from ai_studio.multimedia.studio_source import verified_media_reference
from test_core import Base


class CreativeProofTest(Base):
    def test_grouped_native_evidence_with_mission_and_no_transfer(self):
        store=Store(self.cfg)
        project=store.create("Mission fictive Creative")
        pid=project["id"]
        objective=self.db.add_objective("Fictif")
        binding=bind_owner(self.cfg,store,self.db,pid,objective,confirmed=True)
        cloud=Repository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")
        service=Service(cloud)
        requests=(Request("demo","demo-video","text_to_video","Fixture",2,"16:9"),
                  Request("demo","demo-image","text_to_image","Fixture",1,"1:1"),
                  Request("elevenlabs","fixture-tts","text_to_speech","Fixture",2,AUDIO_FORMAT,"fixture-voice-a"))
        refs=[]
        for i,request in enumerate(requests):
            job=service.create("studio-proof-"+str(i),request)
            jid=job["id"]
            cloud.request_approval(jid)
            cloud.approve_demo(jid,job["request_hash"],"proof-approval-"+str(i))
            service.submit_next(jid)
            service.poll(jid)
            self.assertEqual(service.poll(jid)["state"],"succeeded")
            self.assertEqual(service.download(jid)["state"],"verified")
            refs.append(verified_media_reference(cloud,jid))
        # Initialiser le véritable store sans créer de média.
        self.assertEqual(store.media_list(),[])
        self.db.conn.close()
        try:
            bundle,digest=native.capture(self.cfg,"creative-proof")
        finally:
            self.db=DB(self.cfg.db_path)
        before=native._inventory(bundle)
        common_before=list(self.db.conn.iterdump())
        ordered=list(reversed(refs))
        result=inspect_creative_bundle(self.cfg,store,self.db,pid,"creative-proof",digest,ordered,confirmed=True)
        self.assertEqual(result,{"version":1,"project_id":pid,"binding":binding,
                                "references":ordered,"transfer_allowed":False,"rights_granted":False,
                                "reason":"native_provenance_contract_required"})
        self.assertEqual(inspect_creative_bundle(self.cfg,store,self.db,pid,"creative-proof",digest,ordered,confirmed=True),result)
        with self.assertRaises(StudioError):
            inspect_creative_bundle(self.cfg,store,self.db,pid,"creative-proof",digest,refs,confirmed=False)
        with self.assertRaises(CoordinationError):
            inspect_creative_bundle(self.cfg,store,self.db,pid,"creative-proof","0"*64,refs,confirmed=True)
        stale=[dict(refs[0],sha256="a"*64),*refs[1:]]
        with self.assertRaises(Conflict):
            inspect_creative_bundle(self.cfg,store,self.db,pid,"creative-proof",digest,stale,confirmed=True)
        with self.assertRaises(InvalidRequest):
            inspect_creative_bundle(self.cfg,store,self.db,pid,"creative-proof",digest,[refs[0],refs[0]],confirmed=True)
        for ref in refs:
            with self.assertRaises(StudioError):
                transfer_media(self.cfg,store,self.db,ref)
        self.assertEqual(list(self.db.conn.iterdump()),common_before)
        self.assertEqual(store.media_list(),[])
        self.assertEqual(store.get(pid),project)
        self.assertEqual(native._inventory(bundle),before)
        self.assertFalse(self.db.conn.in_transaction)
        self.db.run("UPDATE objectives SET status='paused' WHERE id=?",(objective,))
        with self.assertRaisesRegex(StudioError,"Mission absente"):
            inspect_creative_bundle(self.cfg,store,self.db,pid,"creative-proof",digest,refs,confirmed=True)
