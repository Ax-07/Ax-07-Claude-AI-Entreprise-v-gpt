"""Concurrence réelle de threads avec modèles fictifs ; aucun réseau."""
from threading import Barrier, Event, Lock
from unittest.mock import patch

from ai_studio import missions
from ai_studio.orchestrator import Studio
from ai_studio.parallel_documents import BatchControl, eligible_pair
from ai_studio.workspace_io import isolated_root
from ai_studio.llm import BudgetExceeded, LLMError
from test_core import Base, FakeLLM, tu


class ParallelDocumentsTest(Base):
    def setUp(self):
        super().setUp()
        self.oid = self.db.add_objective("Documents fictifs")
        pm = missions.assign_pm(self.db, "objectif", self.oid)
        self.db.set_task(pm, status="done", outcome="completed")
        self.cfg.data["runtime"].update(isolated_documents_enabled=True,
                                        parallel_documents_enabled=True, max_tasks_per_cycle=2)

    def task(self, agent, title="Document", **kw):
        return self.db.add_task(title, agent, "Rédige un document fictif autonome.",
                                objective_id=self.oid, created_by="chef_projet",
                                execution_scope="isolated_document", **kw)

    def cycle(self, factory, historical=None):
        studio = Studio(self.cfg, self.db, historical or FakeLLM([]), isolated_worker_factory=factory)
        with patch.object(studio, "schedule_reviews", return_value=0):
            return studio.cycle()

    def test_two_real_workers_overlap_and_write_separate_files(self):
        a,b = self.task("recherche"),self.task("developpement")
        third = self.task("atelier", "Suite", depends_on=[a,b])
        barrier, lock = Barrier(2, timeout=30), Lock()
        active, peak, seen = 0, 0, []
        def factory(tid):
            path = isolated_root(tid)+"/note.md"
            class Model(FakeLLM):
                def complete(inner, *args, **kw):
                    nonlocal active,peak
                    first = not inner.calls
                    if first:
                        with lock:
                            active += 1
                            peak = max(peak,active)
                            seen.append(tid)
                        try:
                            barrier.wait()
                        finally:
                            with lock:
                                active -= 1
                    return super().complete(*args, **kw)
            return Model([[tu("write_file",{"path":path,"content":str(tid)})],
                          [tu("complete_task",{"result":path,"deliverables":[path]})]],
                         usage={"input_tokens":100,"output_tokens":50})
        stats = self.cycle(factory)
        self.assertEqual(stats["ran"],2)
        self.assertIsNone(stats["error"])
        from ai_studio.parallel_incident import KEY
        self.assertIsNone(self.db.kv_get(KEY))
        self.assertEqual(peak,2)
        self.assertCountEqual(seen,[a,b])
        for tid in (a,b):
            self.assertEqual(self.db.task(tid)["outcome"],"completed")
            self.assertEqual((self.cfg.workspace/isolated_root(tid)/"note.md").read_text(),str(tid))
        self.assertEqual(self.db.task(third)["status"],"pending")
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM tasks WHERE agent='chef_projet' AND status='pending'")[0],1)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_reservations")[0],0)

    def test_pair_respects_priority_and_agent_uniqueness(self):
        a=self.task("recherche",priority=1)
        b=self.task("recherche",priority=2)
        c=self.task("atelier",priority=3)
        self.assertFalse(eligible_pair(self.db.next_tasks(10)))
        self.db.set_task(b,status="done",outcome="completed")
        self.assertEqual([r["id"] for r in eligible_pair(self.db.next_tasks(10))],[a,c])
        self.db.add_task("Urgence","pdg",priority=1)
        # a, urgence, c : ne saute pas l'urgence pour composer un lot.
        self.assertFalse(eligible_pair(self.db.next_tasks(10)))

    def test_disabled_isolation_does_not_starve_legacy(self):
        a=self.task("recherche",priority=1)
        self.cfg.data["runtime"]["isolated_documents_enabled"]=False
        legacy=self.db.add_task("Historique","atelier",priority=3)
        self.cfg.data["runtime"]["max_tasks_per_cycle"]=1
        llm=FakeLLM([[tu("complete_task",{"result":"Historique terminé"})]])
        stats=self.cycle(lambda tid: self.fail("Aucun worker autorisé"),llm)
        self.assertEqual(stats["ran"],1)
        self.assertEqual(self.db.task(legacy)["status"],"done")
        self.assertEqual(self.db.task(a)["attempts"],0)

    def test_same_client_refused_before_any_claim(self):
        a,b=self.task("recherche"),self.task("atelier")
        client=FakeLLM([])
        stats=self.cycle(lambda tid:client)
        self.assertIsNotNone(stats["error"])
        self.assertEqual(client.calls,[])
        self.assertTrue(all(self.db.task(t)["attempts"]==0 for t in (a,b)))

    def test_fatal_error_drains_pair_and_does_not_start_third(self):
        a,b=self.task("recherche"),self.task("atelier")
        c=self.task("developpement")
        self.cfg.data["runtime"]["max_tasks_per_cycle"]=3
        barrier=Barrier(2,timeout=30)
        def factory(tid):
            class Model(FakeLLM):
                def complete(inner,*args,**kw):
                    barrier.wait()
                    if tid==a:
                        raise LLMError("Erreur fictive",status=401)
                    return super().complete(*args,**kw)
            path = isolated_root(tid)+"/note.md"
            return Model([[tu("write_file",{"path":path,"content":"Document fictif"}),
                           tu("complete_task",{"result":path,"deliverables":[path]})]],
                         usage={"input_tokens":100,"output_tokens":50})
        stats=self.cycle(factory)
        self.assertIsNotNone(stats["error"])
        self.assertEqual(self.db.task(b)["status"],"done")
        self.assertEqual(self.db.task(c)["attempts"],0)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_reservations")[0],0)

    def test_cycle_limit_one_uses_sequential_model_only(self):
        a,b=self.task("recherche"),self.task("atelier")
        self.cfg.data["runtime"]["max_tasks_per_cycle"]=1
        path=isolated_root(a)+"/note.md"
        llm=FakeLLM([[tu("write_file",{"path":path,"content":"Fictif"}),
                      tu("complete_task",{"result":path,"deliverables":[path]})]])
        stats=self.cycle(lambda tid:self.fail("Lot interdit avec une seule place"),llm)
        self.assertEqual(stats["ran"],1)
        self.assertEqual(self.db.task(a)["status"],"done")
        self.assertEqual(self.db.task(b)["attempts"],0)

    def assert_competing_budget(self, cap_kind):
        # Deux appels demandent chacun 0,02024 USD (1 000 tokens entrée,
        # 1 024 sortie, prix fictifs 10 USD/million). Un seul tient dans 0,03.
        a,b=self.task("recherche"),self.task("atelier")
        third=self.task("developpement")
        self.cfg.data["runtime"].update(max_tasks_per_cycle=3,max_output_tokens=1024)
        self.cfg.data["budget"].update(daily_usd=1.0,monthly_usd=2.0,per_task_usd=0.5)
        self.cfg.data["missions"]["max_usd_per_mission"]=1.0
        # Les tarifs unitaires non-LLM sont des nombres (web_search_per_call, etc.).
        # Les conserver : compute_cost les consulte même avec zéro recherche.
        for model, price in self.cfg.data["prices"].items():
            if isinstance(price, dict) and "input" in price and "output" in price:
                self.cfg.data["prices"][model]={"input":10.0,"output":10.0}
        if cap_kind=="mission":
            self.cfg.data["missions"]["max_usd_per_mission"]=0.03
        else:
            self.cfg.data["budget"][cap_kind+"_usd"]=0.03
        denied=Event()
        calls=[]
        actual_reserve=BatchControl.reserve

        def reserve(batch,guard,*args,**kwargs):
            try:
                return actual_reserve(batch,guard,*args,**kwargs)
            except BudgetExceeded:
                denied.set()
                raise

        def factory(tid):
            class Model(FakeLLM):
                def complete(inner,*args,**kwargs):
                    calls.append(tid)
                    if not denied.wait(30):
                        raise AssertionError("Le concurrent aurait dû être refusé avant règlement.")
                    # La réservation est encore active pendant le refus concurrent.
                    return super().complete(*args,**kwargs)
            path = isolated_root(tid)+"/note.md"
            return Model([[tu("write_file",{"path":path,"content":"Document fictif"}),
                           tu("complete_task",{"result":path,"deliverables":[path]})]],
                         usage={"input_tokens":100,"output_tokens":50})

        with patch("ai_studio.llm.estimate_input_tokens",return_value=1000), patch.object(BatchControl,"reserve",reserve):
            stats=self.cycle(factory)
        self.assertTrue(denied.is_set(), f"Réservation attendue refusée : stats={stats}, appels={calls}")
        self.assertEqual(len(calls),1)
        self.assertIn(calls[0],(a,b))
        winner=self.db.task(calls[0])
        self.assertEqual(winner["outcome"],"completed",f"État gagnant : {winner['status']}, résultat={winner['result']}, stats={stats}")
        self.assertEqual(self.db.task(third)["attempts"],0)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_reservations")[0],0)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations WHERE state='settled'")[0],1)
        self.assertAlmostEqual(self.db.spent("day"),0.0015,places=6)
        self.assertLessEqual(self.db.spent("day"),0.03)
        self.assertTrue(stats["paused"] or stats["error"])

    def test_concurrent_model_calls_respect_day_cap(self):
        self.assert_competing_budget("daily")

    def test_concurrent_model_calls_respect_month_cap(self):
        self.assert_competing_budget("monthly")

    def test_concurrent_model_calls_respect_mission_cap(self):
        self.assert_competing_budget("mission")

    def test_uncertain_call_stops_new_admissions_but_drains_already_admitted(self):
        a,b=self.task("recherche"),self.task("atelier")
        c=self.task("developpement")
        self.cfg.data["runtime"]["max_tasks_per_cycle"]=3
        both=Barrier(2,timeout=30)
        stopped=Event()
        original_stop=BatchControl.stop
        calls=[]
        lock=Lock()

        def stop(batch):
            original_stop(batch)
            stopped.set()

        def factory(tid):
            path=isolated_root(tid)+"/note.md"
            class Model(FakeLLM):
                def complete(inner,*args,**kwargs):
                    with lock:
                        calls.append(tid)
                    both.wait()
                    if tid==a:
                        raise LLMError("Transport fictif incertain",uncertain=True)
                    if not stopped.wait(30):
                        raise AssertionError("Le lot aurait dû être arrêté.")
                    return super().complete(*args,**kwargs)
            return Model([[tu("write_file",{"path":path,"content":"Document partiel"})]],
                         usage={"input_tokens":100,"output_tokens":50})

        with patch.object(BatchControl,"stop",stop):
            stats=self.cycle(factory)
        self.assertCountEqual(calls,[a,b])
        self.assertIsNotNone(stats["error"])
        self.assertEqual(self.db.task(a)["status"],"blocked")
        self.assertEqual(self.db.task(b)["status"],"blocked")
        self.assertEqual(self.db.task(c)["attempts"],0)
        self.assertTrue((self.cfg.workspace/isolated_root(b)/"note.md").is_file())
        row=self.db.one("SELECT task_id,state,reserved_usd FROM budget_operations WHERE state='uncertain'")
        self.assertEqual((row["task_id"],row["state"]),(a,"uncertain"))
        self.assertGreater(row["reserved_usd"],0)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_reservations")[0],1)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations WHERE state='settled'")[0],1)

    def test_incident_survives_new_studio_and_disabled_flags(self):
        from ai_studio.parallel_incident import KEY
        from ai_studio.db import DB
        _a,_b=self.task("recherche"),self.task("atelier")
        client=FakeLLM([])
        self.assertIsNotNone(self.cycle(lambda tid:client)["error"])
        marker=self.db.kv_get(KEY)
        self.assertTrue(marker)
        self.cfg.data["runtime"].update(isolated_documents_enabled=False,parallel_documents_enabled=False)
        legacy=self.db.add_task("Historique","atelier",priority=1)
        other=DB(self.cfg.db_path)
        try:
            studio=Studio(self.cfg,other,client)
            studio.recover()
            with patch.object(studio,"schedule_reviews") as reviews, patch("ai_studio.orchestrator.commerce.sync_all") as sync:
                stats=studio.cycle()
            self.assertIsNotNone(stats["error"])
            reviews.assert_not_called()
            sync.assert_not_called()
            self.assertEqual(other.kv_get(KEY),marker)
            self.assertEqual(other.task(legacy)["attempts"],0)
        finally:
            other.conn.close()
        self.assertEqual(client.calls,[])

    def test_crash_after_marker_before_claim_blocks_next_cycle(self):
        from ai_studio.parallel_incident import KEY
        a,b=self.task("recherche"),self.task("atelier")
        def crash(*args,**kw):
            self.assertTrue(self.db.kv_get(KEY))
            raise RuntimeError("Panne fictive")
        with patch("ai_studio.parallel_documents.run_pair",side_effect=crash):
            with self.assertRaisesRegex(RuntimeError,"Panne fictive"):
                self.cycle(lambda tid:self.fail("Client interdit"))
        self.assertTrue(self.db.kv_get(KEY))
        self.assertEqual(self.db.task(a)["attempts"],0)
        self.assertEqual(self.db.task(b)["attempts"],0)
        self.assertIsNotNone(self.cycle(lambda tid:self.fail("Reprise interdite"))["error"])

    def test_partial_pair_does_not_clear_marker(self):
        from ai_studio.parallel_incident import KEY
        a,b=self.task("recherche"),self.task("atelier")
        def factory(tid):
            return FakeLLM([[tu("complete_task",{"result":"Brouillon fictif","outcome":"partial"})]],
                           usage={"input_tokens":100,"output_tokens":50})
        stats=self.cycle(factory)
        self.assertIsNotNone(stats["error"])
        self.assertTrue(self.db.kv_get(KEY))
        for tid in (a,b):
            self.assertEqual(self.db.task(tid)["outcome"],"partial")
        self.assertIsNotNone(self.cycle(lambda tid:self.fail("Reprise interdite"))["error"])

    def test_marker_insert_failure_prevents_client_construction(self):
        import sqlite3
        from ai_studio.parallel_incident import KEY
        a,b=self.task("recherche"),self.task("atelier")
        self.db.run("CREATE TRIGGER fictive_batch_failure BEFORE INSERT ON kv "
                    "WHEN NEW.k='parallel_document_batch:v1:unresolved' "
                    "BEGIN SELECT RAISE(ABORT,'fictif'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.cycle(lambda tid:self.fail("Aucun client avant marqueur durable"))
        self.assertIsNone(self.db.kv_get(KEY))
        self.assertEqual(self.db.task(a)["attempts"],0)
        self.assertEqual(self.db.task(b)["attempts"],0)
        self.assertFalse(self.db.conn.in_transaction)

    def test_unknown_marker_blocks_general_cycle_even_without_parallel_flags(self):
        from ai_studio.parallel_incident import KEY
        self.db.kv_set(KEY,"")
        self.cfg.data["runtime"].update(isolated_documents_enabled=False,parallel_documents_enabled=False)
        tid=self.db.add_task("Historique","atelier")
        llm=FakeLLM([])
        stats=self.cycle(lambda tid:self.fail("Aucun départ"),llm)
        self.assertIsNotNone(stats["error"])
        self.assertEqual(self.db.kv_get(KEY),"")
        self.assertEqual(self.db.task(tid)["attempts"],0)
        self.assertEqual(llm.calls,[])
