"""Concurrence réelle de threads avec modèles fictifs ; aucun réseau."""
from threading import Barrier, Lock
from unittest.mock import patch

from ai_studio import missions
from ai_studio.orchestrator import Studio
from ai_studio.parallel_documents import eligible_pair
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
                          [tu("complete_task",{"result":path})]],
                         usage={"input_tokens":100,"output_tokens":50})
        stats = self.cycle(factory)
        self.assertEqual(stats["ran"],2)
        self.assertIsNone(stats["error"])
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
            return Model([[tu("complete_task",{"result":"Document fictif"})]],
                         usage={"input_tokens":100,"output_tokens":50})
        stats=self.cycle(factory)
        self.assertIsNotNone(stats["error"])
        self.assertEqual(self.db.task(b)["status"],"done")
        self.assertEqual(self.db.task(c)["attempts"],0)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_reservations")[0],0)

    def test_cycle_limit_one_uses_sequential_model_only(self):
        a,b=self.task("recherche"),self.task("atelier")
        self.cfg.data["runtime"]["max_tasks_per_cycle"]=1
        llm=FakeLLM([[tu("complete_task",{"result":"Fictif"})]])
        stats=self.cycle(lambda tid:self.fail("Lot interdit avec une seule place"),llm)
        self.assertEqual(stats["ran"],1)
        self.assertEqual(self.db.task(a)["status"],"done")
        self.assertEqual(self.db.task(b)["attempts"],0)
