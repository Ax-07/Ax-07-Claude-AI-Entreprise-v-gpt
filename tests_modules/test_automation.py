"""Offline phase B tests, including competing independent Python processes."""
import copy
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from ai_studio.automation.validation import InvalidWorkflow, validate, parse, canonical, MAX_BYTES
from ai_studio.automation.workflows import Repository, Conflict, ExchangeDisabled, NotFound
from ai_studio.automation.contracts import DenyAllAuthorization, Operation
from ai_studio.automation.registry import BLOCKS, AGENTS
from ai_studio.agents import ROLES

def document():
    def node(id, kind, config):
        return {"id": id, "type": kind, "type_version": 1, "config": config, "position": {"x": 0, "y": 0}}
    return {
        "schema_version": 1, "name": "Demo", "description": "", "autonomy": 3, "enabled": False,
        "nodes": [node("start", "trigger.manual", {}),
                  node("research", "agent.task", {"agent_id": "recherche", "instruction": "Test"}),
                  node("review", "control.approval", {"action": "accept_draft"})],
        "edges": [{"from": "start", "output": "event", "to": "research", "input": "trigger"},
                  {"from": "research", "output": "result", "to": "review", "input": "document"}],
        "budget": {"currency": "USD", "max_run_microusd": 0, "max_day_microusd": 0,
                   "max_month_microusd": 0, "max_step_microusd": 0},
        "limits": {"max_steps": 10, "max_iterations": 0, "max_parallel_steps": 1,
                   "max_duration_seconds": 300, "max_retries": 0}}

class ValidationTests(unittest.TestCase):
    def test_graph(self):
        self.assertEqual(validate(document()), (("start", "research", "review"), ("agent.request", "approval.request")))
        self.assertEqual(set(AGENTS), set(ROLES))
        with self.assertRaises(TypeError):
            BLOCKS[("evil", 1)] = None

    def test_invalid_documents(self):
        mutations = [
            lambda d: d.update(schema_version=True),
            lambda d: d.update(schema_version=2),
            lambda d: d.update(enabled=True),
            lambda d: d.update(permissions=["admin"]),
            lambda d: d.update(autonomy=5),
            lambda d: d["nodes"][1].update(type="python.exec"),
            lambda d: d["nodes"][1].update(type_version=2),
            lambda d: d["nodes"][1]["config"].update(agent_id="unknown"),
            lambda d: d["nodes"][1]["config"].update(command="shell"),
            lambda d: d["nodes"][1]["config"].update(instruction="x"*4001),
            lambda d: d["nodes"][1]["config"].update(instruction=123),
            lambda d: d["nodes"][1].update(id="start"),
            lambda d: d["nodes"][1].update(position={"x": True,"y":0}),
            lambda d: d["edges"][0].update(output="missing"),
            lambda d: d["edges"][0].update(to="missing"),
            lambda d: d["edges"][0].update(to="review", input="document"),
            lambda d: d["edges"].append(copy.deepcopy(d["edges"][0])),
            lambda d: d["edges"].pop(),
            lambda d: d["budget"].update(max_run_microusd=-1),
            lambda d: d["budget"].update(max_step_microusd=1),
            lambda d: d["limits"].update(max_retries=1),
            lambda d: d["limits"].update(max_parallel_steps=2),
            lambda d: d["limits"].update(max_steps=2),
            lambda d: d["limits"].update(max_duration_seconds=901),
        ]
        for i, mutate in enumerate(mutations):
            with self.subTest(i=i):
                d = document()
                mutate(d)
                with self.assertRaises(InvalidWorkflow):
                    validate(d)

    def test_cycle(self):
        d = document()
        d["nodes"][2] = {"id":"review","type":"logic.condition","type_version":1,
                         "config":{"operator":"contains","value":"x"},"position":{"x":0,"y":0}}
        d["edges"][0] = {"from":"review","output":"yes","to":"research","input":"trigger"}
        with self.assertRaisesRegex(InvalidWorkflow, "cycle"):
            validate(d)

    def test_json_boundary(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}', b'{"x":1e999}', b'{"x":1.0}', b'\xff', b'['*2000, b' '*100001):
            with self.subTest(raw=raw[:20]), self.assertRaises(InvalidWorkflow):
                parse(raw)
        self.assertEqual(parse(canonical(document())), document())

    def test_deny_all(self):
        self.assertFalse(DenyAllAuthorization().permits(Operation("w",1,"r","s","k","h"), "agent.request"))

class RepositoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "automation.db"
        self.repo = Repository(self.path)
        self.wid = self.repo.create(document(), author="owner")

    def test_versions_and_reopen(self):
        d = document()
        d["name"] = "Second"
        self.assertEqual(self.repo.save(self.wid, d, expected_version=1, author="owner"), 2)
        d["name"] = "Changed outside"
        repo = Repository(self.path)
        self.assertEqual(repo.get(self.wid)["document"]["name"], "Second")
        self.assertEqual(repo.get(self.wid, 1)["document"]["name"], "Demo")
        self.assertEqual([x["version"] for x in repo.history(self.wid)], [1,2])
        with self.assertRaises(Conflict):
            repo.save(self.wid, d, expected_version=1, author="owner")
        with self.assertRaises(NotFound):
            repo.get(self.wid, 3)

    def test_duplicate(self):
        wid = self.repo.duplicate(self.wid, expected_version=1, name="Copy", author="another")
        self.assertNotEqual(wid, self.wid)
        self.assertEqual(self.repo.get(wid)["version"], 1)
        self.assertEqual(self.repo.get(wid)["author"], "another")
        self.assertEqual(self.repo.get(wid)["document"]["name"], "Copy")
        self.assertEqual(self.repo.get(self.wid)["document"]["name"], "Demo")

    def test_exchange(self):
        with self.assertRaises(ExchangeDisabled):
            self.repo.export_json(self.wid)
        with self.assertRaises(ExchangeDisabled):
            self.repo.import_json(b"{}", author="owner")
        repo = Repository(self.path, exchange_enabled=True)
        payload = parse(repo.export_json(self.wid))
        self.assertEqual(set(payload), {"exchange_version","document"})
        payload["document"]["enabled"] = True
        wid = repo.import_json(canonical(payload), author="new_owner")
        self.assertNotEqual(wid, self.wid)
        self.assertFalse(repo.get(wid)["document"]["enabled"])
        self.assertEqual(repo.get(wid)["author"], "new_owner")
        payload["document"]["permissions"] = ["admin"]
        with self.assertRaises(InvalidWorkflow):
            repo.import_json(canonical(payload), author="owner")

    def test_database_guards(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            for sql in ("UPDATE automation_versions SET digest='changed'",
                        "DELETE FROM automation_versions"):
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute(sql)
            db.execute("PRAGMA user_version=999")
        with self.assertRaises(RuntimeError):
            Repository(self.path)

    def test_replace_cannot_mutate_version(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA recursive_triggers=OFF")
            for verb in ("INSERT OR REPLACE", "REPLACE"):
                with self.subTest(verb=verb), self.assertRaises(sqlite3.IntegrityError):
                    db.execute(verb + " INTO automation_versions SELECT workflow_id,version,document,'changed',author,created_at FROM automation_versions")
        self.assertEqual(self.repo.get(self.wid, 1)["document"], document())

    def test_additive_migration_v1(self):
        before = self.repo.get(self.wid)
        # Reconstruct the old v1 schema in a disposable fixture, not a real database.
        with closing(sqlite3.connect(self.path)) as db, db:
            for trigger in ("automation_log_run_insert","automation_log_run_update","automation_log_step_update"):
                db.execute("DROP TRIGGER " + trigger)
            db.execute("DROP TABLE automation_connector_receipts")
            db.execute("DROP TABLE automation_template_instances")
            db.execute("DROP TABLE automation_template_versions")
            db.execute("DROP TABLE automation_design_decisions")
            db.execute("DROP TABLE automation_design_proposals")
            db.execute("DROP TABLE automation_business_exchanges")
            db.execute("DROP TABLE automation_directory_reviews")
            db.execute("DROP TABLE automation_directory_versions")
            db.execute("DROP TABLE automation_schedule_occurrences")
            db.execute("DROP TABLE automation_schedules")
            db.execute("DROP TABLE automation_run_events")
            for table in ("automation_mock_events","automation_mock_operations","automation_mock_contexts","automation_mock_policy"):
                db.execute("DROP TABLE " + table)
            db.execute("DROP TABLE automation_steps")
            db.execute("DROP TABLE automation_runs")
            db.execute("DROP TRIGGER automation_versions_no_replace")
            db.execute("PRAGMA user_version=1")
        repo = Repository(self.path)
        self.assertEqual(repo.get(self.wid), before)
        with closing(sqlite3.connect(self.path)) as db, db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 10)
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT OR REPLACE INTO automation_versions SELECT * FROM automation_versions")

    def test_corrupted_head_fails_closed(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE automation_workflows SET head=9 WHERE id=?", (self.wid,))
        with self.assertRaisesRegex(RuntimeError, "history integrity"):
            self.repo.get(self.wid)
        with self.assertRaisesRegex(RuntimeError, "history integrity"):
            self.repo.save(self.wid, document(), expected_version=9, author="owner")

    def test_corrupted_document_fails_closed(self):
        # Corruption fixture only. Arbitrary SQL/schema admin is not a security boundary.
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DROP TRIGGER automation_versions_no_update")
            db.execute("UPDATE automation_versions SET document=? WHERE workflow_id=?", (b"{}", self.wid))
        with self.assertRaisesRegex(RuntimeError, "version integrity"):
            self.repo.get(self.wid)
        with self.assertRaisesRegex(RuntimeError, "version integrity"):
            self.repo.save(self.wid, document(), expected_version=1, author="owner")

    def test_python_only_types_rejected(self):
        d = document()
        d["nodes"] = tuple(d["nodes"])
        with self.assertRaises(InvalidWorkflow):
            self.repo.create(d, author="owner")
        with self.assertRaises(InvalidWorkflow):
            self.repo.save(self.wid, d, expected_version=1, author="owner")

    def test_exchange_at_document_size_limit(self):
        d = document()
        d["nodes"] = d["nodes"][:1]
        d["edges"] = []
        d["limits"]["max_steps"] = 50
        for i in range(25):
            nid = "agent" + str(i)
            d["nodes"].append({"id":nid,"type":"agent.task","type_version":1,
                "config":{"agent_id":"recherche","instruction":"x"},"position":{"x":0,"y":0}})
            d["edges"].append({"from":"start","output":"event","to":nid,"input":"trigger"})
        remaining = MAX_BYTES - len(canonical(d))
        for node in d["nodes"][1:]:
            extra = min(3999, remaining)
            node["config"]["instruction"] += "x" * extra
            remaining -= extra
        self.assertEqual(remaining, 0)
        self.assertEqual(len(canonical(d)), MAX_BYTES)
        repo = Repository(self.path, exchange_enabled=True)
        wid = repo.create(d, author="owner")
        payload = repo.export_json(wid)
        self.assertGreater(len(payload), MAX_BYTES)
        imported = repo.import_json(payload, author="owner")
        self.assertEqual(repo.get(imported)["document"], d)
        with self.assertRaises(InvalidWorkflow):
            repo.import_json(payload + b" "*100, author="owner")

    def test_foreign_db_not_migrated(self):
        path = self.path.with_name("foreign.db")
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE business (id INTEGER)")
        with self.assertRaises(RuntimeError):
            Repository(path)
        with closing(sqlite3.connect(path)) as db, db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 0)

    def test_invalid_save_atomic(self):
        d = document()
        d["enabled"] = True
        with self.assertRaises(InvalidWorkflow):
            self.repo.save(self.wid, d, expected_version=1, author="owner")
        self.assertEqual(len(self.repo.history(self.wid)), 1)

    def test_threads(self):
        def save(i):
            repo = Repository(self.path)
            d = document()
            d["name"] = str(i)
            try:
                return repo.save(self.wid, d, expected_version=1, author="owner")
            except Conflict:
                return "conflict"
        with ThreadPoolExecutor(max_workers=8) as pool:
            result = list(pool.map(save, range(8)))
        self.assertEqual(result.count(2), 1)
        self.assertEqual(result.count("conflict"), 7)

    def test_processes(self):
        script = """
import sys
from ai_studio.automation.workflows import Repository, Conflict
repo = Repository(sys.argv[1])
doc = repo.get(sys.argv[2], 1)["document"]
doc["name"] = sys.argv[3]
try:
    repo.save(sys.argv[2], doc, expected_version=1, author="owner")
    print("won")
except Conflict:
    print("conflict")
"""
        processes = []
        try:
            for i in range(4):
                processes.append(subprocess.Popen([sys.executable, "-c", script, str(self.path), self.wid, str(i)],
                                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
            results = []
            for p in processes:
                stdout, stderr = p.communicate(timeout=30)
                self.assertEqual(p.returncode, 0, stderr)
                results.append(stdout.strip())
            self.assertEqual(results.count("won"), 1)
            self.assertEqual(results.count("conflict"), 3)
            self.assertEqual(len(self.repo.history(self.wid)), 2)
        finally:
            for p in processes:
                if p.poll() is None:
                    p.kill()
                    p.communicate()
