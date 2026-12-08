"""Pipeline commercial sur la vraie base (lot 4, 06/12/2026) : opportunités reliées aux contacts et aux devis."""
import json
from datetime import date, timedelta

from ai_studio.business.crm import Conflict
from ai_studio.business.owner_pipeline import action as pipeline
from gestion_commerciale.test_factures import _Preparation
from test_server import ServerBase

PATH = "/api/business/pipeline"


class PipelineReel(_Preparation):
    def board(self):
        return pipeline(self.db, {"action": "pipeline_board"})

    def stage(self, board, kind):
        return next(s for s in board["stages"] if s["kind"] == kind and not s["archived"])

    def opportunity(self, title="Site ACME", amount=100000):
        b = self.board()
        oid = pipeline(self.db, {"action": "pipeline_create", "contact_id": self.cid, "stage_id": self.stage(b, "open")["id"],
                                 "board_revision": b["revision"], "fields": {
                                     "title": title, "agent": "ventes", "amount_cents": amount, "close_on": "", "priority": 2,
                                     "next_action": "Rappeler", "notes": ""}})["id"]
        return self.find(oid)

    def find(self, oid):
        return next(o for o in self.board()["opportunities"] if o["id"] == oid)

    def kind(self, o):
        return next(s["kind"] for s in self.board()["stages"] if s["id"] == o["stage_id"])

    def linked_quote(self, o, decisions=("submit", "validate", "accept")):
        q = self.act(action="commercial_quote", contact_id=self.cid, contact_revision=self.crm._snapshot(self.cid)["revision"],
                     fields={"client_type": "pro", "lines": [{"offer_id": self.offer["offer_id"],
                             "version_id": self.offer["current_version"]["id"], "quantity": 1, "discount_bps": 0}],
                             "valid_until": (date.today() + timedelta(days=30)).isoformat(), "terms": "", "delivery": "",
                             "fee_cents": 0, "fee_tax_bps": 0, "opportunity": {"id": o["id"], "revision": o["revision"]}})
        for decision in decisions:
            q = self.act(action="commercial_quote_decide", id=q["id"], revision=q["revision"], digest=q["version"]["digest"],
                         decision=decision, confirm=True)
        return q

    def test_mode_reel_sur_vrai_contact_sans_victoire_manuelle(self):
        b = self.board()
        self.assertEqual((b["mode"], b["opportunities"], b["quotes"]["accepted_rate_bps"]), ("owner", [], None))
        o = self.opportunity()
        self.assertEqual((o["email"], o["quotes"], o["opposed"]), ("achat@acme.fr", [], False))
        b = self.board()
        with self.assertRaisesRegex(Conflict, "devis est accepté"):
            pipeline(self.db, {"action": "pipeline_move", "id": o["id"], "revision": o["revision"],
                               "stage_id": self.stage(b, "won")["id"], "board_revision": b["revision"]})
        pipeline(self.db, {"action": "pipeline_move", "id": o["id"], "revision": o["revision"],
                           "stage_id": self.stage(b, "lost")["id"], "board_revision": b["revision"], "loss_reason": "Budget"})
        self.assertEqual(self.kind(self.find(o["id"])), "lost")
        actors = {r["actor"] for r in self.db.q("SELECT actor FROM crm_pipeline_history")}
        self.assertEqual(actors, {"owner"})
        with self.assertRaises(ValueError):
            pipeline(self.db, {"action": "pipeline_inconnue"})

    def test_devis_accepte_gagne_l_opportunite_au_montant_du_devis(self):
        o = self.opportunity(amount=50000)
        pipeline(self.db, {"action": "pipeline_reminder", "id": o["id"], "revision": o["revision"],
                           "label": "Relancer", "due_on": date.today().isoformat()})
        o = self.find(o["id"])
        q = self.linked_quote(o, ("submit", "validate"))
        o = self.find(o["id"])
        self.assertEqual((self.kind(o), o["quotes"][0]["number"], o["quotes"][0]["state"]), ("open", q["number"], "validated"))
        self.assertEqual(self.board()["quotes"]["pending_cents"], 120000)
        q = self.act(action="commercial_quote_decide", id=q["id"], revision=q["revision"], digest=q["version"]["digest"],
                     decision="accept", confirm=True)
        o = self.find(o["id"])
        self.assertEqual((self.kind(o), o["amount_cents"]), ("won", 120000))
        self.assertEqual([r["state"] for r in o["reminders"]], ["cancelled"])
        last = self.db.q("SELECT event,actor,after_json FROM crm_pipeline_history WHERE entity='opportunity' ORDER BY id DESC LIMIT 1")[0]
        self.assertEqual((last["event"], last["actor"], json.loads(last["after_json"])["quote"]), ("moved", "owner", q["number"]))
        b = self.board()
        self.assertEqual((b["stats"]["won"], b["stats"]["won_cents"]), (1, 120000))
        self.assertEqual((b["quotes"]["by_state"]["accepted"]["count"], b["quotes"]["accepted_rate_bps"]), (1, 10000))
        cohort = b["analytics"]["cohorts"][0]
        self.assertEqual((cohort["won"], cohort["closed_win_rate_bps"]), (1, 10000))

    def test_devis_refuse_perd_l_opportunite_s_il_n_en_reste_aucun(self):
        o = self.opportunity()
        first = self.linked_quote(o, ("submit", "validate"))
        o = self.find(o["id"])
        second = self.linked_quote(o, ("submit", "validate"))
        self.act(action="commercial_quote_decide", id=first["id"], revision=first["revision"],
                 digest=first["version"]["digest"], decision="refuse", confirm=True)
        self.assertEqual(self.kind(self.find(o["id"])), "open")          # le second devis est encore en cours
        self.act(action="commercial_quote_decide", id=second["id"], revision=second["revision"],
                 digest=second["version"]["digest"], decision="refuse", confirm=True)
        o = self.find(o["id"])
        self.assertEqual((self.kind(o), o["loss_reason"]), ("lost", f"Devis {second['number']} refusé"))
        self.assertEqual(self.board()["quotes"]["accepted_rate_bps"], 0)

    def test_devis_sans_opportunite_et_devis_accepte_apres_perte(self):
        self.quote()                                                    # devis sans opportunité : pipeline inchangé
        self.assertEqual(self.board()["opportunities"], [])
        o = self.opportunity()
        q = self.linked_quote(o, ("submit", "validate"))
        b = self.board()
        o = self.find(o["id"])
        pipeline(self.db, {"action": "pipeline_move", "id": o["id"], "revision": o["revision"],
                           "stage_id": self.stage(b, "lost")["id"], "board_revision": b["revision"], "loss_reason": "Silence"})
        self.act(action="commercial_quote_decide", id=q["id"], revision=q["revision"], digest=q["version"]["digest"],
                 decision="accept", confirm=True)
        o = self.find(o["id"])
        self.assertEqual((self.kind(o), o["loss_reason"]), ("won", ""))   # le client a fini par accepter


class PipelineRoute(ServerBase):
    def test_route_reelle_origine_exacte(self):
        self.assertEqual(self.req("POST", PATH, {"action": "pipeline_board"}, {"X-AI-Studio": "1"})[0], 403)
        status, data, _ = self.req("POST", PATH, {"action": "pipeline_board"},
                                   {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual((status, data["mode"], data["opportunities"]), (200, "owner", []))
        status, _, _ = self.req("POST", PATH, {"action": "billing_board"},
                                {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual(status, 400)


class PipelineDemoIsolee(ServerBase):
    def setUp(self):
        from unittest.mock import patch
        from ai_studio import server
        with patch("test_server.make_server", side_effect=lambda cfg, port: server.make_server(cfg, port, demo_mode=True)):
            super().setUp()

    def test_route_servie_par_la_demo(self):
        status, data, _ = self.req("POST", PATH, {"action": "pipeline_board"},
                                   {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual((status, data["mode"]), (200, "demo"))
