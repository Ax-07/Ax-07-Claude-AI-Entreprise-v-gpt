"""H2 : vraie analyse FFmpeg, fournisseur fictif, concurrence et audit inerte."""
import copy
import math
import multiprocessing
import struct
import tempfile
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ai_studio.studio import archive
from ai_studio.studio.models import Conflict, Missing, StudioError, TICKS
from ai_studio.studio.repository import Store, uid, EMPTY_LICENSE
from ai_studio.studio.arrangement.repository import Arrangement
from ai_studio.studio.arrangement.analysis import workspace
from ai_studio.studio.arrangement.edits import build_edits
from ai_studio.studio.arrangement import analysis, audit
from test_studio_arrangement import FakeProvider, apply_process
from test_studio_templates import grant
import test_studio_render as base


class H2Test(base.RealRenderTest):
    test_real_composition_audio_mix_and_ffprobe=None
    test_real_cancellation_does_not_publish=None
    test_real_embedded_audio_and_hidden_track=None
    test_unconfirmed_stop_blocks_queue_and_preserves_inputs=None

    def fixture(self):
        v=self.video("red")
        path=self.root/"silence.wav"
        with wave.open(str(path),"wb") as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(8000)
            w.writeframes(b"".join(struct.pack("<h",int(3000*math.sin(2*math.pi*440*i/8000))) for i in range(8000))+b"\0\0"*8000)
        a=self.asset(path)
        grant(self.store,v);grant(self.store,a)
        p=self.project([base.track("video",v,duration=3),base.track("audio",a,start=1,duration=2)],[v,a])
        return p,v,a

    def decision(self,p):
        return (p["project_id"],p["id"],p["revision"],p["digest"])

    def test_real_scene_audio_split_move_render_and_audit(self):
        p,v,a=self.fixture()
        video=p["document"]["tracks"][0]["clips"][0]
        sound=p["document"]["tracks"][1]["clips"][0]
        provider=FakeProvider({"schema":2,"operations":[{"op":"split","clip_id":video["id"],"offset":TICKS},
                                                       {"op":"move","clip_id":sound["id"],"start":0}]})
        service=Arrangement(self.store,provider,cfg=self.cfg)
        q=service.propose(p["id"],2,"Montage synthétique",TICKS,[v["id"],a["id"]],"reorganize")
        metrics={x["id"]:x["technical"] for x in q["analysis"]}
        cuts=metrics[v["id"]]["video"]["scene_ticks"]
        self.assertTrue(any(abs(x-TICKS)<=TICKS//4 for x in cuts),cuts)
        self.assertIsNone(metrics[v["id"]]["audio"])
        audio=metrics[a["id"]]["audio"]
        self.assertGreater(audio["peak"],2800);self.assertGreater(audio["rms"],1300)
        self.assertEqual(audio["silences"],[[TICKS,2*TICKS]])
        self.assertNotIn("filename",provider.context["media"][0])
        self.assertEqual(self.store.get(p["id"]),p)
        self.assertEqual(len(q["after"]["tracks"][0]["clips"]),2)
        self.assertEqual(q["after"]["tracks"][0]["clips"][1]["source_in"],TICKS)
        self.assertEqual(q["after"]["tracks"][1]["clips"][0]["start"],0)
        self.assertFalse((self.store.root/"analysis"/"work").exists())
        service.approve(*self.decision(q))
        applied=service.apply(*self.decision(q))["project"]
        self.assertEqual(applied["document"],q["after"])
        job=self.queue.enqueue(p["id"],3,"draft")
        result=base.worker.run_one(self.cfg,self.queue)
        self.assertEqual(result["status"],"succeeded",str(result))
        output=self.queue.root/result["result"]["filename"]
        self.assertGreater(self.rgb(output,.5)[1],150)
        self.assertLess(self.rgb(output,1.5)[1],80)
        self.assertGreater(self.amplitudes(output,.5)[0],1000)
        self.assertLess(self.amplitudes(output,1.5)[0],150)
        self.assertEqual(self.store.get(p["id"]),applied)
        # Deuxième proposition approuvée mais non consommée.
        sound=applied["document"]["tracks"][1]["clips"][0]
        provider.plan={"schema":2,"operations":[{"op":"move","clip_id":sound["id"],"start":TICKS}]}
        waiting=service.propose(p["id"],3,"Autre",TICKS,[a["id"]],"reorganize")
        service.approve(*self.decision(waiting))
        records=service.audit(p["id"])
        self.assertEqual({x["status"] for x in records},{"approved","applied"})
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);path=root/"audit.zip";dest=root/"restored"
            archive.export(self.store,path)
            manifest=archive.snapshot(self.store)
            self.assertEqual(manifest["version"],3)
            self.assertEqual(manifest["arrangement_audit"],records)
            self.assertNotIn("payload",records[0])
            invalid=copy.deepcopy(manifest)
            invalid["arrangement_audit"][0]["payload"]={"approval":True}
            with self.assertRaises(StudioError):
                archive.validate_manifest(invalid)
            invalid=copy.deepcopy(manifest)
            invalid["arrangement_audit"][0]["revision"]=999
            with self.assertRaises(StudioError):
                archive.validate_manifest(invalid)
            self.assertEqual(archive.restore_backup(self.cfg,path,dest)["arrangement_audit"],2)
            restored=Store(SimpleNamespace(data_dir=dest,get=self.cfg.get))
            inert=Arrangement(restored)
            self.assertEqual(inert.audit(p["id"]),records)
            self.assertEqual(inert.list(p["id"]),[])
            for old in (q,waiting):
                for operation in (inert.approve,inert.reject,inert.apply):
                    with self.assertRaises(Missing):
                        operation(*self.decision(old))
            self.assertEqual(restored.get(p["id"]),applied)
            self.assertEqual(restored.change(p["id"],3,"undo")["document"],p["document"])
            self.assertEqual(archive.snapshot(restored)["arrangement_audit"],records)
            second=root/"audit-restored.zip"
            archive.export(restored,second)
            with archive.read_archive(second,"backup") as (_,m,_assets):
                self.assertEqual(m["version"],3)
                self.assertEqual(m["arrangement_audit"],records)

    def test_edit_contract_and_concurrent_h2_apply(self):
        p,v,a=self.fixture()
        doc=p["document"]
        c=doc["tracks"][0]["clips"][0]
        d=doc["tracks"][1]["clips"][0]
        with self.store.transaction() as conn:
            assets=self.store.assets(conn)
        op={"op":"split","clip_id":c["id"],"offset":TICKS}
        for bad in ({**op,"offset":True},{**op,"offset":0},{**op,"offset":3*TICKS},{**op,"command":"bad"},
                    {**op,"clip_id":d["id"]},{"op":"delete","clip_id":c["id"]}):
            with self.subTest(bad=bad),self.assertRaises(StudioError):
                build_edits(doc,{"schema":2,"operations":[bad]},assets,[v["id"]],TICKS)
        locked=copy.deepcopy(doc);locked["tracks"][0]["locked"]=True
        with self.assertRaises(StudioError):
            build_edits(locked,{"schema":2,"operations":[op]},assets,[v["id"]],TICKS)
        fading=copy.deepcopy(doc);fading["schema_version"]=2
        fading["tracks"][0]["clips"][0]["effects"]={"video_in":TICKS}
        with self.assertRaises(StudioError):
            build_edits(fading,{"schema":2,"operations":[op]},assets,[v["id"]],TICKS)
        overlap=copy.deepcopy(doc)
        other=copy.deepcopy(c);other.update(id=uid(),start=3*TICKS,duration=TICKS)
        overlap["tracks"][0]["clips"].append(other)
        with self.assertRaises(StudioError):
            build_edits(overlap,{"schema":2,"operations":[{"op":"move","clip_id":c["id"],"start":TICKS}]},assets,[v["id"]],TICKS)
        with workspace(self.store):
            with self.assertRaises(Conflict):
                with workspace(self.store):
                    pass
        service=Arrangement(self.store,FakeProvider({"schema":2,"operations":[op]}),cfg=self.cfg)
        q=service.propose(p["id"],2,"Découpage",TICKS,[v["id"]],"reorganize")
        service.approve(*self.decision(q))
        ctx=multiprocessing.get_context("spawn")
        ready,start,out=ctx.Queue(),ctx.Event(),ctx.Queue()
        workers=[ctx.Process(target=apply_process,args=(str(self.cfg.data_dir),*self.decision(q),ready,start,out)) for _ in range(2)]
        try:
            for proc in workers: proc.start()
            for _ in workers: self.assertTrue(ready.get(timeout=30))
            start.set()
            self.assertCountEqual([out.get(timeout=40) for _ in workers],[("applied",3),("conflict",None)])
        finally:
            start.set()
            for proc in workers:
                proc.join(10)
                if proc.is_alive(): proc.terminate();proc.join(10)
            ready.close();out.close()
        self.assertEqual(self.store.get(p["id"])["revision"],3)
        self.assertEqual(service.get(p["id"],q["id"])["status"],"applied")

    def test_h2_license_recheck_after_analysis_and_before_application(self):
        p,v,a=self.fixture()
        clip=p["document"]["tracks"][0]["clips"][0]
        plan={"schema":2,"operations":[{"op":"split","clip_id":clip["id"],"offset":TICKS}]}
        provider=FakeProvider(plan)
        service=Arrangement(self.store,provider,cfg=self.cfg)
        owned={**EMPTY_LICENSE,"status":"owned"}
        def revoke(_context):
            self.store.set_license(v["id"],EMPTY_LICENSE,owned)
            return copy.deepcopy(plan)
        # Analyse FFmpeg réelle terminée ; révocation avant persistance.
        with patch.object(provider,"propose",side_effect=revoke):
            with self.assertRaisesRegex(StudioError,"Droits du média"):
                service.propose(p["id"],2,"Révocation",TICKS,[v["id"]],"reorganize")
        self.assertEqual(service.list(p["id"]),[])
        self.assertEqual(self.store.get(p["id"]),p)
        self.assertFalse((self.store.root/"analysis"/"work").exists())
        grant(self.store,v)
        q=service.propose(p["id"],2,"Découpage autorisé",TICKS,[v["id"]],"reorganize")
        self.store.set_license(v["id"],EMPTY_LICENSE,owned)
        with self.assertRaises(StudioError):
            service.approve(*self.decision(q))
        self.assertEqual(service.get(p["id"],q["id"])["status"],"pending")
        grant(self.store,v)
        service.approve(*self.decision(q))
        self.store.set_license(v["id"],EMPTY_LICENSE,owned)
        with self.assertRaises(StudioError):
            service.apply(*self.decision(q))
        self.assertEqual(self.store.get(p["id"]),p)
        self.assertEqual(service.get(p["id"],q["id"])["status"],"approved")
        service.reject(*self.decision(q))
        with self.assertRaises(Conflict):
            service.apply(*self.decision(q))

    def test_manual_adjustment_replaces_approval_atomically(self):
        p,v,a=self.fixture()
        clip=p["document"]["tracks"][0]["clips"][0]
        plan={"schema":2,"operations":[{"op":"split","clip_id":clip["id"],"offset":TICKS}]}
        provider=FakeProvider(plan)
        service=Arrangement(self.store,provider,cfg=self.cfg)
        old=service.propose(p["id"],2,"Découpage",TICKS,[v["id"]],"reorganize")
        service.approve(*self.decision(old))
        bad={"schema":2,"operations":[{"op":"split","clip_id":clip["id"],"offset":0}]}
        with self.assertRaises(StudioError):
            service.revise(*self.decision(old),bad)
        self.assertEqual(service.get(p["id"],old["id"])["status"],"approved")
        self.assertEqual(len(service.list(p["id"])),1)
        newplan={"schema":2,"operations":[{"op":"split","clip_id":clip["id"],"offset":2*TICKS}]}
        with patch.object(provider,"propose",side_effect=AssertionError("aucun fournisseur pour une décision manuelle")) as call:
            new=service.revise(*self.decision(old),newplan)
            call.assert_not_called()
        self.assertEqual(new["status"],"pending")
        self.assertEqual(new["provider"],"owner_adjustment")
        self.assertEqual(new["replaces"],{"id":old["id"],"digest":old["digest"]})
        self.assertNotEqual(new["digest"],old["digest"])
        self.assertEqual(new["after"]["tracks"][0]["clips"][1]["source_in"],2*TICKS)
        self.assertEqual(service.get(p["id"],old["id"])["status"],"rejected")
        self.assertEqual(self.store.get(p["id"]),p)
        service=Arrangement(Store(self.cfg),provider,cfg=self.cfg)
        for previous in (old,new):
            with self.assertRaises(Conflict):
                service.apply(*self.decision(previous))
        with self.assertRaises(Conflict):
            service.revise(*self.decision(old),newplan)
        service.approve(*self.decision(new))
        self.assertEqual(service.apply(*self.decision(new))["project"]["document"],new["after"])

    def test_adjustment_cannot_replace_concurrently_applied_proposal(self):
        p,v,a=self.fixture()
        clip=p["document"]["tracks"][0]["clips"][0]
        plan={"schema":2,"operations":[{"op":"split","clip_id":clip["id"],"offset":TICKS}]}
        service=Arrangement(self.store,FakeProvider(plan),cfg=self.cfg)
        q=service.propose(p["id"],2,"Découpage",TICKS,[v["id"]],"reorganize")
        service.approve(*self.decision(q))
        original=analysis.analyze
        def interleave(*args):
            metrics=original(*args)
            service.apply(*self.decision(q))
            return metrics
        with patch.object(analysis,"analyze",side_effect=interleave):
            with self.assertRaises(Conflict):
                service.revise(*self.decision(q),plan)
        self.assertEqual(len(service.list(p["id"])),1)
        self.assertEqual(service.get(p["id"],q["id"])["status"],"applied")
        self.assertEqual(self.store.get(p["id"])["revision"],3)

    def test_analysis_failure_no_proposal_and_preserves_unconfirmed_work(self):
        p,v,a=self.fixture()
        service=Arrangement(self.store,FakeProvider(),cfg=self.cfg)
        from ai_studio.studio.render.process import ProcessUnconfirmed
        with patch.object(analysis,"sample",side_effect=ProcessUnconfirmed("arrêt non confirmé")):
            with self.assertRaises(ProcessUnconfirmed):
                service.propose(p["id"],2,"Analyse",TICKS,[v["id"]],"reorganize")
        self.assertEqual(service.list(p["id"]),[])
        self.assertEqual(self.store.get(p["id"]),p)
        self.assertTrue((self.store.root/"analysis"/"work").exists())
        with self.assertRaises(StudioError):
            service.propose(p["id"],2,"Nouvelle",TICKS,[v["id"]],"reorganize")
