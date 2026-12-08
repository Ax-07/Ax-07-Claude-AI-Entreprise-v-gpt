"""Livre des recettes et récapitulatif URSSAF depuis les factures réglées (comptabilité d'encaissement)."""
import base64
import json
from datetime import date

from ai_studio import commerce, reports
from ai_studio.business import receipts
from ai_studio.db import iso
from gestion_commerciale.test_factures import TODAY, _Preparation

YEAR = date.today().year
MONTH = TODAY[:7]


class Recettes(_Preparation):
    def paid_invoice(self):
        inv = self.issue(self.draft(self.quote()))
        return self.act(action="invoice_paid", id=inv["id"], revision=inv["revision"], paid_on=TODAY,
                        method="virement", confirm=True)

    def fresh(self, inv):
        return next(i for i in self.act(action="commercial_board")["invoices"] if i["id"] == inv["id"])

    def test_sans_facture_rien_et_base_vierge_sans_table(self):
        self.assertEqual(receipts.entries(self.db.conn), [])
        s = receipts.summary(self.cfg, self.db.conn, YEAR)
        self.assertEqual((s["net_cents"], s["social_cents"], s["alert"]), (0, 0, None))
        self.assertEqual(len(s["months"]), 12)
        self.assertEqual([q["quarter"] for q in s["quarters"]], ["T1", "T2", "T3", "T4"])

    def test_base_scellee_sans_lecture_du_schema(self):
        """Distribution P4 : l'autoriseur SQLite refuse sqlite_master ; aucune recette, pas d'erreur."""
        import sqlite3
        self.paid_invoice()
        conn = sqlite3.connect(self.cfg.db_path)
        self.addCleanup(conn.close)
        conn.set_authorizer(lambda action, a, *_: sqlite3.SQLITE_DENY if a == "sqlite_master" else sqlite3.SQLITE_OK)
        self.assertEqual(receipts.entries(conn), [])
        self.assertEqual(receipts.summary(self.cfg, conn, YEAR)["net_cents"], 0)

    def test_brouillon_et_facture_non_reglee_ne_comptent_pas(self):
        self.issue(self.draft(self.quote()))
        self.assertEqual(receipts.entries(self.db.conn), [])
        self.assertEqual(commerce.revenue(self.db)["invoices_month"], 0)

    def test_reglement_puis_remboursement_d_avoir(self):
        paid = self.paid_invoice()
        rows = receipts.entries(self.db.conn)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["piece"], rows[0]["amount_cents"], rows[0]["net_cents"], rows[0]["method"]),
                         ("FAC-000001", 120000, 120000, "virement"))
        self.assertIn("ACME SAS", rows[0]["origin"])
        f = self.fresh(paid)
        note = self.act(action="credit_issue", id=f["id"], revision=f["revision"], digest=f["digest"],
                        amount_cents=20000, reason="Geste commercial", confirm=True)
        self.assertEqual(len(receipts.entries(self.db.conn)), 1, "un avoir non remboursé ne sort pas d'argent")
        self.act(action="credit_refund", id=note["id"], refunded_on=TODAY, method="virement", confirm=True)
        rows = receipts.entries(self.db.conn)
        self.assertEqual([r["net_cents"] for r in rows], [120000, -20000])
        self.assertEqual(rows[1]["kind"], "remboursement")
        self.assertTrue(rows[1]["piece"].startswith("AV-000001"))
        s = receipts.summary(self.cfg, self.db.conn, YEAR)
        self.assertEqual(s["net_cents"], 100000)
        self.assertEqual(s["social_cents"], round(100000 * 0.256))
        month = next(m for m in s["months"] if m["month"] == MONTH)
        self.assertEqual((month["invoices_cents"], month["count"]), (100000, 2))
        self.assertEqual(receipts.summary(self.cfg, self.db.conn, YEAR - 1)["net_cents"], 0)

    def test_avoir_avant_reglement_reduit_l_encaissement_sans_ligne_negative(self):
        inv = self.issue(self.draft(self.quote()))
        f = self.fresh(inv)
        self.act(action="credit_issue", id=f["id"], revision=f["revision"], digest=f["digest"],
                 amount_cents=30000, reason="Erreur de quantité", confirm=True)
        f = self.fresh(inv)
        self.act(action="invoice_paid", id=f["id"], revision=f["revision"], paid_on=TODAY, method="carte", confirm=True)
        self.assertEqual([r["amount_cents"] for r in receipts.entries(self.db.conn)], [90000])

    def test_ca_du_mois_bilan_et_tableau_de_bord(self):
        self.paid_invoice()
        self.db.run("INSERT INTO sales(id,created_at,amount,currency,customer_email,livemode,recorded_at) VALUES (?,?,?,?,?,?,?)",
                    ("cs_reel", iso(), 50.0, "EUR", "a@b.fr", 1, iso()))
        rev = commerce.revenue(self.db)
        self.assertEqual((rev["invoices_month"], rev["invoices_total"], rev["month"]), (1200.0, 1200.0, 50.0))
        rep = reports.monthly(self.cfg, self.db, MONTH)
        self.assertEqual(rep["invoices"], {"revenue": 1200.0, "receipts": 1, "social": round(1200 * 0.256, 2)})
        self.assertIn("dont factures réglées", reports.to_markdown(rep))
        s = receipts.summary(self.cfg, self.db.conn, YEAR)
        self.assertEqual((s["invoices_cents"], s["stripe_cents"], s["net_cents"]), (120000, 5000, 125000))

    def test_alerte_seuil_de_franchise(self):
        self.paid_invoice()
        self.cfg.data["finance"]["vat_threshold_eur"] = 1000
        self.cfg.data["finance"]["vat_threshold_major_eur"] = 1100
        self.assertIn("seuil majoré", receipts.summary(self.cfg, self.db.conn, YEAR)["alert"])
        self.cfg.data["finance"]["vat_threshold_major_eur"] = 5000
        self.assertIn("prend fin l'an prochain", receipts.summary(self.cfg, self.db.conn, YEAR)["alert"])
        self.cfg.data["company"]["legal"]["vat_exempt"] = False
        self.assertIsNone(receipts.summary(self.cfg, self.db.conn, YEAR)["alert"])

    def test_csv_livre_des_recettes(self):
        self.paid_invoice()
        text = receipts.csv_text(receipts.entries(self.db.conn))
        self.assertTrue(text.startswith("﻿Date d'encaissement;Pièce;Client;Mode de règlement"))
        self.assertIn(f"{TODAY};FAC-000001;", text)
        self.assertIn(";Virement;1200,00;0,00;1200,00", text)
        evil = receipts.csv_text([{"date": TODAY, "piece": "FAC-1", "origin": "=HYPERLINK(1)", "method": "autre",
                                   "amount_cents": 1, "net_cents": 1, "tax_cents": 0}])
        self.assertIn(";'=HYPERLINK(1);", evil)

    def test_route_http(self):
        import http.client
        import threading
        from ai_studio.server import make_server
        from test_server import login_test_cookie
        self.paid_invoice()
        srv = make_server(self.cfg, 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        port = srv.server_address[1]
        cookie = login_test_cookie(self.cfg, port)

        def get(path):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            c.request("GET", path, headers={"Host": f"127.0.0.1:{port}", "Cookie": cookie})
            r = c.getresponse()
            body = json.loads(r.read())
            c.close()
            return r.status, body
        status, body = get(f"/api/finances/receipts?year={YEAR}")
        self.assertEqual((status, body["net_cents"]), (200, 120000))
        status, body = get(f"/api/finances/receipts?year={YEAR}&format=csv")
        self.assertEqual(body["filename"], f"livre-des-recettes-{YEAR}.csv")
        self.assertIn("FAC-000001", base64.b64decode(body["data"]).decode("utf-8"))
        self.assertEqual(get("/api/finances/receipts?year=1900")[0], 400)
