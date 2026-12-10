"""Propositions 07G.1 : contexte minimal, validation, revue, CAS local."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import runpy
import unittest

from ai_studio.studio import automation_proposals as ap
from ai_studio.studio.models import validate, StudioError

poc=runpy.run_path(str(Path(__file__).resolve().parents[3]/"outils/parcours/studio_native_timeline.py"))


class AutomationProposalTest(unittest.TestCase):
    def setUp(self):
        self.doc,self.assets=poc["fixture"]()
        self.frame=poc["FRAME"]
        self.cid=self.doc["tracks"][0]["clips"][0]["id"]
        self.aid=self.doc["tracks"][2]["clips"][0]["id"]
        self.selected=[self.cid,self.aid]
        self.context=ap.provider_context(self.doc,self.assets,self.selected,frame_ticks=self.frame)
        self.plan=ap.simulate_plan(self.context)

    def prepare(self,plan=None,doc=None,selected=None,revision=0):
        return ap.prepare(self.doc if doc is None else doc,self.assets,
                          self.selected if selected is None else selected,revision,
                          self.plan if plan is None else plan,frame_ticks=self.frame)

    def test_context_minimal_and_simulation(self):
        self.assertEqual(len(self.context["clips"]),2)
        self.assertEqual(len(self.plan["operations"]),2)
        self.assertEqual({op["parameter"] for op in self.plan["operations"]},{"scale","volume"})
        for clip in self.context["clips"]:
            self.assertEqual(set(clip),{"clip_id","duration","parameters"})
        self.assertNotIn("Mire",str(self.context))
        self.assertNotIn("filename",str(self.context))
        self.assertNotIn("asset_id",str(self.context))
        self.assertNotIn("automation",self.doc["tracks"][0]["clips"][0])

    def test_review_and_atomic_native_history(self):
        model=poc["Timeline"](self.doc,self.assets,automation_enabled=True)
        proposal=model.prepare_automation_proposal(self.selected,self.plan)
        self.assertEqual(model.document,self.doc)
        self.assertEqual(model.revision,0)
        changes=ap.review(proposal)
        self.assertTrue(all(c["before"] is None for c in changes))
        with self.assertRaises(StudioError):
            model.apply_automation_proposal(self.selected,proposal)
        self.assertEqual(model.document,self.doc)
        model.apply_automation_proposal(self.selected,proposal,approved=True)
        candidate=model.document
        self.assertEqual(candidate["schema_version"],3)
        self.assertEqual(model.revision,1)
        self.assertEqual(candidate,ap.candidate_document(proposal))
        with self.assertRaises(StudioError):
            validate(candidate,self.assets)
        model.undo()
        self.assertEqual(model.document,self.doc)
        model.redo()
        self.assertEqual(model.document,candidate)

    def test_context_and_plan_are_isolated(self):
        before=deepcopy(self.doc)
        proposal=self.prepare()
        self.plan["operations"][0]["curve"]["points"][0]["value"]=1
        self.context["clips"].clear()
        candidate=ap.candidate_document(proposal)
        candidate["tracks"].clear()
        changes=ap.review(proposal)
        changes.clear()
        self.assertEqual(len(ap.review(proposal)),2)
        self.assertTrue(ap.candidate_document(proposal)["tracks"])
        self.assertEqual(self.doc,before)

    def test_reject_invalid_or_outside_plan(self):
        variants=[]
        for k,v in (("op","delete_clip"),("parameter","rotation"),("clip_id",self.doc["tracks"][1]["clips"][0]["id"]),
                    ("approved",True),("curve",None),("parameter",[])):
            bad=deepcopy(self.plan)
            bad["operations"][0][k]=v
            variants.append(bad)
        bad=deepcopy(self.plan)
        bad["operations"].append(deepcopy(bad["operations"][0]))
        variants.append(bad)
        bad=deepcopy(self.plan)
        bad["operations"][0]["curve"]["points"][0]["offset"]=1
        variants.append(bad)
        bad=deepcopy(self.plan)
        bad["operations"][0]["curve"]["points"][0]["value"]=999999
        variants.append(bad)
        bad=deepcopy(self.plan)
        bad["approved"]=True
        variants.append(bad)
        for plan in variants:
            with self.subTest(plan=plan),self.assertRaises(StudioError):
                self.prepare(plan)
        self.assertEqual(self.doc["schema_version"],2)

    def test_reject_stale_tampered_and_changed_selection(self):
        p=self.prepare()
        def accept(doc=self.doc,revision=0,selected=self.selected,proposal=p):
            return ap.accept(doc,self.assets,selected,revision,proposal,frame_ticks=self.frame,approved=True)
        with self.assertRaises(StudioError):
            accept(revision=1)
        changed=deepcopy(self.doc)
        changed["name"]="Autre montage"
        with self.assertRaises(StudioError):
            accept(doc=changed)
        with self.assertRaises(StudioError):
            accept(selected=[self.cid])
        with self.assertRaises(StudioError):
            accept(proposal=replace(p,candidate_json="{}"))
        with self.assertRaises(StudioError):
            accept(proposal=replace(p,review_json="[]"))

    def test_locked_hidden_muted_and_archived(self):
        for index,key in ((0,"locked"),(0,"hidden"),(2,"muted")):
            doc=deepcopy(self.doc)
            doc["tracks"][index][key]=True
            with self.assertRaises(StudioError):
                self.prepare(doc=doc)
        doc=deepcopy(self.doc)
        doc["archived"]=True
        with self.assertRaises(StudioError):
            self.prepare(doc=doc)
        for selected in ([self.cid,self.cid],[],["f"*32]):
            with self.assertRaises(StudioError):
                self.prepare(selected=selected)

    def test_explicit_replacement_and_noop(self):
        doc=ap.candidate_document(self.prepare())
        op=next(deepcopy(o) for o in self.plan["operations"] if o["parameter"]=="scale")
        plan={"schema":1,"operations":[op]}
        with self.assertRaises(StudioError):
            self.prepare(plan,doc=doc)
        op["op"]="replace_envelope"
        with self.assertRaises(StudioError):
            self.prepare(plan,doc=doc)
        op["curve"]["points"][-1]["value"]=60000
        p=self.prepare(plan,doc=doc)
        self.assertIsNotNone(ap.review(p)[0]["before"])
        self.assertEqual(ap.review(p)[0]["after"],op["curve"])
        ctx=ap.provider_context(doc,self.assets,self.selected,frame_ticks=self.frame)
        self.assertEqual(ap.simulate_plan(ctx)["operations"],[])

    def test_native_disabled_and_stale_after_undo(self):
        model=poc["Timeline"](self.doc,self.assets)
        with self.assertRaises(StudioError):
            model.prepare_automation_proposal(self.selected,self.plan)
        model=poc["Timeline"](self.doc,self.assets,automation_enabled=True)
        p=model.prepare_automation_proposal(self.selected,self.plan)
        model.transform(self.cid,dict(scale=50,x=0,y=0,opacity=100))
        model.undo()
        self.assertEqual(model.document,self.doc)
        with self.assertRaises(StudioError):
            model.apply_automation_proposal(self.selected,p,approved=True)


    def test_review_session_refuse_and_apply(self):
        model=poc["Timeline"](self.doc,self.assets,automation_enabled=True)
        session=poc["AutomationReview"]()
        self.assertTrue(session.prepare(model,self.selected,self.assets))
        view=session.view
        self.assertEqual(view["state"],"ready")
        self.assertEqual(len(view["rows"]),2)
        self.assertEqual({row["parameter"] for row in view["rows"]},{"scale","volume"})
        self.assertEqual(model.document,self.doc)
        self.assertTrue(session.reject())
        self.assertFalse(session.reject())
        self.assertEqual(model.revision,0)
        self.assertTrue(session.prepare(model,self.selected,self.assets))
        self.assertTrue(session.accept(model,self.selected))
        self.assertEqual(model.revision,1)
        self.assertEqual(session.view["state"],"accepted")
        with self.assertRaises(StudioError):
            session.accept(model,self.selected)
        model.undo()
        self.assertEqual(model.document,self.doc)

    def test_review_session_stale_and_empty(self):
        model=poc["Timeline"](self.doc,self.assets,automation_enabled=True)
        session=poc["AutomationReview"]()
        self.assertTrue(session.prepare(model,self.selected,self.assets))
        self.assertTrue(session.invalidate(model,[self.cid]))
        self.assertEqual(session.view["state"],"stale")
        self.assertFalse(session.invalidate(model,[self.cid]))
        self.assertTrue(session.prepare(model,self.selected,self.assets))
        model.transform(self.cid,dict(scale=50,x=0,y=0,opacity=100))
        with self.assertRaises(StudioError):
            session.accept(model,self.selected)
        self.assertEqual(session.view["state"],"error")
        self.assertTrue(session.prepare(model,self.selected,self.assets))
        session.accept(model,self.selected)
        before=model.document
        rev=model.revision
        self.assertFalse(session.prepare(model,self.selected,self.assets))
        self.assertEqual(session.view["state"],"empty")
        self.assertEqual(model.document,before)
        self.assertEqual(model.revision,rev)

    def test_review_session_projection_isolated_and_partial_selection(self):
        model=poc["Timeline"](self.doc,self.assets,automation_enabled=True)
        model.set_envelope(self.cid,"scale",{"interpolation":"linear","points":[{"offset":0,"value":35000}]})
        session=poc["AutomationReview"]()
        self.assertTrue(session.prepare(model,self.selected,self.assets))
        view=session.view
        self.assertEqual(view["skipped"],1)
        self.assertEqual(view["rows"][0]["parameter"],"volume")
        self.assertEqual(view["rows"][0]["before"],100)
        self.assertEqual(view["rows"][0]["points"][-1]["value"],70000)
        view["rows"].clear()
        self.assertEqual(len(session.view["rows"]),1)
        self.assertFalse(session.prepare(model,[],self.assets))
        self.assertEqual(session.view["state"],"error")
        self.assertIsNone(session.pending)


    def test_agent_request_and_reply(self):
        import json
        from ai_studio.studio import automation_agent_bridge as ab
        request=ab.build_request(self.doc,self.assets,self.selected,0,"Zoom progressif",frame_ticks=self.frame)
        self.assertIn("Zoom progressif",request.prompt)
        self.assertNotIn("Superposition",request.prompt)
        self.assertNotIn("filename",request.prompt)
        self.assertIn(request.request_id,request.prompt)
        reply=json.dumps({**self.plan,"request_id":request.request_id})
        proposal=ab.prepare_reply(self.doc,self.assets,self.selected,0,request,reply,frame_ticks=self.frame)
        self.assertEqual(ap.review(proposal),ap.review(self.prepare()))
        for invalid in ("", "{}", "Texte libre", reply.replace(request.request_id,"0"*32),
                        reply.replace('"schema": 1','"schema": 1, "schema": 1'),
                        reply.replace('"schema": 1','"schema": NaN'),
                        reply[:-1]+',"approved":true}',"x"*48001):
            with self.subTest(invalid=invalid[:80]),self.assertRaises(StudioError):
                ab.prepare_reply(self.doc,self.assets,self.selected,0,request,invalid,frame_ticks=self.frame)
        with self.assertRaises(StudioError):
            ab.prepare_reply(self.doc,self.assets,self.selected,1,request,reply,frame_ticks=self.frame)
        empty=json.dumps({"schema":1,"request_id":request.request_id,"operations":[]})
        self.assertIsNone(ab.prepare_reply(self.doc,self.assets,self.selected,0,request,empty,frame_ticks=self.frame))

    def test_handoff_general_curve_and_replacement(self):
        import json
        model=poc["Timeline"](self.doc,self.assets,automation_enabled=True)
        old={"interpolation":"hold","points":[{"offset":0,"value":35000},{"offset":2*poc["TICKS"],"value":45000}]}
        model.set_envelope(self.cid,"scale",old)
        session=poc["AutomationReview"]()
        handoff=poc["AgentHandoff"]()
        self.assertTrue(handoff.prepare(model,[self.cid],self.assets,"Remplace la courbe par un Bézier"))
        request=handoff.request
        new={"interpolation":"bezier","points":[
            {"offset":0,"value":35000,"in_value":35000,"out_value":35000,"out_time":0},
            {"offset":2*poc["TICKS"],"value":60000,"in_value":60000,"out_value":60000,"in_time":2000000000}]}
        reply=json.dumps({"schema":1,"request_id":request.request_id,"operations":[
            {"op":"replace_envelope","clip_id":self.cid,"parameter":"scale","curve":new}]})
        before=model.document
        revision=model.revision
        self.assertFalse(handoff.receive(model,[self.cid],self.assets,"non JSON",session))
        self.assertIs(handoff.request,request)
        self.assertTrue(handoff.receive(model,[self.cid],self.assets,reply,session))
        self.assertIsNone(handoff.request)
        self.assertEqual(session.view["source"],"imported")
        self.assertEqual(session.view["replaced"],1)
        self.assertEqual(session.view["rows"][0]["before_curve"],old)
        self.assertEqual(session.view["rows"][0]["curve"],new)
        self.assertEqual(model.document,before)
        self.assertEqual(model.revision,revision)
        self.assertTrue(session.accept(model,[self.cid]))
        self.assertEqual(model.revision,revision+1)
        self.assertEqual(model.document["tracks"][0]["clips"][0]["automation"]["scale"],new)
        model.undo()
        self.assertEqual(model.document,before)

    def test_handoff_stale_and_bounds(self):
        model=poc["Timeline"](self.doc,self.assets,automation_enabled=True)
        handoff=poc["AgentHandoff"]()
        for instruction in ("","x"*1001,"bad\x00"):
            self.assertFalse(handoff.prepare(model,self.selected,self.assets,instruction))
            self.assertIsNone(handoff.request)
        self.assertTrue(handoff.prepare(model,self.selected,self.assets,"Zoom"))
        self.assertTrue(handoff.invalidate(model,[self.cid]))
        self.assertIsNone(handoff.request)


    def test_agent_missing_unused_endpoint_handles_only(self):
        import json
        from ai_studio.studio import automation_agent_bridge as ab
        from ai_studio.studio import automation_curves as ac
        model=poc["Timeline"](self.doc,self.assets,automation_enabled=True)
        session=poc["AutomationReview"]()
        handoff=poc["AgentHandoff"]()
        self.assertTrue(handoff.prepare(model,[self.cid],self.assets,"Zoom doux"))
        request=handoff.request
        duration=2*poc["TICKS"]
        curve={"interpolation":"bezier","points":[
            {"offset":0,"value":35000,"out_value":35000},
            {"offset":duration,"value":60000,"in_value":60000}]}
        payload={"schema":1,"request_id":request.request_id,"operations":[
            {"op":"set_envelope","clip_id":self.cid,"parameter":"scale","curve":curve}]}
        reply=json.dumps(payload)
        # Missing active control points must not be fabricated.
        for point,key in ((0,"out_value"),(1,"in_value")):
            bad=deepcopy(payload)
            del bad["operations"][0]["curve"]["points"][point][key]
            self.assertFalse(handoff.receive(model,[self.cid],self.assets,json.dumps(bad),session,source="server"))
            self.assertIn(key+" manquant",handoff.message)
            self.assertIs(handoff.request,request)
            self.assertIsNone(session.pending)
        # Invalid supplied values, unknown fields and stale IDs remain rejected.
        for key,value in (("in_value",None),("in_value",999999),("surplus",0)):
            bad=deepcopy(payload)
            bad["operations"][0]["curve"]["points"][0][key]=value
            with self.assertRaises(StudioError):
                ab.prepare_reply(self.doc,self.assets,[self.cid],0,request,json.dumps(bad),frame_ticks=self.frame)
        bad=deepcopy(payload)
        bad["request_id"]="f"*32
        self.assertFalse(handoff.receive(model,[self.cid],self.assets,json.dumps(bad),session,source="server"))
        self.assertTrue(handoff.receive(model,[self.cid],self.assets,reply,session,source="server"))
        self.assertEqual(session.view["source"],"server")
        self.assertIn("2 poignée(s)",session.view["message"])
        self.assertEqual(model.document,self.doc)
        self.assertEqual(model.revision,0)
        fixed=session.view["rows"][0]["curve"]
        expected=deepcopy(curve)
        expected["points"][0]["in_value"]=35000
        expected["points"][1]["out_value"]=60000
        self.assertEqual(fixed,expected)
        for t in (0,duration//4,duration//2,3*duration//4,duration):
            self.assertEqual(ac.evaluate(fixed,t),ac.evaluate(curve,t))
        self.assertTrue(session.accept(model,[self.cid]))
        self.assertEqual(model.revision,1)
        model.undo()
        self.assertEqual(model.document,self.doc)
        model.redo()
        self.assertEqual(model.document["tracks"][0]["clips"][0]["automation"]["scale"],fixed)
        self.assertNotIn("in_value",curve["points"][0])
        self.assertNotIn("out_value",curve["points"][1])
