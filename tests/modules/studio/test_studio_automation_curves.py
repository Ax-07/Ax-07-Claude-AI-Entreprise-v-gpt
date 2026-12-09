"""Contrat candidat v3, sans Qt, MLT, base ni serveur."""
from copy import deepcopy
from fractions import Fraction
import unittest

from ai_studio.studio import automation_curves as ac
from ai_studio.studio.models import TICKS, new_document, validate, StudioError


def curve(*points, interpolation="linear"):
    return {"interpolation":interpolation, "points":[{"offset":t,"value":v} for t,v in points]}


class AutomationTest(unittest.TestCase):
    def setUp(self):
        self.aid, self.cid, self.tid = "1"*32, "2"*32, "3"*32
        self.assets = {self.aid:{"kind":"video","duration_ticks":10*TICKS}}
        self.doc = new_document("Enveloppes")
        self.doc["schema_version"] = 3
        self.doc["asset_ids"] = [self.aid]
        self.doc["tracks"] = [{"id":self.tid,"type":"video","name":"V1","locked":False,
                               "muted":False,"hidden":False,"clips":[
                                   {"id":self.cid,"asset_id":self.aid,"start":2*TICKS,
                                    "source_in":TICKS,"duration":4*TICKS,"effects":{"opacity":70}}]}]
        self.fade = curve((0,0),(2*TICKS,100000),(4*TICKS,0))

    def clip(self, doc):
        return doc["tracks"][0]["clips"][0]

    def test_explicit_v3_gate_and_v2_unchanged(self):
        ac.validate_preview_document(self.doc,self.assets)
        with self.assertRaises(StudioError):
            validate(self.doc,self.assets)
        old = deepcopy(self.doc)
        old["schema_version"] = 2
        validate(old,self.assets)
        self.clip(old)["automation"] = {"opacity":self.fade}
        with self.assertRaises(StudioError):
            validate(old,self.assets)

    def test_add_remove_and_static_fallback(self):
        updated = ac.replace_envelope(self.doc,self.assets,self.cid,"opacity",self.fade)
        self.assertNotIn("automation",self.clip(self.doc))
        self.assertEqual(ac.effective_value(self.clip(updated),"opacity",TICKS),50)
        self.assertEqual(ac.effective_value(self.clip(updated),"scale",TICKS),100)
        self.assertEqual(ac.replace_envelope(updated,self.assets,self.cid,"opacity",None),self.doc)
        self.assertEqual(ac.effective_value(self.clip(self.doc),"opacity",TICKS),70)

    def test_linear_and_hold_exact(self):
        linear = curve((10,0),(13,1000))
        self.assertEqual(ac.evaluate(linear,11),Fraction(1000,3))
        self.assertEqual(ac.evaluate(linear,0),0)
        self.assertEqual(ac.evaluate(linear,100),1000)
        hold = curve((10,0),(13,1000),interpolation="hold")
        self.assertEqual(ac.evaluate(hold,12),0)
        self.assertEqual(ac.evaluate(hold,13),1000)

    def test_bad_values_and_fields(self):
        for bad in (curve(), curve((0,True)), curve((0,100001)), curve((0,1.2)),
                    curve((-1,0)), curve((4*TICKS+1,0)), curve((0,0),(0,1)),
                    curve((2,0),(1,1)), curve((0,0),interpolation="bezier"),
                    curve(*[(i,0) for i in range(ac.MAX_POINTS+1)])):
            with self.subTest(bad=bad), self.assertRaises(StudioError):
                ac.replace_envelope(self.doc,self.assets,self.cid,"opacity",bad)
        for parameter in ("rotation","volume","unknown"):
            with self.assertRaises(StudioError):
                ac.replace_envelope(self.doc,self.assets,self.cid,parameter,self.fade)
        bad = deepcopy(self.doc)
        self.clip(bad)["unexpected"] = True
        with self.assertRaises(StudioError):
            ac.validate_preview_document(bad,self.assets)

    def test_clip_local_move_copy_and_split(self):
        updated = ac.replace_envelope(self.doc,self.assets,self.cid,"opacity",self.fade)
        original = self.clip(updated)
        moved = {**original,"start":10*TICKS}
        self.assertEqual(ac.effective_value(moved,"opacity",TICKS),50)
        copy = deepcopy(original)
        copy["automation"]["opacity"]["points"][0]["value"] = 5
        self.assertEqual(ac.effective_value(original,"opacity",0),0)
        left = ac.reframe_clip_automation(original,{**original,"duration":TICKS})
        right = ac.reframe_clip_automation(original,{**original,"source_in":2*TICKS,
                                                      "start":3*TICKS,"duration":3*TICKS})
        self.assertEqual(ac.effective_value(left,"opacity",TICKS),50)
        self.assertEqual(ac.effective_value(right,"opacity",0),50)
        for t in (0,TICKS,2*TICKS,3*TICKS):
            self.assertEqual(ac.effective_value(right,"opacity",t),
                             ac.effective_value(original,"opacity",t+TICKS))

    def test_trim_extension_and_hold_boundary(self):
        envelopes = {"opacity":curve((1,20000),(3,80000),interpolation="hold")}
        sliced = ac.slice_envelopes(envelopes,4,2,2)["opacity"]
        self.assertEqual(ac.evaluate(sliced,0),20000)
        self.assertEqual(ac.evaluate(sliced,1),80000)
        extended = ac.slice_envelopes(envelopes,4,-2,8)["opacity"]
        self.assertEqual(ac.evaluate(extended,0),20000)
        self.assertEqual(ac.evaluate(extended,8),80000)
        rounded = ac.slice_envelopes({"opacity":curve((0,0),(3,1000))},3,1,2)["opacity"]
        self.assertEqual(ac.evaluate(rounded,0),333)

    def test_locks_and_audio_compatibility(self):
        locked = deepcopy(self.doc)
        locked["tracks"][0]["locked"] = True
        with self.assertRaises(StudioError):
            ac.replace_envelope(locked,self.assets,self.cid,"opacity",self.fade)
        archived = deepcopy(self.doc)
        archived["archived"] = True
        with self.assertRaises(StudioError):
            ac.replace_envelope(archived,self.assets,self.cid,"opacity",self.fade)
        audio = deepcopy(self.doc)
        audio["tracks"][0]["type"] = "audio"
        self.clip(audio).pop("effects")
        assets = {self.aid:{"kind":"audio","duration_ticks":10*TICKS}}
        updated = ac.replace_envelope(audio,assets,self.cid,"gain_db",curve((0,-12000),(TICKS,0)))
        self.assertEqual(ac.effective_value(self.clip(updated),"gain_db",TICKS//2),-6)
        with self.assertRaises(StudioError):
            ac.replace_envelope(audio,assets,self.cid,"opacity",self.fade)

    def test_global_point_budget(self):
        doc = deepcopy(self.doc)
        template = self.clip(doc)
        for i in range(9):
            c = deepcopy(template)
            c["id"] = f"{100+i:032x}"
            c["automation"] = {"opacity":curve(*[(j,0) for j in range(ac.MAX_POINTS)])}
            if i == 0:
                doc["tracks"][0]["clips"] = []
            doc["tracks"][0]["clips"].append(c)
        with self.assertRaisesRegex(StudioError,"Trop de points"):
            ac.validate_preview_document(doc,self.assets)


    def test_overwrite_residuals_follow_source_time(self):
        updated = ac.replace_envelope(self.doc,self.assets,self.cid,"opacity",self.fade)
        original = self.clip(updated)
        left = ac.reframe_clip_automation(original,{**original,"duration":TICKS})
        right = ac.reframe_clip_automation(original,{**original,"source_in":4*TICKS,
                                                      "start":5*TICKS,"duration":TICKS})
        self.assertEqual(ac.effective_value(left,"opacity",TICKS),50)
        self.assertEqual(ac.effective_value(right,"opacity",0),50)
        self.assertEqual(ac.effective_value(right,"opacity",TICKS//2),25)
        self.assertEqual(ac.effective_value(right,"opacity",TICKS),0)

    def test_text_and_wrong_schema_rejected(self):
        bad = deepcopy(self.doc)
        bad["schema_version"] = 2
        with self.assertRaises(StudioError):
            ac.validate_preview_document(bad,self.assets)
        bad = deepcopy(self.doc)
        bad["tracks"][0]["type"] = "text"
        c = self.clip(bad)
        c.pop("effects")
        c.update(asset_id=None,source_in=0,text="Titre",automation={"opacity":self.fade})
        with self.assertRaises(StudioError):
            ac.validate_preview_document(bad,self.assets)


    def test_bezier_exact_evaluation_and_validation(self):
        points=[{"offset":0,"value":0,"in_value":0,"out_value":0},
                {"offset":4*TICKS,"value":100000,"in_value":100000,"out_value":100000}]
        fx={"interpolation":"bezier","points":points}
        doc=ac.replace_envelope(self.doc,self.assets,self.cid,"opacity",fx)
        self.assertEqual(ac.effective_value(self.clip(doc),"opacity",TICKS),Fraction(125,8))
        self.assertEqual(ac.evaluate(fx,2*TICKS),50000)
        for key,value in (("out_value",100001),("in_value",True)):
            bad=deepcopy(fx)
            bad["points"][0][key]=value
            with self.assertRaises(StudioError):
                ac.replace_envelope(self.doc,self.assets,self.cid,"opacity",bad)

    def test_bezier_subdivision_and_extension(self):
        fx={"interpolation":"bezier","points":[
            {"offset":0,"value":10000,"in_value":10000,"out_value":90000},
            {"offset":4*TICKS,"value":80000,"in_value":20000,"out_value":80000}]}
        for start,duration in ((TICKS,2*TICKS),(-TICKS,6*TICKS),(0,TICKS),(3*TICKS,2*TICKS)):
            sliced=ac.slice_envelopes({"opacity":fx},4*TICKS,start,duration)["opacity"]
            for t in range(0,duration+1,TICKS//20):
                self.assertLessEqual(abs(ac.evaluate(sliced,t)-ac.evaluate(fx,t+start)),1)
        self.assertEqual(fx["points"][0]["out_value"],90000)


    def test_mixed_segments_evaluation_and_slice(self):
        points=[{"offset":i*TICKS,"value":v,"in_value":v,"out_value":v,"segment":mode}
                for i,(v,mode) in enumerate(((0,"linear"),(60000,"hold"),(20000,"bezier"),(100000,"linear")))]
        fx={"interpolation":"mixed","points":points}
        doc=ac.replace_envelope(self.doc,self.assets,self.cid,"opacity",fx)
        self.assertEqual(ac.effective_value(self.clip(doc),"opacity",TICKS//2),30)
        self.assertEqual(ac.evaluate(fx,2*TICKS-1),60000)
        self.assertEqual(ac.evaluate(fx,2*TICKS),20000)
        self.assertEqual(ac.evaluate(fx,2*TICKS+TICKS//4),32500)
        for start,duration in ((TICKS//2,2*TICKS),(TICKS+1,TICKS-1),(2*TICKS,TICKS),(-TICKS,5*TICKS)):
            sliced=ac.slice_envelopes({"opacity":fx},4*TICKS,start,duration)["opacity"]
            offsets=set(range(0,duration+1,TICKS//40))|{duration}
            offsets|={p["offset"]-start for p in points if 0<=p["offset"]-start<=duration}
            for offset in offsets:
                self.assertLessEqual(abs(ac.evaluate(sliced,offset)-ac.evaluate(fx,start+offset)),1)
        bad=deepcopy(fx)
        bad["points"][0]["segment"]="mixed"
        with self.assertRaises(StudioError):
            ac.replace_envelope(self.doc,self.assets,self.cid,"opacity",bad)
        bad=deepcopy(fx)
        del bad["points"][1]["out_value"]
        with self.assertRaises(StudioError):
            ac.replace_envelope(self.doc,self.assets,self.cid,"opacity",bad)


    def test_free_bezier_inverts_time_and_rejects_crossing(self):
        # x1=0, x2=0.5 ; t=0.5 -> x=0.3125, y=0.5.
        fx={"interpolation":"bezier","points":[
            {"offset":0,"value":0,"in_value":0,"out_value":0,"out_time":0},
            {"offset":4*TICKS,"value":100000,"in_value":100000,"out_value":100000,
             "in_time":ac.HANDLE_UNIT//2}]}
        ac.replace_envelope(self.doc,self.assets,self.cid,"opacity",fx)
        self.assertAlmostEqual(ac.evaluate(fx,5*TICKS//4),50000,places=7)
        self.assertNotAlmostEqual(ac.evaluate(fx,2*TICKS),50000)
        for value in (ac.HANDLE_UNIT,-1,True):
            bad=deepcopy(fx)
            bad["points"][0]["out_time"]=value
            with self.assertRaises(StudioError):
                ac.replace_envelope(self.doc,self.assets,self.cid,"opacity",bad)

    def test_free_bezier_subdivision_and_extension(self):
        fx={"interpolation":"bezier","points":[
            {"offset":0,"value":10000,"in_value":10000,"out_value":90000,"out_time":0},
            {"offset":4*TICKS,"value":80000,"in_value":20000,"out_value":80000,
             "in_time":ac.HANDLE_UNIT//2}]}
        for start,duration in ((TICKS,2*TICKS),(-TICKS,6*TICKS),(0,TICKS),(3*TICKS,2*TICKS)):
            sliced=ac.slice_envelopes({"opacity":fx},4*TICKS,start,duration)["opacity"]
            for t in range(0,duration+1,TICKS//40):
                self.assertLessEqual(abs(ac.evaluate(sliced,t)-ac.evaluate(fx,t+start)),1.1)

    def test_free_bezier_mixed_slice(self):
        points=[{"offset":i*TICKS,"value":v,"in_value":v,"out_value":v,"segment":mode}
                for i,(v,mode) in enumerate(((0,"linear"),(60000,"hold"),(20000,"bezier"),(100000,"linear")))]
        points[2]["out_time"]=0
        points[3]["in_time"]=ac.HANDLE_UNIT//2
        fx={"interpolation":"mixed","points":points}
        sliced=ac.slice_envelopes({"opacity":fx},4*TICKS,TICKS//2,2*TICKS+TICKS//4)["opacity"]
        for offset in range(0,2*TICKS+TICKS//4+1,TICKS//40):
            self.assertLessEqual(abs(ac.evaluate(sliced,offset)-ac.evaluate(fx,offset+TICKS//2)),1.1)
