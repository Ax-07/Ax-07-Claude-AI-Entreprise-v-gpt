"""Real HTTP handler with the exact common R05 DB/LLM/process_lock, no paid path."""
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from ai_studio import auth
from ai_studio.config import load_config
from ai_studio.db import DB
from ai_studio.server import make_server
from ai_studio.multimedia.finance import FinanceAdapter
from ai_studio.multimedia.repository import Repository


class RealFinanceHTTP(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cfg=load_config(Path(temp.name))
        self.cfg.data["budget"].update(daily_usd=5,monthly_usd=5,per_task_usd=5)
        self.cfg.data["missions"]["max_usd_per_mission"]=5
        self.db=DB(self.cfg.db_path)
        self.addCleanup(self.db.conn.close)
        self.task=self.db.add_task("Fictional task","creative",objective_id=self.db.add_objective("Fictional mission"))
        self.session=auth.get_key(self.cfg)
        self.repo=Repository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")
        self.start()
        self.guard=patch("ai_studio.multimedia.runway_https._exchange",side_effect=AssertionError("network forbidden"))
        self.guard.start()
        self.addCleanup(self.guard.stop)

    def start(self):
        self.srv=make_server(self.cfg,0)
        self.port=self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever,daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def post(self,path,body,*,session=True,origin=True):
        host=f"127.0.0.1:{self.port}"
        headers={"Host":host,"Content-Type":"application/json","X-AI-Studio":"1"}
        if session: headers["Cookie"]=f"{auth.COOKIE}={self.session}"
        if origin: headers["Origin"]="http://"+host
        con=http.client.HTTPConnection("127.0.0.1",self.port,timeout=10)
        try:
            con.request("POST",path,body=json.dumps(body),headers=headers)
            reply=con.getresponse()
            return reply.status,json.loads(reply.read())
        finally:
            con.close()

    def job(self,key):
        code,row=self.post("/api/creative/jobs",{"provider":"runway","model":"gen4.5","mode":"text_to_video",
            "prompt":"Fictional HTTP","duration":2,"ratio":"16:9","reference_id":None,"request_key":key})
        self.assertEqual(code,200,row)
        return "/api/creative/finance/"+row["id"]+"/",row["id"]

    def test_positive_owner_http_and_reconciliation(self):
        path,jid=self.job("http")
        self.assertEqual(self.post(path+"prepare",{"task_id":self.task},session=False)[0],401)
        self.assertEqual(self.post(path+"prepare",{"task_id":self.task},origin=False)[0],403)
        code,prepared=self.post(path+"prepare",{"task_id":self.task})
        self.assertEqual(code,200,prepared)
        fp=prepared["fingerprint"]
        self.assertEqual(prepared["quote"]["upper_microusd"],240000)
        self.assertEqual(prepared["consent"],"prepared")
        self.assertFalse(prepared["live_enabled"])
        self.assertEqual(self.post(path+"authorize",{"fingerprint":fp,"confirmed":False})[0],409)
        self.assertEqual(self.post(path+"authorize",{"fingerprint":"stale","confirmed":True})[0],409)
        code,authorized=self.post(path+"authorize",{"fingerprint":fp,"confirmed":True})
        self.assertEqual(code,200,authorized)
        self.assertEqual(authorized["consent"],"authorized")
        self.assertEqual(self.post(path+"authorize",{"fingerprint":fp,"confirmed":True})[0],409)
        self.assertEqual(self.post(path+"reserve",{"fingerprint":fp})[0],400)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0],0)
        code,view=self.post(path+"view",{})
        self.assertEqual(code,200,view)
        self.assertEqual(view["fingerprint"],fp)
        self.assertNotIn("owner_proof",json.dumps(view))
        self.assertNotIn(self.session,json.dumps(view))
        # Test-only local reservation via actual R05, not exposed by HTTP.
        adapter=FinanceAdapter(self.cfg,self.db,self.repo)
        adapter.reserve(jid,fp)
        adapter.mark_uncertain(jid,fp)
        self.assertEqual(self.post(path+"reconcile",{"fingerprint":fp,"actual_microusd":120000,"invoice_checked":False})[0],409)
        code,settled=self.post(path+"reconcile",{"fingerprint":fp,"actual_microusd":120000,"invoice_checked":True})
        self.assertEqual(code,200,settled)
        self.assertEqual(settled["financial_state"],"settled")
        self.assertEqual(self.post(path+"reconcile",{"fingerprint":fp,"actual_microusd":120000,"invoice_checked":True})[0],200)
        self.assertEqual(self.post(path+"reconcile",{"fingerprint":fp,"actual_microusd":130000,"invoice_checked":True})[0],409)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0],1)

    def test_revocation_persists_after_http_restart(self):
        path,jid=self.job("revoke")
        code,quote=self.post(path+"prepare",{"task_id":self.task})
        self.assertEqual(code,200,quote)
        fp=quote["fingerprint"]
        self.assertEqual(self.post(path+"authorize",{"fingerprint":fp,"confirmed":True})[0],200)
        self.assertEqual(self.post(path+"revoke",{"fingerprint":fp,"confirmed":True})[1]["consent"],"revoked")
        self.srv.shutdown()
        self.srv.server_close()
        self.start()
        code,state=self.post(path+"view",{})
        self.assertEqual(code,200,state)
        self.assertEqual(state["consent"],"revoked")
        self.assertEqual(self.post(path+"authorize",{"fingerprint":fp,"confirmed":True})[0],409)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0],0)


    def test_http_does_not_recreate_missing_bound_ledger(self):
        path,jid=self.job("missing-ledger")
        code,q=self.post(path+"prepare",{"task_id":self.task})
        self.assertEqual(code,200,q)
        self.db.conn.close()
        saved=self.cfg.db_path.with_name("preserved-studio.db")
        self.cfg.db_path.rename(saved)
        code,body=self.post(path+"view",{})
        self.assertEqual((code,body["error"]),(409,"creative_financial_recovery_required"))
        self.assertFalse(self.cfg.db_path.exists())
        self.assertTrue(saved.exists())
