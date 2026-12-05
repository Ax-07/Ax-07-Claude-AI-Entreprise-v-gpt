"""Primitives et contrat isolé candidats (pas de worker ni réseau)."""
import os
from pathlib import Path
from unittest.mock import patch

from ai_studio.agents import ROLES
from ai_studio.tools import ToolContext, allowed_tools, run_tool
from ai_studio.workspace_io import atomic_output, isolated_root, write_gate
from test_core import Base


class WorkspaceIOTest(Base):
    def ctx(self, agent="atelier", isolated=False):
        from ai_studio import missions
        oid = self.db.add_objective("Objectif documentaire fictif")
        missions.assign_pm(self.db, "objectif", oid)
        tid = self.db.add_task("Travail fictif", agent, objective_id=oid, created_by="chef_projet",
                               execution_scope="isolated_document" if isolated else "legacy")
        self.db.set_task(tid, status="running")
        return ToolContext(self.cfg, self.db, agent, self.db.task(tid), list(ROLES),
                           isolated_task_id=tid if isolated else None)

    def put(self, ctx, path, text="Fictif", append=False):
        return run_tool("write_file", ctx, {"path": path, "content": text, "append": append})

    def test_isolated_scope_denies_other_tasks_and_parent(self):
        a, b = self.ctx(isolated=True), self.ctx(isolated=True)
        pa, pb = isolated_root(a.task["id"]), isolated_root(b.task["id"])
        self.assertIn("enregistré", self.put(a, pa+"/note.md"))
        self.assertIn("enregistré", self.put(b, pb+"/note.md"))
        for path in (pb+"/note.md", pa+"/../tache-"+str(b.task["id"])+"/note.md", "public.md"):
            self.assertIn("Refusé", self.put(a, path, "Intrusion"))
            self.assertIn("Refusé", run_tool("read_file", a, {"path": path}))
        self.assertEqual((self.cfg.workspace / pb / "note.md").read_text(), "Fictif")
        self.assertIn("note.md", run_tool("list_files", a, {"folder": pa}))

    def test_isolated_dispatcher_only_permits_explicit_tools(self):
        a = self.ctx(isolated=True)
        self.assertEqual(allowed_tools(a), {"complete_task","write_file","read_file","inspect_pdf","list_files","create_pdf"})
        for tool in ("seo_check","delegate_task","request_owner_decision","package_files","deliver_order","render_video","remember","fetch_url"):
            self.assertIn("Refusé", run_tool(tool, a, {}))
        self.assertEqual(self.db.pending_approvals(), [])
        a.isolated_task_id += 1
        self.assertEqual(allowed_tools(a), frozenset())

    def test_legacy_cannot_write_or_read_unattested_reserved_namespace(self):
        a, b = self.ctx(isolated=True), self.ctx("chef_projet")
        path = isolated_root(a.task["id"]) + "/note.md"
        self.assertIn("enregistré", self.put(a, path))
        self.assertIn("Refusé", self.put(b, path, "Ecrasement"))
        self.assertIn("Refusé", self.put(b, "public/../"+path, "Ecrasement"))
        self.assertIn("Refusé", run_tool("read_file", b, {"path": path}))

    def test_isolated_hardlink_refused(self):
        a = self.ctx(isolated=True)
        path = isolated_root(a.task["id"]) + "/note.md"
        self.assertIn("enregistré", self.put(a, path))
        source = self.cfg.workspace / path
        alias = source.with_name("alias.md")
        os.link(source, alias)
        self.assertIn("alias", self.put(a, path, "Intrusion"))
        self.assertIn("alias", run_tool("read_file", a, {"path": str(alias.relative_to(self.cfg.workspace))}))
        self.assertEqual(source.read_text(), "Fictif")

    def test_atomic_output_keeps_old_version_on_failure(self):
        dest = self.cfg.workspace / "old.md"
        dest.write_text("Ancien")
        with self.assertRaises(RuntimeError):
            with atomic_output(dest) as tmp:
                tmp.write_text("Tronqué")
                raise RuntimeError("Panne fictive")
        self.assertEqual(dest.read_text(), "Ancien")
        self.assertEqual(list(dest.parent.glob(".ecriture-*")), [])
        with atomic_output(dest) as tmp:
            tmp.write_text("Nouveau")
        self.assertEqual(dest.read_text(), "Nouveau")

    def test_append_and_limit_preserve_existing_file(self):
        a = self.ctx()
        self.assertIn("enregistré", self.put(a, "note.md", "A"*199999))
        self.assertIn("complété", self.put(a, "note.md", "B", append=True))
        self.assertIn("trop gros", self.put(a, "note.md", "C", append=True))
        self.assertEqual((self.cfg.workspace/"note.md").read_bytes(), b"A"*199999+b"B")
        with write_gate(self.cfg):
            self.assertIn("Erreur", self.put(a, "note.md", "Intrusion"))
        self.assertEqual((self.cfg.workspace/"note.md").stat().st_size, 200000)

    def test_package_root_and_aliased_members_refused(self):
        a = self.ctx("developpement")
        self.assertIn("Refusé", run_tool("package_files", a, {"folder": ".", "name": "root"}))
        self.assertIn("enregistré", self.put(a, "site/index.html"))
        source = self.cfg.workspace/"site"/"index.html"
        os.link(source, source.with_name("alias.html"))
        self.assertIn("alias", run_tool("package_files", a, {"folder":"site","name":"site"}))
        self.assertFalse((self.cfg.workspace/"site.zip").exists())

    def test_isolated_pdf_creates_only_local_output(self):
        a = self.ctx(isolated=True)
        path = isolated_root(a.task["id"])+"/rapport.html"
        self.assertIn("enregistré", self.put(a,path,"<html><body>Fictif</body></html>"))
        def render(cfg, src, dest):
            self.assertIn("Fictif",src.read_text())
            dest.write_bytes(b"%PDF-1.4\n"+b"x"*1500)
            return dest
        with patch("ai_studio.pdf.html_to_pdf",side_effect=render) as convert:
            self.assertIn("PDF créé", run_tool("create_pdf",a,{"path":path}))
            self.assertIn("déjà présent", run_tool("create_pdf",a,{"path":path}))
            self.assertIn("Refusé", run_tool("create_pdf",a,{"path":"autre.html"}))
            self.assertEqual(convert.call_count,1)
        self.assertTrue((self.cfg.workspace/path).with_suffix(".pdf").exists())
        self.assertFalse(self.db.pending_approvals())
