"""P1 R03 : acquisitions concurrentes, récupération sûre, sans réseau."""
import concurrent.futures
import subprocess
import sys
import threading
import time
from pathlib import Path

from ai_studio.db import DB
from ai_studio.llm import BudgetGuard
from ai_studio.orchestrator import Studio
from ai_studio.process_lock import MaintenanceBusy, scheduler_gate, task_gate
from ai_studio.runner import run_task
from test_core import Base, FakeLLM, tu


class TaskConcurrencyTest(Base):
    def test_two_connections_only_one_claim_wins(self):
        tid = self.db.add_task("Tâche fictive", "recherche")
        barrier = threading.Barrier(2, timeout=15)

        def claim():
            db = DB(self.cfg.db_path)
            try:
                snapshot = db.task(tid)
                barrier.wait()
                row = db.claim_task(tid, snapshot["attempts"])
                return row is not None
            finally:
                db.conn.close()

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(claim) for _ in range(2)]
            self.assertEqual(sorted(f.result(timeout=45) for f in futures), [False, True])
        self.assertEqual(self.db.task(tid)["status"], "running")
        self.assertEqual(self.db.task(tid)["attempts"], 1)

    def test_stale_completed_task_cannot_call_model_again(self):
        tid = self.db.add_task("Tâche fictive", "recherche")
        stale = self.db.task(tid)
        llm = FakeLLM([[tu("complete_task", {"result": "Résultat fictif"})]])
        self.assertEqual(run_task(self.cfg, self.db, llm, self.guard, stale), "done")
        self.assertEqual(run_task(self.cfg, self.db, llm, self.guard, stale), "skipped")
        self.assertEqual(len(llm.calls), 1)
        self.assertEqual(self.db.task(tid)["attempts"], 1)

    def test_stale_attempt_cannot_claim_new_pending_attempt(self):
        tid = self.db.add_task("Tâche fictive", "recherche")
        stale = self.db.task(tid)
        self.assertIsNotNone(self.db.claim_task(tid, 0))
        self.db.set_task(tid, status="pending")
        llm = FakeLLM([])
        self.assertEqual(run_task(self.cfg, self.db, llm, self.guard, stale), "skipped")
        self.assertEqual(llm.calls, [])
        self.assertEqual(self.db.task(tid)["attempts"], 1)

    def test_recover_excludes_active_execution_and_preserves_running_task(self):
        tid = self.db.add_task("Tâche fictive", "recherche")
        self.assertIsNotNone(self.db.claim_task(tid, 0))
        studio = Studio(self.cfg, self.db, FakeLLM([]))
        with task_gate(self.cfg.db_path):
            with self.assertRaises(MaintenanceBusy):
                studio.recover()
            self.assertEqual(self.db.task(tid)["status"], "running")
        studio.recover()
        self.assertEqual(self.db.task(tid)["status"], "blocked")
        self.assertIn("relance explicite", self.db.task(tid)["result"])
        self.assertEqual(self.db.task(tid)["attempts"], 1)
        self.assertEqual(studio.cycle()["ran"], 0)

    def test_scheduler_contention_skips_cycle_without_side_effects(self):
        tid = self.db.add_task("Tâche fictive", "recherche")
        llm = FakeLLM([])
        studio = Studio(self.cfg, self.db, llm)
        with scheduler_gate(self.cfg.db_path):
            result = studio.cycle()
            self.assertTrue(result["busy"])
            self.assertEqual(result["ran"], 0)
            with self.assertRaises(MaintenanceBusy):
                studio.recover()
        self.assertEqual(llm.calls, [])
        self.assertEqual(self.db.task(tid)["status"], "pending")
        self.assertIsNone(self.db.kv_get("last_cycle_at"))

    def test_two_processes_cannot_execute_same_task_or_recover_live_claim(self):
        tid = self.db.add_task("Tâche fictive", "recherche")
        stale = self.db.task(tid)
        ready = self.dir / "runner-ready"
        release = self.dir / "runner-release"
        script = (
            "import sys, time\n"
            "from pathlib import Path\n"
            "from ai_studio.config import load_config\n"
            "from ai_studio.db import DB\n"
            "from ai_studio.llm import BudgetGuard\n"
            "from ai_studio.runner import run_task\n"
            "cfg=load_config(Path(sys.argv[1]))\n"
            "db=DB(cfg.db_path)\n"
            "class Model:\n"
            "    def complete(self, *args):\n"
            "        Path(sys.argv[3]).write_text('ready')\n"
            "        end=time.monotonic()+45\n"
            "        while not Path(sys.argv[4]).exists():\n"
            "            if time.monotonic()>end: raise RuntimeError('timeout')\n"
            "            time.sleep(.02)\n"
            "        return {'content':[{'type':'text','text':'Résultat fictif'}],"
            "'stop_reason':'end_turn','usage':{'input_tokens':100,'output_tokens':20}}\n"
            "try:\n"
            "    print(run_task(cfg,db,Model(),BudgetGuard(cfg,db),db.task(int(sys.argv[2]))))\n"
            "finally: db.conn.close()\n"
        )
        proc = subprocess.Popen([sys.executable, "-c", script, str(self.dir), str(tid),
                                 str(ready), str(release)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            end = time.monotonic() + 30
            while not ready.exists() and proc.poll() is None and time.monotonic() < end:
                time.sleep(.02)
            self.assertTrue(ready.exists(), "Le processus n'a pas atteint le modèle fictif")
            llm = FakeLLM([])
            self.assertEqual(run_task(self.cfg, self.db, llm, self.guard, stale), "skipped")
            self.assertEqual(llm.calls, [])
            with self.assertRaises(MaintenanceBusy):
                Studio(self.cfg, self.db, llm).recover()
            self.assertEqual(self.db.task(tid)["status"], "running")
        finally:
            release.touch()
            try:
                out, err = proc.communicate(timeout=45)
            except subprocess.TimeoutExpired:
                proc.kill()
                out, err = proc.communicate()
        self.assertEqual(proc.returncode, 0, err)
        self.assertEqual(out.strip(), "done")
        self.assertEqual(self.db.task(tid)["status"], "done")
        self.assertEqual(self.db.task(tid)["attempts"], 1)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM events WHERE kind='start' AND task_id=?", (tid,))[0], 1)

    def test_real_process_exit_leaves_claim_blocked_until_explicit_retry(self):
        tid = self.db.add_task("Tâche fictive", "recherche")
        script = (
            "import os, sys\n"
            "from pathlib import Path\n"
            "from ai_studio.config import load_config\n"
            "from ai_studio.db import DB\n"
            "from ai_studio.process_lock import task_gate\n"
            "cfg=load_config(Path(sys.argv[1])); db=DB(cfg.db_path)\n"
            "with task_gate(cfg.db_path):\n"
            "    assert db.claim_task(int(sys.argv[2]), 0) is not None\n"
            "    os._exit(73)\n"
        )
        proc = subprocess.run([sys.executable, "-c", script, str(self.dir), str(tid)],
                              capture_output=True, text=True, timeout=45)
        self.assertEqual(proc.returncode, 73, proc.stderr)
        self.assertEqual(self.db.task(tid)["status"], "running")
        studio = Studio(self.cfg, self.db, FakeLLM([]))
        studio.recover()
        self.assertEqual(self.db.task(tid)["status"], "blocked")
        self.assertEqual(self.db.task(tid)["attempts"], 1)
        self.assertEqual(studio.cycle()["ran"], 0)
        # Même commande que la relance propriétaire, après vérification explicite.
        self.db.run("UPDATE tasks SET status='pending', attempts=0 WHERE id=? AND status='blocked'", (tid,))
        llm = FakeLLM([[tu("complete_task", {"result": "Résultat après contrôle"})]])
        self.assertEqual(run_task(self.cfg, self.db, llm, self.guard, self.db.task(tid)), "done")
