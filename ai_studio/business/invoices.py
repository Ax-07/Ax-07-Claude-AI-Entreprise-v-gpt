"""Factures réelles depuis un devis accepté (05/12/2026). Aucun paiement en ligne ni envoi au client.

- Une facture naît en brouillon depuis un devis accepté (au plus une facture active par devis).
- Le numéro FAC-000001 n'est attribué qu'à l'émission, dans l'ordre d'émission : séquence
  continue et chronologique, sans trou (les brouillons annulés ne sont jamais numérotés).
- À l'émission, la date, l'échéance et les mentions légales du profil (Paramètres) sont figées.
  Une facture émise ne peut plus être modifiée ni supprimée (déclencheurs SQLite) ; seul le
  règlement (date, montant, moyen) s'enregistre ensuite, une fois.
- Acomptes (06/12/2026) : factures d'acompte (`kind='deposit'`) depuis un devis accepté, en pourcentage
  ou en montant, dans la même série FAC continue, mention « Facture d'acompte » et référence au devis ;
  leur total reste inférieur à celui du devis. La facture finale (de solde) n'est possible qu'une fois
  les acomptes émis et réglés (ou annulés par avoir) : elle reprend le total du devis, liste les acomptes
  (numéro, date, montant) et ne demande que le reste. Plus d'acompte ni d'avoir sur acompte ensuite.
- Correction : avoir (AV-000001, série continue distincte, numéro attribué à l'émission), total ou
  partiel, motif obligatoire, cumul plafonné au montant de la facture, immuable ; remboursement
  enregistrable une fois si la facture était réglée. Aucun remboursement n'est déclenché.
"""
import json
from datetime import date, timedelta

from .commercial import canonical, check_digest, confirmed, fingerprint
from .crm.store import Conflict
from .pipeline import day, integer
from ..db import iso

METHODS = ("virement", "carte", "cheque", "especes", "autre")
DDL = (
    """CREATE TABLE IF NOT EXISTS crm_invoices(id INTEGER PRIMARY KEY,quote_id INTEGER NOT NULL REFERENCES crm_quotes(id),
    quote_version_id INTEGER NOT NULL REFERENCES crm_quote_versions(id),revision INTEGER NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('draft','issued','cancelled')),payload TEXT NOT NULL,digest TEXT NOT NULL,
    issue_seq INTEGER UNIQUE,issued_at TEXT,paid_on TEXT,paid_cents INTEGER,payment_method TEXT,created_at TEXT NOT NULL,
    CHECK((state='issued')=(issue_seq IS NOT NULL)))""",
    """CREATE TABLE IF NOT EXISTS crm_invoice_history(id INTEGER PRIMARY KEY,invoice_id INTEGER NOT NULL REFERENCES crm_invoices(id),
    revision INTEGER NOT NULL,event TEXT NOT NULL,digest TEXT NOT NULL,created_at TEXT NOT NULL)""",
)
TRIGGERS = (
    "CREATE TRIGGER IF NOT EXISTS crm_invoices_kind_frozen BEFORE UPDATE OF kind ON crm_invoices WHEN NEW.kind IS NOT OLD.kind "
    "BEGIN SELECT RAISE(ABORT,'Type de facture immuable'); END",
    "CREATE TRIGGER IF NOT EXISTS crm_invoices_no_delete BEFORE DELETE ON crm_invoices "
    "BEGIN SELECT RAISE(ABORT,'Facture immuable'); END",
    "CREATE TRIGGER IF NOT EXISTS crm_invoice_history_no_update BEFORE UPDATE ON crm_invoice_history "
    "BEGIN SELECT RAISE(ABORT,'Historique immuable'); END",
    "CREATE TRIGGER IF NOT EXISTS crm_invoice_history_no_delete BEFORE DELETE ON crm_invoice_history "
    "BEGIN SELECT RAISE(ABORT,'Historique immuable'); END",
    # Émise : seuls les champs de règlement peuvent passer de NULL à une valeur, une seule fois.
    """CREATE TRIGGER IF NOT EXISTS crm_invoices_issued_frozen BEFORE UPDATE ON crm_invoices WHEN OLD.state='issued' AND (
    NEW.state<>OLD.state OR NEW.payload<>OLD.payload OR NEW.digest<>OLD.digest OR NEW.issue_seq IS NOT OLD.issue_seq
    OR NEW.issued_at IS NOT OLD.issued_at OR NEW.quote_id<>OLD.quote_id OR NEW.quote_version_id<>OLD.quote_version_id
    OR (OLD.paid_on IS NOT NULL AND (NEW.paid_on IS NOT OLD.paid_on OR NEW.paid_cents IS NOT OLD.paid_cents
        OR NEW.payment_method IS NOT OLD.payment_method)))
    BEGIN SELECT RAISE(ABORT,'Facture émise immuable'); END""",
    "CREATE TRIGGER IF NOT EXISTS crm_invoices_cancelled_frozen BEFORE UPDATE ON crm_invoices WHEN OLD.state='cancelled' "
    "BEGIN SELECT RAISE(ABORT,'Brouillon annulé immuable'); END",
    # Numérotation continue : chaque émission prend exactement le numéro suivant.
    """CREATE TRIGGER IF NOT EXISTS crm_invoices_sequence BEFORE UPDATE OF issue_seq ON crm_invoices
    WHEN NEW.issue_seq IS NOT NULL AND OLD.issue_seq IS NULL
    AND NEW.issue_seq<>(SELECT COALESCE(MAX(issue_seq),0)+1 FROM crm_invoices)
    BEGIN SELECT RAISE(ABORT,'Numérotation de facture non continue'); END""",
    "CREATE TRIGGER IF NOT EXISTS crm_invoices_born_draft BEFORE INSERT ON crm_invoices WHEN NEW.state<>'draft' "
    "OR NEW.issue_seq IS NOT NULL BEGIN SELECT RAISE(ABORT,'Une facture naît en brouillon'); END",
    """CREATE TABLE IF NOT EXISTS crm_credit_notes(id INTEGER PRIMARY KEY,invoice_id INTEGER NOT NULL REFERENCES crm_invoices(id),
    credit_seq INTEGER NOT NULL UNIQUE,amount_cents INTEGER NOT NULL CHECK(amount_cents>0),payload TEXT NOT NULL,digest TEXT NOT NULL,
    issued_at TEXT NOT NULL,refunded_on TEXT,refund_method TEXT)""",
    "CREATE TRIGGER IF NOT EXISTS crm_credit_notes_no_delete BEFORE DELETE ON crm_credit_notes "
    "BEGIN SELECT RAISE(ABORT,'Avoir immuable'); END",
    """CREATE TRIGGER IF NOT EXISTS crm_credit_notes_frozen BEFORE UPDATE ON crm_credit_notes WHEN
    NEW.invoice_id<>OLD.invoice_id OR NEW.credit_seq<>OLD.credit_seq OR NEW.amount_cents<>OLD.amount_cents
    OR NEW.payload<>OLD.payload OR NEW.digest<>OLD.digest OR NEW.issued_at<>OLD.issued_at
    OR (OLD.refunded_on IS NOT NULL AND (NEW.refunded_on IS NOT OLD.refunded_on OR NEW.refund_method IS NOT OLD.refund_method))
    BEGIN SELECT RAISE(ABORT,'Avoir immuable'); END""",
    """CREATE TRIGGER IF NOT EXISTS crm_credit_notes_sequence BEFORE INSERT ON crm_credit_notes
    WHEN NEW.credit_seq<>(SELECT COALESCE(MAX(credit_seq),0)+1 FROM crm_credit_notes)
    BEGIN SELECT RAISE(ABORT,'Numérotation des avoirs non continue'); END""",
)


def number(seq):
    return f"FAC-{seq:06d}"


def credit_number(seq):
    return f"AV-{seq:06d}"


def percent_label(bps):
    """3000 → « 30 % », 1250 → « 12,5 % »."""
    whole, rest = divmod(bps, 100)
    return f"{whole},{f'{rest:02d}'.rstrip('0')} %" if rest else f"{whole} %"


def split(amount, net, tax):
    """Répartit un montant TTC entre HT et TVA dans la proportion de la facture (centimes entiers)."""
    total = net + tax
    if not total:
        return 0, 0
    part_tax = (amount * tax * 2 + total) // (total * 2)       # arrondi au centime le plus proche
    return amount - part_tax, part_tax


class Invoices:
    def __init__(self, commercial):
        if commercial.mode != "owner":
            raise ValueError("Factures réelles : mode réel requis")
        self.c = commercial
        self.conn = commercial.conn
        with commercial.crm.transaction():
            for sql in DDL:
                self.conn.execute(sql)
            # Acomptes (06/12/2026) : colonne ajoutée sans réécrire la table ; une seule facture FINALE active
            # par devis (l'ancien index « une facture active par devis » est remplacé, données inchangées).
            if "kind" not in {r[1] for r in self.conn.execute("PRAGMA table_info(crm_invoices)")}:
                self.conn.execute("ALTER TABLE crm_invoices ADD COLUMN kind TEXT NOT NULL DEFAULT 'final' "
                                  "CHECK(kind IN ('final','deposit'))")
            self.conn.execute("DROP INDEX IF EXISTS crm_invoices_one_active")
            self.conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS crm_invoices_one_final ON crm_invoices(quote_id) "
                              "WHERE state<>'cancelled' AND kind='final'")
            for sql in TRIGGERS:
                self.conn.execute(sql)

    def get(self, iid):
        r = self.conn.execute("SELECT * FROM crm_invoices WHERE id=?", (integer(iid),)).fetchone()
        if not r:
            raise Conflict("Facture inconnue")
        r = dict(r)
        r["data"] = json.loads(r.pop("payload"))
        check_digest(r["digest"], fingerprint(r["data"]))
        r["number"] = number(r["issue_seq"]) if r["issue_seq"] else None
        r["paid"] = r["paid_on"] is not None
        r["credits"] = [self.credit(c[0]) for c in self.conn.execute(
            "SELECT id FROM crm_credit_notes WHERE invoice_id=? ORDER BY credit_seq", (r["id"],))]
        r["credited_cents"] = sum(c["amount_cents"] for c in r["credits"])
        r["deposits_cents"] = r["data"].get("deposits_cents", 0)
        r["due_cents"] = r["data"]["total_cents"] - r["deposits_cents"] - r["credited_cents"]
        return r

    def _final_active(self, quote_id):
        return self.conn.execute("SELECT 1 FROM crm_invoices WHERE quote_id=? AND kind='final' AND state<>'cancelled'",
                                 (quote_id,)).fetchone() is not None

    def _deposits(self, quote_id):
        return [self.get(r[0]) for r in self.conn.execute(
            "SELECT id FROM crm_invoices WHERE quote_id=? AND kind='deposit' AND state<>'cancelled' ORDER BY id", (quote_id,))]

    def create_deposit(self, qid, revision, digest, percent_bps=None, amount_cents=None):
        """Brouillon de facture d'acompte : pourcentage du devis (en points de base) OU montant TTC en centimes."""
        if (percent_bps is None) == (amount_cents is None):
            raise ValueError("Indique un pourcentage ou un montant d'acompte, pas les deux")
        with self.c.crm.transaction():
            q = self.c.quote(qid)
            v = q["version"]
            check_digest(digest, v["digest"])
            if q["state"] != "accepted" or q["revision"] != integer(revision):
                raise Conflict("Devis accepté et à jour requis")
            if "seller" not in v["data"]:
                raise Conflict("Devis de démonstration : facture réelle impossible")
            if self._final_active(q["id"]):
                raise Conflict("Facture finale déjà créée pour ce devis : plus d'acompte possible")
            d = v["data"]
            total = d["total_cents"]
            if percent_bps is not None:
                bps = integer(percent_bps, 1, 9999)
                amount = (total * bps + 5000) // 10000
            else:
                bps = None
                amount = integer(amount_cents, 1, max(total - 1, 1))
            already = sum(x["data"]["total_cents"] for x in self._deposits(q["id"]))
            if amount < 1 or already + amount >= total:
                raise ValueError(f"Les acomptes doivent rester inférieurs au total du devis : "
                                 f"{(total - already - 1) / 100:.2f} € au plus pour celui-ci")
            net, tax = split(amount, d["net_cents"], d["tax_cents"])
            pct = f" de {percent_label(bps)}" if bps else ""
            data = {"kind": "deposit", "quote_id": q["id"], "quote_number": q["number"], "quote_version": v["seq"],
                    "quote_issued_on": v["created_at"][:10] if v.get("created_at") else None,
                    "quote_total_cents": total, "percent_bps": bps, "customer": d["customer"],
                    "client_type": d["seller"]["client_type"], "currency": d["currency"],
                    "label": f"Acompte{pct} sur le devis {q['number']}",
                    "designation": " ; ".join(r["name"] for r in d["lines"])[:500],
                    "net_cents": net, "tax_cents": tax, "total_cents": amount, "service_date": None, "terms": d["terms"]}
            dg = fingerprint(data)
            iid = self.conn.execute("INSERT INTO crm_invoices(quote_id,quote_version_id,revision,state,payload,digest,created_at,kind) "
                                    "VALUES (?,?,1,'draft',?,?,?,'deposit')", (q["id"], v["id"], canonical(data), dg, iso())).lastrowid
            self.event(iid, 1, "draft:deposit", dg)
            return self.get(iid)

    def credit(self, cid):
        r = self.conn.execute("SELECT * FROM crm_credit_notes WHERE id=?", (integer(cid),)).fetchone()
        if not r:
            raise Conflict("Avoir inconnu")
        r = dict(r)
        r["data"] = json.loads(r.pop("payload"))
        check_digest(r["digest"], fingerprint(r["data"]))
        r["number"] = credit_number(r["credit_seq"])
        r["refunded"] = r["refunded_on"] is not None
        return r

    def issue_credit(self, iid, revision, digest, amount_cents, reason, confirm):
        """Avoir total ou partiel sur une facture émise ; numéro AV suivant, mentions du moment figées."""
        confirmed(confirm)
        from . import legal_profile
        from .crm.store import clean
        reason = clean(reason, 300, True)
        with self.c.crm.transaction():
            inv = self.get(iid)
            check_digest(digest, inv["digest"])
            if inv["state"] != "issued" or inv["revision"] != integer(revision):
                raise Conflict("Facture émise et à jour requise")
            if inv["kind"] == "deposit" and self._final_active(inv["quote_id"]):
                raise Conflict("Acompte déjà déduit d'une facture finale : corrige la facture finale par un avoir")
            amount = integer(amount_cents, 1, inv["due_cents"]) if inv["due_cents"] > 0 else None
            if amount is None:
                raise Conflict("Facture déjà entièrement couverte par des avoirs")
            d = inv["data"]
            net, tax = split(amount, d["net_cents"], d["tax_cents"])
            today = date.today().isoformat()
            data = {"invoice_id": inv["id"], "invoice_number": inv["number"], "invoice_issued_on": d["issued_on"],
                    "customer": d["customer"], "client_type": d["client_type"], "currency": d["currency"],
                    "reason": reason, "issued_on": today, "net_cents": net, "tax_cents": tax, "total_cents": amount,
                    "full": amount == d["total_cents"],
                    "seller": {"vat_exempt": d["seller"]["vat_exempt"],
                               "mentions": legal_profile.mentions(self.c.legal, document="facture", client=d["client_type"])[:5]}}
            seq = self.conn.execute("SELECT COALESCE(MAX(credit_seq),0)+1 FROM crm_credit_notes").fetchone()[0]
            dg = fingerprint(data)
            cid = self.conn.execute("INSERT INTO crm_credit_notes(invoice_id,credit_seq,amount_cents,payload,digest,issued_at) "
                                    "VALUES (?,?,?,?,?,?)", (inv["id"], seq, amount, canonical(data), dg, iso())).lastrowid
            self.conn.execute("UPDATE crm_invoices SET revision=revision+1 WHERE id=?", (inv["id"],))
            self.event(inv["id"], inv["revision"] + 1, "credit:" + credit_number(seq), dg)
            return self.credit(cid)

    def mark_refunded(self, cid, refunded_on, method, confirm):
        """Enregistre un remboursement fait hors application, si la facture avait été réglée."""
        confirmed(confirm)
        if method not in METHODS:
            raise ValueError("Moyen de remboursement inconnu")
        with self.c.crm.transaction():
            note = self.credit(cid)
            inv = self.get(note["invoice_id"])
            if note["refunded"] or not inv["paid"]:
                raise Conflict("Remboursement : avoir non remboursé sur une facture réglée requis")
            when = day(refunded_on)
            if when > date.today().isoformat():
                raise ValueError("Date de remboursement dans le futur")
            self.conn.execute("UPDATE crm_credit_notes SET refunded_on=?,refund_method=? WHERE id=?", (when, method, note["id"]))
            self.event(inv["id"], inv["revision"], "refund:" + note["number"], note["digest"])
            return self.credit(note["id"])

    def event(self, iid, revision, name, digest):
        self.conn.execute("INSERT INTO crm_invoice_history(invoice_id,revision,event,digest,created_at) VALUES (?,?,?,?,?)",
                          (iid, revision, name, digest, iso()))

    def create(self, qid, revision, digest, service_date):
        """Brouillon depuis la version acceptée d'un devis. service_date : date de la prestation (AAAA-MM-JJ)."""
        with self.c.crm.transaction():
            q = self.c.quote(qid)
            v = q["version"]
            check_digest(digest, v["digest"])
            if q["state"] != "accepted" or q["revision"] != integer(revision):
                raise Conflict("Devis accepté et à jour requis")
            if "seller" not in v["data"]:
                raise Conflict("Devis de démonstration : facture réelle impossible")
            if self._final_active(q["id"]):
                raise Conflict("Ce devis a déjà une facture finale")
            deducted = []
            for dep in self._deposits(q["id"]):
                if dep["state"] == "draft":
                    raise Conflict(f"Brouillon d'acompte {dep['id']} en cours : émets-le ou annule-le d'abord")
                if not dep["paid"] and dep["due_cents"] > 0:
                    raise Conflict(f"Acompte {dep['number']} non réglé : enregistre son règlement ou annule-le par un avoir")
                kept = dep["data"]["total_cents"] - dep["credited_cents"]
                if kept > 0:
                    net, tax = split(kept, dep["data"]["net_cents"], dep["data"]["tax_cents"])
                    deducted.append({"number": dep["number"], "issued_on": dep["data"]["issued_on"], "paid_on": dep["paid_on"],
                                     "total_cents": kept, "net_cents": net, "tax_cents": tax})
            d = v["data"]
            data = {"quote_id": q["id"], "quote_number": q["number"], "quote_version": v["seq"], "customer": d["customer"],
                    "client_type": d["seller"]["client_type"], "currency": d["currency"], "lines": d["lines"],
                    "fee_cents": d["fee_cents"], "fee_tax_bps": d["fee_tax_bps"], "fee_tax_cents": d["fee_tax_cents"],
                    "net_cents": d["net_cents"], "tax_cents": d["tax_cents"], "total_cents": d["total_cents"],
                    "service_date": day(service_date), "terms": d["terms"]}
            if deducted:
                data.update(deposits=deducted, deposits_cents=sum(x["total_cents"] for x in deducted))
            dg = fingerprint(data)
            iid = self.conn.execute("INSERT INTO crm_invoices(quote_id,quote_version_id,revision,state,payload,digest,created_at) "
                                    "VALUES (?,?,1,'draft',?,?,?)", (q["id"], v["id"], canonical(data), dg, iso())).lastrowid
            self.event(iid, 1, "draft", dg)
            return self.get(iid)

    def issue(self, iid, revision, digest, confirm):
        """Attribue le numéro suivant, fige date, échéance et mentions légales du moment."""
        confirmed(confirm)
        from . import legal_profile
        with self.c.crm.transaction():
            inv = self.get(iid)
            check_digest(digest, inv["digest"])
            if inv["state"] != "draft" or inv["revision"] != integer(revision):
                raise Conflict("Brouillon à jour requis")
            data = dict(inv["data"])
            mentions = legal_profile.mentions(self.c.legal, document="facture", client=data["client_type"])
            today = date.today()
            data.update(issued_on=today.isoformat(), due_on=(today + timedelta(days=self.c.legal["payment_days"])).isoformat(),
                        seller={"vat_exempt": self.c.legal["vat_exempt"], "mentions": mentions})
            if data["service_date"] is not None and data["service_date"] > data["issued_on"]:
                raise ValueError("Date de prestation postérieure à la date d'émission")
            seq = self.conn.execute("SELECT COALESCE(MAX(issue_seq),0)+1 FROM crm_invoices").fetchone()[0]
            dg = fingerprint(data)
            self.conn.execute("UPDATE crm_invoices SET state='issued',payload=?,digest=?,issue_seq=?,issued_at=?,revision=revision+1 "
                              "WHERE id=? AND state='draft' AND revision=?", (canonical(data), dg, seq, iso(), inv["id"], inv["revision"]))
            self.event(inv["id"], inv["revision"] + 1, "issued:" + number(seq), dg)
            return self.get(inv["id"])

    def cancel(self, iid, revision, confirm):
        confirmed(confirm)
        with self.c.crm.transaction():
            inv = self.get(iid)
            if inv["state"] != "draft" or inv["revision"] != integer(revision):
                raise Conflict("Seul un brouillon à jour peut être annulé ; une facture émise se corrige par un avoir")
            self.conn.execute("UPDATE crm_invoices SET state='cancelled',revision=revision+1 WHERE id=?", (inv["id"],))
            self.event(inv["id"], inv["revision"] + 1, "cancelled", inv["digest"])
            return self.get(inv["id"])

    def mark_paid(self, iid, revision, paid_on, method, confirm):
        """Enregistre un règlement reçu hors de l'application (montant total). Aucun paiement n'est déclenché."""
        confirmed(confirm)
        if method not in METHODS:
            raise ValueError("Moyen de paiement inconnu")
        with self.c.crm.transaction():
            inv = self.get(iid)
            if inv["state"] != "issued" or inv["paid"] or inv["revision"] != integer(revision):
                raise Conflict("Facture émise, non réglée et à jour requise")
            if inv["due_cents"] <= 0:
                raise Conflict("Facture entièrement couverte par des avoirs : rien à régler")
            paid = day(paid_on)
            if paid > date.today().isoformat():
                raise ValueError("Date de règlement dans le futur")
            self.conn.execute("UPDATE crm_invoices SET paid_on=?,paid_cents=?,payment_method=?,revision=revision+1 WHERE id=?",
                              (paid, inv["due_cents"], method, inv["id"]))
            self.event(inv["id"], inv["revision"] + 1, "paid:" + method, inv["digest"])
            return self.get(inv["id"])

    def history(self, iid):
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM crm_invoice_history WHERE invoice_id=? ORDER BY id", (integer(iid),))]

    def listing(self):
        return [self.get(r[0]) for r in self.conn.execute("SELECT id FROM crm_invoices ORDER BY id DESC LIMIT 500")]
