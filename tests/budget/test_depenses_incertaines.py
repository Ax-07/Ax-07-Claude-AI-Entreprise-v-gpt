"""Réconciliation des dépenses d'IA incertaines depuis le tableau de bord (plan d'audit, étape 1)."""
from ai_studio import module_finance
from test_server import ServerBase


class DepensesIncertaines(ServerBase):
    def uncertain(self, usd=0.02):
        from ai_studio.llm import BudgetGuard
        guard = BudgetGuard(self.cfg, self.db)
        tid = self.db.add_task("Analyse coupée", "recherche")
        rid = guard.reserve_fixed("recherche", tid, "claude-haiku-5-5", usd, searches=0)
        guard.mark_uncertain(rid)
        return rid, tid

    def test_liste_et_alerte_d_accueil(self):
        status, body, _ = self.req("GET", "/api/costs/uncertain")
        self.assertEqual((status, body["items"]), (200, []))
        rid, tid = self.uncertain()
        status, body, _ = self.req("GET", "/api/costs/uncertain")
        self.assertEqual([(i["reservation_id"], i["task_id"], i["task_title"]) for i in body["items"]],
                         [(rid, tid, "Analyse coupée")])
        self.assertEqual(self.req("GET", "/api/status")[1]["uncertain_spend"], 1)

    def test_reconciliation_controlee(self):
        rid, _ = self.uncertain()
        origin = {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"}
        body = {"id": rid, "usd": "0.0123", "searches": 0, "confirm": True}
        self.assertEqual(self.req("POST", "/api/costs/reconcile", body, {"X-AI-Studio": "1"})[0], 403)   # Origin exacte
        for bad in ({**body, "confirm": False}, {**body, "usd": "-1"}, {**body, "usd": "1e3"}, {**body, "id": "1"},
                    {**body, "extra": 1}, {**body, "searches": -1}):
            self.assertEqual(self.req("POST", "/api/costs/reconcile", bad, origin)[0], 400, bad)
        self.assertEqual(self.db.one("SELECT state FROM budget_operations WHERE reservation_id=?", (rid,))[0], "uncertain")
        status, out, _ = self.req("POST", "/api/costs/reconcile", body, origin)
        self.assertEqual((status, out), (200, {"id": rid, "usd": 0.0123}))
        self.assertEqual(self.db.one("SELECT state FROM budget_operations WHERE reservation_id=?", (rid,))[0], "settled")
        self.assertAlmostEqual(self.db.spent("day"), 0.0123)
        status, out, _ = self.req("POST", "/api/costs/reconcile", body, origin)
        self.assertEqual((status, out["error"]), (400, "Cette dépense n'est plus incertaine"))
        self.assertEqual(self.req("GET", "/api/status")[1]["uncertain_spend"], 0)

    def test_reservation_orpheline_apres_arret(self):
        from ai_studio.llm import BudgetGuard
        guard = BudgetGuard(self.cfg, self.db)
        rid = guard.reserve_fixed("recherche", self.db.add_task("Appel en cours", "recherche"), "claude-haiku-5-5", 0.01, searches=0)
        ids = lambda: [i["reservation_id"] for i in module_finance.uncertain_spend(self.cfg, self.db)["items"]]
        self.assertEqual(ids(), [], "appel actif récent : peut-être en cours")
        with self.assertRaisesRegex(ValueError, "Cette dépense n'est plus incertaine"):
            module_finance.reconcile_from_dashboard(self.cfg, self.db, {"id": rid, "usd": "0", "confirm": True})
        self.db.run("UPDATE budget_operations SET updated_at='2000-01-01T00:00:00' WHERE reservation_id=?", (rid,))
        with self.assertRaisesRegex(ValueError, "appel au modèle ou une maintenance est en cours"):
            module_finance.reconcile_from_dashboard(self.cfg, self.db, {"id": rid, "usd": "0", "confirm": True})
        guard._close_handle(rid)        # arrêt du moteur pendant l'appel : plus aucun verrou tenu
        self.assertEqual(ids(), [rid])
        out = module_finance.reconcile_from_dashboard(self.cfg, self.db, {"id": rid, "usd": "0.004", "confirm": True})
        self.assertEqual(out["usd"], 0.004)
        self.assertEqual(ids(), [])

    def test_zero_libere_sans_cout(self):
        rid, _ = self.uncertain()
        out = module_finance.reconcile_from_dashboard(self.cfg, self.db, {"id": rid, "usd": "0", "confirm": True})
        self.assertEqual(out["usd"], 0.0)
        self.assertEqual(self.db.one("SELECT state FROM budget_operations WHERE reservation_id=?", (rid,))[0], "released")
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0], 0)
