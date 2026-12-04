"""Préparation de clients natifs avec identifiants fictifs ; aucun réseau."""
import os
from unittest.mock import patch

from ai_studio.config import DEFAULTS
from ai_studio.llm import AnthropicClient, OpenAIClient, models_for
from ai_studio.isolated_provider import prepare_provider_batch
from test_core import Base


class IsolatedProviderTest(Base):
    def setUp(self):
        super().setUp()
        env=patch.dict(os.environ, {"ANTHROPIC_API_KEY":"fictif-anthropic",
                                   "OPENAI_API_KEY":"fictif-openai",
                                   "OPENAI_BASE_URL":"https://example.invalid/v1"}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        self.cfg.data["provider"]="anthropic"
        self.cfg.data["runtime"].update(isolated_documents_enabled=True,
                                        parallel_documents_enabled=True,
                                        parallel_provider_clients_enabled=True,
                                        selected_text_enabled=False)
        self.send=patch("ai_studio.llm._http_post_json",side_effect=AssertionError("Transport interdit")).start()
        self.addCleanup(patch.stopall)

    def test_explicit_opt_in_and_individual_mode(self):
        self.assertIs(DEFAULTS["runtime"]["parallel_provider_clients_enabled"],False)
        historical=AnthropicClient()
        for flag in ("isolated_documents_enabled","parallel_documents_enabled","parallel_provider_clients_enabled"):
            self.cfg.data["runtime"][flag]=False
            with self.assertRaises(ValueError):
                prepare_provider_batch(self.cfg,historical)
            self.cfg.data["runtime"][flag]=True
        self.cfg.data["runtime"]["selected_text_enabled"]=True
        with self.assertRaises(ValueError):
            prepare_provider_batch(self.cfg,historical)
        self.send.assert_not_called()

    def test_distinct_anthropic_clients_and_no_transport(self):
        historical=AnthropicClient()
        snapshot, (a,b)=prepare_provider_batch(self.cfg,historical)
        self.assertIsNot(a,b)
        self.assertIsNot(a,historical)
        self.assertIsNot(b,historical)
        self.assertEqual(a.api_key,b.api_key)
        self.assertIsNone(a.transport)
        self.assertEqual(snapshot["provider"],"anthropic")
        self.send.assert_not_called()

    def test_openai_mutable_reasoning_is_not_shared(self):
        self.cfg.data["provider"]="openai"
        historical=OpenAIClient(reasoning_effort=self.cfg.get("openai","reasoning_effort",default="none"))
        snapshot,(a,b)=prepare_provider_batch(self.cfg,historical)
        old=b.reasoning_effort
        self.assertEqual(a.url,historical.url)
        a.reasoning_effort=None
        self.assertEqual(b.reasoning_effort,old)
        self.assertEqual(historical.reasoning_effort,old)
        self.send.assert_not_called()

    def test_snapshot_does_not_follow_later_config_changes(self):
        snapshot,_=prepare_provider_batch(self.cfg,AnthropicClient())
        model=models_for(snapshot)["default"]
        price=snapshot["prices"][model]["input"]
        self.cfg.data["prices"][model]["input"]=price+100
        self.cfg.data["provider"]="openai"
        self.assertEqual(snapshot["prices"][model]["input"],price)
        self.assertEqual(snapshot["provider"],"anthropic")
        self.assertEqual(models_for(snapshot)["default"],model)
        self.assertEqual(snapshot.db_path,self.cfg.db_path)
        self.send.assert_not_called()

    def test_unknown_auto_mismatch_and_injected_transport_refused(self):
        for provider in ("auto","inconnu","openai"):
            self.cfg.data["provider"]=provider
            with self.assertRaises(ValueError):
                prepare_provider_batch(self.cfg,AnthropicClient())
        self.cfg.data["provider"]="anthropic"
        with self.assertRaises(ValueError):
            prepare_provider_batch(self.cfg,AnthropicClient(transport=lambda *args: {}))
        self.send.assert_not_called()

    def test_missing_unknown_or_invalid_price_refused(self):
        model=models_for(self.cfg)["default"]
        old=self.cfg.data["prices"][model]
        for price in (None, {}, {"input":0,"output":1}, {"input":True,"output":1},
                      {"input":float("nan"),"output":1}, {"input":1,"output":1,"long_threshold":100}):
            self.cfg.data["prices"][model]=price
            with self.assertRaises(ValueError):
                prepare_provider_batch(self.cfg,AnthropicClient())
        self.cfg.data["prices"][model]=old
        self.cfg.data["models"]["anthropic"]["default"]="fictif-sans-tarif"
        with self.assertRaises(ValueError):
            prepare_provider_batch(self.cfg,AnthropicClient())
        self.send.assert_not_called()

    def test_credential_timeout_or_endpoint_divergence_refused(self):
        historical=AnthropicClient()
        with patch.dict(os.environ,{"ANTHROPIC_API_KEY":"autre-fictif"}):
            with self.assertRaises(ValueError):
                prepare_provider_batch(self.cfg,historical)
        with self.assertRaises(ValueError):
            prepare_provider_batch(self.cfg,AnthropicClient(timeout=historical.timeout+1))
        self.cfg.data["provider"]="openai"
        historical=OpenAIClient()
        with patch.dict(os.environ,{"OPENAI_BASE_URL":"https://other.invalid/v1"}):
            with self.assertRaises(ValueError):
                prepare_provider_batch(self.cfg,historical)
        self.send.assert_not_called()

    def native_tasks(self):
        from ai_studio import missions
        oid=self.db.add_objective("Lot natif fictif")
        pm=missions.assign_pm(self.db,"objectif",oid)
        self.db.set_task(pm,status="done",outcome="completed")
        ids=[self.db.add_task("Document fictif",agent,objective_id=oid,
                              created_by="chef_projet",execution_scope="isolated_document")
             for agent in ("recherche","atelier")]
        self.cfg.data["runtime"].update(max_tasks_per_cycle=2,max_output_tokens=1024)
        return ids

    def native_cycle(self, historical=None, factory=None):
        from ai_studio.orchestrator import Studio
        studio=Studio(self.cfg,self.db,historical or AnthropicClient(),isolated_worker_factory=factory)
        with patch.object(studio,"schedule_reviews",return_value=0):
            return studio.cycle()

    def test_native_cycle_uses_real_adapters_with_fake_transport_and_reservations(self):
        import re
        from threading import Barrier, Lock
        from ai_studio.db import DB
        from ai_studio.parallel_incident import KEY
        from ai_studio.workspace_io import isolated_root
        from test_core import tu
        ids=self.native_tasks()
        both=Barrier(2,timeout=30)
        lock=Lock()
        seen=[]
        def fake_send(url,body,headers,timeout):
            root=re.search(r"travaux-isoles/tache-[0-9]+",body["system"][0]["text"]).group()
            tid=int(root.rsplit("-",1)[1])
            db=DB(self.cfg.db_path)
            try:
                self.assertTrue(db.kv_get(KEY))
                self.assertTrue(db.one("SELECT 1 FROM budget_operations WHERE task_id=? AND state='active'",(tid,)))
            finally:
                db.conn.close()
            with lock:
                seen.append(tid)
            both.wait()
            rel=root+"/note.md"
            return {"content":[tu("write_file",{"path":rel,"content":"Fictif"}),
                                tu("complete_task",{"result":"Fictif","deliverables":[rel]})],
                    "stop_reason":"tool_use","usage":{"input_tokens":100,"output_tokens":50}}
        self.send.side_effect=fake_send
        stats=self.native_cycle()
        self.assertIsNone(stats["error"],stats)
        self.assertEqual(stats["ran"],2)
        self.assertCountEqual(seen,ids)
        self.assertIsNone(self.db.kv_get(KEY))
        for tid in ids:
            self.assertEqual(self.db.task(tid)["outcome"],"completed")
            self.assertTrue((self.cfg.workspace/isolated_root(tid)/"note.md").is_file())
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_reservations")[0],0)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations WHERE state='settled'")[0],2)

    def test_native_single_uses_isolated_client_and_reservation(self):
        import json
        import re
        from ai_studio.db import DB
        from ai_studio.parallel_incident import KEY
        from test_core import tu
        a,b=self.native_tasks()
        self.db.set_task(b,status="blocked")
        # Un seul créneau : le suivi PM créé par wake_pm doit rester en attente.
        self.cfg.data["runtime"]["max_tasks_per_cycle"]=1
        def fake_send(url,body,headers,timeout):
            root=re.search(r"travaux-isoles/tache-[0-9]+",body["system"][0]["text"]).group()
            self.assertEqual(root,f"travaux-isoles/tache-{a}")
            db=DB(self.cfg.db_path)
            try:
                marker=json.loads(db.kv_get(KEY))
                self.assertEqual(marker["version"],2)
                self.assertEqual([t["id"] for t in marker["tasks"]],[a])
                self.assertTrue(db.one("SELECT 1 FROM budget_operations WHERE task_id=? AND state='active'",(a,)))
            finally:
                db.conn.close()
            rel=root+"/note.md"
            return {"content":[tu("write_file",{"path":rel,"content":"Fictif"}),
                                tu("complete_task",{"result":"Fictif","deliverables":[rel]})],
                    "stop_reason":"tool_use","usage":{"input_tokens":100,"output_tokens":50}}
        self.send.side_effect=fake_send
        historical=AnthropicClient()
        with patch.object(historical,"complete",side_effect=AssertionError("Client historique interdit")) as legacy:
            stats=self.native_cycle(historical)
            legacy.assert_not_called()
        self.assertIsNone(stats["error"],stats)
        self.assertEqual(stats["ran"],1)
        self.send.assert_called_once()
        pm=self.db.one("SELECT status,attempts FROM tasks WHERE agent='chef_projet' AND status='pending' AND objective_id=?",
                       (self.db.task(a)["objective_id"],))
        self.assertIsNotNone(pm)
        self.assertEqual(pm["attempts"],0)
        self.assertEqual(self.db.task(a)["outcome"],"completed")
        self.assertEqual(self.db.task(b)["attempts"],0)
        self.assertTrue((self.cfg.workspace/f"travaux-isoles/tache-{a}/note.md").is_file())
        self.assertIsNone(self.db.kv_get(KEY))
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_reservations")[0],0)

    def test_native_mixed_factory_or_disabled_flag_refused(self):
        a,b=self.native_tasks()
        self.assertIsNotNone(self.native_cycle(factory=lambda tid:self.fail("Injection interdite"))["error"])
        self.cfg.data["runtime"]["parallel_documents_enabled"]=False
        self.assertIsNotNone(self.native_cycle()["error"])
        self.assertTrue(all(self.db.task(tid)["attempts"]==0 for tid in (a,b)))
        self.send.assert_not_called()

    def test_native_missing_price_stops_durably_before_claim(self):
        from ai_studio.parallel_incident import KEY
        ids=self.native_tasks()
        self.cfg.data["prices"].pop(models_for(self.cfg)["default"])
        self.assertIsNotNone(self.native_cycle()["error"])
        self.assertTrue(self.db.kv_get(KEY))
        self.assertTrue(all(self.db.task(tid)["attempts"]==0 for tid in ids))
        self.send.assert_not_called()

    def test_native_unresolved_finance_refuses_before_claim(self):
        from ai_studio.parallel_incident import KEY
        ids=self.native_tasks()
        self.db.run("INSERT INTO budget_operations(reservation_id,agent,task_id,model,reserved_usd,state,updated_at) "
                    "VALUES (99,'atelier',?,'fictif',0.001,'uncertain','2026-01-01')",(ids[0],))
        self.assertIsNotNone(self.native_cycle()["error"])
        self.assertTrue(self.db.kv_get(KEY))
        self.assertTrue(all(self.db.task(tid)["attempts"]==0 for tid in ids))
        self.send.assert_not_called()

    def test_snapshot_change_stops_new_reservation(self):
        from ai_studio.isolated_provider import ensure_batch_config
        from ai_studio.parallel_documents import BatchControl
        snapshot,_=prepare_provider_batch(self.cfg,AnthropicClient())
        batch=BatchControl(lambda:ensure_batch_config(self.cfg,snapshot))
        self.cfg.data["budget"]["daily_usd"]=0.01
        with patch.object(self.guard,"reserve") as reserve:
            with self.assertRaises(RuntimeError):
                batch.reserve(self.guard)
            self.assertIsNone(batch.reserve(self.guard))
            reserve.assert_not_called()
        self.send.assert_not_called()

    def test_native_requires_explicit_positive_financial_caps(self):
        historical=AnthropicClient()
        for section,key in (("budget","daily_usd"),("budget","monthly_usd"),
                            ("budget","per_task_usd"),("missions","max_usd_per_mission")):
            old=self.cfg.data[section][key]
            self.cfg.data[section][key]=0
            with self.assertRaises(ValueError):
                prepare_provider_batch(self.cfg,historical)
            self.cfg.data[section][key]=old
        self.send.assert_not_called()



    def test_native_single_one_slot_no_second_claim(self):
        from ai_studio.parallel_incident import KEY
        from test_core import tu
        a,b=self.native_tasks()
        self.cfg.data["runtime"]["max_tasks_per_cycle"]=1
        self.send.side_effect=None
        self.send.return_value={"content":[tu("complete_task",{"result":"Brouillon","outcome":"partial"})],
                                "stop_reason":"tool_use","usage":{"input_tokens":100,"output_tokens":50}}
        stats=self.native_cycle()
        self.assertIsNotNone(stats["error"])
        self.assertEqual(self.db.task(a)["attempts"],1)
        self.assertEqual(self.db.task(b)["attempts"],0)
        self.assertTrue(self.db.kv_get(KEY))
        self.send.assert_called_once()

    def _repair_candidate_fixture(self, reason="explicit_partial"):
        from ai_studio.parallel_incident import begin_batch
        from ai_studio.isolated_evidence import capture, finish_partial, finish_with_manifest
        a,b=self.native_tasks()
        self.db.run("UPDATE tasks SET description=? WHERE id=?",("Note fictive, faits complets.",a))
        oid=self.db.task(a)["objective_id"]
        begin_batch(self.db,[self.db.task(a),self.db.task(b)])
        for tid in (a,b):
            self.assertIsNotNone(self.db.claim_task(tid,0))
        self.assertTrue(finish_partial(self.db,a,oid,1,"Brouillon",0,reason=reason))
        rel=f"travaux-isoles/tache-{b}/note.md"
        path=self.cfg.workspace/rel
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text("Document fictif",encoding="utf-8")
        manifest=capture(self.cfg,self.db,b,oid,[rel])
        finish_with_manifest(self.cfg,self.db,b,oid,1,manifest,"Document fictif",0)
        return a,b,oid,path

    def test_repair_candidate_is_read_only_and_preserves_stop(self):
        from ai_studio.parallel_incident import KEY, inspect_repair_candidate, inspect_incident
        from ai_studio import missions
        a,b,oid,path=self._repair_candidate_fixture()
        before=[tuple(r) for r in self.db.q("SELECT * FROM tasks ORDER BY id")]
        kv=[tuple(r) for r in self.db.q("SELECT * FROM kv ORDER BY k")]
        diagnostic=inspect_incident(self.cfg,self.db)
        plan=inspect_repair_candidate(self.cfg,self.db)
        self.assertTrue(plan["eligible"],plan)
        self.assertEqual(plan["incident_digest"],diagnostic["digest"])
        self.assertEqual(plan["candidate"],{"task_id":a,"attempt":1,"objective_id":oid,
                                           "agent":"recherche","execution_scope":"isolated_document"})
        self.assertEqual([tuple(r) for r in self.db.q("SELECT * FROM tasks ORDER BY id")],before)
        self.assertEqual([tuple(r) for r in self.db.q("SELECT * FROM kv ORDER BY k")],kv)
        self.assertTrue(self.db.kv_get(KEY))
        self.assertIn("refusée",missions.verify(self.cfg,self.db,"objectif",oid,"ok"))
        self.assertIsNotNone(self.native_cycle()["error"])
        self.send.assert_not_called()

    def test_repair_candidate_refuses_budget_and_historical_unknown(self):
        from ai_studio.parallel_incident import inspect_repair_candidate
        from ai_studio.isolated_evidence import partial_key
        a,b,oid,path=self._repair_candidate_fixture("task_budget")
        self.assertFalse(inspect_repair_candidate(self.cfg,self.db)["eligible"])
        self.db.run("DELETE FROM kv WHERE k=?",(partial_key(a,1),))
        result=inspect_repair_candidate(self.cfg,self.db)
        self.assertFalse(result["eligible"])
        self.assertIsNone(result["candidate"])
        self.send.assert_not_called()

    def test_repair_candidate_refuses_modified_sibling_proof(self):
        from ai_studio.parallel_incident import inspect_repair_candidate
        a,b,oid,path=self._repair_candidate_fixture()
        path.write_text("Contenu modifié",encoding="utf-8")
        result=inspect_repair_candidate(self.cfg,self.db)
        self.assertFalse(result["eligible"],result)
        self.assertTrue(any("non vérifiable" in reason for reason in result["reasons"]))
        self.send.assert_not_called()

    def test_repair_candidate_refuses_dependency(self):
        from ai_studio.parallel_incident import inspect_repair_candidate
        a,b,oid,path=self._repair_candidate_fixture()
        self.db.add_task("Suite fictive","atelier",objective_id=oid,created_by="chef_projet",depends_on=[a])
        result=inspect_repair_candidate(self.cfg,self.db)
        self.assertFalse(result["eligible"],result)
        self.assertTrue(any("Dépendance" in reason for reason in result["reasons"]))
        self.send.assert_not_called()

    def test_prepare_repair_creates_one_blocked_task_without_replaying(self):
        from ai_studio.parallel_incident import KEY, inspect_repair_candidate, prepare_repair, repair_key
        from ai_studio.db import DB
        from ai_studio import missions
        import json
        a,b,oid,path=self._repair_candidate_fixture()
        original=dict(self.db.task(a))
        sibling=dict(self.db.task(b))
        marker=self.db.kv_get(KEY)
        plan=inspect_repair_candidate(self.cfg,self.db)
        receipt=prepare_repair(self.cfg,self.db,plan["incident_digest"])
        tid=receipt["replacement_task_id"]
        row=self.db.task(tid)
        self.assertEqual((row["status"],row["attempts"],row["outcome"],row["cost_usd"]),
                         ("blocked",0,None,0))
        self.assertIsNone(row["result"])
        self.assertEqual((row["description"],row["agent"],row["objective_id"],row["execution_scope"]),
                         (original["description"],original["agent"],oid,"isolated_document"))
        self.assertEqual(dict(self.db.task(a)),original)
        self.assertEqual(dict(self.db.task(b)),sibling)
        self.assertEqual(self.db.kv_get(KEY),marker)
        self.assertIsNone(self.db.claim_task(tid,0))
        self.assertIn("refusée",missions.verify(self.cfg,self.db,"objectif",oid,"ok"))
        other=DB(self.cfg.db_path)
        try:
            self.assertEqual(json.loads(other.kv_get(repair_key(oid))),receipt)
            self.assertFalse(inspect_repair_candidate(self.cfg,other)["eligible"])
            with self.assertRaises(ValueError):
                prepare_repair(self.cfg,other,plan["incident_digest"])
        finally:
            other.conn.close()
        self.assertIsNotNone(self.native_cycle()["error"])
        self.send.assert_not_called()

    def test_prepare_repair_refuses_stale_digest_without_creation(self):
        from ai_studio.parallel_incident import prepare_repair, repair_key
        a,b,oid,path=self._repair_candidate_fixture()
        count=self.db.one("SELECT COUNT(*) FROM tasks")[0]
        with self.assertRaises(ValueError):
            prepare_repair(self.cfg,self.db,"0"*64)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM tasks")[0],count)
        self.assertIsNone(self.db.kv_get(repair_key(oid)))
        self.send.assert_not_called()

    def test_prepare_repair_rolls_back_task_if_receipt_insert_fails(self):
        import sqlite3
        from ai_studio.parallel_incident import KEY, inspect_repair_candidate, prepare_repair, repair_key
        a,b,oid,path=self._repair_candidate_fixture()
        before=[tuple(r) for r in self.db.q("SELECT * FROM tasks ORDER BY id")]
        marker=self.db.kv_get(KEY)
        plan=inspect_repair_candidate(self.cfg,self.db)
        self.db.run("CREATE TRIGGER repair_failure BEFORE INSERT ON kv "
                    "WHEN NEW.k LIKE 'isolated_repair:v1:%' BEGIN SELECT RAISE(ABORT,'fictif'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            prepare_repair(self.cfg,self.db,plan["incident_digest"])
        self.assertEqual([tuple(r) for r in self.db.q("SELECT * FROM tasks ORDER BY id")],before)
        self.assertIsNone(self.db.kv_get(repair_key(oid)))
        self.assertEqual(self.db.kv_get(KEY),marker)
        self.assertFalse(self.db.conn.in_transaction)
        self.send.assert_not_called()

    def test_repair_authorization_opt_in_and_residual_budget(self):
        from ai_studio.parallel_incident import KEY, _digest, inspect_repair_candidate, prepare_repair, authorize_repair
        a,b,oid,path=self._repair_candidate_fixture()
        self.cfg.data["budget"].update(per_task_usd=0.15,daily_usd=2,monthly_usd=20)
        self.cfg.data["missions"]["max_usd_per_mission"]=3
        self.db.add_cost("recherche",a,"fictif",0,0,0,0.04)
        self.db.set_task(a,cost_usd=0.04)
        receipt=prepare_repair(self.cfg,self.db,inspect_repair_candidate(self.cfg,self.db)["incident_digest"])
        from ai_studio.llm import BudgetGuard
        expected=min(left for left,_ in BudgetGuard(self.cfg,self.db)._limits(a))
        self.assertEqual(receipt["prepared_limit_micros"],expected)
        marker=self.db.kv_get(KEY)
        with self.assertRaisesRegex(ValueError,"désactivée"):
            authorize_repair(self.cfg,self.db,oid,_digest(receipt))
        self.cfg.data["runtime"]["isolated_repair_enabled"]=True
        self.cfg.data["budget"]["per_task_usd"]=0.3
        authorized=authorize_repair(self.cfg,self.db,oid,_digest(receipt))
        self.assertEqual(authorized["authorized_limit_micros"],expected)
        self.assertEqual(authorized["state"],"authorized")
        row=self.db.task(receipt["replacement_task_id"])
        self.assertEqual((row["status"],row["attempts"],row["cost_usd"]),("blocked",0,0))
        self.assertIsNone(self.db.claim_task(row["id"],0))
        self.assertEqual(self.db.kv_get(KEY),marker)
        with self.assertRaises(ValueError):
            authorize_repair(self.cfg,self.db,oid,_digest(receipt))
        self.assertIsNotNone(self.native_cycle()["error"])
        self.send.assert_not_called()

    def test_repair_authorization_refuses_exhausted_budget_and_stale_receipt(self):
        from ai_studio.parallel_incident import _digest, inspect_repair_candidate, prepare_repair, authorize_repair, repair_key
        a,b,oid,path=self._repair_candidate_fixture()
        receipt=prepare_repair(self.cfg,self.db,inspect_repair_candidate(self.cfg,self.db)["incident_digest"])
        self.cfg.data["runtime"]["isolated_repair_enabled"]=True
        raw=self.db.kv_get(repair_key(oid))
        with self.assertRaises(ValueError):
            authorize_repair(self.cfg,self.db,oid,"0"*64)
        self.db.add_cost("recherche",a,"fictif",0,0,0,self.cfg["budget"]["daily_usd"])
        with self.assertRaisesRegex(ValueError,"reliquat"):
            authorize_repair(self.cfg,self.db,oid,_digest(receipt))
        self.assertEqual(self.db.kv_get(repair_key(oid)),raw)
        self.send.assert_not_called()

    def test_repair_authorization_refuses_changed_replacement_or_sibling(self):
        from ai_studio.parallel_incident import _digest, inspect_repair_candidate, prepare_repair, authorize_repair
        a,b,oid,path=self._repair_candidate_fixture()
        receipt=prepare_repair(self.cfg,self.db,inspect_repair_candidate(self.cfg,self.db)["incident_digest"])
        self.cfg.data["runtime"]["isolated_repair_enabled"]=True
        path.write_text("Modifié",encoding="utf-8")
        with self.assertRaises(ValueError):
            authorize_repair(self.cfg,self.db,oid,_digest(receipt))
        path.write_text("Document fictif",encoding="utf-8")
        self.db.run("UPDATE tasks SET description='Autre consigne' WHERE id=?",(receipt["replacement_task_id"],))
        with self.assertRaisesRegex(ValueError,"Identité"):
            authorize_repair(self.cfg,self.db,oid,_digest(receipt))
        self.send.assert_not_called()

    def _authorized_repair_budget_fixture(self):
        from ai_studio.parallel_incident import _digest, inspect_repair_candidate, prepare_repair, authorize_repair
        a,b,oid,path=self._repair_candidate_fixture()
        self.cfg.data["budget"].update(per_task_usd=0.15,daily_usd=2,monthly_usd=20)
        self.cfg.data["missions"]["max_usd_per_mission"]=3
        self.db.add_cost("recherche",a,"fictif",0,0,0,0.04)
        self.db.set_task(a,cost_usd=0.04)
        receipt=prepare_repair(self.cfg,self.db,inspect_repair_candidate(self.cfg,self.db)["incident_digest"])
        self.cfg.data["runtime"]["isolated_repair_enabled"]=True
        authorized=authorize_repair(self.cfg,self.db,oid,_digest(receipt))
        return a,oid,authorized

    def test_repair_budget_limit_tracks_costs_and_configuration(self):
        from ai_studio.llm import BudgetGuard, _micros, ROUND_FLOOR
        from ai_studio.db import DB
        a,oid,authorized=self._authorized_repair_budget_fixture()
        tid=authorized["replacement_task_id"]
        limit=authorized["authorized_limit_micros"]
        self.assertGreater(limit,0)
        self.db.add_cost("recherche",tid,"fictif",0,0,0,0.01)
        other=DB(self.cfg.db_path)
        try:
            guard=BudgetGuard(self.cfg,other)
            def remaining():
                return next(left for left,reason in guard._limits(tid) if reason=="Plafond correctif estimé atteint")
            self.assertEqual(remaining(),limit-10000)
            self.cfg.data["budget"]["per_task_usd"]=0.3
            self.assertEqual(remaining(),limit-10000)
            self.cfg.data["budget"]["per_task_usd"]=0.045
            expected=min(limit,_micros(guard._task_cap(a),ROUND_FLOOR)-40000)-10000
            self.assertEqual(remaining(),expected)
            self.cfg.data["runtime"]["isolated_repair_enabled"]=False
            self.assertLessEqual(remaining(),0)
        finally:
            other.conn.close()
        self.send.assert_not_called()

    def test_repair_authorization_cannot_reserve_even_after_incident_resolution(self):
        from ai_studio.llm import BudgetGuard, BudgetExceeded
        from ai_studio.parallel_incident import inspect_incident, resolve_incident
        a,oid,authorized=self._authorized_repair_budget_fixture()
        tid=authorized["replacement_task_id"]
        incident=inspect_incident(self.cfg,self.db)
        resolve_incident(self.cfg,self.db,{"confirm":True,"digest":incident["digest"],
                                            "note":"Essai fictif, aucune correction lancée."})
        guard=BudgetGuard(self.cfg,self.db)
        model=models_for(self.cfg)["default"]
        with self.assertRaisesRegex(BudgetExceeded,"non admise"):
            guard.reserve("recherche",tid,model,"Fictif",[],[],1024)
        with self.assertRaisesRegex(BudgetExceeded,"non admise"):
            guard.reserve_fixed("recherche",tid,"fictif",0.001)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_reservations")[0],0)
        self.send.assert_not_called()

    def test_repair_financial_link_fails_closed_if_receipt_or_binding_changed(self):
        import json
        from ai_studio.llm import BudgetGuard, BudgetExceeded
        from ai_studio.parallel_incident import repair_key, repair_task_key
        a,oid,authorized=self._authorized_repair_budget_fixture()
        tid=authorized["replacement_task_id"]
        guard=BudgetGuard(self.cfg,self.db)
        self.db.kv_set(repair_key(oid),json.dumps({**authorized,"authorized_limit_micros":authorized["prepared_limit_micros"]+1}))
        with self.assertRaises(BudgetExceeded):
            guard._limits(tid)
        self.db.kv_set(repair_key(oid),json.dumps(authorized))
        self.db.run("DELETE FROM kv WHERE k=?",(repair_task_key(tid),))
        with self.assertRaises(BudgetExceeded):
            guard._limits(tid)
        self.send.assert_not_called()

    def test_execute_repair_native_single_and_no_replay(self):
        import json
        from ai_studio.parallel_incident import KEY, _digest, execute_repair, repair_execution_key
        from ai_studio.isolated_evidence import load_verified
        from ai_studio import missions
        from test_core import tu
        a,oid,authorized=self._authorized_repair_budget_fixture()
        tid=authorized["replacement_task_id"]
        old=dict(self.db.task(a))
        marker=self.db.kv_get(KEY)
        other=self.db.add_task("Autre mission fictive","pdg")
        def fake_send(url,body,headers,timeout):
            self.assertIn(f"travaux-isoles/tache-{tid}/",body["system"][0]["text"])
            self.assertEqual(self.db.task(tid)["status"],"running")
            self.assertEqual(self.db.task(other)["attempts"],0)
            rel=f"travaux-isoles/tache-{tid}/note.md"
            return {"content":[tu("write_file",{"path":rel,"content":"Correction fictive"}),
                                tu("complete_task",{"result":"Correction fictive","outcome":"completed","deliverables":[rel]})],
                    "stop_reason":"tool_use","usage":{"input_tokens":100,"output_tokens":50}}
        self.send.side_effect=fake_send
        result=execute_repair(self.cfg,self.db,AnthropicClient(),oid,_digest(authorized))
        self.assertEqual(result,{"task_id":tid,"status":"done","error":False,"general_cycle_blocked":True})
        self.assertEqual(self.db.task(tid)["outcome"],"completed")
        load_verified(self.cfg,self.db,tid,oid)
        self.assertEqual(dict(self.db.task(a)),old)
        self.assertEqual(json.loads(self.db.kv_get(repair_execution_key(oid)))["original_marker"],marker)
        self.assertIsNotNone(self.db.kv_get(KEY))
        self.assertNotEqual(self.db.kv_get(KEY),marker)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_reservations")[0],0)
        self.assertLessEqual(self.db.task_cost(tid)*1000000,authorized["authorized_limit_micros"])
        self.assertIn("refusée",missions.verify(self.cfg,self.db,"objectif",oid,"ok"))
        with self.assertRaisesRegex(ValueError,"consommée"):
            execute_repair(self.cfg,self.db,AnthropicClient(),oid,_digest(authorized))
        self.assertIsNotNone(self.native_cycle()["error"])
        self.assertEqual(self.db.task(other)["attempts"],0)
        self.send.assert_called_once()

    def _completed_repair_fixture(self):
        from ai_studio.parallel_incident import _digest, execute_repair
        from test_core import tu
        a,oid,authorized=self._authorized_repair_budget_fixture()
        tid=authorized["replacement_task_id"]
        rel=f"travaux-isoles/tache-{tid}/note.md"
        self.send.side_effect=None
        self.send.return_value={"content":[tu("write_file",{"path":rel,"content":"Correction fictive"}),
                                           tu("complete_task",{"result":"Correction fictive","deliverables":[rel]})],
                                "stop_reason":"tool_use","usage":{"input_tokens":100,"output_tokens":50}}
        result=execute_repair(self.cfg,self.db,AnthropicClient(),oid,_digest(authorized))
        self.assertEqual(result["status"],"done",result)
        self.assertFalse(result["error"],result)
        return a,oid,authorized,self.cfg.workspace/rel

    def test_attested_repair_closure_preserves_original_and_owner_review(self):
        from ai_studio.parallel_incident import KEY, _digest, attest_repair, load_substitution, inspect_incident, resolve_incident
        from ai_studio import missions
        from ai_studio.db import DB
        a,oid,authorized,path=self._completed_repair_fixture()
        tid=authorized["replacement_task_id"]
        old=dict(self.db.task(a))
        receipt=attest_repair(self.cfg,self.db,oid,_digest(authorized))
        self.assertEqual(receipt["replacement_task_id"],tid)
        self.assertEqual(load_substitution(self.db,oid),receipt)
        self.assertIsNotNone(self.db.kv_get(KEY))
        self.assertIn("refusée",missions.close(self.db,"objectif",oid,"Dossier fictif",cfg=self.cfg))
        with self.assertRaises(ValueError):
            attest_repair(self.cfg,self.db,oid,_digest(authorized))
        incident=inspect_incident(self.cfg,self.db)
        resolve_incident(self.cfg,self.db,{"confirm":True,"digest":incident["digest"],
                                            "note":"Recette fictive : substitution attestée."})
        self.assertIn("refusée",missions.verify(self.cfg,self.db,"objectif",oid,"ok"))
        self.assertIn("clôturée",missions.close(self.db,"objectif",oid,"Dossier fictif corrigé",cfg=self.cfg))
        self.assertIn("terminée",missions.verify(self.cfg,self.db,"objectif",oid,"ok"))
        self.assertEqual(dict(self.db.task(a)),old)
        self.assertEqual(self.db.task(tid)["outcome"],"verified")
        other=DB(self.cfg.db_path)
        try:
            self.assertEqual(load_substitution(other,oid),receipt)
        finally:
            other.conn.close()
        self.send.assert_called_once()

    def test_attestation_refuses_changed_replacement_and_original_sibling(self):
        from ai_studio.parallel_incident import _digest, attest_repair, substitution_key
        a,oid,authorized,path=self._completed_repair_fixture()
        path.write_text("Modifié",encoding="utf-8")
        with self.assertRaises(ValueError):
            attest_repair(self.cfg,self.db,oid,_digest(authorized))
        path.write_text("Correction fictive",encoding="utf-8")
        sibling=self.cfg.workspace/f"travaux-isoles/tache-{a+1}/note.md"
        sibling.write_text("Altéré",encoding="utf-8")
        with self.assertRaises(ValueError):
            attest_repair(self.cfg,self.db,oid,_digest(authorized))
        self.assertIsNone(self.db.kv_get(substitution_key(oid)))
        self.send.assert_called_once()

    def test_substitution_does_not_bypass_material_recheck(self):
        from ai_studio.parallel_incident import _digest, attest_repair, inspect_incident, resolve_incident, substitution_key
        from ai_studio import missions
        import json
        a,oid,authorized,path=self._completed_repair_fixture()
        receipt=attest_repair(self.cfg,self.db,oid,_digest(authorized))
        incident=inspect_incident(self.cfg,self.db)
        resolve_incident(self.cfg,self.db,{"confirm":True,"digest":incident["digest"],
                                            "note":"Recette fictive : substitution attestée."})
        path.write_text("Altéré",encoding="utf-8")
        self.assertIn("refusée",missions.close(self.db,"objectif",oid,"Dossier fictif",cfg=self.cfg))
        path.write_text("Correction fictive",encoding="utf-8")
        self.db.kv_set(substitution_key(oid),json.dumps({**receipt,"original_task_id":999}))
        self.assertIn("refusée",missions.close(self.db,"objectif",oid,"Dossier fictif",cfg=self.cfg))
        self.assertEqual(self.db.task(a)["outcome"],"partial")
        self.send.assert_called_once()

    def test_resume_repair_rechecks_documents_and_is_single_use(self):
        from ai_studio.parallel_incident import KEY, _digest, attest_repair, resume_repaired_mission, repair_resume_key
        a,oid,authorized,path=self._completed_repair_fixture()
        receipt=attest_repair(self.cfg,self.db,oid,_digest(authorized))
        marker=self.db.kv_get(KEY)
        path.write_text("Altéré",encoding="utf-8")
        with self.assertRaises(ValueError):
            resume_repaired_mission(self.cfg,self.db,oid,_digest(receipt))
        self.assertEqual(self.db.kv_get(KEY),marker)
        self.assertIsNone(self.db.kv_get(repair_resume_key(oid)))
        path.write_text("Correction fictive",encoding="utf-8")
        resumed=resume_repaired_mission(self.cfg,self.db,oid,_digest(receipt))
        self.assertIsNone(self.db.kv_get(KEY))
        self.assertEqual(resumed["task_ids"],[a+1,authorized["replacement_task_id"]])
        pm=self.db.task(resumed["pm_task_id"])
        self.assertEqual((pm["status"],pm["attempts"]),("pending",0))
        self.assertIn("Correction matérielle attestée",pm["description"])
        self.assertEqual(self.db.task(a)["outcome"],"partial")
        self.assertIsNone(self.db.one("SELECT owner_check FROM objectives WHERE id=?",(oid,))[0])
        with self.assertRaises(ValueError):
            resume_repaired_mission(self.cfg,self.db,oid,_digest(receipt))
        self.send.assert_called_once()

    def test_native_cycle_automatically_repairs_only_fresh_eligible_incident(self):
        from ai_studio.parallel_incident import KEY, repair_resume_key, load_substitution
        from test_core import tu
        import re
        a,b,oid,path=self._repair_candidate_fixture()
        other=self.db.add_task("Autre tâche fictive","pdg")
        self.cfg.data["runtime"]["isolated_repair_enabled"]=True
        def fake_send(url,body,headers,timeout):
            root=re.search(r"travaux-isoles/tache-[0-9]+",body["system"][0]["text"]).group()
            rel=root+"/note.md"
            return {"content":[tu("write_file",{"path":rel,"content":"Correction fictive"}),
                                tu("complete_task",{"result":"Correction fictive","deliverables":[rel]})],
                    "stop_reason":"tool_use","usage":{"input_tokens":100,"output_tokens":50}}
        self.send.side_effect=fake_send
        with patch("ai_studio.commerce.sync_all",side_effect=AssertionError("Service externe interdit")):
            stats=self.native_cycle()
        self.assertTrue(stats.get("repair_resumed"),stats)
        self.assertEqual(stats["ran"],1)
        self.assertIsNone(stats["error"])
        self.assertIsNone(self.db.kv_get(KEY))
        self.assertIsNotNone(self.db.kv_get(repair_resume_key(oid)))
        self.assertEqual(load_substitution(self.db,oid)["original_task_id"],a)
        self.assertEqual(self.db.task(other)["attempts"],0)
        self.send.assert_called_once()

    def test_native_cycle_failed_correction_never_retries(self):
        from ai_studio.parallel_incident import KEY, repair_execution_key, repair_resume_key
        from test_core import tu
        a,b,oid,path=self._repair_candidate_fixture()
        self.cfg.data["runtime"]["isolated_repair_enabled"]=True
        self.send.return_value={"content":[tu("complete_task",{"result":"Toujours incomplet","outcome":"partial"})],
                                "stop_reason":"tool_use","usage":{"input_tokens":100,"output_tokens":50}}
        stats=self.native_cycle()
        self.assertIsNotNone(stats["error"])
        self.assertIsNotNone(self.db.kv_get(KEY))
        self.assertIsNotNone(self.db.kv_get(repair_execution_key(oid)))
        self.assertIsNone(self.db.kv_get(repair_resume_key(oid)))
        self.assertIsNotNone(self.native_cycle()["error"])
        self.send.assert_called_once()

    def test_execute_repair_refuses_stale_or_disabled_without_consumption(self):
        from ai_studio.parallel_incident import KEY, _digest, execute_repair, repair_execution_key
        a,oid,authorized=self._authorized_repair_budget_fixture()
        marker=self.db.kv_get(KEY)
        with self.assertRaises(ValueError):
            execute_repair(self.cfg,self.db,AnthropicClient(),oid,"0"*64)
        self.cfg.data["runtime"]["isolated_repair_enabled"]=False
        with self.assertRaises(ValueError):
            execute_repair(self.cfg,self.db,AnthropicClient(),oid,_digest(authorized))
        self.assertIsNone(self.db.kv_get(repair_execution_key(oid)))
        self.assertEqual(self.db.kv_get(KEY),marker)
        self.assertEqual(self.db.task(authorized["replacement_task_id"])["status"],"blocked")
        self.send.assert_not_called()

    def test_execute_repair_interrupted_before_worker_no_implicit_replay(self):
        from ai_studio.parallel_incident import KEY, _digest, execute_repair, repair_execution_key
        from ai_studio.llm import BudgetGuard, BudgetExceeded
        from ai_studio.runner import run_task
        from ai_studio.parallel_documents import BatchControl
        a,oid,authorized=self._authorized_repair_budget_fixture()
        tid=authorized["replacement_task_id"]
        with patch("ai_studio.parallel_documents.run_single",side_effect=RuntimeError("Panne fictive")):
            with self.assertRaisesRegex(RuntimeError,"Panne"):
                execute_repair(self.cfg,self.db,AnthropicClient(),oid,_digest(authorized))
        self.assertIsNotNone(self.db.kv_get(repair_execution_key(oid)))
        marker=self.db.kv_get(KEY)
        guard=BudgetGuard(self.cfg,self.db,batch_marker=marker)
        batch=BatchControl(marker=marker)
        self.assertEqual(run_task(self.cfg,self.db,AnthropicClient(),guard,self.db.task(tid),batch=batch),"skipped")
        self.assertEqual(self.db.task(tid)["attempts"],0)
        with self.assertRaises(BudgetExceeded):
            guard.reserve("recherche",tid,models_for(self.cfg)["default"],"Fictif",[],[],1024)
        with self.assertRaisesRegex(ValueError,"consommée"):
            execute_repair(self.cfg,self.db,AnthropicClient(),oid,_digest(authorized))
        self.assertIsNotNone(self.native_cycle()["error"])
        self.send.assert_not_called()

    def test_repair_preflight_refuses_incompatible_open_work(self):
        from ai_studio.parallel_incident import KEY, inspect_repair_candidate, repair_key
        a,b,oid,path=self._repair_candidate_fixture()
        self.cfg.data["runtime"]["isolated_repair_enabled"]=True
        self.db.add_task("Autre travail fictif","marketing",objective_id=oid,created_by="chef_projet")
        before=[tuple(r) for r in self.db.q("SELECT * FROM tasks ORDER BY id")]
        plan=inspect_repair_candidate(self.cfg,self.db)
        self.assertFalse(plan["eligible"],plan)
        self.assertTrue(any("Travaux ouverts" in reason for reason in plan["reasons"]))
        self.assertIsNotNone(self.native_cycle()["error"])
        self.assertEqual([tuple(r) for r in self.db.q("SELECT * FROM tasks ORDER BY id")],before)
        self.assertIsNone(self.db.kv_get(repair_key(oid)))
        self.assertIsNotNone(self.db.kv_get(KEY))
        self.send.assert_not_called()

    def test_repair_execution_refuses_changed_owner_instruction(self):
        from ai_studio.parallel_incident import KEY, _digest, execute_repair, repair_execution_key
        from ai_studio.missions import instruction_key
        a,oid,authorized=self._authorized_repair_budget_fixture()
        self.db.kv_set(instruction_key("objectif",oid),"Nouvelle consigne fictive.")
        marker=self.db.kv_get(KEY)
        with self.assertRaisesRegex(ValueError,"périmètre"):
            execute_repair(self.cfg,self.db,AnthropicClient(),oid,_digest(authorized))
        self.assertIsNone(self.db.kv_get(repair_execution_key(oid)))
        self.assertEqual(self.db.kv_get(KEY),marker)
        self.send.assert_not_called()

    def test_repair_attestation_refuses_scope_change_after_transport(self):
        from ai_studio.parallel_incident import KEY, _digest, attest_repair, substitution_key
        from ai_studio.missions import instruction_key
        a,oid,authorized,path=self._completed_repair_fixture()
        self.db.kv_set(instruction_key("objectif",oid),"Nouvelle consigne fictive.")
        with self.assertRaisesRegex(ValueError,"périmètre"):
            attest_repair(self.cfg,self.db,oid,_digest(authorized))
        self.assertIsNone(self.db.kv_get(substitution_key(oid)))
        self.assertIsNotNone(self.db.kv_get(KEY))
        self.send.assert_called_once()

    def test_native_single_preparation_failure_owner_resolution(self):
        from ai_studio.parallel_incident import KEY, inspect_incident, resolve_incident
        a,b=self.native_tasks()
        self.db.set_task(b,status="blocked")
        self.cfg.data["prices"].pop(models_for(self.cfg)["default"])
        self.assertIsNotNone(self.native_cycle()["error"])
        self.send.assert_not_called()
        self.assertEqual(self.db.task(a)["attempts"],0)
        self.assertTrue(self.db.kv_get(KEY))
        self.assertIsNotNone(self.native_cycle()["error"])
        incident=inspect_incident(self.cfg,self.db)
        self.assertTrue(incident["can_resolve"],incident)
        self.assertEqual([t["id"] for t in incident["tasks"]],[a])
        receipt=resolve_incident(self.cfg,self.db,{"confirm":True,"digest":incident["digest"],
                                                 "note":"Incident fictif contrôlé"})
        self.assertEqual(receipt["quarantined"],[a])
        self.assertEqual(self.db.task(a)["status"],"blocked")
        self.assertIsNone(self.db.kv_get(KEY))

    def test_native_single_openai_adapter(self):
        import json
        import re
        from ai_studio.parallel_incident import KEY
        a,b=self.native_tasks()
        self.db.set_task(b,status="blocked")
        # Un seul créneau : le suivi PM créé par wake_pm doit rester en attente.
        self.cfg.data["runtime"]["max_tasks_per_cycle"]=1
        self.cfg.data["provider"]="openai"
        historical=OpenAIClient(reasoning_effort=self.cfg.get("openai","reasoning_effort",default="none"))
        def fake_send(url,body,headers,timeout):
            root=re.search(r"travaux-isoles/tache-[0-9]+",body["messages"][0]["content"]).group()
            self.assertEqual(root,f"travaux-isoles/tache-{a}")
            self.assertTrue(self.db.kv_get(KEY))
            self.assertTrue(self.db.one("SELECT 1 FROM budget_operations WHERE task_id=? AND state='active'",(a,)))
            rel=root+"/note.md"
            calls=[{"id":str(i),"type":"function","function":{"name":name,"arguments":json.dumps(args)}}
                   for i,(name,args) in enumerate((("write_file",{"path":rel,"content":"Fictif"}),
                       ("complete_task",{"result":"Fictif","deliverables":[rel]})))]
            return {"choices":[{"message":{"tool_calls":calls},"finish_reason":"tool_calls"}],
                    "usage":{"prompt_tokens":100,"completion_tokens":50}}
        self.send.side_effect=fake_send
        with patch.object(historical,"complete",side_effect=AssertionError("Client historique interdit")) as legacy:
            stats=self.native_cycle(historical)
            legacy.assert_not_called()
        self.assertIsNone(stats["error"],stats)
        self.assertEqual(stats["ran"],1)
        self.send.assert_called_once()
        pm=self.db.one("SELECT status,attempts FROM tasks WHERE agent='chef_projet' AND status='pending' AND objective_id=?",
                       (self.db.task(a)["objective_id"],))
        self.assertIsNotNone(pm)
        self.assertEqual(pm["attempts"],0)
        self.assertEqual(self.db.task(a)["outcome"],"completed")
        self.assertIsNone(self.db.kv_get(KEY))
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_reservations")[0],0)


    def test_native_openai_pair_overlaps_with_independent_reservations(self):
        import json
        import re
        from threading import Barrier, Lock
        from ai_studio.db import DB
        from ai_studio.parallel_incident import KEY
        from ai_studio.isolated_evidence import load_verified
        ids=self.native_tasks()
        self.cfg.data["provider"]="openai"
        historical=OpenAIClient(reasoning_effort=self.cfg.get("openai","reasoning_effort",default="none"))
        both=Barrier(2,timeout=30)
        lock=Lock()
        seen=[]
        def fake_send(url,body,headers,timeout):
            root=re.search(r"travaux-isoles/tache-[0-9]+",body["messages"][0]["content"]).group()
            tid=int(root.rsplit("-",1)[1])
            db=DB(self.cfg.db_path)
            try:
                marker=json.loads(db.kv_get(KEY))
                self.assertEqual(marker["version"],1)
                self.assertCountEqual([t["id"] for t in marker["tasks"]],ids)
                self.assertTrue(db.one("SELECT 1 FROM budget_operations WHERE task_id=? AND state='active'",(tid,)))
                with lock:
                    seen.append(tid)
                both.wait()
                self.assertEqual(db.one("SELECT COUNT(*) FROM budget_operations WHERE state='active'")[0],2)
                both.wait()
            finally:
                db.conn.close()
            rel=root+"/note.md"
            calls=[{"id":str(i),"type":"function","function":{"name":name,"arguments":json.dumps(args)}}
                   for i,(name,args) in enumerate((("write_file",{"path":rel,"content":"Fictif"}),
                       ("complete_task",{"result":"Fictif","deliverables":[rel]})))]
            return {"choices":[{"message":{"tool_calls":calls},"finish_reason":"tool_calls"}],
                    "usage":{"prompt_tokens":100,"completion_tokens":50}}
        self.send.side_effect=fake_send
        with patch.object(historical,"complete",side_effect=AssertionError("Client historique interdit")):
            stats=self.native_cycle(historical)
        self.assertIsNone(stats["error"],stats)
        self.assertEqual(stats["ran"],2)
        self.assertCountEqual(seen,ids)
        self.assertEqual(self.send.call_count,2)
        for tid in ids:
            row=self.db.task(tid)
            self.assertEqual(row["outcome"],"completed")
            load_verified(self.cfg,self.db,tid,row["objective_id"])
        self.assertIsNone(self.db.kv_get(KEY))
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_reservations")[0],0)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations WHERE state='settled'")[0],2)

    def test_incident_blocks_direct_runner_and_chat_before_effects(self):
        from ai_studio import chat
        from ai_studio.runner import run_task
        from ai_studio.parallel_incident import KEY
        ids=self.native_tasks()
        self.db.kv_set(KEY,"marqueur inconnu")
        legacy=self.db.add_task("Tâche historique fictive","atelier")
        historical=AnthropicClient()
        for tid in [legacy,*ids]:
            self.assertEqual(run_task(self.cfg,self.db,historical,self.guard,self.db.task(tid)),"skipped")
            self.assertEqual(self.db.task(tid)["attempts"],0)
        with patch.object(chat,"LLM_FACTORY",side_effect=AssertionError("Construction interdite")):
            with self.assertRaises(chat.ChatBusy):
                chat.send(self.cfg,self.db,"Question fictive")
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM chat")[0],0)
        self.send.assert_not_called()

    def test_batch_marker_refuses_while_direct_access_holds_task_gate(self):
        from ai_studio.parallel_incident import KEY, begin_batch
        from ai_studio.process_lock import task_gate, MaintenanceBusy
        ids=self.native_tasks()
        with task_gate(self.cfg.db_path):
            with self.assertRaises(MaintenanceBusy):
                begin_batch(self.db,[self.db.task(tid) for tid in ids])
        self.assertIsNone(self.db.kv_get(KEY))
        self.send.assert_not_called()

    def test_mail_watch_does_not_connect_during_incident(self):
        from ai_studio import mail_watch
        from ai_studio.parallel_incident import KEY
        from threading import Event
        self.db.kv_set(KEY,"marqueur inconnu")
        stop=Event()
        with patch.object(stop,"wait",return_value=False), patch("ai_studio.commerce.sync_inbox") as sync:
            mail_watch.watch(self.cfg,lambda:self.db,connect=lambda:self.fail("IMAP interdit"),stop=stop,max_loops=1)
        sync.assert_not_called()
        self.send.assert_not_called()


    def test_incident_financial_gate_refuses_llm_and_fixed_before_reservation(self):
        from ai_studio.llm import BudgetExceeded
        from ai_studio.parallel_incident import KEY
        model=models_for(self.cfg)["default"]
        self.db.kv_set(KEY,"")
        with self.assertRaises(BudgetExceeded):
            self.guard.reserve("pdg",None,model,"Fictif",[],[],1024)
        for label in ("openai:tts","brave-search","p2-simulation"):
            with self.assertRaises(BudgetExceeded):
                self.guard.reserve_fixed("pdg",None,label,0.001)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_reservations")[0],0)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0],0)
        self.assertFalse(self.db.conn.in_transaction)
        self.send.assert_not_called()

    def test_active_fixed_reservation_defers_marker_until_settlement(self):
        from ai_studio.parallel_incident import KEY, begin_batch
        from ai_studio.process_lock import MaintenanceBusy
        ids=self.native_tasks()
        rid=self.guard.reserve_fixed("pdg",None,"fictif",0.001)
        try:
            with self.assertRaises(MaintenanceBusy):
                begin_batch(self.db,[self.db.task(tid) for tid in ids])
            self.assertIsNone(self.db.kv_get(KEY))
        finally:
            self.guard.release(rid)
        self.assertTrue(begin_batch(self.db,[self.db.task(tid) for tid in ids]))
        self.send.assert_not_called()

    def test_batch_financial_admission_matches_task_and_disallows_fixed(self):
        from ai_studio.llm import BudgetGuard, BudgetExceeded
        from ai_studio.parallel_incident import KEY, begin_batch
        a,b=self.native_tasks()
        marker=begin_batch(self.db,[self.db.task(a)])
        task=self.db.task(a)
        self.assertIsNotNone(self.db.claim_task(a,task["attempts"]))
        guard=BudgetGuard(self.cfg,self.db,batch_marker=marker)
        model=models_for(self.cfg)["default"]
        agent=task["agent"]
        with self.assertRaises(BudgetExceeded):
            guard.reserve(agent,b,model,"Fictif",[],[],1024)
        with self.assertRaises(BudgetExceeded):
            guard.reserve_fixed(agent,a,"fictif",0.001)
        with self.assertRaises(BudgetExceeded):
            self.guard.reserve(agent,a,model,"Fictif",[],[],1024)
        rid,_=guard.reserve(agent,a,model,"Fictif",[],[],1024)
        guard.release(rid)
        self.db.kv_set(KEY,"marqueur divergent")
        with self.assertRaises(BudgetExceeded):
            guard.reserve(agent,a,model,"Fictif",[],[],1024)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_reservations")[0],0)
        self.send.assert_not_called()

    def test_incident_leaves_external_approval_unmodified(self):
        from ai_studio import approvals
        from ai_studio.parallel_incident import KEY
        aid=self.db.add_approval("ventes",None,"stripe_payment_link",{"product_name":"Fictif"},"Test")
        before=dict(self.db.approval(aid))
        self.db.kv_set(KEY,"incident fictif")
        with patch.dict(approvals.EXECUTORS,{"stripe_payment_link":lambda *args:self.fail("Appel externe interdit")}):
            with self.assertRaises(approvals.NotReady):
                approvals.decide(self.cfg,self.db,aid,True)
            with self.assertRaises(approvals.NotReady):
                approvals.execute(self.cfg,self.db,aid,"stripe_payment_link",{"product_name":"Fictif"})
            self.assertEqual(approvals.reconcile(self.cfg,self.db),{"stuck":0,"resolved":0,"waiting":0})
        self.assertEqual(dict(self.db.approval(aid)),before)
        self.send.assert_not_called()

    def test_incident_allows_release_of_preexisting_reservation(self):
        from ai_studio.parallel_incident import KEY
        rid=self.guard.reserve_fixed("pdg",None,"fictif",0.001)
        # Simulation d'un marqueur restauré alors qu'une dépense reste active.
        self.db.kv_set(KEY,"incident fictif")
        self.guard.release(rid)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_reservations")[0],0)
        self.assertEqual(self.db.kv_get(KEY),"incident fictif")
        self.send.assert_not_called()


    def test_incident_blocks_cli_and_http_retry_without_mutation(self):
        from types import SimpleNamespace
        from ai_studio.__main__ import cmd_relancer
        from ai_studio.server import retry_task, ApiError
        from ai_studio.task_retry import RetryRefused
        from ai_studio.parallel_incident import KEY
        tid=self.db.add_task("Historique fictif","atelier")
        self.db.set_task(tid,status="failed",attempts=2,result="Preuve fictive")
        before=dict(self.db.task(tid))
        self.db.kv_set(KEY,"")
        for target in (None,tid):
            with self.assertRaises(RetryRefused):
                cmd_relancer(self.cfg,self.db,SimpleNamespace(id=target))
        with self.assertRaises(ApiError):
            retry_task(self.cfg,self.db,tid)
        self.assertEqual(dict(self.db.task(tid)),before)
        self.assertFalse(self.db.conn.in_transaction)

    def test_bulk_retry_excludes_isolated_and_unresolved_cost(self):
        from types import SimpleNamespace
        from ai_studio.__main__ import cmd_relancer
        from ai_studio.task_retry import RetryRefused
        a,b=self.native_tasks()
        legacy=self.db.add_task("Historique fictif","atelier")
        uncertain=self.db.add_task("Dépense fictive","atelier")
        for tid in (a,b,legacy,uncertain):
            self.db.set_task(tid,status="blocked",attempts=2,result="Conserver")
        self.db.run("INSERT INTO budget_operations(reservation_id,agent,task_id,model,reserved_usd,state,updated_at) "
                    "VALUES (99,'atelier',?,'fictif',0.001,'uncertain','2026-01-01')",(uncertain,))
        before={tid:dict(self.db.task(tid)) for tid in (a,b,uncertain)}
        with self.assertRaises(RetryRefused):
            cmd_relancer(self.cfg,self.db,SimpleNamespace(id=a))
        with self.assertRaises(RetryRefused):
            cmd_relancer(self.cfg,self.db,SimpleNamespace(id=uncertain))
        with patch("ai_studio.__main__._out"):
            cmd_relancer(self.cfg,self.db,SimpleNamespace(id=None))
        self.assertEqual(self.db.task(legacy)["status"],"pending")
        self.assertEqual(self.db.task(legacy)["attempts"],0)
        for tid,row in before.items():
            self.assertEqual(dict(self.db.task(tid)),row)

    def test_incident_suspends_direct_sync_without_advancing_cursors(self):
        from ai_studio import commerce
        from ai_studio.parallel_incident import KEY
        self.db.kv_set("stripe_sync_ts","123")
        self.db.kv_set("inbox_last_uid","42")
        self.db.kv_set(KEY,"incident fictif")
        with self.assertRaises(commerce.SyncSuspended):
            commerce.sync_stripe(self.cfg,self.db,request=lambda *args:self.fail("Stripe interdit"))
        with self.assertRaises(commerce.SyncSuspended):
            commerce.sync_inbox(self.cfg,self.db,connect=lambda:self.fail("IMAP interdit"))
        with self.assertRaises(commerce.SyncSuspended):
            commerce.process_inbox(self.cfg,self.db)
        self.assertEqual(commerce.sync_all(self.cfg,self.db),{"paused":True})
        self.assertEqual(self.db.kv_get("stripe_sync_ts"),"123")
        self.assertEqual(self.db.kv_get("inbox_last_uid"),"42")
        self.assertIsNone(self.db.kv_get("sync_stripe_at"))
        self.assertIsNone(self.db.kv_get("sync_inbox_at"))

    def test_sync_in_progress_defers_batch_marker(self):
        from ai_studio import commerce
        from ai_studio.parallel_incident import KEY, begin_batch
        from ai_studio.process_lock import MaintenanceBusy
        ids=self.native_tasks()
        def request(*args):
            with self.assertRaises(MaintenanceBusy):
                begin_batch(self.db,[self.db.task(tid) for tid in ids])
            self.assertIsNone(self.db.kv_get(KEY))
            return {"data":[],"has_more":False}
        self.assertTrue(commerce.sync_stripe(self.cfg,self.db,request=request)["complete"])
        self.assertTrue(begin_batch(self.db,[self.db.task(tid) for tid in ids]))
        self.send.assert_not_called()


    def _documentary_mission_e2e(self,provider,*,partial=False,repair=False):
        """Vrais cycles, vrais outils et adaptateurs ; seuls les modèles sont scriptés."""
        import hashlib
        import json
        import re
        import zipfile
        from contextlib import ExitStack
        from threading import Barrier, Lock
        from ai_studio import missions, backup
        from ai_studio.db import DB
        from ai_studio.orchestrator import Studio
        from ai_studio.parallel_incident import (KEY, inspect_incident, resolve_incident,
                                                 load_substitution, repair_resume_key, repair_execution_key,
                                                 repair_key)
        from ai_studio.isolated_evidence import load_verified
        from ai_studio.workspace_io import isolated_root

        self.cfg.data["provider"]=provider
        self.cfg.data["runtime"].update(max_tasks_per_cycle=1,max_output_tokens=1024,
                                        isolated_repair_enabled=repair)
        self.cfg.data["server_tools"]["web_search"]["enabled"]=False
        self.cfg.data["server_tools"]["web_fetch"]["enabled"]=False
        historical=AnthropicClient() if provider=="anthropic" else OpenAIClient(
            reasoning_effort=self.cfg.get("openai","reasoning_effort",default="none"))
        oid=self.db.add_objective("Recette fictive : produire deux notes documentaires internes.")
        studio=Studio(self.cfg,self.db,historical)
        both=Barrier(2,timeout=20)
        lock=Lock()
        seen=[]
        phase="pdg"
        receipt_id=None

        def response(calls):
            if provider=="anthropic":
                return {"content":[{"type":"tool_use","id":f"call-{i}","name":name,"input":args}
                                   for i,(name,args) in enumerate(calls)],
                        "stop_reason":"tool_use","usage":{"input_tokens":100,"output_tokens":50}}
            return {"choices":[{"message":{"tool_calls":[
                    {"id":f"call-{i}","type":"function","function":{"name":name,"arguments":json.dumps(args)}}
                    for i,(name,args) in enumerate(calls)]},"finish_reason":"tool_calls"}],
                    "usage":{"prompt_tokens":100,"completion_tokens":50}}

        def fake_send(url,body,headers,timeout):
            nonlocal receipt_id
            system=body["system"][0]["text"] if provider=="anthropic" else body["messages"][0]["content"]
            names={t.get("name") for t in body["tools"]} if provider=="anthropic" else {
                t["function"]["name"] for t in body["tools"]}
            match=re.search(r"travaux-isoles/tache-[0-9]+",system)
            with lock:
                seen.append(phase)
            observer=DB(self.cfg.db_path)
            try:
                if phase=="pdg":
                    self.assertIn("assign_project_manager",names)
                    self.assertIsNone(observer.kv_get(KEY))
                    return response([("assign_project_manager",{"kind":"objectif","id":oid,"brief":"Deux notes internes indépendantes."}),
                                     ("complete_task",{"result":"Mission confiée au chef de projet."})])
                if phase=="delegation":
                    self.assertIn("delegate_task",names)
                    self.assertIn("une planification correctement déléguée est completed",system)
                    self.assertIn("close_mission concerne la mission globale",system)
                    calls=[("delegate_task",{"agent":agent,"title":"Note "+agent,
                            "description":"Rédiger une note interne à partir de ces faits fictifs complets.",
                            "execution_scope":"isolated_document"})
                           for agent in ("recherche","atelier")]
                    return response(calls+[("complete_task",{"result":"Deux travaux documentaires délégués."})])
                if phase=="production":
                    self.assertIsNotNone(match)
                    self.assertIn("Le moteur calcule la preuve pendant cet appel",system)
                    self.assertIn("Son absence avant cet appel ne justifie pas outcome=partial",system)
                    specs=[t if provider=="anthropic" else t["function"] for t in body["tools"]]
                    complete=next(t for t in specs if t["name"]=="complete_task")
                    self.assertIn("Le moteur calcule la preuve pendant cet appel",complete["description"])
                    self.assertIn("Clôture la tâche actuelle",complete["description"])
                    self.assertNotIn("delegate_task",names)
                    self.assertNotIn("send_email",names)
                    root=match.group()
                    tid=int(root.rsplit("-",1)[1])
                    row=observer.task(tid)
                    self.assertEqual(row["objective_id"],oid)
                    self.assertEqual(row["status"],"running")
                    marker=json.loads(observer.kv_get(KEY))
                    self.assertIn(tid,[t["id"] for t in marker["tasks"]])
                    self.assertTrue(observer.one("SELECT 1 FROM budget_operations WHERE task_id=? AND state='active'",(tid,)))
                    if partial:
                        return response([("write_file",{"path":root+"/brouillon.md","content":"Brouillon incomplet."}),
                                         ("complete_task",{"result":"Résultat fictif incomplet.","outcome":"partial",
                                                           "deliverables":[root+"/brouillon.md"]})])
                    both.wait()
                    self.assertEqual(observer.one("SELECT COUNT(*) FROM budget_operations WHERE state='active'")[0],2)
                    both.wait()
                    if repair and row["agent"]=="recherche":
                        return response([("write_file",{"path":root+"/brouillon.md","content":"Brouillon incomplet."}),
                                         ("complete_task",{"result":"Résultat fictif incomplet.","outcome":"partial",
                                                           "deliverables":[root+"/brouillon.md"]})])
                    rel=root+"/note.md"
                    return response([("write_file",{"path":rel,"content":"Note fictive "+row["agent"]}),
                                     ("complete_task",{"result":"Note produite.","deliverables":[rel]})])
                if phase=="correction":
                    self.assertTrue(repair)
                    self.assertIsNotNone(match)
                    root=match.group()
                    tid=int(root.rsplit("-",1)[1])
                    authorized=json.loads(observer.kv_get(repair_key(oid)))
                    ticket=json.loads(observer.kv_get(repair_execution_key(oid)))
                    self.assertEqual(tid,authorized["replacement_task_id"])
                    self.assertEqual(ticket["task_id"],tid)
                    self.assertEqual(observer.task(tid)["attempts"],1)
                    self.assertEqual(observer.task(authorized["original_task_id"])["outcome"],"partial")
                    self.assertEqual(json.loads(observer.kv_get(KEY))["tasks"],[
                        {"id":tid,"attempt":1,"objective_id":oid}])
                    self.assertTrue(observer.one("SELECT 1 FROM budget_operations WHERE task_id=? AND state='active'",(tid,)))
                    self.assertNotIn("delegate_task",names)
                    self.assertNotIn("send_email",names)
                    rel=root+"/note.md"
                    return response([("write_file",{"path":rel,"content":"Note fictive recherche corrigée"}),
                                     ("complete_task",{"result":"Correction complète.","deliverables":[rel]})])
                if phase=="controle":
                    ids=[r[0] for r in observer.q("SELECT id FROM tasks WHERE objective_id=? AND execution_scope='isolated_document' ORDER BY id",(oid,))]
                    original_id=None
                    if repair:
                        substitution=load_substitution(observer,oid)
                        self.assertIsNotNone(substitution)
                        self.assertEqual(len(ids),3)
                        original_id=substitution["original_task_id"]
                        ids.remove(original_id)
                        self.assertIn(substitution["replacement_task_id"],ids)
                        self.assertIsNotNone(observer.kv_get(repair_resume_key(oid)))
                    self.assertEqual(len(ids),2)
                    self.assertTrue({"get_task_result","consolidate_isolated","verify_isolated_consolidation","close_mission"}<=names)
                    row=observer.one("SELECT v FROM kv WHERE k GLOB 'isolated_consolidation:v1:*'")
                    if row is None:
                        review_ids=([original_id] if repair else [])+ids
                        return response([("get_task_result",{"task_id":tid}) for tid in review_ids]+
                                        [("consolidate_isolated",{"task_ids":ids})])
                    receipt=json.loads(row[0])
                    receipt_id=receipt["manifest_sha256"]
                    messages=json.dumps(body["messages"],ensure_ascii=False)
                    self.assertIn("Archive interne vérifiée",messages)
                    self.assertIn("Fichiers attestés",messages)
                    if repair:
                        self.assertIn("Résultat partiel historique remplacé matériellement",messages)
                    return response([("verify_isolated_consolidation",{"receipt_id":receipt_id}),
                                     ("close_mission",{"summary":"Les deux notes internes fictives sont produites et consolidées dans une archive vérifiée."}),
                                     ("complete_task",{"result":"Clôture documentaire soumise au propriétaire."})])
                self.fail("Appel fournisseur hors scénario : "+phase)
            finally:
                observer.conn.close()

        self.send.side_effect=fake_send
        # Les services périodiques sans rapport avec la mission sont neutralisés.
        # Le planificateur, le runner, les outils, la comptabilité et les preuves restent réels.
        with ExitStack() as stack:
            for name in ("backup.daily","commerce.sync_all","prospects.due_followups",
                         "aftercare.due","reports.run_monthly","audit.run_weekly",
                         "security.check","notify.check"):
                stack.enter_context(patch("ai_studio."+name,return_value=None))
            stack.enter_context(patch("socket.socket.connect",side_effect=AssertionError("Réseau réel interdit")))
            def cycle(expected):
                stats=studio.cycle()
                self.assertEqual(stats["ran"],expected,stats)
                self.assertIsNone(stats["error"],stats)
                self.assertIsNone(stats["paused"],stats)
            cycle(1)
            self.assertEqual(self.db.one("SELECT project_manager FROM objectives WHERE id=?",(oid,))[0],"chef_projet")
            phase="delegation"
            cycle(1)
            ids=[r[0] for r in self.db.q("SELECT id FROM tasks WHERE objective_id=? AND execution_scope='isolated_document' ORDER BY id",(oid,))]
            self.assertEqual(len(ids),2)
            self.assertTrue(all(self.db.task(tid)["attempts"]==0 for tid in ids))
            phase="production"
            if partial:
                stats=studio.cycle()
                self.assertIsNotNone(stats["error"],stats)
                self.assertTrue(self.db.kv_get(KEY))
                self.assertEqual(self.db.task(ids[0])["outcome"],"partial")
                self.assertTrue((self.cfg.workspace/isolated_root(ids[0])/"brouillon.md").is_file())
                with self.assertRaises(ValueError):
                    load_verified(self.cfg,self.db,ids[0],oid)
                self.assertIsNone(self.db.kv_get(f"isolated_manifest:v1:{ids[0]}:1"))
                self.assertEqual(self.db.task(ids[1])["attempts"],0)
                count=self.send.call_count
                marker=self.db.kv_get(KEY)
                self.db.conn.close()
                self.db=DB(self.cfg.db_path)
                studio=Studio(self.cfg,self.db,historical)
                studio.recover()
                self.assertIsNotNone(studio.cycle()["error"])
                self.assertEqual(self.send.call_count,count)
                self.assertEqual(self.db.kv_get(KEY),marker)
                incident=inspect_incident(self.cfg,self.db)
                self.assertTrue(incident["can_resolve"],incident)
                self.assertEqual(incident["tasks"][0]["partial_reason"],"explicit_partial")
                resolve_incident(self.cfg,self.db,{"confirm":True,"digest":incident["digest"],
                    "note":"Recette fictive : résultat partiel examiné, mission à archiver."})
                self.assertIsNone(self.db.kv_get(KEY))
                self.assertIn("refusée",missions.verify(self.cfg,self.db,"objectif",oid,"ok"))
                self.assertIn("archivée",missions.verify(self.cfg,self.db,"objectif",oid,"archive","Recette interrompue"))
                self.assertEqual(self.db.task(ids[1])["attempts"],0)
                self.assertEqual(self.send.call_count,count)
            else:
                self.cfg.data["runtime"]["max_tasks_per_cycle"]=2
                if repair:
                    stats=studio.cycle()
                    self.assertEqual(stats["ran"],2,stats)
                    self.assertIsNotNone(stats["error"],stats)
                    self.assertIsNotNone(self.db.kv_get(KEY))
                    self.assertEqual(self.db.task(ids[0])["outcome"],"partial")
                    self.assertEqual(self.db.task(ids[1])["outcome"],"completed")
                    original=dict(self.db.task(ids[0]))
                    original_id=ids[0]
                    self.assertIn("refusée",missions.verify(self.cfg,self.db,"objectif",oid,"ok"))
                    phase="correction"
                    stats=studio.cycle()
                    self.assertEqual(stats["ran"],1,stats)
                    self.assertTrue(stats.get("repair_resumed"),stats)
                    self.assertIsNone(stats["error"],stats)
                    self.assertIsNone(stats["paused"],stats)
                    substitution=load_substitution(self.db,oid)
                    self.assertEqual(substitution["original_task_id"],original_id)
                    ids=[ids[1],substitution["replacement_task_id"]]
                    self.assertEqual(dict(self.db.task(original_id)),original)
                    self.assertEqual(self.db.task(ids[1])["attempts"],1)
                    self.assertTrue((self.cfg.workspace/isolated_root(original_id)/"brouillon.md").is_file())
                    with self.assertRaises(ValueError):
                        load_verified(self.cfg,self.db,original_id,oid)
                else:
                    cycle(2)
                self.assertIsNone(self.db.kv_get(KEY))
                for tid in ids:
                    self.assertEqual(self.db.task(tid)["outcome"],"completed")
                    load_verified(self.cfg,self.db,tid,oid)
                self.assertEqual(self.db.one("SELECT COUNT(*) FROM tasks WHERE objective_id=? AND agent='chef_projet' AND status='pending'",(oid,))[0],1)
                self.assertIn("refusée",missions.verify(self.cfg,self.db,"objectif",oid,"ok"))
                phase="controle"
                self.cfg.data["runtime"]["max_tasks_per_cycle"]=1
                cycle(1)
                self.assertIsNotNone(receipt_id)
                objective=self.db.one("SELECT status,owner_check FROM objectives WHERE id=?",(oid,))
                self.assertEqual(objective["status"],"done")
                self.assertIsNone(objective["owner_check"])
                receipt=json.loads(self.db.kv_get("isolated_consolidation:v1:"+receipt_id))
                archive=self.cfg.workspace/receipt["path"]
                self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(),receipt["archive_sha256"])
                with zipfile.ZipFile(archive) as z:
                    self.assertIsNone(z.testzip())
                self.assertEqual(len(receipt["manifest"]["files"]),2)
                self.assertEqual({f["task_id"] for f in receipt["manifest"]["files"]},set(ids))
                self.assertIn("confirmée",missions.verify(self.cfg,self.db,"objectif",oid,"ok"))
                self.assertTrue(all(self.db.task(tid)["outcome"]=="verified" for tid in ids))
                if repair:
                    self.assertEqual(dict(self.db.task(original_id)),original)
                    self.assertEqual(load_substitution(self.db,oid),substitution)
                self.assertIn("archivée",missions.verify(self.cfg,self.db,"objectif",oid,"archive","Recette fictive terminée"))
                phase="fini"
                cycle(0)
                self.assertTrue(archive.is_file())
                saved=backup.make_backup(self.cfg,self.db,"autonomie-fictive")
                self.assertEqual(backup.inspect_document_backup(self.cfg,saved.name),{"manifests":2,"files":2})
                expected=["pdg","delegation","production","production","controle","controle"]
                if repair:
                    expected.append("correction")
                    self.assertEqual(dict(self.db.task(original_id)),original)
                    self.assertEqual(load_substitution(self.db,oid),substitution)
                self.assertCountEqual(seen,expected)
            self.assertEqual(self.db.one("SELECT status FROM objectives WHERE id=?",(oid,))[0],"archived")
            self.assertFalse(self.db.pending_approvals())
            self.assertEqual(self.db.one("SELECT COUNT(*) FROM sales")[0],0)
            self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_reservations")[0],0)
            self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations WHERE state IN ('active','uncertain')")[0],0)
            self.assertGreater(self.db.task_cost(ids[0]),0)
            self.assertLessEqual(missions.mission_cost(self.db,"objectif",oid),self.cfg.get("missions","max_usd_per_mission"))
            self.assertLessEqual(self.db.spent("day"),self.cfg.get("budget","daily_usd"))

    def test_documentary_mission_e2e_anthropic(self):
        self._documentary_mission_e2e("anthropic")

    def test_documentary_mission_e2e_openai(self):
        self._documentary_mission_e2e("openai")

    def test_documentary_mission_e2e_partial_restart_and_archive(self):
        self._documentary_mission_e2e("anthropic",partial=True)

    def test_documentary_mission_e2e_autonomous_repair_anthropic(self):
        self._documentary_mission_e2e("anthropic",repair=True)

    def test_documentary_mission_e2e_autonomous_repair_openai(self):
        self._documentary_mission_e2e("openai",repair=True)
