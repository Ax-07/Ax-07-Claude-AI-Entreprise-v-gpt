"""R08 : file réelle SQLite, processus Python fictifs, aucun GPU ni réseau."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch

from ai_studio import local_ai as ai, local_ai_worker as worker, backup
from test_core import Base

GPU = "GPU-12345678-1234-1234-1234-123456789abc"
HW = {"gpus": [{"uuid": GPU, "free_mib": 12000}]}
CODE = Path(__file__).resolve().parents[1]
HEADER = """
import json, os, sys, time
from pathlib import Path
from ai_studio import local_ai as ai
from ai_studio.local_ai_worker import config
cfg = config(sys.argv[1])
"""


class LocalRecoveryTest(Base):
    def install(self):
        return ai.enqueue(self.cfg, {"kind": "install"}, start=lambda c: None)["id"]

    def fake_generation(self, key=None, prompt="Scène fictive"):
        # Aucun environnement, modèle ou matériel réel n'est consulté.
        body = {"kind": "generate", "prompt": prompt}
        if key is not None:
            body["request_id"] = key
        p = {**ai.DEFAULT, "gpus": [GPU]}
        with patch.object(ai, "runtime_ready", return_value=True), patch.object(ai, "model_ready", return_value=True), patch.object(ai, "hardware", return_value=HW), patch.object(ai, "profile", return_value=p):
            return ai.enqueue(self.cfg, body, start=lambda c: None)

    def spawn(self, body, *args):
        p = subprocess.Popen([sys.executable, "-c", HEADER + body, str(self.dir), *map(str,args)],
                             cwd=str(CODE), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, env=ai.child_env())
        self.addCleanup(self.stop, p)
        return p

    @staticmethod
    def stop(p):
        if p.poll() is None:
            p.kill()
        p.communicate(timeout=20)

    def wait_file(self, path, process):
        deadline = time.monotonic() + 25
        while not path.exists():
            if process.poll() is not None:
                self.fail("Processus fictif arrêté avant le point de contrôle : " + str(process.returncode))
            if time.monotonic() > deadline:
                self.fail("Point de contrôle non atteint")
            time.sleep(.025)

    def test_two_processes_atomic_claim_only_one_winner(self):
        jid = self.install()
        go = self.dir / "go"
        code = """
deadline = time.monotonic() + 25
while not Path(sys.argv[2]).exists():
    if time.monotonic() > deadline: sys.exit(3)
    time.sleep(.02)
job = ai.claim(cfg)
print(json.dumps(job["id"] if job else None), flush=True)
"""
        ps = [self.spawn(code, go) for _ in range(2)]
        go.touch()
        results = []
        for p in ps:
            out, err = p.communicate(timeout=35)
            self.assertEqual(p.returncode, 0, err)
            results.append(json.loads(out))
        self.assertEqual(results.count(jid), 1)
        self.assertEqual(results.count(None), 1)
        self.assertEqual(ai.job_state(self.cfg, jid), "running")
        self.assertEqual(ai.recover(self.cfg)["interrupted"], 1)
        self.assertEqual(ai.job_state(self.cfg, jid), "interrupted")

    def test_surviving_child_prevents_recovery_until_real_kill(self):
        jid = self.install()
        queued = self.fake_generation()["id"]
        job = ai.claim(self.cfg)
        token = job["claim_token"]
        ready = self.dir / "child.ready"
        p = self.spawn("""
with ai.worker_access(cfg), ai.child_gate(cfg):
    assert ai.begin_child(cfg, int(sys.argv[2]), sys.argv[3])
    Path(sys.argv[4]).touch()
    time.sleep(120)
""", jid, token, ready)
        self.wait_file(ready, p)
        with self.assertRaisesRegex(ai.EngineError, "encore actif"):
            ai.recover(self.cfg)
        with self.assertRaises(ai.EngineError):
            ai.resume(self.cfg, {"confirm": True}, start=lambda c: self.fail("démarrage interdit"))
        worker.supervise(self.cfg)  # ne doit pas récupérer ni démarrer de charge
        self.assertEqual(ai.job_state(self.cfg, jid), "running")
        self.assertEqual(ai.job_state(self.cfg, queued), "queued")
        p.kill()
        p.communicate(timeout=20)
        result = ai.recover(self.cfg)
        self.assertEqual(result, {"interrupted": 1, "queued": 1, "unresolved": 1})
        self.assertIsNone(ai.claim(self.cfg))
        self.assertIsNone(ai.begin_child(self.cfg, jid, token))
        with self.assertRaises(ai.EngineError):
            ai.update(self.cfg, jid, token, state="done")
        with self.assertRaises(ai.EngineError):
            ai.resume(self.cfg, {"confirm": "true"}, start=lambda c: self.fail("démarrage interdit"))
        launched = []
        self.assertEqual(ai.resume(self.cfg, {"confirm": True}, start=lambda c: launched.append(True))["unresolved"], 0)
        self.assertEqual(launched, [True])
        self.assertEqual(ai.claim(self.cfg)["id"], queued)
        self.assertEqual(ai.job_state(self.cfg, jid), "interrupted")

    def test_abrupt_supervisor_exit_keeps_queued_and_revokes_claim(self):
        jid = self.install()
        second = self.fake_generation()["id"]
        p = self.spawn("""
with ai.worker_access(cfg), ai.supervisor_gate(cfg):
    assert ai.claim(cfg)["id"] == int(sys.argv[2])
    os._exit(73)
""", jid)
        out, err = p.communicate(timeout=30)
        self.assertEqual(p.returncode, 73, err)
        with ai.store(self.cfg) as db:
            token = db.execute("SELECT claim_token FROM jobs WHERE id=?", (jid,)).fetchone()[0]
        self.assertTrue(token)
        self.assertEqual(ai.recover(self.cfg)["interrupted"], 1)
        self.assertEqual(ai.recover(self.cfg)["interrupted"], 0)
        self.assertEqual(ai.job_state(self.cfg, second), "queued")
        self.assertIsNone(ai.begin_child(self.cfg, jid, token))
        with self.assertRaises(ai.EngineError):
            ai.update(self.cfg, jid, token, progress=50)

    def test_partial_video_after_abrupt_child_exit_is_never_replayed(self):
        jid = self.fake_generation("fictif-1")["id"]
        job = ai.claim(self.cfg)
        p = self.spawn("""
with ai.worker_access(cfg), ai.child_gate(cfg):
    assert ai.begin_child(cfg, int(sys.argv[2]), sys.argv[3])
    out = ai.root(cfg)/"outputs"
    out.mkdir(exist_ok=True)
    (out/(sys.argv[2]+".tmp.mp4")).write_bytes(b"partiel fictif")
    os._exit(73)
""", jid, job["claim_token"])
        out, err = p.communicate(timeout=30)
        self.assertEqual(p.returncode, 73, err)
        self.assertEqual(ai.recover(self.cfg)["interrupted"], 1)
        self.assertEqual((ai.root(self.cfg)/"outputs"/f"{jid}.tmp.mp4").read_bytes(), b"partiel fictif")
        with self.assertRaises(ai.EngineError):
            ai.output(self.cfg, jid)
        with self.assertRaises(ai.EngineError):
            self.fake_generation("autre")
        self.assertEqual(self.fake_generation("fictif-1"), {"id": jid, "reused": True})
        with self.assertRaisesRegex(backup.BackupError, "interrompue"):
            backup.make_backup(self.cfg, self.db, "fictif")
        ai.resume(self.cfg, {"confirm": True}, start=lambda c: self.fail("aucune tâche en attente"))
        self.assertIsNone(ai.claim(self.cfg))
        self.assertEqual(ai.job_state(self.cfg, jid), "interrupted")
        self.assertEqual(self.fake_generation("fictif-1")["id"], jid)
        self.assertNotEqual(self.fake_generation("nouveau-choix")["id"], jid)

    def test_idempotence_and_token_fences_terminal_generation(self):
        jid = self.fake_generation("cle")["id"]
        self.assertEqual(self.fake_generation("cle"), {"id": jid, "reused": True})
        with self.assertRaises(ai.EngineError):
            self.fake_generation("cle", "Autre prompt")
        with self.assertRaises(ai.EngineError):
            self.fake_generation("autre-cle")
        job = ai.claim(self.cfg)
        token = job["claim_token"]
        self.assertNotIn("claim_token", ai.jobs(self.cfg)[0])
        self.assertIsNone(ai.begin_child(self.cfg, jid, "faux"))
        self.assertIsNotNone(ai.begin_child(self.cfg, jid, token))
        self.assertIsNone(ai.begin_child(self.cfg, jid, token))
        with self.assertRaises(ai.EngineError):
            ai.update(self.cfg, jid, "faux", progress=100)
        with self.assertRaises(ai.EngineError):
            ai.update(self.cfg, jid, token, state="done")
        out = ai.root(self.cfg)/"outputs"
        out.mkdir()
        (out/f"{jid}.mp4").write_bytes(b"video fictive")
        ai.update(self.cfg, jid, token, state="done", progress=100)
        self.assertEqual(ai.output(self.cfg, jid), b"video fictive")
        self.assertEqual(self.fake_generation("cle"), {"id": jid, "reused": True})
        with self.assertRaises(ai.EngineError):
            ai.update(self.cfg, jid, token, state="failed")
        self.assertEqual(ai.job_state(self.cfg, jid), "done")

    def test_supervisor_child_cycle_and_duplicate_child_no_effect(self):
        jid = self.install()
        seen = []
        def transport(args, log, *, env=None, timeout=7200):
            token = env["HQ_LOCAL_JOB_TOKEN"]
            self.assertEqual(worker.child(self.cfg, jid, token), 0)
            self.assertEqual(worker.child(self.cfg, jid, token), 2)
        with patch.object(worker, "run_command", side_effect=transport), patch.object(worker, "install", side_effect=lambda c,l: seen.append(True)):
            worker.supervise(self.cfg)
        self.assertEqual(seen, [True])
        self.assertEqual(ai.job_state(self.cfg, jid), "done")
        self.assertIsNone(ai.claim(self.cfg))

    def test_failed_launch_leaves_queue_not_false_terminal_state(self):
        def fail(cfg):
            raise OSError("fictif")
        jid = ai.enqueue(self.cfg, {"kind": "install"}, start=fail)["id"]
        self.assertEqual(ai.job_state(self.cfg, jid), "queued")
        seen = []
        ai.resume(self.cfg, {"confirm": True}, start=lambda c: seen.append(True))
        self.assertEqual(seen, [True])

    def test_legacy_running_schema_recovers_without_destroying_rows(self):
        import sqlite3
        path = ai.root(self.cfg)/"engine.sqlite"
        with sqlite3.connect(path) as con:
            con.execute("CREATE TABLE jobs (id INTEGER PRIMARY KEY AUTOINCREMENT,kind TEXT NOT NULL,state TEXT NOT NULL,payload TEXT NOT NULL,created REAL NOT NULL,updated REAL NOT NULL,progress INTEGER NOT NULL DEFAULT 0,message TEXT NOT NULL DEFAULT '',gpu TEXT,worker_pid INTEGER)")
            con.execute("INSERT INTO jobs(kind,state,payload,created,updated) VALUES ('generate','running','{}',1,1)")
            con.execute("INSERT INTO jobs(kind,state,payload,created,updated) VALUES ('install','queued','{}',1,1)")
        con.close()
        self.assertEqual(ai.recover(self.cfg), {"interrupted": 1, "queued": 1, "unresolved": 1})
        self.assertEqual([(j["id"],j["state"]) for j in ai.jobs(self.cfg)], [(2,"queued"),(1,"interrupted")])
        self.assertIsNone(ai.claim(self.cfg))

    def test_interprocess_same_request_is_one_job_and_replay_ignores_busy_gpu(self):
        go = self.dir / "enqueue.go"
        code = """
from unittest.mock import patch
p = {**ai.DEFAULT, "gpus": ["GPU-12345678-1234-1234-1234-123456789abc"]}
hw = {"gpus": [{"uuid": p["gpus"][0], "free_mib": 12000}]}
deadline = time.monotonic() + 25
while not Path(sys.argv[2]).exists():
    if time.monotonic() > deadline: sys.exit(3)
    time.sleep(.02)
with patch.object(ai,"runtime_ready",return_value=True), patch.object(ai,"model_ready",return_value=True), patch.object(ai,"hardware",return_value=hw), patch.object(ai,"profile",return_value=p):
    result = ai.enqueue(cfg, {"kind":"generate","prompt":"Scène fictive","request_id":"meme-requete"}, start=lambda c:None)
    print(json.dumps(result), flush=True)
"""
        ps = [self.spawn(code, go) for _ in range(2)]
        go.touch()
        results = []
        for proc in ps:
            out, err = proc.communicate(timeout=35)
            self.assertEqual(proc.returncode, 0, err)
            results.append(json.loads(out))
        self.assertEqual(results[0]["id"], results[1]["id"])
        self.assertEqual(sum(bool(x.get("reused")) for x in results), 1)
        self.assertEqual(len(ai.jobs(self.cfg)), 1)
        p = {**ai.DEFAULT, "gpus": [GPU]}
        with patch.object(ai,"profile",return_value=p), patch.object(ai,"hardware",side_effect=AssertionError("GPU non consulté")), patch.object(ai,"runtime_ready",return_value=False):
            self.assertEqual(ai.enqueue(self.cfg, {"kind":"generate","prompt":"Scène fictive","request_id":"meme-requete"},
                                        start=lambda c:self.fail("aucune relance")), {"id":results[0]["id"],"reused":True})
