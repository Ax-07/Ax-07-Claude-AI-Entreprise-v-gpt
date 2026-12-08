"""Envoi des devis, factures et avoirs au client : PDF figé au coffre, demande dans la file de validation,
rien ne part avant la décision du propriétaire (mode test, oppositions et empreinte vérifiés à l'envoi)."""
import json
import os
from unittest.mock import patch

from ai_studio import approvals
from ai_studio.business import invoice_pdf, quote_pdf
from ai_studio.legal import review_required
from ai_studio.outgoing import frozen_path
from gestion_commerciale.test_factures import TODAY, _Preparation

PDF = b"%PDF-1.4 document de test"


class FakeSMTP:
    sent = []

    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self, *a, **k):
        pass

    def login(self, *a, **k):
        pass

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)


class EnvoiDocuments(_Preparation):
    def setUp(self):
        super().setUp()
        FakeSMTP.sent = []
        os.environ.update(SMTP_HOST="smtp.exemple.fr", SMTP_USER="studio@exemple.fr", SMTP_PASSWORD="x")
        for target, name in ((quote_pdf, "render"), (invoice_pdf, "render"), (invoice_pdf, "render_credit")):
            p = patch.object(target, name, lambda *a, **k: PDF)
            p.start()
            self.addCleanup(p.stop)
        p = patch.object(approvals.smtplib, "SMTP", FakeSMTP)
        p.start()
        self.addCleanup(p.stop)

    def validated(self):
        q = self.quote(accept=False)
        return self.act(action="commercial_quote_decide", id=q["id"], revision=q["revision"],
                        digest=q["version"]["digest"], decision="validate", confirm=True)

    def payload(self, aid):
        return json.loads(self.db.approval(aid)["payload"])

    def test_devis_valide_seulement_et_sans_doublon(self):
        q = self.quote(accept=False)
        with self.assertRaisesRegex(ValueError, "validé"):
            self.act(action="quote_send", id=q["id"], version_id=q["version"]["id"])
        q = self.validated()
        r = self.act(action="quote_send", id=q["id"], version_id=q["version"]["id"])
        p = self.payload(r["approval_id"])
        self.assertEqual((p["to"], p["business_document"], p["attachment"]), ("achat@acme.fr", q["number"], q["number"] + "-v1.pdf"))
        self.assertIn("Bon pour accord", p["body"])
        self.assertEqual(frozen_path(self.cfg, p).read_bytes(), PDF)
        self.assertFalse(review_required(self.cfg, self.db.approval(r["approval_id"])))   # pas de la prospection
        with self.assertRaisesRegex(ValueError, "attend déjà"):
            self.act(action="quote_send", id=q["id"], version_id=q["version"]["id"])
        self.assertEqual(FakeSMTP.sent, [])                                              # rien n'est parti
        board = self.act(action="commercial_board")
        sent = next(x for x in board["quotes"] if x["id"] == q["id"])
        self.assertEqual(sent["sends"], [{"approval_id": r["approval_id"], "status": "pending"}])

    def test_envoi_apres_decision_avec_piece_jointe_et_objet_modifie(self):
        q = self.validated()
        aid = self.act(action="quote_send", id=q["id"], version_id=q["version"]["id"])["approval_id"]
        approvals.decide(self.cfg, self.db, aid, True, edits={"subject": "Votre devis"})
        self.assertEqual(self.db.approval(aid)["status"], "executed")
        msg = FakeSMTP.sent[-1]
        self.assertEqual((msg["To"], msg["Subject"]), ("achat@acme.fr", "Votre devis"))
        attachment = next(msg.iter_attachments())
        self.assertEqual((attachment.get_filename(), attachment.get_content()), ("DEV-000001-v1.pdf", PDF))

    def test_facture_et_avoir(self):
        draft = self.draft(self.quote())
        with self.assertRaisesRegex(ValueError, "émise"):
            self.act(action="invoice_send", id=draft["id"])
        inv = self.issue(draft)
        p = self.payload(self.act(action="invoice_send", id=inv["id"])["approval_id"])
        self.assertEqual(p["attachment"], "FAC-000001.pdf")
        self.assertIn("à régler avant le", p["body"])
        note = self.act(action="credit_issue", id=inv["id"], revision=inv["revision"] + 0, digest=inv["digest"],
                        amount_cents=20000, reason="Remise", confirm=True)
        p = self.payload(self.act(action="credit_send", id=note["id"])["approval_id"])
        self.assertEqual((p["attachment"], p["business_document"]), ("AV-000001.pdf", "AV-000001"))
        self.assertIn("FAC-000001", p["body"])

    def test_facture_reglee_envoyee_comme_acquittee(self):
        inv = self.issue(self.draft(self.quote()))
        self.act(action="invoice_paid", id=inv["id"], revision=inv["revision"], paid_on=TODAY, method="virement", confirm=True)
        p = self.payload(self.act(action="invoice_send", id=inv["id"])["approval_id"])
        self.assertIn("acquittée", p["body"])

    def test_opposition_bloque_l_envoi(self):
        q = self.validated()
        aid = self.act(action="quote_send", id=q["id"], version_id=q["version"]["id"])["approval_id"]
        self.crm.suppress("achat@acme.fr")
        approvals.decide(self.cfg, self.db, aid, True)
        a = self.db.approval(aid)
        self.assertEqual(a["status"], "error")
        self.assertIn("Opposition", a["result"])
        self.assertEqual(FakeSMTP.sent, [])

    def test_mode_test_bloque_un_destinataire_non_autorise(self):
        self.cfg.data["company"]["test_mode"] = {"enabled": True, "recipients": ["moi@exemple.fr"]}
        inv = self.issue(self.draft(self.quote()))
        aid = self.act(action="invoice_send", id=inv["id"])["approval_id"]
        approvals.decide(self.cfg, self.db, aid, True)
        a = self.db.approval(aid)
        self.assertEqual(a["status"], "error")
        self.assertIn("mode test", a["result"])
        self.assertEqual(FakeSMTP.sent, [])
