"""Discussion directe avec le PDG depuis le tableau de bord (faux modèle : aucun coût)."""
import unittest

from ai_studio import chat
from test_core import Base, FakeLLM, tu


class ChatTest(Base):
    def tearDown(self):
        chat.LLM_FACTORY = None

    def test_question_then_mission(self):
        llm = FakeLLM([
            [tu("company_stats", {})],
            [{"type": "text", "text": "Aucune vente pour l'instant, 0 tâche en cours."}],
            [tu("launch_mission", {"title": "Prospection des artisans lyonnais", "instructions": "20 artisans sans site, email Site vitrine",
                                   "project_manager": True, "activity": "services"}),
             tu("launch_mission", {"title": "Point sur les avis Google", "instructions": "Synthèse en 10 lignes", "agent": "recherche"})],
            [{"type": "text", "text": "Mission #1 lancée avec un chef de projet, mission #2 confiée au Labo."}],
        ])
        chat.LLM_FACTORY = lambda cfg: llm
        r = chat.send(self.cfg, self.db, "Où en est-on ?")
        self.assertEqual((r["text"], r["actions"]), ("Aucune vente pour l'instant, 0 tâche en cours.", []))
        self.assertGreater(r["cost_usd"], 0)
        t1 = r["thread"]
        r = chat.send(self.cfg, self.db, "Lance la prospection des artisans à Lyon", t1)
        self.assertEqual(len(r["actions"]), 2)
        objs = self.db.q("SELECT id, activity, project_manager FROM objectives ORDER BY id")
        self.assertEqual([(o["activity"], o["project_manager"]) for o in objs], [("services", "chef_projet"), (None, None)])
        tasks = self.db.q("SELECT agent, objective_id FROM tasks ORDER BY id")
        self.assertEqual([(t["agent"], t["objective_id"]) for t in tasks], [("chef_projet", objs[0]["id"]), ("recherche", objs[1]["id"])])
        self.assertIn("Mission #", r["actions"][0])                             # chaque demande devient une mission numérotée
        # l'historique est repris comme contexte : 3e appel = 2 messages du propriétaire + 1 réponse
        third = llm.calls[2]["messages"]
        self.assertEqual([m["role"] for m in third], ["user", "assistant", "user"])
        self.assertEqual([m["role"] for m in chat.history(self.db, t1)], ["owner", "pdg", "owner", "pdg"])
        self.assertEqual(chat.threads(self.db)[0]["title"], "Où en est-on ?")       # titre = premier message
        names = [t["name"] for t in llm.calls[0]["tools"]]
        self.assertIn("launch_mission", names); self.assertNotIn("delegate_task", names)   # pas de tâche orpheline
        self.assertNotIn("send_email", [t["name"] for t in llm.calls[0]["tools"]])   # pas d'action externe directe

    def test_chat_owner_instruction_is_exact_and_reopens_paused_mission(self):
        from ai_studio import missions
        oid = self.db.add_objective("Catalogue descriptif")
        kick = missions.assign_pm(self.db, "objectif", oid)
        self.db.set_task(kick, status="done")
        self.db.run("UPDATE objectives SET status='paused' WHERE id=?", (oid,))
        aid = self.db.add_approval("chef_projet", kick, "decision", {"question": "Budget ?"}, "Décision en attente")
        args = {"kind": "objectif", "id": oid, "brief": "Résumé incomplet"}
        chat.LLM_FACTORY = lambda cfg: FakeLLM([[tu("assign_project_manager", args)], [tu("assign_project_manager", args)],
                                               [{"type": "text", "text": "Consigne transmise."}]])
        request = "Reprends la mission, conserve les réserves et ne publie rien."
        result = chat.send(self.cfg, self.db, request)
        self.assertEqual(len(result["actions"]), 1)
        self.assertEqual(missions.current_instruction(self.db, "objectif", oid), request)
        self.assertEqual(missions.detail(self.db, "objectif", oid)["status"], "active")
        self.assertEqual(self.db.approval(aid)["status"], "pending")
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM tasks WHERE objective_id=? AND status='pending'", (oid,))[0], 1)

    def test_chat_refusal_not_reported_as_success(self):
        from ai_studio import missions
        oid = self.db.add_objective("Catalogue clôturé")
        missions.assign_pm(self.db, "objectif", oid)
        self.db.run("UPDATE objectives SET status='done' WHERE id=?", (oid,))
        chat.LLM_FACTORY = lambda cfg: FakeLLM([[tu("assign_project_manager", {"kind": "objectif", "id": oid, "brief": "Reprendre"})],
                                               [{"type": "text", "text": "C'est lancé."}]])
        reply = chat.send(self.cfg, self.db, "Reprends cette mission.")
        self.assertEqual(reply["actions"], [])
        self.assertIn("Refusé", reply["text"])

    def test_separate_threads(self):
        llm = FakeLLM([[{"type": "text", "text": "R1"}], [{"type": "text", "text": "R2"}], [{"type": "text", "text": "R3"}]])
        chat.LLM_FACTORY = lambda cfg: llm
        a = chat.send(self.cfg, self.db, "Sujet A : la prospection")["thread"]
        b = chat.new_thread(self.db)
        chat.send(self.cfg, self.db, "Sujet B : les factures", b)
        self.assertEqual(len(llm.calls[1]["messages"]), 1)                       # nouvelle discussion : rien de A
        chat.send(self.cfg, self.db, "Et la suite pour A ?", a)
        self.assertEqual([m["role"] for m in llm.calls[2]["messages"]], ["user", "assistant", "user"])
        ts = chat.threads(self.db)
        self.assertEqual([t["id"] for t in ts], [a, b])                         # la plus récemment utilisée d'abord
        self.assertEqual((ts[0]["messages"], ts[1]["title"]), (4, "Sujet B : les factures"))
        with self.assertRaises(ValueError):
            chat.send(self.cfg, self.db, "?", 999)

    def test_legacy_messages_grouped(self):
        import sqlite3
        from ai_studio.db import DB
        from ai_studio import schema_migrations as schema
        # Véritable schéma historique avant les fils et R09 : ne pas injecter
        # des lignes anciennes dans une base déjà migrée.
        path = self.dir / "chat-legacy.db"
        con = sqlite3.connect(path)
        try:
            con.execute("CREATE TABLE chat(id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT NOT NULL, "
                        "text TEXT NOT NULL, cost_usd REAL NOT NULL DEFAULT 0, created_at TEXT NOT NULL)")
            con.execute("INSERT INTO chat(role, text, created_at) VALUES ('owner','ancien','2026-11-27T20:00:00+00:00')")
            con.commit()
            self.assertEqual(schema.check_version(con, schema.STUDIO_MIGRATIONS), 0)
        finally:
            con.close()
        for _ in range(2):
            db2 = DB(path)
            try:
                self.assertEqual(schema.check_version(db2.conn, schema.STUDIO_MIGRATIONS), len(schema.STUDIO_MIGRATIONS))
                self.assertEqual([t["title"] for t in chat.threads(db2)], ["Première discussion"])
                self.assertEqual([m["text"] for m in chat.history(db2)], ["ancien"])
            finally:
                db2.conn.close()

    def test_limits(self):
        chat.LLM_FACTORY = lambda cfg: FakeLLM([])
        with self.assertRaises(ValueError):
            chat.send(self.cfg, self.db, "   ")
        with self.assertRaises(ValueError):
            chat.send(self.cfg, self.db, "x" * 5000)
        self.db.add_cost("pdg", None, "m", 1, 1, 0, 0.6)                       # budget du jour dépassé (0,50 $)
        r = chat.send(self.cfg, self.db, "Bonjour")
        self.assertIn("budget", r["text"])
        from ai_studio.llm import LLMError
        def broken(cfg):
            raise LLMError("ANTHROPIC_API_KEY manquante")
        chat.LLM_FACTORY = broken
        self.db.run("DELETE FROM costs")
        self.assertIn("ANTHROPIC_API_KEY", chat.send(self.cfg, self.db, "Bonjour")["text"])

    def test_busy_thread_rejected_before_message_and_other_thread_usable(self):
        from ai_studio.process_lock import acquire
        a = chat.new_thread(self.db, "A")
        b = chat.new_thread(self.db, "B")
        fake = FakeLLM([[{"type": "text", "text": "B uniquement"}],
                        [{"type": "text", "text": "A ensuite"}]])
        chat.LLM_FACTORY = lambda cfg: fake
        with acquire(self.cfg.db_path, exclusive=True, lock_name=f"studio.chat.{a}.lock"):
            with self.assertRaises(chat.ChatBusy):
                chat.send(self.cfg, self.db, "Ne doit pas être enregistré", a)
            self.assertEqual(chat.history(self.db, a), [])
            self.assertEqual(fake.calls, [])
            self.assertEqual(chat.send(self.cfg, self.db, "Sujet B", b)["text"], "B uniquement")
        self.assertEqual(chat.send(self.cfg, self.db, "Sujet A", a)["text"], "A ensuite")
        self.assertEqual([x["text"] for x in chat.history(self.db, a)], ["Sujet A", "A ensuite"])
        self.assertEqual(len(fake.calls), 2)


from test_server import ServerBase


class NativeMissionJourneyTest(ServerBase):
    def test_chat_mission_file_and_owner_verification(self):
        from unittest.mock import patch
        from ai_studio.llm import BudgetGuard
        from ai_studio.runner import run_task
        self.cfg.data["runtime"]["max_output_tokens"] = 1024
        director = FakeLLM([[tu("launch_mission", {"title": "Note fictive", "instructions": "Rédige un document de recette.",
                                                   "agent": "atelier"})],
                            [{"type": "text", "text": "Mission lancée."}]])
        with patch.object(chat, "LLM_FACTORY", lambda cfg: director):
            st, reply, _ = self.post("/api/chat", {"text": "Confie une note fictive à l'Atelier."})
        self.assertEqual(st, 200)
        self.assertEqual(len(reply["actions"]), 1)
        self.assertEqual(len(director.calls), 2)
        task = self.db.one("SELECT * FROM tasks WHERE agent='atelier'")
        self.assertIsNotNone(task)
        self.assertEqual(task["status"], "pending")
        oid = task["objective_id"]
        self.assertIsNotNone(oid)
        worker = FakeLLM([[tu("write_file", {"path": "note-fixture.md", "content": "# Note fictive"})],
                          [tu("complete_task", {"result": "Note disponible : note-fixture.md"})]])
        self.assertEqual(run_task(self.cfg, self.db, worker, BudgetGuard(self.cfg, self.db), task), "done")
        st, mission, _ = self.req("GET", f"/api/missions/objectif/{oid}")
        self.assertEqual(st, 200)
        self.assertTrue(mission["to_check"])
        self.assertIn("note-fixture.md", mission["tasks"][0]["result"])
        self.assertEqual(self.req("GET", "/api/file?path=note-fixture.md", session=False)[0], 401)
        self.assertEqual(self.req("GET", "/api/file?path=note-fixture.md")[1]["content"], "# Note fictive")
        self.assertEqual(self.req("GET", "/api/download?path=note-fixture.md")[1], "# Note fictive")
        self.assertEqual(self.post(f"/api/missions/objectif/{oid}", {"verdict": "ok", "note": "Document relu."})[0], 200)
        self.assertEqual(self.db.task(task["id"])["outcome"], "verified")
        self.assertEqual(self.req("GET", f"/api/chat?thread={reply['thread']}")[1]["messages"][-1]["text"], "Mission lancée.")
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0], 4)


if __name__ == "__main__":
    unittest.main()
