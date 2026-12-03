"""Consolidation de sources fictives, aucune exécution modèle ni publication."""
import hashlib
import json
import os
import zipfile
from unittest.mock import patch

from ai_studio import missions, isolated_evidence, isolated_consolidation as consolidation
from ai_studio.agents import ROLES
from ai_studio.tools import ToolContext, run_tool
from ai_studio.workspace_io import isolated_root
from test_core import Base


class IsolatedConsolidationTest(Base):
    def setUp(self):
        super().setUp()
        self.cfg.data["runtime"]["isolated_documents_enabled"] = True
        self.oid = self.db.add_objective("Objectif documentaire fictif")
        missions.assign_pm(self.db, "objectif", self.oid)
        self.a, self.pa = self.source("recherche", b"Note A")
        self.b, self.pb = self.source("atelier", b"Note B")
        self.ctx = self.context()

    def source(self, agent, data):
        tid = self.db.add_task("Note fictive", agent, objective_id=self.oid,
                               created_by="chef_projet", execution_scope="isolated_document")
        self.db.claim_task(tid, 0)
        rel = isolated_root(tid) + "/note.md"
        path = self.cfg.workspace / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        proof = isolated_evidence.capture(self.cfg,self.db,tid,self.oid,[rel])
        isolated_evidence.finish_with_manifest(self.cfg,self.db,tid,self.oid,1,proof,"Fictif",0)
        return tid,path

    def context(self, agent="chef_projet", oid=None):
        tid = self.db.add_task("Consolidation fictive",agent,objective_id=self.oid if oid is None else oid)
        self.db.claim_task(tid,0)
        return ToolContext(self.cfg,self.db,agent,self.db.task(tid),list(ROLES),claimed_attempt=1)

    def test_exact_copies_provenance_and_no_external_effects(self):
        result = consolidation.consolidate(self.ctx,[self.b,self.a])
        proof = result["manifest"]
        self.assertEqual(proof["objective_id"],self.oid)
        self.assertEqual(proof["coordinator_task_id"],self.ctx.task["id"])
        self.assertEqual([f["task_id"] for f in proof["files"]],[self.a,self.b])
        with zipfile.ZipFile(self.cfg.workspace/result["path"]) as z:
            self.assertEqual(json.loads(z.read("manifest.json")),proof)
            self.assertEqual(hashlib.sha256(z.read("manifest.json")).hexdigest(),result["manifest_sha256"])
            for item, data in zip(proof["files"],(b"Note A",b"Note B")):
                self.assertEqual(z.read(item["member"]),data)
                self.assertEqual(item["attempt"],1)
                self.assertEqual(item["sha256"],hashlib.sha256(data).hexdigest())
        self.assertEqual(self.pa.read_bytes(),b"Note A")
        self.assertEqual(self.pb.read_bytes(),b"Note B")
        self.assertEqual(self.db.pending_approvals(),[])
        self.assertEqual(self.db.task_cost(self.ctx.task["id"]),0)
        self.assertIn("Refusé",run_tool("read_file",self.ctx,{"path":result["path"]}))

    def test_existing_version_is_not_overwritten(self):
        result=consolidation.consolidate(self.ctx,[self.a,self.b])
        path=self.cfg.workspace/result["path"]
        before=path.read_bytes()
        with self.assertRaisesRegex(ValueError,"existante"):
            consolidation.consolidate(self.ctx,[self.b,self.a])
        self.assertEqual(path.read_bytes(),before)
        self.assertEqual(list(path.parent.glob(".consolidation-*")),[])

    def test_other_mission_and_nonmanager_refused(self):
        other=self.db.add_objective("Autre objectif fictif")
        for ctx in (self.context("chef_projet",other),self.context("juridique"),self.context("atelier")):
            with self.assertRaises(ValueError):
                consolidation.consolidate(ctx,[self.a])

    def test_disabled_stale_or_finished_context_refused(self):
        self.cfg.data["runtime"]["isolated_documents_enabled"]=False
        with self.assertRaises(ValueError):
            consolidation.consolidate(self.ctx,[self.a])
        self.cfg.data["runtime"]["isolated_documents_enabled"]=True
        self.ctx.finished=True
        with self.assertRaises(ValueError):
            consolidation.consolidate(self.ctx,[self.a])
        self.ctx.finished=False
        self.db.set_task(self.ctx.task["id"],attempts=2)
        with self.assertRaises(ValueError):
            consolidation.consolidate(self.ctx,[self.a])

    def test_changed_source_refused_before_archive_creation(self):
        self.pa.write_bytes(b"Modifie")
        with self.assertRaises(ValueError):
            consolidation.consolidate(self.ctx,[self.a,self.b])
        self.assertFalse((self.cfg.workspace/"travaux-isoles"/"consolidations").exists())

    def test_copy_failure_removes_temporary_and_preserves_sources(self):
        with patch.object(consolidation,"_copy_member",side_effect=OSError("Panne fictive")):
            with self.assertRaises(OSError):
                consolidation.consolidate(self.ctx,[self.a,self.b])
        folder=self.cfg.workspace/"travaux-isoles"/"consolidations"
        self.assertEqual(list(folder.rglob("*.zip")),[])
        self.assertEqual(list(folder.rglob(".consolidation-*")),[])
        self.assertEqual(self.pa.read_bytes(),b"Note A")

    def test_duplicate_invalid_ids_and_limits_refused(self):
        for ids in ([],[self.a,self.a],[True],[99999],[self.a,2**63]):
            with self.assertRaises(ValueError):
                consolidation.consolidate(self.ctx,ids)
        with patch.object(consolidation,"MAX_BYTES",10):
            with self.assertRaises(ValueError):
                consolidation.consolidate(self.ctx,[self.a,self.b])

    def test_durable_tool_receipt_and_idempotent_retry(self):
        out=run_tool("consolidate_isolated",self.ctx,{"task_ids":[self.a,self.b]})
        self.assertIn("Identifiant du reçu",out)
        fingerprint=out.split("Identifiant du reçu : ")[1].splitlines()[0]
        self.assertEqual(len(fingerprint),64)
        self.assertEqual(out,run_tool("consolidate_isolated",self.ctx,{"task_ids":[self.b,self.a]}))
        from ai_studio.db import DB
        other=DB(self.cfg.db_path)
        try:
            self.assertIsNotNone(other.kv_get(consolidation._receipt_key(fingerprint)))
        finally:
            other.conn.close()
        self.assertIn("Reçu vérifié",run_tool("verify_isolated_consolidation",self.context("pdg"),{"receipt_id":fingerprint}))
        self.assertEqual(self.db.pending_approvals(),[])

    def test_orphan_archive_is_not_adopted(self):
        result=consolidation.consolidate(self.ctx,[self.a])
        original=(self.cfg.workspace/result["path"]).read_bytes()
        self.assertIn("Refusé",run_tool("consolidate_isolated",self.ctx,{"task_ids":[self.a]}))
        self.assertIsNone(self.db.kv_get(consolidation._receipt_key(result["manifest_sha256"])))
        self.assertEqual((self.cfg.workspace/result["path"]).read_bytes(),original)

    def test_modified_archive_refused(self):
        receipt=consolidation.consolidate(self.ctx,[self.a],durable=True)
        path=self.cfg.workspace/receipt["path"]
        with path.open("ab") as stream:
            stream.write(b"alteration")
        with self.assertRaisesRegex(ValueError,"modifiée"):
            consolidation.verify_receipt(self.ctx,receipt["manifest_sha256"])
        self.assertIn("Refusé",run_tool("consolidate_isolated",self.ctx,{"task_ids":[self.a]}))

    def test_source_change_after_archive_refuses_reuse(self):
        receipt=consolidation.consolidate(self.ctx,[self.a],durable=True)
        self.pa.write_bytes(b"Modification")
        self.assertIn("Refusé",run_tool("verify_isolated_consolidation",self.ctx,{"receipt_id":receipt["manifest_sha256"]}))

    def test_receipt_cross_mission_and_nonmanager_refused(self):
        receipt=consolidation.consolidate(self.ctx,[self.a],durable=True)
        other=self.db.add_objective("Autre objectif fictif")
        for ctx in (self.context("pdg",other),self.context("juridique"),self.context("atelier")):
            self.assertIn("Refusé",run_tool("verify_isolated_consolidation",ctx,{"receipt_id":receipt["manifest_sha256"]}))
            self.assertIn("Refusé",run_tool("consolidate_isolated",ctx,{"task_ids":[self.a]}))

    def test_receipt_insert_failure_leaves_orphan_for_review(self):
        import sqlite3
        self.db.run("CREATE TRIGGER fictive_receipt_failure BEFORE INSERT ON kv "
                    "WHEN NEW.k LIKE 'isolated_consolidation:v1:%' BEGIN SELECT RAISE(ABORT,'fictif'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            consolidation.consolidate(self.ctx,[self.a],durable=True)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM kv WHERE k LIKE 'isolated_consolidation:v1:%'")[0],0)
        folder=self.cfg.workspace/"travaux-isoles"/"consolidations"
        self.assertEqual(len(list(folder.rglob("*.zip"))),1)
        self.assertFalse(self.db.conn.in_transaction)
        self.assertIn("Refusé",run_tool("consolidate_isolated",self.ctx,{"task_ids":[self.a]}))
