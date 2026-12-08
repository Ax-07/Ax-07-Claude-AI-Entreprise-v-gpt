"""Factures réelles : brouillon depuis un devis accepté, numéros FAC continus à l'émission, immuabilité."""
import base64
import os
import sqlite3
from datetime import date, timedelta

from ai_studio.business import legal_profile as lp
from ai_studio.business.crm import CRM
from ai_studio.business.owner_commercial import action
from test_core import Base

PROFIL = {"name": "Jean Dupont", "siret": "12345678900012", "address": "1 rue de Paris, 75001 Paris",
          "email": "contact@exemple.fr", "clientele": "pro"}
TODAY = date.today().isoformat()


class _Preparation(Base):
    """Profil légal complet, client ACME et offre approuvée ; aucun test ici."""
    def setUp(self):
        super().setUp()
        lp.save(self.cfg, PROFIL)
        crm = CRM(self.db)
        org = crm.organization("ACME SAS", {"professional_address": "5 avenue Test, 69000 Lyon"})
        self.cid = crm.contact("achat@acme.fr", "Marie Martin", organization_id=org, source="owner")
        self.crm = crm
        offer = self.act(action="commercial_offer", reference="SITE", fields={
            "name": "Site vitrine", "kind": "service", "description": "Site 5 pages", "price_cents": 120000,
            "tax_bps": 0, "agent": "developpement", "delay_hours": 72})
        self.offer = self.act(action="commercial_offer_decide", id=offer["offer_id"], revision=offer["revision"],
                              digest=offer["pending_version"]["digest"], decision="approve", confirm=True)

    def act(self, **body):
        return action(self.cfg, self.db, body)

    def quote(self, accept=True):
        q = self.act(action="commercial_quote", contact_id=self.cid, contact_revision=self.crm._snapshot(self.cid)["revision"],
                     fields={"client_type": "pro", "lines": [{"offer_id": self.offer["offer_id"],
                             "version_id": self.offer["current_version"]["id"], "quantity": 1, "discount_bps": 0}],
                             "valid_until": (date.today() + timedelta(days=30)).isoformat(), "terms": "Acompte de 30 %.",
                             "delivery": "3 semaines", "fee_cents": 0, "fee_tax_bps": 0})
        for decision in (("submit", "validate", "accept") if accept else ("submit",)):
            q = self.act(action="commercial_quote_decide", id=q["id"], revision=q["revision"], digest=q["version"]["digest"],
                         decision=decision, confirm=True)
        return q

    def draft(self, q, service_date=TODAY):
        return self.act(action="invoice_create", quote_id=q["id"], revision=q["revision"], digest=q["version"]["digest"],
                        service_date=service_date)

    def issue(self, inv):
        return self.act(action="invoice_issue", id=inv["id"], revision=inv["revision"], digest=inv["digest"], confirm=True)



class Factures(_Preparation):
    def test_devis_accepte_requis_et_une_seule_facture_active(self):
        q = self.quote(accept=False)
        with self.assertRaisesRegex(ValueError, "accepté"):
            self.draft(q)
        q = self.quote()
        inv = self.draft(q)
        self.assertEqual((inv["state"], inv["number"]), ("draft", None))
        with self.assertRaisesRegex(ValueError, "déjà une facture"):
            self.draft(q)
        self.act(action="invoice_cancel", id=inv["id"], revision=inv["revision"], confirm=True)
        self.assertEqual(self.draft(q)["state"], "draft")             # nouveau brouillon après annulation

    def test_numerotation_continue_dans_l_ordre_d_emission(self):
        a, b, c = (self.draft(self.quote()) for _ in range(3))
        self.act(action="invoice_cancel", id=a["id"], revision=a["revision"], confirm=True)
        self.assertEqual(self.issue(c)["number"], "FAC-000001")
        self.assertEqual(self.issue(b)["number"], "FAC-000002")
        self.assertIsNone(self.act(action="commercial_board")["invoices"][-1]["number"])   # brouillon annulé : sans numéro

    def test_emission_fige_dates_et_mentions_puis_immuable(self):
        inv = self.issue(self.draft(self.quote()))
        data = inv["data"]
        self.assertEqual(data["issued_on"], TODAY)
        self.assertEqual(data["due_on"], (date.today() + timedelta(days=30)).isoformat())
        self.assertIn("Escompte pour paiement anticipé : néant.", data["seller"]["mentions"])
        self.assertIn(lp.VAT_MENTION, data["seller"]["mentions"])
        lp.save(self.cfg, {"payment_days": 10})
        self.assertEqual(self.act(action="invoice_history", id=inv["id"])["history"][-1]["event"], "issued:FAC-000001")
        for sql in ("UPDATE crm_invoices SET payload='{}' WHERE id=?", "DELETE FROM crm_invoices WHERE id=?",
                    "UPDATE crm_invoices SET issue_seq=9 WHERE id=?", "UPDATE crm_invoices SET state='cancelled' WHERE id=?"):
            with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                self.db.conn.execute(sql, (inv["id"],))
        self.db.conn.rollback()
        with self.assertRaisesRegex(ValueError, "brouillon"):
            self.act(action="invoice_cancel", id=inv["id"], revision=inv["revision"], confirm=True)

    def test_reglement_enregistre_une_seule_fois(self):
        inv = self.issue(self.draft(self.quote()))
        future = (date.today() + timedelta(days=1)).isoformat()
        with self.assertRaisesRegex(ValueError, "futur"):
            self.act(action="invoice_paid", id=inv["id"], revision=inv["revision"], paid_on=future, method="virement", confirm=True)
        paid = self.act(action="invoice_paid", id=inv["id"], revision=inv["revision"], paid_on=TODAY, method="virement", confirm=True)
        self.assertTrue(paid["paid"])
        self.assertEqual(paid["paid_cents"], 120000)
        with self.assertRaisesRegex(ValueError, "non réglée"):
            self.act(action="invoice_paid", id=paid["id"], revision=paid["revision"], paid_on=TODAY, method="carte", confirm=True)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.conn.execute("UPDATE crm_invoices SET paid_on=NULL WHERE id=?", (paid["id"],))
        self.db.conn.rollback()

    def test_date_de_prestation_et_parametres(self):
        q = self.quote()
        inv = self.draft(q, service_date=(date.today() + timedelta(days=5)).isoformat())
        with self.assertRaisesRegex(ValueError, "postérieure"):
            self.issue(inv)
        with self.assertRaisesRegex(ValueError, "Paramètres de facture"):
            self.act(action="invoice_issue", id=inv["id"], revision=inv["revision"], digest=inv["digest"], confirm=True, x=1)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM approvals")[0], 0)           # rien n'est envoyé

    def test_pdf_facture(self):
        if hasattr(os, "geteuid") and os.geteuid() == 0 and os.environ.get("PDF_NO_SANDBOX") != "1":
            self.skipTest("lancé en root sans PDF_NO_SANDBOX=1")
        inv = self.issue(self.draft(self.quote()))
        pdf = self.act(action="invoice_pdf", id=inv["id"])
        self.assertEqual(pdf["filename"], "FAC-000001.pdf")
        self.assertTrue(base64.b64decode(pdf["data"]).startswith(b"%PDF-"))
        draft = self.draft(self.quote())
        with self.assertRaisesRegex(ValueError, "émise"):
            self.act(action="invoice_pdf", id=draft["id"])

    def test_restauration_forcee_refusee_si_une_facture_emise_disparaitrait(self):
        from ai_studio import backup
        from ai_studio.db import DB
        first = self.issue(self.draft(self.quote()))
        backup.make_backup(self.cfg, self.db, "avec-une")
        self.issue(self.draft(self.quote()))                       # FAC-000002, après la sauvegarde
        self.db.conn.close()
        try:
            with self.assertRaisesRegex(backup.BackupError, "émis après la sauvegarde"):
                backup.restore(self.cfg, "avec-une", force=True)
        finally:
            self.db = DB(self.cfg.db_path)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM crm_invoices WHERE issue_seq IS NOT NULL")[0], 2)
        # Une sauvegarde postérieure à toutes les émissions reste restaurable (forcée, CRM divergent).
        backup.make_backup(self.cfg, self.db, "avec-deux")
        self.act(action="invoice_paid", id=first["id"], revision=first["revision"], paid_on=TODAY, method="virement", confirm=True)
        self.db.conn.close()
        try:
            backup.restore(self.cfg, "avec-deux", force=True)
        finally:
            self.db = DB(self.cfg.db_path)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM crm_invoices WHERE issue_seq IS NOT NULL")[0], 2)


class Avoirs(_Preparation):
    """Avoirs (05/12/2026) : série AV continue, plafond, immuabilité, remboursement, effet sur le règlement."""
    def issue_credit(self, inv, cents, reason="Erreur de quantité"):
        fresh = next(i for i in self.act(action="commercial_board")["invoices"] if i["id"] == inv["id"])
        return self.act(action="credit_issue", id=fresh["id"], revision=fresh["revision"], digest=fresh["digest"],
                        amount_cents=cents, reason=reason, confirm=True)

    def fresh(self, inv):
        return next(i for i in self.act(action="commercial_board")["invoices"] if i["id"] == inv["id"])

    def test_avoirs_partiels_numerotes_et_plafonnes(self):
        inv = self.issue(self.draft(self.quote()))
        first = self.issue_credit(inv, 20000)
        self.assertEqual((first["number"], first["data"]["invoice_number"], first["data"]["full"]), ("AV-000001", "FAC-000001", False))
        second = self.issue_credit(inv, 100000)
        self.assertEqual(second["number"], "AV-000002")
        self.assertEqual(self.fresh(inv)["due_cents"], 0)
        with self.assertRaisesRegex(ValueError, "entièrement couverte"):
            self.issue_credit(inv, 1)
        with self.assertRaisesRegex(ValueError, "rien à régler"):
            f = self.fresh(inv)
            self.act(action="invoice_paid", id=f["id"], revision=f["revision"], paid_on=TODAY, method="virement", confirm=True)

    def test_montant_et_motif_controles(self):
        inv = self.issue(self.draft(self.quote()))
        for cents, reason in ((0, "x"), (120001, "x"), (100, "")):
            with self.subTest(cents=cents, reason=reason), self.assertRaises(ValueError):
                self.issue_credit(inv, cents, reason)
        draft = self.draft(self.quote())
        with self.assertRaisesRegex(ValueError, "émise"):
            self.act(action="credit_issue", id=draft["id"], revision=draft["revision"], digest=draft["digest"],
                     amount_cents=100, reason="x", confirm=True)

    def test_reglement_tient_compte_des_avoirs_et_remboursement(self):
        inv = self.issue(self.draft(self.quote()))
        note = self.issue_credit(inv, 20000)
        with self.assertRaisesRegex(ValueError, "facture réglée"):
            self.act(action="credit_refund", id=note["id"], refunded_on=TODAY, method="virement", confirm=True)
        f = self.fresh(inv)
        paid = self.act(action="invoice_paid", id=f["id"], revision=f["revision"], paid_on=TODAY, method="virement", confirm=True)
        self.assertEqual(paid["paid_cents"], 100000)
        later = self.issue_credit(inv, 10000, "Geste commercial")
        refunded = self.act(action="credit_refund", id=later["id"], refunded_on=TODAY, method="virement", confirm=True)
        self.assertTrue(refunded["refunded"])
        with self.assertRaisesRegex(ValueError, "non remboursé"):
            self.act(action="credit_refund", id=later["id"], refunded_on=TODAY, method="carte", confirm=True)

    def test_avoir_immuable_et_sequence_continue(self):
        inv = self.issue(self.draft(self.quote()))
        note = self.issue_credit(inv, 5000)
        for sql in ("UPDATE crm_credit_notes SET amount_cents=1 WHERE id=?", "DELETE FROM crm_credit_notes WHERE id=?"):
            with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                self.db.conn.execute(sql, (note["id"],))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.conn.execute("INSERT INTO crm_credit_notes(invoice_id,credit_seq,amount_cents,payload,digest,issued_at) "
                                 "VALUES (?,5,1,'{}','x','t')", (inv["id"],))
        self.db.conn.rollback()

    def test_tva_repartie_si_assujetti(self):
        from ai_studio.business.invoices import split
        self.assertEqual(split(12000, 10000, 2000), (10000, 2000))
        self.assertEqual(split(100, 10000, 2000), (83, 17))
        self.assertEqual(split(5000, 5000, 0), (5000, 0))

    def test_pdf_avoir(self):
        if hasattr(os, "geteuid") and os.geteuid() == 0 and os.environ.get("PDF_NO_SANDBOX") != "1":
            self.skipTest("lancé en root sans PDF_NO_SANDBOX=1")
        note = self.issue_credit(self.issue(self.draft(self.quote())), 20000)
        pdf = self.act(action="credit_pdf", id=note["id"])
        self.assertEqual(pdf["filename"], "AV-000001.pdf")
        self.assertTrue(base64.b64decode(pdf["data"]).startswith(b"%PDF-"))

    def test_restauration_forcee_protege_les_avoirs(self):
        from ai_studio import backup
        from ai_studio.db import DB
        inv = self.issue(self.draft(self.quote()))
        backup.make_backup(self.cfg, self.db, "avant-avoir")
        self.issue_credit(inv, 5000)
        self.db.conn.close()
        try:
            with self.assertRaisesRegex(backup.BackupError, "émis après la sauvegarde"):
                backup.restore(self.cfg, "avant-avoir", force=True)
        finally:
            self.db = DB(self.cfg.db_path)
