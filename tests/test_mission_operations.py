"""Raccordements opérationnels de mission, sans fournisseur ni réseau."""
from unittest.mock import patch
from ai_studio import missions
from ai_studio.agents import ROLES
from ai_studio.tools import ToolContext, run_tool
from test_core import Base


class MissionOperationsTest(Base):
    def setUp(self):
        super().setUp()
        self.oid = self.db.add_objective("Catalogue interne")
        self.pm = missions.assign_pm(self.db, "objectif", self.oid)
        self.db.set_task(self.pm, status="running")
        self.ctx = ToolContext(self.cfg, self.db, "chef_projet", self.db.task(self.pm), list(ROLES))

    def delegate(self, title="Diagnostic", description="Relire les documents"):
        return run_tool("delegate_task", self.ctx, {"agent": "atelier", "title": title, "description": description})

    def test_exact_duplicate_and_distinct_steps(self):
        self.assertIn("créée", self.delegate())
        self.assertIn("Doublon", self.delegate("  DIAGNOSTIC ", "Relire  les documents"))
        self.assertIn("créée", self.delegate("Diagnostic", "Autre document"))
        self.assertEqual(len(self.db.q("SELECT id FROM tasks WHERE agent='atelier'")), 2)

    def test_cancel_only_unstarted_duplicate_same_mission(self):
        self.delegate()
        self.delegate("Diagnostic bis")
        a, b = [row[0] for row in self.db.q("SELECT id FROM tasks WHERE agent='atelier' ORDER BY id")]
        other = self.db.add_objective("Autre")
        c = self.db.add_task("Diagnostic", "atelier", objective_id=other, created_by="chef_projet")
        def cancel(target, keep):
            return run_tool("cancel_duplicate_task", self.ctx, {"task_id": target, "keep_id": keep, "reason": "Même travail documentaire"})
        self.assertIn("Refusé", cancel(c, a))
        self.assertIn("Refusé", cancel(a, a))
        self.db.set_task(a, status="running", attempts=1)
        self.assertIn("Refusé", cancel(a, b))
        self.assertIn("annulé", cancel(b, a))
        self.assertEqual(self.db.task(b)["status"], "cancelled")
        self.assertEqual(self.db.task(a)["status"], "running")
        self.assertEqual(self.db.task(c)["status"], "pending")

    def test_cancellation_preserves_approval(self):
        self.delegate()
        self.delegate("Diagnostic bis")
        a, b = [row[0] for row in self.db.q("SELECT id FROM tasks WHERE agent='atelier' ORDER BY id")]
        self.db.add_approval("atelier", b, "decision", {"question": "Continuer ?"}, "Test")
        out = run_tool("cancel_duplicate_task", self.ctx, {"task_id": b, "keep_id": a, "reason": "Même travail documentaire"})
        self.assertIn("Refusé", out)
        self.assertEqual(self.db.task(b)["status"], "pending")

    def test_costs_and_capabilities(self):
        self.delegate()
        aid = self.db.one("SELECT id FROM tasks WHERE agent='atelier'")[0]
        self.db.add_cost("atelier", aid, "test", 100, 100, 0, .012345)
        self.assertIn("0.012345", run_tool("mission_status", self.ctx, {}))
        self.assertIn("0.012345", run_tool("list_tasks", self.ctx, {"agent": "atelier"}))
        detail = run_tool("get_task_result", self.ctx, {"task_id": aid})
        self.assertIn("Relire les documents", detail)
        self.assertIn("0.012345", detail)
        self.assertIn("Solde global disponible", run_tool("budget_status", self.ctx, {}))
        self.assertIn("create_pdf", run_tool("list_agent_capabilities", self.ctx, {"agent": "atelier"}))
        self.assertIn("save_offer", run_tool("list_agent_capabilities", self.ctx, {"agent": "finance"}))
        self.assertNotIn("save_offer", ROLES["chef_projet"].all_tools())

    def test_new_instruction_read_stays_in_mission_scope(self):
        other = self.db.add_objective("Autre mission")
        tid = self.db.add_task("Diagnostic", "atelier", "Consigne privée hors mission", objective_id=other)
        out = run_tool("get_task_result", self.ctx, {"task_id": tid})
        self.assertIn("hors périmètre", out)
        self.assertNotIn("Consigne privée hors mission", out)

    def test_pdf_native_local_no_overwrite_and_scope(self):
        aid = self.db.add_task("PDF", "atelier", objective_id=self.oid)
        ctx = ToolContext(self.cfg, self.db, "atelier", self.db.task(aid), list(ROLES))
        src = self.cfg.workspace / "catalogue.html"
        src.write_text("<html><body>Catalogue</body></html>", encoding="utf-8")
        def render(cfg, local, dest):
            self.assertNotEqual(local, src)
            self.assertEqual(local.read_bytes(), src.read_bytes())
            dest.write_bytes(b"%PDF-1.4\n" + b"x" * 1500)
            return dest
        with patch("ai_studio.pdf.html_to_pdf", side_effect=render) as convert:
            self.assertIn("PDF créé", run_tool("create_pdf", ctx, {"path": "catalogue.html"}))
            self.assertIn("déjà présent", run_tool("create_pdf", ctx, {"path": "catalogue.html"}))
            self.assertIn("hors de l'espace", run_tool("create_pdf", ctx, {"path": "../config.html"}))
            self.assertIn("Refusé", run_tool("create_pdf", self.ctx, {"path": "catalogue.html"}))
            self.assertEqual(convert.call_count, 1)
        self.assertTrue(src.with_suffix(".pdf").read_bytes().startswith(b"%PDF-"))
        self.assertEqual(self.db.q("SELECT id FROM approvals"), [])


    def test_incomplete_mission_cannot_be_declared_achieved_by_bilan(self):
        out = run_tool("close_mission", self.ctx, {"summary": "Mission non atteinte, aucun livrable n'a été produit.", "outcome": "achieved"})
        self.assertIn("refusée", out)
        self.assertEqual(missions.detail(self.db, "objectif", self.oid)["status"], "active")
        out = run_tool("close_mission", self.ctx, {"summary": "Travail suspendu, la production attend une décision de méthode.", "outcome": "paused"})
        self.assertIn("suspendue", out)
        self.assertFalse(missions.detail(self.db, "objectif", self.oid)["declared_done"])

    def test_catalogue_needs_pdf_evidence(self):
        self.db.run("UPDATE objectives SET text=? WHERE id=?", ("Créer un catalogue commercial PDF", self.oid))
        summary = "Le catalogue est annoncé terminé et contrôlé."
        out = run_tool("close_mission", self.ctx, {"summary": summary, "outcome": "achieved", "deliverables": []})
        self.assertIn("refusée", out)
        self.assertIn("PDF", out)
        out = run_tool("close_mission", self.ctx, {"summary": summary, "outcome": "achieved", "deliverables": ["absent.pdf"]})
        self.assertIn("refusée", out)

    def test_catalogue_rejects_internal_and_modified_pdf(self):
        from ai_studio.mission_quality import record_pdf
        self.db.run("UPDATE objectives SET text=? WHERE id=?", ("Créer un catalogue commercial PDF", self.oid))
        html = self.cfg.workspace / "catalogue.html"
        pdf = html.with_suffix(".pdf")
        pdf.write_bytes(b"%PDF-1.4\n/Type /Page\n" + b"x"*1500 + b"\n%%EOF\n")
        html.write_text("<html><body>Document STRICTEMENT INTERNE</body></html>", encoding="utf-8")
        record_pdf(self.db, self.cfg.workspace.resolve(), html, html.read_bytes(), pdf)
        args = {"summary": "Catalogue commercial final livré pour vérification.", "outcome": "achieved", "deliverables": ["catalogue.pdf"]}
        self.assertIn("brouillon interne", run_tool("close_mission", self.ctx, args))
        html.write_text("<html><body>Catalogue commercial de services</body></html>", encoding="utf-8")
        self.assertIn("modifié", run_tool("close_mission", self.ctx, args))
        self.assertEqual(missions.detail(self.db, "objectif", self.oid)["status"], "active")


    def _legal_ctx(self, oid=None):
        tid = self.db.add_task("Relecture documentaire", "juridique", objective_id=oid or self.oid)
        self.db.set_task(tid, status="running")
        return ToolContext(self.cfg, self.db, "juridique", self.db.task(tid), list(ROLES))

    def test_document_review_bound_to_mission_and_version(self):
        path = self.cfg.workspace / "catalogue.html"
        path.write_text("<html><body>Catalogue</body></html>", encoding="utf-8")
        args = {"path": "catalogue.html", "verdict": "favorable_reserves", "notes": "Livrable descriptif possible.",
                "before_sale": "CGV avant vente.", "required_corrections": ""}
        self.assertIn("Refusé", run_tool("record_document_review", self.ctx, args))
        legal = self._legal_ctx()
        self.assertIn("enregistré", run_tool("record_document_review", legal, args))
        self.assertIn("non finalisé", run_tool("get_document_review", self.ctx, {"path": args["path"]}))
        self.db.set_task(legal.task["id"], status="done", outcome="partial")
        out = run_tool("get_document_review", self.ctx, {"path": args["path"]})
        self.assertIn("favorable_reserves", out)
        self.assertIn("CGV avant vente", out)
        other = self.db.add_objective("Autre mission")
        other_pm = missions.assign_pm(self.db, "objectif", other)
        other_ctx = ToolContext(self.cfg, self.db, "chef_projet", self.db.task(other_pm), list(ROLES))
        self.assertIn("Aucun avis", run_tool("get_document_review", other_ctx, {"path": args["path"]}))
        path.write_text("Version changée", encoding="utf-8")
        self.assertIn("périmé", run_tool("get_document_review", self.ctx, {"path": args["path"]}))
        self.assertEqual(self.db.q("SELECT id FROM approvals"), [])

    def test_catalogue_review_blocks_corrections_not_before_sale_reserves(self):
        from ai_studio.mission_quality import record_pdf
        self.db.run("UPDATE objectives SET text=? WHERE id=?", ("Créer un catalogue commercial PDF relu par le juridique", self.oid))
        html = self.cfg.workspace / "catalogue.html"
        pdf = html.with_suffix(".pdf")
        html.write_text("<html><body><h1>Catalogue descriptif</h1><p>Présentation des prestations.</p></body></html>", encoding="utf-8")
        pdf.write_bytes(b"%PDF-1.4\n/Type /Page\n" + b"x"*1500 + b"\n%%EOF\n")
        record_pdf(self.db, self.cfg.workspace.resolve(), html, html.read_bytes(), pdf)
        args = {"summary": "Catalogue descriptif final remis au propriétaire.", "outcome": "achieved", "deliverables": ["catalogue.pdf"]}
        with patch("ai_studio.pdf_reader.compare_source", return_value=(True, "Texte comparable.")):
            self.assertIn("Aucun avis", run_tool("close_mission", self.ctx, args))
            legal = self._legal_ctx()
            review = {"path": "catalogue.html", "verdict": "corrections", "notes": "Corriger le périmètre.",
                      "before_sale": "", "required_corrections": "Préciser le nombre de pages."}
            self.assertIn("enregistré", run_tool("record_document_review", legal, review))
            self.db.set_task(legal.task["id"], status="done")
            self.assertIn("avis corrections", run_tool("close_mission", self.ctx, args))
            legal = self._legal_ctx()
            review.update(verdict="favorable_reserves", notes="Catalogue descriptif acceptable.", before_sale="CGV avant vente.", required_corrections="")
            self.assertIn("enregistré", run_tool("record_document_review", legal, review))
            self.db.set_task(legal.task["id"], status="done", outcome="partial")
            self.assertIn("clôturée", run_tool("close_mission", self.ctx, args))
        self.assertEqual(missions.detail(self.db, "objectif", self.oid)["status"], "done")
        self.assertEqual(self.db.q("SELECT id FROM approvals"), [])

    def test_read_pdf_and_geometry(self):
        from types import SimpleNamespace
        p = self.cfg.workspace / "test.pdf"
        p.write_bytes(b"%PDF-1.4\n")
        xml = b'<html xmlns="http://www.w3.org/1999/xhtml"><body><doc><page width="595" height="842"><word xMin="20" yMin="25" xMax="50" yMax="40">Bonjour</word><word xMin="590" yMin="10" xMax="610" yMax="20">bord</word></page></doc></body></html>'
        def extract(cmd, **kwargs):
            self.assertEqual(cmd[-2], str(p.resolve()))
            self.assertEqual(kwargs["timeout"], 30)
            return SimpleNamespace(returncode=0, stdout=xml if "-bbox-layout" in cmd else b"Bonjour\n89 euros\n\f")
        with patch("ai_studio.pdf_reader.shutil.which", return_value="pdftotext"), patch("ai_studio.pdf_reader.subprocess.run", side_effect=extract):
            out = run_tool("read_file", self.ctx, {"path": "test.pdf"})
            self.assertIn("Bonjour", out)
            self.assertIn("89 euros", out)
            out = run_tool("inspect_pdf", self.ctx, {"path": "test.pdf", "first": 1, "last": 1})
            self.assertIn("1 hors page", out)
            self.assertIn("Bonjour", out)
            self.assertIn("pas une revue visuelle", out)
        self.assertTrue(self.ctx.tainted)

    def test_pdf_unavailable_and_scope(self):
        p = self.cfg.workspace / "test.pdf"
        p.write_bytes(b"%PDF-1.4\n")
        with patch("ai_studio.pdf_reader.shutil.which", return_value=None):
            self.assertIn("introuvable dans PATH", run_tool("read_file", self.ctx, {"path": "test.pdf"}))
            self.assertIn("introuvable dans PATH", run_tool("inspect_pdf", self.ctx, {"path": "test.pdf", "first": 1, "last": 1}))
        self.assertIn("hors de l'espace", run_tool("inspect_pdf", self.ctx, {"path": "../config.pdf", "first": 1, "last": 1}))

    def test_pdf_text_comparison_detects_large_difference(self):
        from ai_studio.pdf_reader import compare_source
        p = self.cfg.workspace / "test.pdf"
        p.write_bytes(b"%PDF-1.4\n")
        html = "<html><body><h1>Catalogue</h1><p>Diagnostic documentaire de cinq pages.</p></body></html>"
        with patch("ai_studio.pdf_reader.available", return_value=True):
            with patch("ai_studio.pdf_reader.text_pages", return_value=["Catalogue Diagnostic documentaire de cinq pages."]):
                ok, msg = compare_source(p, html, 1)
                self.assertTrue(ok)
                self.assertIn("100.0%", msg)
            with patch("ai_studio.pdf_reader.text_pages", return_value=["Autre texte"]):
                self.assertFalse(compare_source(p, html, 1)[0])
            with patch("ai_studio.pdf_reader.text_pages", return_value=[""]):
                self.assertFalse(compare_source(p, html, 1)[0])


    def test_instruction_reused_by_pending_and_future_agents(self):
        from ai_studio.runner import _briefing
        self.db.set_task(self.pm, status="pending", created_by="systeme")
        msg = "Corriger les trois prix. Aucun envoi externe."
        out = missions.relay_owner_instruction(self.db, "objectif", self.oid, msg)
        self.assertIn("Consigne enregistrée", out)
        self.assertEqual(self.db.task(self.pm)["created_by"], "systeme")
        self.assertEqual(self.db.task(self.pm)["priority"], 1)
        self.assertIn(msg, _briefing(self.db, self.db.task(self.pm)))
        self.assertIn(msg, missions.dossier(self.db, "objectif", self.oid))
        self.assertIn("déjà enregistrée", missions.relay_owner_instruction(self.db, "objectif", self.oid, msg))
        tid = self.db.add_task("Corrections", "atelier", objective_id=self.oid)
        self.assertIn(msg, _briefing(self.db, self.db.task(tid)))
        other = self.db.add_task("Autre", "atelier")
        self.assertNotIn(msg, _briefing(self.db, self.db.task(other)))

    def test_static_read_cache_only(self):
        from ai_studio.tools import run_cached_tool
        cache = {}
        args = {"agent": "atelier"}
        self.assertFalse(run_cached_tool("list_agent_capabilities", self.ctx, args, cache)[1])
        self.assertTrue(run_cached_tool("list_agent_capabilities", self.ctx, args, cache)[1])
        self.assertFalse(run_cached_tool("list_tasks", self.ctx, {"agent": "atelier"}, cache)[1])
        self.assertFalse(run_cached_tool("list_agent_capabilities", self.ctx, args, cache)[1])
        self.assertFalse(run_cached_tool("list_tasks", self.ctx, {"agent": "atelier"}, cache)[1])

    def test_document_review_through_native_runner_and_partial_result(self):
        from ai_studio.runner import run_task
        from ai_studio.llm import BudgetGuard
        from test_core import FakeLLM, tu
        html = self.cfg.workspace / "catalogue.html"
        html.write_text("<html><body>Catalogue descriptif</body></html>", encoding="utf-8")
        tid = self.db.add_task("Relecture finale", "juridique", objective_id=self.oid)
        self.cfg.data["runtime"]["max_output_tokens"] = 1024
        self.cfg.data["budget"]["per_task_usd"] = .25  # faux modèle ; réserve suffisante pour le rôle fort
        llm = FakeLLM([[tu("record_document_review", {"path": "catalogue.html", "verdict": "favorable_reserves",
                       "notes": "Favorable pour le catalogue descriptif", "before_sale": "CGV avant vente", "required_corrections": ""})],
                       [tu("complete_task", {"result": "Avis rendu, contrôle visuel non réalisé.", "outcome": "partial"})]],
                      usage={"input_tokens": 40, "output_tokens": 20})
        self.assertEqual(run_task(self.cfg, self.db, llm, BudgetGuard(self.cfg, self.db), self.db.task(tid)), "done")
        self.assertEqual(self.db.task(tid)["outcome"], "partial")
        self.assertGreaterEqual(len(llm.calls), 2, self.db.task(tid)["result"])
        contents = [block.get("content", "") for message in llm.calls[1]["messages"] if isinstance(message["content"], list)
                    for block in message["content"] if block.get("type") == "tool_result"]
        self.assertTrue(any("Avis documentaire enregistré" in str(value) for value in contents), repr(contents))
        self.assertIn("favorable_reserves", run_tool("get_document_review", self.ctx, {"path": "catalogue.html"}))

    def test_pdf_geometry_compatibility_fallback(self):
        from ai_studio.pdf_reader import inspect, PdfReadError
        from pathlib import Path
        p = self.cfg.workspace / "test.pdf"
        p.write_bytes(b"%PDF-1.4\n")
        xml = b'<html><body><doc><page width="595" height="842"><word xMin="20" yMin="25" xMax="50" yMax="40">Bonjour</word></page></doc></body></html>'
        def extract(path, first, last, mode):
            if mode == "-bbox-layout":
                raise PdfReadError("Option indisponible")
            return xml if mode == "-bbox" else b"Bonjour\n\f"
        with patch("ai_studio.pdf_reader._extract", side_effect=extract) as call:
            self.assertIn("Page 1 :", inspect(p, 1, 1))
            self.assertEqual([x.args[-1] for x in call.call_args_list], ["-layout", "-bbox-layout", "-bbox"])
