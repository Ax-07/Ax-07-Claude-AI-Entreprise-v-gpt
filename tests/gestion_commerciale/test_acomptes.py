"""Factures d'acompte et facture de solde (lot 2 de la feuille de route, 06/12/2026)."""
from unittest.mock import patch

from ai_studio.business import invoice_pdf, receipts
from gestion_commerciale.test_factures import TODAY, _Preparation


class Acomptes(_Preparation):
    def deposit(self, q, percent=None, amount=None):
        return self.act(action="deposit_create", quote_id=q["id"], revision=q["revision"], digest=q["version"]["digest"],
                        percent_bps=percent, amount_cents=amount)

    def pay(self, inv, when=TODAY):
        return self.act(action="invoice_paid", id=inv["id"], revision=inv["revision"], paid_on=when, method="virement",
                        confirm=True)

    def fresh(self, inv):
        return next(i for i in self.act(action="commercial_board")["invoices"] if i["id"] == inv["id"])

    def test_acompte_en_pourcentage_numerote_dans_la_serie_FAC(self):
        q = self.quote()
        dep = self.deposit(q, percent=3000)
        self.assertEqual((dep["kind"], dep["state"], dep["number"]), ("deposit", "draft", None))
        self.assertEqual(dep["data"]["total_cents"], 36000)               # 30 % de 1 200 €
        self.assertEqual(dep["data"]["label"], f"Acompte de 30 % sur le devis {q['number']}")
        self.assertEqual(self.deposit(q, percent=1250)["data"]["total_cents"], 15000)
        self.assertEqual(self.issue(dep)["number"], "FAC-000001")

    def test_acompte_en_montant_et_plafond(self):
        q = self.quote()
        self.assertEqual(self.deposit(q, amount=100000)["data"]["total_cents"], 100000)
        with self.assertRaisesRegex(ValueError, "inférieurs au total du devis : 199.99 €"):
            self.deposit(q, amount=20000)                                   # 1 000 + 200 = total : refusé
        self.assertEqual(self.deposit(q, amount=19999)["data"]["total_cents"], 19999)
        for bad in ({"percent": 3000, "amount": 1000}, {}):
            with self.assertRaisesRegex(ValueError, "pourcentage ou un montant"):
                self.deposit(q, **bad)
        with self.assertRaises(ValueError):
            self.deposit(self.quote(), percent=10000)                     # 100 % : c'est une facture, pas un acompte
        with self.assertRaisesRegex(ValueError, "accepté"):
            self.deposit(self.quote(accept=False), percent=3000)

    def test_facture_de_solde_deduit_les_acomptes_regles(self):
        q = self.quote()
        dep = self.issue(self.deposit(q, percent=3000))
        with self.assertRaisesRegex(ValueError, "non réglé"):
            self.draft(q)
        self.pay(dep)
        pending = self.deposit(q, amount=1000)
        with self.assertRaisesRegex(ValueError, "Brouillon d'acompte"):
            self.draft(q)
        self.act(action="invoice_cancel", id=pending["id"], revision=pending["revision"], confirm=True)
        final = self.draft(q)
        self.assertEqual((final["kind"], final["deposits_cents"], final["due_cents"]), ("final", 36000, 84000))
        self.assertEqual([x["number"] for x in final["data"]["deposits"]], ["FAC-000001"])
        with self.assertRaisesRegex(ValueError, "plus d'acompte"):
            self.deposit(q, percent=1000)
        dep = self.fresh(dep)
        with self.assertRaisesRegex(ValueError, "déjà déduit"):
            self.act(action="credit_issue", id=dep["id"], revision=dep["revision"], digest=dep["digest"],
                     amount_cents=1000, reason="Erreur", confirm=True)
        final = self.issue(final)
        self.assertEqual(final["number"], "FAC-000002")
        final = self.pay(final)
        self.assertEqual(final["paid_cents"], 84000)
        rows = receipts.entries(self.db.conn)
        self.assertEqual([(r["piece"], r["amount_cents"]) for r in rows], [("FAC-000001", 36000), ("FAC-000002", 84000)])
        self.assertEqual(sum(r["net_cents"] for r in rows), 120000)

    def test_acompte_annule_par_avoir_n_est_pas_deduit(self):
        q = self.quote()
        dep = self.issue(self.deposit(q, percent=3000))
        self.act(action="credit_issue", id=dep["id"], revision=dep["revision"], digest=dep["digest"],
                 amount_cents=36000, reason="Acompte annulé", confirm=True)
        final = self.draft(q)
        self.assertEqual((final["deposits_cents"], final["due_cents"]), (0, 120000))
        self.assertNotIn("deposits", final["data"])

    def test_documents_pdf_et_envoi(self):
        q = self.quote()
        dep = self.pay(self.issue(self.deposit(q, percent=3000)))
        html = invoice_pdf.document(dep)
        for text in ("Facture d'acompte n° FAC-000001", f"Acompte de 30 % sur le devis {q['number']}",
                     "Montant de l'acompte à payer", "Acompte acquitté le"):
            self.assertIn(text, html)
        final = self.issue(self.draft(q))
        html = invoice_pdf.document(final)
        for text in ("Facture de solde n° FAC-000002", "Acomptes déjà versés", "FAC-000001", "Total de la prestation",
                     "Reste à payer : 840,00"):
            self.assertIn(text, html)
        with patch.object(invoice_pdf, "render", return_value=b"%PDF-1.4 fictif"), \
                patch("ai_studio.outgoing.freeze_bytes", return_value={"attachment": "x.pdf", "attachment_sha256": "0" * 64}):
            sent = self.act(action="invoice_send", id=final["id"])
        payload = self.db.approval(sent["approval_id"])["payload"]
        self.assertIn("840,00", payload)
        self.assertIn("acomptes déjà versés", payload)

    def test_base_existante_sans_type_de_facture(self):
        """Une base créée avant les acomptes (sans colonne kind, ancien index « une facture par devis ») est
        mise à niveau sans perte : la facture existante devient finale."""
        q = self.quote()
        conn = self.db.conn
        conn.execute("""CREATE TABLE crm_invoices(id INTEGER PRIMARY KEY,quote_id INTEGER NOT NULL REFERENCES crm_quotes(id),
            quote_version_id INTEGER NOT NULL REFERENCES crm_quote_versions(id),revision INTEGER NOT NULL,
            state TEXT NOT NULL CHECK(state IN ('draft','issued','cancelled')),payload TEXT NOT NULL,digest TEXT NOT NULL,
            issue_seq INTEGER UNIQUE,issued_at TEXT,paid_on TEXT,paid_cents INTEGER,payment_method TEXT,created_at TEXT NOT NULL,
            CHECK((state='issued')=(issue_seq IS NOT NULL)))""")
        conn.execute("CREATE UNIQUE INDEX crm_invoices_one_active ON crm_invoices(quote_id) WHERE state<>'cancelled'")
        conn.commit()
        old = self.draft(q)                                     # créé par le code actuel sur l'ancienne table
        self.assertEqual(old["kind"], "final")
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        self.assertNotIn("crm_invoices_one_active", names)
        self.assertIn("crm_invoices_one_final", names)
        with self.assertRaisesRegex(ValueError, "plus d'acompte"):
            self.deposit(q, percent=3000)
        with self.assertRaises(Exception):
            conn.execute("UPDATE crm_invoices SET kind='deposit' WHERE id=?", (old["id"],))
        conn.rollback()
