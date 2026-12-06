"""Primitives d'écriture de l'espace de travail (pas de worker ni réseau)."""
import os

from ai_studio.agents import ROLES
from ai_studio.tools import ToolContext, run_tool
from ai_studio.workspace_io import atomic_output, write_gate
from test_core import Base


class WorkspaceIOTest(Base):
    def ctx(self, agent="atelier"):
        from ai_studio import missions
        oid = self.db.add_objective("Objectif documentaire fictif")
        missions.assign_pm(self.db, "objectif", oid)
        tid = self.db.add_task("Travail fictif", agent, objective_id=oid, created_by="chef_projet")
        self.db.set_task(tid, status="running")
        return ToolContext(self.cfg, self.db, agent, self.db.task(tid), list(ROLES))

    def put(self, ctx, path, text="Fictif", append=False):
        return run_tool("write_file", ctx, {"path": path, "content": text, "append": append})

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
