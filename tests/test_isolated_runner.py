"""Raccordement séquentiel du contrat isolé ; fournisseur fictif."""
import sqlite3

from ai_studio import missions, schema_migrations as schema
from ai_studio.agents import ROLES
from ai_studio.db import DB
from ai_studio.runner import run_task
from ai_studio.tools import ToolContext, allowed_tools, run_tool
from ai_studio.workspace_io import isolated_root
from test_core import Base, FakeLLM, tu


class IsolatedRunnerTest(Base):
    def setUp(self):
        super().setUp()
        self.oid = self.db.add_objective("Production documentaire fictive")
        self.pm = missions.assign_pm(self.db, "objectif", self.oid)

    def task(self, **kw):
        return self.db.add_task("Document", "recherche", "Rédige un document fictif autonome.",
                                objective_id=self.oid, created_by="chef_projet",
                                execution_scope="isolated_document", **kw)

    def enable(self):
        self.cfg.data["runtime"]["isolated_documents_enabled"] = True

    def test_disabled_default_does_not_claim_or_spend(self):
        tid = self.task()
        llm = FakeLLM([])
        self.assertEqual(run_task(self.cfg, self.db, llm, self.guard, self.db.task(tid)), "skipped")
        self.assertEqual(self.db.task(tid)["attempts"], 0)
        self.assertEqual(self.db.task_cost(tid), 0)
        self.assertEqual(llm.calls, [])

    def test_real_runner_only_offers_isolated_tools_and_writes_own_folder(self):
        self.enable()
        tid = self.task()
        path = isolated_root(tid)+"/note.md"
        llm = FakeLLM([
            [tu("write_file", {"path": "catalogue.md", "content": "Intrusion"}),
             tu("request_owner_decision", {"question": "Fictif", "context": "Fictif"})],
            [tu("write_file", {"path": path, "content": "Document fictif"})],
            [tu("complete_task", {"result": path, "deliverables": [path]}),
             tu("write_file", {"path": path, "content": "Écrasement"})],
        ], usage={"input_tokens":100, "output_tokens":50})
        self.assertEqual(run_task(self.cfg, self.db, llm, self.guard, self.db.task(tid)), "done")
        self.assertEqual(self.db.task(tid)["outcome"], "completed")
        self.assertEqual((self.cfg.workspace/path).read_text(encoding="utf-8"), "Document fictif")
        self.assertFalse((self.cfg.workspace/"catalogue.md").exists())
        self.assertFalse(self.db.pending_approvals())
        for call in llm.calls:
            self.assertEqual({t["name"] for t in call["tools"]},
                             {"complete_task","write_file","read_file","inspect_pdf","list_files"})
        self.assertIn("Refusé", str(llm.calls[1]["messages"]))
        from ai_studio.isolated_evidence import load_verified
        self.assertEqual(load_verified(self.cfg,self.db,tid,self.oid)["files"][0]["path"],path)

    def test_marker_survives_reopen_and_cannot_be_downgraded(self):
        tid = self.task()
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.set_task(tid, execution_scope="legacy")
        self.db.conn.rollback()
        other = DB(self.cfg.db_path)
        try:
            self.assertEqual(other.task(tid)["execution_scope"], "isolated_document")
        finally:
            other.conn.close()
        self.assertEqual(self.db.task(self.pm)["execution_scope"], "legacy")

    def test_legacy_context_cannot_dispatch_isolated_task(self):
        tid = self.task()
        self.db.set_task(tid, status="running")
        ctx = ToolContext(self.cfg,self.db,"recherche",self.db.task(tid),list(ROLES))
        self.assertEqual(allowed_tools(ctx), frozenset())
        self.assertIn("Refusé",run_tool("write_file",ctx,{"path":"public.md","content":"Fictif"}))

    def test_false_marker_and_archived_objective_refused(self):
        tid = self.task()
        self.db.set_task(tid,status="running")
        ctx = ToolContext(self.cfg,self.db,"recherche",self.db.task(tid),list(ROLES),isolated_task_id=tid)
        self.assertTrue(allowed_tools(ctx))
        self.db.run("UPDATE objectives SET status='archived' WHERE id=?",(self.oid,))
        self.assertEqual(allowed_tools(ctx),frozenset())
        with self.assertRaises(ValueError):
            self.task()

    def test_creation_refuses_command_nonproducer_and_unmanaged_objective(self):
        with self.assertRaises(ValueError):
            self.task(order_ref=123)
        with self.assertRaises(ValueError):
            self.db.add_task("Fictif","ventes",objective_id=self.oid,created_by="chef_projet",execution_scope="isolated_document")
        with self.assertRaises(ValueError):
            self.db.add_task("Fictif","recherche",objective_id=self.db.add_objective("Non piloté"),created_by="chef_projet",execution_scope="isolated_document")

    def test_version_two_upgrade_preserves_legacy_and_blocks_old_reader(self):
        # Reconstruire un schéma v2 réel à partir de la base de test : SQLite
        # moderne permet DROP COLUMN, sans conserver le trigger du lot v3.
        self.db.run("DROP TRIGGER task_execution_scope_immutable")
        self.db.run("ALTER TABLE tasks DROP COLUMN execution_scope")
        self.db.run("DELETE FROM _hq_schema_migrations WHERE version>=3")
        self.db.run("PRAGMA user_version=2")
        other = DB(self.cfg.db_path)
        try:
            self.assertEqual(other.task(self.pm)["execution_scope"], "legacy")
            self.assertEqual(schema.check_version(other.conn,schema.STUDIO_MIGRATIONS),len(schema.STUDIO_MIGRATIONS))
            with self.assertRaises(schema.SchemaError):
                schema.check_version(other.conn,schema.STUDIO_MIGRATIONS[:2])
        finally:
            other.conn.close()

    def test_isolated_completion_requires_real_file_and_can_correct(self):
        self.enable()
        tid = self.task()
        path = isolated_root(tid)+"/note.md"
        llm = FakeLLM([
            [tu("complete_task", {"result":"Fichier annoncé", "deliverables":[path]})],
            [tu("write_file", {"path":path,"content":"Document corrigé"}),
             tu("complete_task", {"result":"Fichier produit","deliverables":[path]})]
        ],usage={"input_tokens":100,"output_tokens":50})
        self.assertEqual(run_task(self.cfg,self.db,llm,self.guard,self.db.task(tid)),"done")
        self.assertEqual(self.db.task(tid)["outcome"],"completed")
        self.assertIn("preuve matérielle invalide",str(llm.calls[1]["messages"]))
        from ai_studio.isolated_evidence import load_verified
        self.assertEqual(load_verified(self.cfg,self.db,tid,self.oid)["files"][0]["path"],path)

    def test_partial_isolated_completion_does_not_create_manifest(self):
        self.enable()
        tid = self.task()
        path = isolated_root(tid)+"/note.md"
        llm = FakeLLM([[tu("write_file",{"path":path,"content":"Brouillon"}),
                        tu("complete_task",{"result":"Incomplet","outcome":"partial","deliverables":[path]})]])
        self.assertEqual(run_task(self.cfg,self.db,llm,self.guard,self.db.task(tid)),"done")
        self.assertEqual(self.db.task(tid)["outcome"],"partial")
        from ai_studio.isolated_evidence import manifest_key
        self.assertIsNone(self.db.kv_get(manifest_key(tid,1)))

    def test_invalidated_proof_with_same_attempt_becomes_partial(self):
        from unittest.mock import patch
        from ai_studio.isolated_evidence import manifest_key
        self.enable()
        tid = self.task()
        path = isolated_root(tid)+"/note.md"
        llm = FakeLLM([[tu("write_file",{"path":path,"content":"Fictif"}),
                        tu("complete_task",{"result":"Fictif","deliverables":[path]})]])
        with patch("ai_studio.isolated_evidence.finish_with_manifest",side_effect=ValueError("Preuve divergente")):
            self.assertEqual(run_task(self.cfg,self.db,llm,self.guard,self.db.task(tid)),"done")
        self.assertEqual(self.db.task(tid)["outcome"],"partial")
        self.assertIsNone(self.db.kv_get(manifest_key(tid,1)))

    def test_concurrent_state_change_is_not_overwritten_on_proof_refusal(self):
        from unittest.mock import patch
        from ai_studio.isolated_evidence import manifest_key
        self.enable()
        tid = self.task()
        path = isolated_root(tid)+"/note.md"
        llm = FakeLLM([[tu("write_file",{"path":path,"content":"Fictif"}),
                        tu("complete_task",{"result":"Fictif","deliverables":[path]})]])
        def changed(*args):
            self.db.set_task(tid,status="blocked",result="Décision concurrente fictive")
            raise ValueError("Preuve divergente")
        with patch("ai_studio.isolated_evidence.finish_with_manifest",side_effect=changed):
            self.assertEqual(run_task(self.cfg,self.db,llm,self.guard,self.db.task(tid)),"blocked")
        row=self.db.task(tid)
        self.assertEqual(row["status"],"blocked")
        self.assertEqual(row["result"],"Décision concurrente fictive")
        self.assertIsNone(self.db.kv_get(manifest_key(tid,1)))

    def test_partial_terminal_cas_refuses_other_attempt_or_existing_proof(self):
        from ai_studio.isolated_evidence import finish_partial, manifest_key
        self.enable()
        tid=self.task()
        self.assertIsNotNone(self.db.claim_task(tid,0))
        self.assertFalse(finish_partial(self.db,tid,self.oid,2,"Ancienne tentative",0))
        self.assertEqual(self.db.task(tid)["status"],"running")
        for manager in (None, ""):
            self.db.run("UPDATE objectives SET project_manager=? WHERE id=?",(manager,self.oid))
            self.assertFalse(finish_partial(self.db,tid,self.oid,1,"Mission non pilotée",0))
            self.assertEqual(self.db.task(tid)["status"],"running")
        self.db.run("UPDATE objectives SET project_manager='chef_projet' WHERE id=?",(self.oid,))
        self.db.kv_set(manifest_key(tid,1),"preuve interne fictive")
        self.assertFalse(finish_partial(self.db,tid,self.oid,1,"Ne pas écraser",0))
        self.assertEqual(self.db.kv_get(manifest_key(tid,1)),"preuve interne fictive")
        self.assertEqual(self.db.task(tid)["status"],"running")
