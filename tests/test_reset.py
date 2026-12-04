"""Remise à zéro opérationnelle (sauvegarde d'abord, conservation de ce qui a de la valeur)."""
import unittest

from ai_studio import reset
from test_core import Base


class ResetTest(Base):
    def test_fresh_start_keeps_what_matters(self):
        db = self.db
        oid = db.add_objective("Vieille mission"); t = db.add_task("vieille tâche", "pdg", objective_id=oid)
        db.add_approval("ventes", t, "send_email", {"to": "a@b.fr", "subject": "s", "body": "b"}, "r")
        db.add_cost("pdg", t, "m", 1, 1, 0, 0.2)
        db.run("INSERT INTO sales(id, created_at, amount, currency, livemode, recorded_at) VALUES ('essai_1','2026-11-27T10:00:00+00:00',89,'EUR',0,'x')")
        db.run("INSERT INTO sales(id, created_at, amount, currency, livemode, recorded_at) VALUES ('cs_reel','2026-11-27T10:00:00+00:00',89,'EUR',1,'x')")
        db.run("INSERT INTO memory(agent, topic, content, created_at) VALUES ('proprietaire','consigne','tutoyer','x'), ('ventes','faux','pas de canal email','x')")
        (self.cfg.workspace / "livraisons").mkdir(parents=True, exist_ok=True)
        (self.cfg.workspace / "livraisons" / "rapport.md").write_text("ancien", encoding="utf-8")
        r = reset.fresh_start(self.cfg, db, agent_memory=True)
        for table in ("tasks", "objectives", "approvals", "chat"):
            self.assertEqual(db.one(f"SELECT COUNT(*) FROM {table}")[0], 0, table)
        self.assertEqual([x["id"] for x in db.q("SELECT id FROM sales")], ["cs_reel"])          # vraie vente conservée
        self.assertEqual(db.one("SELECT COUNT(*) FROM costs")[0], 1)                             # coûts conservés (budget)
        self.assertEqual([x["agent"] for x in db.q("SELECT agent FROM memory")], ["proprietaire"])
        self.assertEqual(list(self.cfg.workspace.iterdir()), [])
        from pathlib import Path
        self.assertTrue((Path(r["workspace_archive"]) / "livraisons" / "rapport.md").exists())
        self.assertTrue((Path(r["backup"]) / "studio.db").exists())
        # la nouvelle tâche ne récupère pas les coûts de l'ancienne (numérotation non réutilisée)
        self.assertGreater(db.add_task("nouvelle", "pdg"), t)
        self.assertEqual(db.add_objective("Nouvelle mission"), 1)                                  # les missions repartent à 1


    def test_test_prospects_cleared_stop_always_kept(self):
        from ai_studio import prospects
        self.cfg.data["company"]["test_mode"] = {"enabled": True, "recipients": ["Moi@Exemple.fr"]}
        for e, st in (("moi@exemple.fr", "contacte"), ("autre@societe.fr", "contacte"), ("zoe@cafe.fr", "stop")):
            prospects.save(self.db, e, "https://x.fr"); prospects.set_status(self.db, e, st)
        self.assertEqual(reset.fresh_start(self.cfg, self.db)["prospects"], 1)
        self.assertEqual(sorted(r[0] for r in self.db.q("SELECT email FROM prospects")), ["autre@societe.fr", "zoe@cafe.fr"])
        self.assertEqual(reset.fresh_start(self.cfg, self.db, all_prospects=True)["prospects"], 1)
        self.assertEqual([r[0] for r in self.db.q("SELECT email FROM prospects")], ["zoe@cafe.fr"])     # « STOP » gardé


    def test_incident_refuses_reset_and_delete_before_backup(self):
        from unittest.mock import patch
        from ai_studio.parallel_incident import KEY
        from ai_studio.incident_maintenance import IncidentMaintenanceRefused
        oid=self.db.add_objective("Fictif")
        tid=self.db.add_task("Document fictif","atelier",objective_id=oid)
        proof=self.cfg.workspace/"preuve.md"
        proof.write_text("Fictif",encoding="utf-8")
        self.db.kv_set(KEY,"")
        with patch("ai_studio.backup.make_backup") as save:
            with self.assertRaises(IncidentMaintenanceRefused):
                reset.fresh_start(self.cfg,self.db)
            with self.assertRaises(IncidentMaintenanceRefused):
                reset.delete_mission(self.cfg,self.db,"objectif",oid)
            save.assert_not_called()
        self.assertIsNotNone(self.db.task(tid))
        self.assertEqual(self.db.kv_get(KEY),"")
        self.assertEqual(proof.read_text(encoding="utf-8"),"Fictif")

    def test_unresolved_finance_refuses_destructive_maintenance(self):
        from unittest.mock import patch
        from ai_studio.incident_maintenance import IncidentMaintenanceRefused
        oid=self.db.add_objective("Fictif")
        tid=self.db.add_task("Fictif","atelier",objective_id=oid)
        self.db.run("INSERT INTO budget_operations(reservation_id,agent,task_id,model,reserved_usd,state,updated_at) "
                    "VALUES (99,'atelier',?,'fictif',0.001,'uncertain','2026-01-01')",(tid,))
        with patch("ai_studio.backup.make_backup") as save:
            with self.assertRaises(IncidentMaintenanceRefused):
                reset.fresh_start(self.cfg,self.db)
            with self.assertRaises(IncidentMaintenanceRefused):
                reset.delete_mission(self.cfg,self.db,"objectif",oid)
            save.assert_not_called()
        self.assertIsNotNone(self.db.task(tid))
        self.assertEqual(self.db.one("SELECT state FROM budget_operations WHERE reservation_id=99")[0],"uncertain")


    def test_isolated_mission_archived_without_deleting_evidence(self):
        from ai_studio import missions
        from ai_studio.server import set_objective, ApiError
        oid=self.db.add_objective("Document fictif")
        pm=missions.assign_pm(self.db,"objectif",oid)
        self.db.set_task(pm,status="done",outcome="completed")
        tid=self.db.add_task("Note fictive","atelier",objective_id=oid,
                             created_by="chef_projet",execution_scope="isolated_document")
        self.db.set_task(tid,status="done",attempts=1,outcome="completed")
        proof=self.cfg.workspace/"preuve.md"
        proof.write_text("Fictif",encoding="utf-8")
        self.db.kv_set(f"isolated_manifest:v1:{tid}:1","preuve fictive")
        before=dict(self.db.task(tid))
        with self.assertRaises(ValueError):
            reset.delete_mission(self.cfg,self.db,"objectif",oid)
        with self.assertRaises(ValueError):
            reset.fresh_start(self.cfg,self.db)
        self.assertIn("archivée",missions.verify(self.cfg,self.db,"objectif",oid,"archive","Essai terminé"))
        self.assertEqual(self.db.one("SELECT status FROM objectives WHERE id=?",(oid,))[0],"archived")
        self.assertEqual(dict(self.db.task(tid)),before)
        self.assertEqual(self.db.kv_get(f"isolated_manifest:v1:{tid}:1"),"preuve fictive")
        self.assertEqual(proof.read_text(encoding="utf-8"),"Fictif")
        with self.assertRaises(ApiError):
            set_objective(self.cfg,self.db,oid,{"status":"active"})
        with self.assertRaises(ValueError):
            missions.verify(self.cfg,self.db,"objectif",oid,"issue","Nouvelle demande")

    def test_isolated_archive_refuses_open_approval(self):
        from ai_studio import missions
        oid=self.db.add_objective("Fictif")
        pm=missions.assign_pm(self.db,"objectif",oid)
        self.db.set_task(pm,status="done",outcome="completed")
        tid=self.db.add_task("Note fictive","atelier",objective_id=oid,
                             created_by="chef_projet",execution_scope="isolated_document")
        self.db.add_approval("atelier",tid,"decision",{"question":"Fictif"},"Test")
        with self.assertRaisesRegex(ValueError,"Validation non résolue"):
            missions.verify(self.cfg,self.db,"objectif",oid,"archive")
        self.assertEqual(self.db.task(tid)["status"],"pending")
        self.assertEqual(self.db.one("SELECT status FROM objectives WHERE id=?",(oid,))[0],"active")


if __name__ == "__main__":
    unittest.main()
