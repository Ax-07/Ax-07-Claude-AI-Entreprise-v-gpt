"""Exécution des actions validées par le propriétaire."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import smtplib
import sqlite3
import urllib.error
import uuid
from email.message import EmailMessage

from .db import iso
from .process_lock import approval_gate, task_gate, MaintenanceBusy
from .tools.business import stripe_request


class Uncertain(Exception):
    """L'opération externe a peut-être eu lieu : on ne sait pas (coupure réseau au mauvais moment). Elle n'est
    jamais relancée à l'aveugle : réconciliation (Stripe et GitHub : même clé, sans doublon ; email : recherche dans
    « Messages envoyés »), sinon décision du propriétaire (audit FIN-03)."""


# Opérations qu'on peut relancer sans risque de doublon avec la même clé d'exécution.
SAFE_RETRY = {"stripe_payment_link", "publish_page"}
STUCK_MINUTES = 10           # exécution « en cours » depuis plus longtemps : le programme a été interrompu
MAX_RECONCILE = 5


def send_email(cfg, payload: dict) -> str:
    from .outgoing import check_recipient, frozen_path
    check_recipient(cfg, payload.get("to"))              # mode test : contrôle final, quel que soit le chemin suivi
    from .business.suppression import check_path, send_gate
    check_path(cfg.db_path, payload.get("to"), host_legacy=True)
    if payload.get("prospect"):
        check_path(cfg.db_path, payload["prospect"], host_legacy=True)
    attached = frozen_path(cfg, payload) if payload.get("attachment") else None   # empreinte vérifiée AVANT toute connexion
    host = os.environ.get("SMTP_HOST"); user = os.environ.get("SMTP_USER"); pwd = os.environ.get("SMTP_PASSWORD")
    if not (host and user and pwd):
        raise RuntimeError("SMTP non configuré (SMTP_HOST, SMTP_USER, SMTP_PASSWORD dans .env)")
    port = int(os.environ.get("SMTP_PORT", "587"))
    sender = os.environ.get("SMTP_FROM", user)
    msg = EmailMessage()
    msg["From"] = f"{cfg.get('email', 'from_name', default='')} <{sender}>"
    msg["To"] = payload["to"]
    msg["Subject"] = payload["subject"]
    msg.set_content(payload["body"])
    if payload.get("reply_message_id"):
        msg["In-Reply-To"] = payload["reply_message_id"]
        msg["References"] = payload["reply_message_id"]
    if attached is not None:
        import hashlib
        import mimetypes
        data = attached.read_bytes()
        if hashlib.sha256(data).hexdigest() != payload["attachment_sha256"]:   # relu en mémoire : c'est ce qui part
            raise RuntimeError(f"Pièce jointe modifiée depuis la validation : {payload['attachment']}. Rien n'a été envoyé.")
        ctype = (mimetypes.guess_type(attached.name)[0] or "application/octet-stream").split("/", 1)
        msg.add_attachment(data, maintype=ctype[0], subtype=ctype[1], filename=attached.name)
    if payload.get("message_id"):
        msg["Message-ID"] = payload["message_id"]       # permet de le retrouver dans « Messages envoyés » (réconciliation)
    # Avant DATA (connexion, chiffrement, identification) : échec certain, rien n'est parti.
    s = smtplib.SMTP_SSL(host, port, timeout=30) if port == 465 else smtplib.SMTP(host, port, timeout=30)
    try:
        if port != 465:
            s.starttls()
        s.login(user, pwd)
        accepted = False
        try:
            # Native B3 gate holds the same SQLite write transaction against
            # STOP/alias changes during final SMTP DATA. No new transport.
            with send_gate(cfg.db_path, payload["to"], payload.get("prospect"), host_legacy=True):
                s.send_message(msg)
                accepted = True
        except sqlite3.Error as e:
            if accepted:
                raise Uncertain("Contrôle local interrompu après acceptation SMTP.") from e
            raise
        except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPDataError,
                smtplib.SMTPNotSupportedError, smtplib.SMTPHeloError):
            raise                                        # refus explicite du serveur : pas envoyé
        except (smtplib.SMTPException, OSError) as e:    # coupure pendant l'envoi : le serveur a peut-être accepté
            raise Uncertain(f"connexion perdue pendant l'envoi ({type(e).__name__} : {e})") from e
    finally:
        try:
            s.quit()                                     # une erreur ici (après l'acceptation) ne change rien à l'envoi
        except Exception:
            try:
                s.close()
            except Exception:
                pass
    return f"Email envoyé à {payload['to']}"


def create_payment_link(cfg, payload: dict) -> str:
    params = {
        "currency": "eur",
        "unit_amount": int(round(float(payload["amount_eur"]) * 100)),
        "product_data[name]": payload["product_name"],
    }
    if payload.get("recurring") in ("month", "year"):
        params["recurring[interval]"] = payload["recurring"]
    key = payload.get("_exec_key") or ""
    try:
        price = stripe_request("POST", "prices", params, idempotency_key=f"{key}-price" if key else None)
        link = stripe_request("POST", "payment_links", {"line_items[0][price]": price["id"], "line_items[0][quantity]": 1},
                              idempotency_key=f"{key}-link" if key else None)
    except urllib.error.HTTPError as e:
        if e.code >= 500 or e.code in (409, 429):        # Stripe indisponible ou occupé : sans danger de réessayer (même clé)
            raise Uncertain(f"Stripe {e.code}") from e
        raise RuntimeError(f"Stripe a refusé la demande ({e.code})") from e
    except (urllib.error.URLError, OSError) as e:
        raise Uncertain(f"Stripe injoignable pendant la création ({e})") from e
    payload["_result"] = {"id": link["id"], "url": link["url"]}      # relié à la fiche d'offre par decide()
    return f"Lien de paiement créé : {link['url']}"


def publish_page(cfg, payload: dict) -> str:
    from .commerce import publish_page as publish
    try:
        return publish(cfg, payload)
    except (urllib.error.URLError, OSError) as e:        # republier le même contenu au même endroit est sans danger
        if isinstance(e, urllib.error.HTTPError) and e.code < 500:
            raise
        raise Uncertain(f"GitHub injoignable pendant la publication ({e})") from e


def youtube_upload(cfg, payload: dict) -> str:
    from .youtube import upload
    return upload(cfg, payload)


EXECUTORS = {"send_email": send_email, "stripe_payment_link": create_payment_link, "publish_page": publish_page,
             "youtube_upload": youtube_upload}

# Réglages nécessaires à chaque action : s'ils manquent, la validation est refusée et la demande reste en attente,
# au lieu d'échouer (ce qui faisait croire aux agents qu'aucun moyen d'envoi n'existait).
SETUP = {"send_email": ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"), "stripe_payment_link": ("STRIPE_SECRET_KEY",),
         "publish_page": ("GITHUB_PAGES_REPO", "GITHUB_TOKEN"),
         "youtube_upload": ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN")}


class LegalBlocked(ValueError):
    """Demande sans avis juridique favorable : validable seulement avec une dérogation explicite du propriétaire."""


class AuthorizationDenied(ValueError):
    """Une demande ne possède pas d'autorisation humaine exploitable."""


class NotReady(Exception):
    """L'action ne peut pas encore être exécutée : un réglage manque dans .env."""


def missing_setup(action: str) -> str:
    return ", ".join(k for k in SETUP.get(action, ()) if not os.environ.get(k))


EMAIL_RE = __import__("re").compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[a-zA-Z]{2,}$")


def apply_edits(action: str, payload: dict, edits: dict | None, cfg=None) -> list[str]:
    """Modifications faites par le propriétaire avant de valider (email : destinataire, objet, texte)."""
    if not edits or action != "send_email":
        return []
    changed = []
    for k in ("to", "subject", "body"):
        if k in edits and str(edits[k]).strip() and str(edits[k]).strip() != str(payload.get(k, "")).strip():
            v = str(edits[k]).strip()
            if k == "to" and not EMAIL_RE.match(v):
                raise ValueError(f"Adresse email invalide : {v}")
            if k == "to" and cfg is not None:
                from .outgoing import OutgoingError, check_recipient
                try:
                    check_recipient(cfg, v)
                except OutgoingError as e:
                    raise ValueError(f"Destinataire refusé : {e}") from None
            if k == "subject":
                v = " ".join(v.split())[:200]
            payload[k] = v
            changed.append({"to": "destinataire", "subject": "objet", "body": "texte"}[k])
    return changed


def _message_id(approval_id: int, key: str) -> str:
    sender = os.environ.get("SMTP_FROM") or os.environ.get("SMTP_USER") or ""
    domain = sender.rsplit("@", 1)[-1].strip(" >") if "@" in sender else "ai-studio.local"
    return f"<studio-{approval_id}-{key[:16]}@{domain}>"


def _after_success(cfg, db, action: str, payload: dict, approval_id: int | None = None) -> None:
    """Suites locales d'une opération réussie (prospect, boîte mail, commande, offre)."""
    if action == "send_email" and payload.get("prospect"):
        from . import prospects
        prospects.on_sent(cfg, db, payload["prospect"], payload.get("template", ""))
    if action == "send_email" and payload.get("in_reply_to"):
        db.run("UPDATE inbox SET status='replied' WHERE id=?", (payload["in_reply_to"],))
        if approval_id is not None:
            from .support_tickets import on_reply_sent
            on_reply_sent(db, payload["in_reply_to"], approval_id)
    if action == "send_email" and payload.get("order"):
        from .commerce import mark_delivered
        mark_delivered(db, payload["order"], f"Livrable envoyé : {payload.get('attachment')}")
    if action == "youtube_upload" and payload.get("video_id"):
        res = payload.get("_result") or {}
        db.run("UPDATE videos SET status='published', youtube_id=?, url=?, updated_at=? WHERE id=?",
               (res.get("id"), res.get("url"), iso(), payload["video_id"]))
    if action == "stripe_payment_link" and payload.get("offer_id") and payload.get("_result"):
        db.run("UPDATE offers SET payment_link_id=?, payment_link_url=? WHERE id=?",
               (payload["_result"]["id"], payload["_result"]["url"], payload["offer_id"]))
        if payload.get("offer_snapshot"):
            db.kv_set(f"offer_payment_version:{payload['offer_id']}", json.dumps(payload["offer_snapshot"], ensure_ascii=False))


def _mark_executed(cfg, db, approval_id: int, action: str, payload: dict, res: str) -> None:
    # Le succès est enregistré EN PREMIER : si une suite locale échoue ensuite, l'opération n'est pas refaite.
    db.set_approval(approval_id, status="executed", decided_at=iso(), result=res,
                    payload=json.dumps(payload, ensure_ascii=False))
    try:
        _after_success(cfg, db, action, payload, approval_id)
    except Exception:
        db.log("systeme", "erreur", f"Demande #{approval_id} exécutée, mais sa suite locale a échoué")


def _notify_uncertain(cfg, db, approval_id: int, action: str, why: str) -> None:
    from . import notify
    db.log("systeme", "incertain", f"Demande #{approval_id} ({action}) : issue incertaine")
    notify.send(cfg, db, f"Demande #{approval_id} : issue incertaine",
                "Coupure pendant l'exécution. Rien ne sera relancé sans vérification : voir le tableau de bord.")


INTERNAL_ACTIONS = frozenset({"decision", "agent_rule", "offer", "media", "offer_sale"})
EXTERNAL_ACTIONS = frozenset({"send_email", "stripe_payment_link", "publish_page", "youtube_upload"})


def _canonical(payload):
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _authorization(row, payload, key):
    """Empreinte du contenu validé ; SQLite et les appels Python internes sont de confiance."""
    bound = [row["id"], row["agent"], row["task_id"], row["action"], key,
             row["legal_block"], row["review"], payload]
    return hashlib.sha256(_canonical(bound).encode("utf-8")).hexdigest()


def _authorized(row, payload):
    if not row or not row["owner_authorization"] or not row["exec_key"]:
        return False
    try:
        stored = json.loads(row["payload"])
        return (isinstance(payload, dict) and _canonical(stored) == _canonical(payload)
                and hmac.compare_digest(row["owner_authorization"], _authorization(row, payload, row["exec_key"])))
    except (ValueError, TypeError):
        return False


def execute(cfg, db, approval_id: int, action: str, payload: dict) -> tuple[str, str]:
    """Seul un reçu de décision correspondant exactement à la demande permet un appel externe."""
    try:
        with task_gate(cfg.db_path), approval_gate(cfg.db_path):
            return _execute(cfg, db, approval_id, action, payload)
    except MaintenanceBusy as exc:
        raise NotReady("Une autre décision ou reprise est en cours.") from exc


def _execute(cfg, db, approval_id: int, action: str, payload: dict) -> tuple[str, str]:
    """Exécute une opération externe validée (audit FIN-03). Renvoie (statut, texte) : executed, error ou uncertain.

    La clé d'exécution et le Message-ID sont enregistrés AVANT l'appel externe : après une coupure, on sait quoi
    vérifier (email dans « Messages envoyés ») ou on relance sans doublon (Stripe et GitHub, même clé)."""
    from .legal import ready_for_owner
    row = db.approval(approval_id)
    if (not row or action not in EXTERNAL_ACTIONS or action not in EXECUTORS
            or row["action"] != action or not _authorized(row, payload) or not ready_for_owner(cfg, row)):
        raise AuthorizationDenied("Exécution refusée : autorisation humaine absente ou demande modifiée.")
    retry = row["status"] == "uncertain"
    if retry:
        if action not in SAFE_RETRY or int(row["exec_attempts"] or 0) >= MAX_RECONCILE:
            raise AuthorizationDenied("Nouvelle validation humaine nécessaire.")
    elif row["status"] != "processing" or row["started_at"] is not None:
        raise AuthorizationDenied("Exécution refusée : demande non disponible.")
    key = row["exec_key"]
    if action == "send_email" and not payload.get("message_id"):
        raise AuthorizationDenied("Identifiant d'envoi absent de la demande validée.")
    cur = db.conn.execute(
        "UPDATE approvals SET status='processing',started_at=?,exec_attempts=COALESCE(exec_attempts,0)+? "
        "WHERE id=? AND status=? AND started_at IS ? AND owner_authorization=? AND payload=? AND exec_key=?",
        (iso(), int(retry), approval_id, row["status"], row["started_at"], row["owner_authorization"], row["payload"], key))
    db.conn.commit()
    if cur.rowcount != 1:
        raise AuthorizationDenied("Autorisation déjà prise ou modifiée.")
    run = dict(payload, _exec_key=key)
    try:
        if action == "stripe_payment_link" and run.get("offer_id"):
            from .offers import payment_error
            error = payment_error(db, run)
            if error:
                raise ValueError(error)
        if action == "send_email":
            from .business.suppression import host_blocked
            if (host_blocked(db.conn, run.get("to")) or
                    (run.get("prospect") and host_blocked(db.conn, run["prospect"]))):
                raise ValueError("Opposition commerciale : envoi bloqué")
        res = EXECUTORS[action](cfg, run)
    except Uncertain as e:
        db.set_approval(approval_id, status="uncertain", result=str(e))
        _notify_uncertain(cfg, db, approval_id, action, str(e))
        return "uncertain", str(e)
    except Exception as e:                       # échec certain : rien n'a été fait
        db.set_approval(approval_id, status="error", decided_at=iso(), result=str(e))
        if action == "send_email" and payload.get("prospect"):
            from . import prospects
            prospects.on_not_sent(db, payload["prospect"])
        return "error", str(e)
    if run.get("_result"):
        payload["_result"] = run["_result"]
    _mark_executed(cfg, db, approval_id, action, payload, res)
    return "executed", res


def sent_copy_exists(message_id: str, connect=None) -> bool | None:
    """Cherche l'email dans le dossier « Messages envoyés » (IMAP, dossier marqué \\Sent). None si impossible."""
    import imaplib
    import re as _re
    from .commerce import imap_settings
    host, user, pwd = imap_settings()
    if not connect and not (host and user and pwd):
        return None
    try:
        M = connect() if connect else imaplib.IMAP4_SSL(host, 993, timeout=30)
        if not connect:
            M.login(user, pwd)
        try:
            typ, boxes = M.list()
            sent = None
            for b in boxes or []:
                line = b.decode("utf-8", "replace") if isinstance(b, bytes) else str(b)
                if "\\Sent" in line:
                    m = _re.search(r'"([^"]+)"\s*$', line) or _re.search(r"(\S+)\s*$", line)
                    sent = m.group(1) if m else None
                    break
            if not sent:
                return None
            M.select(f'"{sent}"', readonly=True)
            typ, data = M.search(None, "HEADER", "Message-ID", message_id)
            return bool(data and data[0] and data[0].split())
        finally:
            try:
                M.logout()
            except Exception:
                pass
    except Exception:
        return None


def reconcile(cfg, db, sent_lookup=sent_copy_exists) -> dict:
    try:
        with task_gate(cfg.db_path), approval_gate(cfg.db_path):
            return _reconcile(cfg, db, sent_lookup)
    except MaintenanceBusy:
        return {"stuck": 0, "resolved": 0, "waiting": 0}


def _reconcile(cfg, db, sent_lookup) -> dict:
    """À chaque cycle : exécutions interrompues → incertaines ; incertaines → résolues si possible, sans doublon."""
    from datetime import timedelta
    from .db import now
    out = {"stuck": 0, "resolved": 0, "waiting": 0}
    limit = iso(now() - timedelta(minutes=STUCK_MINUTES))
    for a in db.q("SELECT * FROM approvals WHERE status='processing' AND (started_at IS NULL OR started_at < ?)", (limit,)):
        db.set_approval(a["id"], status="uncertain", result="Exécution interrompue (programme arrêté pendant l'opération).")
        _notify_uncertain(cfg, db, a["id"], a["action"], "exécution interrompue")
        out["stuck"] += 1
    for a in db.q("SELECT * FROM approvals WHERE status='uncertain' ORDER BY id"):
        payload = json.loads(a["payload"])
        tries = int(a["exec_attempts"] or 0)
        # Les opérations historiques sans reçu ne sont jamais renvoyées.
        # Une vérification en lecture seule du dossier Envoyés reste possible.
        from .legal import ready_for_owner
        authorized = _authorized(a, payload)
        if a["owner_authorization"] and (not authorized or not ready_for_owner(cfg, a)):
            out["waiting"] += 1
            continue
        if a["action"] in SAFE_RETRY and authorized and tries < MAX_RECONCILE and not missing_setup(a["action"]):
            status, res = execute(cfg, db, a["id"], a["action"], payload)          # même clé : pas de doublon
            if status != "uncertain":
                out["resolved"] += 1
                db.log("systeme", "decision", f"Demande #{a['id']} incertaine réconciliée : {status}", a["task_id"])
                _follow_up(db, a, payload, f"Demande #{a['id']} : {'exécutée' if status == 'executed' else 'échec'} — {res}")
            continue
        if a["action"] == "send_email" and payload.get("message_id"):
            found = sent_lookup(payload["message_id"])
            if found:
                _mark_executed(cfg, db, a["id"], a["action"], payload, "Email envoyé (retrouvé dans les messages envoyés)")
                db.log("systeme", "decision", f"Demande #{a['id']} : email retrouvé dans les messages envoyés, marqué envoyé", a["task_id"])
                out["resolved"] += 1
                if not payload.get("order"):
                    _follow_up(db, a, payload, f"Ton email #{a['id']} est bien parti (vérifié après une coupure).")
                continue
        out["waiting"] += 1                       # le propriétaire tranche dans le tableau de bord
    return out


def _follow_up(db, a, payload, text: str) -> None:
    summary = payload.get("subject") or payload.get("product_name") or payload.get("title") or a["action"]
    db.add_task(f"Suite à la demande #{a['id']} : {summary}"[:120], a["agent"],
                f"{text}\nContexte initial : {a['reason']}\nPoursuis le travail en conséquence, puis termine la tâche.",
                priority=2, parent_id=a["task_id"], created_by="systeme")


def decision_version(row) -> str:
    """Empreinte opaque de la ligne examinée, pas une autorisation."""
    return hashlib.sha256(json.dumps(dict(row), ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def _check_decision_version(row, expected_version):
    if expected_version is not None and (row is None or not isinstance(expected_version, str)
                                         or decision_version(row) != expected_version):
        raise NotReady("La demande a changé depuis sa consultation : relis-la avant de décider.")


def resolve_uncertain(cfg, db, approval_id: int, done: bool, *, expected_version=None) -> str:
    if type(done) is not bool:
        raise ValueError("Confirmation humaine explicite requise.")
    try:
        with approval_gate(cfg.db_path):
            return _resolve_uncertain(cfg, db, approval_id, done, expected_version=expected_version)
    except MaintenanceBusy as exc:
        raise NotReady("Une autre décision ou reprise est en cours.") from exc


def _resolve_uncertain(cfg, db, approval_id: int, done: bool, *, expected_version=None) -> str:
    """Le propriétaire a vérifié : l'opération a bien eu lieu (done) ou non (la demande revient à valider)."""
    a = db.approval(approval_id)
    _check_decision_version(a, expected_version)
    if not a or a["status"] != "uncertain":
        return "Cette demande n'est pas dans l'état incertain."
    payload = json.loads(a["payload"])
    if done:
        if a["action"] not in EXTERNAL_ACTIONS or (a["owner_authorization"] and not _authorized(a, payload)):
            raise AuthorizationDenied("Demande inconnue ou contenu modifié : vérification manuelle requise.")
        _mark_executed(cfg, db, approval_id, a["action"], payload, "Confirmé par le propriétaire")
        db.log("proprietaire", "decision", f"Demande #{approval_id} incertaine : confirmée comme faite", a["task_id"])
        if not payload.get("order"):
            _follow_up(db, a, payload, f"Ta demande #{approval_id} a bien été exécutée (confirmé par le propriétaire).")
        return "Marquée comme faite."
    payload.pop("message_id", None)               # nouvel essai = nouvelle clé et nouvelle décision
    db.set_approval(approval_id, status="pending", exec_key=None, started_at=None, exec_attempts=0, result=None,
                    owner_authorization=None,
                    payload=json.dumps(payload, ensure_ascii=False))
    db.log("proprietaire", "decision", f"Demande #{approval_id} incertaine : non faite, remise en validation", a["task_id"])
    return "Remise dans les validations : tu peux la valider à nouveau."


def decide(cfg, db, approval_id: int, approve: bool, note: str = "", edits: dict | None = None,
           override_legal: bool = False, *, expected_version=None) -> str:
    if type(approve) is not bool or type(override_legal) is not bool:
        raise ValueError("Décision humaine explicite requise.")
    try:
        with task_gate(cfg.db_path), approval_gate(cfg.db_path):
            return _decide(cfg, db, approval_id, approve, note, edits, override_legal, expected_version=expected_version)
    except MaintenanceBusy as exc:
        raise NotReady("Une autre décision ou reprise est en cours.") from exc


def _decide(cfg, db, approval_id, approve, note, edits, override_legal, *, expected_version=None):
    a = db.approval(approval_id)
    _check_decision_version(a, expected_version)
    if not a:
        return "Demande introuvable."
    if a["action"] == "module_finance_simulation":
        raise AuthorizationDenied("Utiliser la décision financière exacte dédiée.")
    if a["status"] == "review" and approve:
        raise LegalBlocked("Relecture juridique en cours : validation impossible pour le moment.")
    if a["status"] != "pending" and not (a["status"] == "review" and not approve):
        return f"Déjà traitée ({a['status']})."
    if approve and a["action"] not in INTERNAL_ACTIONS | EXTERNAL_ACTIONS:
        raise AuthorizationDenied("Action inconnue : validation refusée par défaut.")
    if approve and a["action"] in EXTERNAL_ACTIONS and a["action"] not in EXECUTORS:
        raise AuthorizationDenied("Exécuteur non autorisé.")
    from .legal import ready_for_owner, review_required, queue_reviews
    if approve and not ready_for_owner(cfg, a):
        queue_reviews(cfg, db)
        raise LegalBlocked("Relecture juridique du contenu courant requise avant la décision humaine.")
    if approve and a["legal_block"]:
        if not override_legal:
            raise LegalBlocked("Demande bloquée : pas d'avis juridique favorable. Pour la valider quand même, coche la "
                               "dérogation (elle est enregistrée), ou demande une modification.")
    payload = json.loads(a["payload"])
    if approve and a["action"] == "offer_sale":
        from .offers import sale_request_error
        if a["legal_verdict"] != "ok" or a["legal_block"]:
            raise LegalBlocked("Autorisation commerciale : avis favorable requis sur la version exacte, sans dérogation.")
        error = sale_request_error(db, payload)
        if error:
            raise NotReady(error)
    if approve and a["action"] == "stripe_payment_link" and payload.get("offer_id"):
        from .offers import payment_error
        error = payment_error(db, payload)
        if error:
            raise NotReady(error)
    changed = apply_edits(a["action"], payload, edits, cfg) if approve else []
    if changed and review_required(cfg, a):
        db.set_approval(approval_id, payload=json.dumps(payload, ensure_ascii=False),
                        legal_digest=None, legal_verdict=None, review=None, legal_block=1, notified=0)
        queue_reviews(cfg, db)
        raise LegalBlocked("Contenu modifié : nouvelle relecture juridique et nouvelle décision humaine nécessaires.")
    key, receipt = None, None
    if approve and a["action"] in EXTERNAL_ACTIONS:
        missing = missing_setup(a["action"])
        if missing:
            raise NotReady(f"Impossible d'exécuter la demande #{approval_id} : {missing} manquant(s) dans .env. "
                           "Elle reste en attente : complète .env, redémarre le moteur, puis valide-la à nouveau.")
        # Ces métadonnées ne sont jamais choisies par le modèle.
        for reserved in ("_exec_key", "_result", "message_id"):
            payload.pop(reserved, None)
        key = uuid.uuid4().hex
        if a["action"] == "send_email":
            payload["message_id"] = _message_id(approval_id, key)
        receipt = _authorization(a, payload, key)
    # Décision et contenu approuvé sont enregistrés dans la même transition.
    cur = db.conn.execute(
        "UPDATE approvals SET status='processing',payload=?,exec_key=?,started_at=NULL,exec_attempts=0,owner_authorization=? "
        "WHERE id=? AND status=? AND action=? AND agent=? AND task_id IS ? AND payload=? AND legal_block IS ? AND review IS ?",
        (json.dumps(payload, ensure_ascii=False), key, receipt, approval_id, a["status"], a["action"], a["agent"], a["task_id"],
         a["payload"], a["legal_block"], a["review"]))
    db.conn.commit()
    if cur.rowcount != 1:
        return "Déjà en cours de traitement ou demande modifiée."
    if approve and a["legal_block"]:
        db.log("proprietaire", "derogation", f"Demande #{approval_id} ({a['action']}) validée par DÉROGATION, sans avis "
               "juridique favorable. Avis conservé dans la demande.", a["task_id"])
    if changed:
        db.log("proprietaire", "decision", f"Demande #{approval_id} modifiée avant validation : {', '.join(changed)}")
    order = payload.get("order")
    if not order and a["task_id"]:
        row = db.one("SELECT order_ref FROM tasks WHERE id=?", (a["task_id"],))
        order = row[0] if row else None
    if order and note.strip():
        from .commerce import add_owner_note
        add_owner_note(db, order, note)             # la consigne reste attachée à la commande, au-delà de cette tâche
    if a["action"] == "media":                      # image pour les vidéos : décision interne, aucun agent à relancer
        from .medias import decide as decide_media
        res = decide_media(db, payload, approve, note)
        db.set_approval(approval_id, status="approved" if approve else "rejected", decided_at=iso(), result=res)
        db.log("proprietaire", "decision", f"Demande #{approval_id} (media) : {'approved' if approve else 'rejected'}")
        return ("VALIDÉ : " if approve else "REFUSÉ : ") + res
    if not approve:
        db.set_approval(approval_id, status="rejected", decided_at=iso(), result=note or "Refusé")
        # Annuler seulement une relecture système encore en attente. Un avis
        # tardif sur la demande rejetée est déjà refusé par le contrôle juridique.
        from .legal import review_matches
        if a["review_task"] and review_matches(a):
            db.run("UPDATE tasks SET status='cancelled', updated_at=? WHERE id=? "
                   "AND agent='juridique' AND created_by='systeme' AND status='pending'",
                   (iso(), a["review_task"]))
        if a["action"] == "send_email" and payload.get("prospect"):
            from . import prospects
            prospects.on_not_sent(db, payload["prospect"])
        if a["action"] == "offer":
            from .offers import decide as decide_offer
            decide_offer(db, payload, False)
        if a["action"] == "youtube_upload" and payload.get("video_id"):
            db.run("UPDATE videos SET status='rejected', updated_at=? WHERE id=?", (iso(), payload["video_id"]))
        outcome = f"REFUSÉ par le propriétaire. {note}".strip()
    elif a["action"] in EXTERNAL_ACTIONS:
        status, res = execute(cfg, db, approval_id, a["action"], payload)
        if status == "uncertain":
            outcome = (f"VALIDÉ, mais l'issue est INCERTAINE : {res}. Rien ne sera relancé automatiquement sans "
                       "vérification ; tu seras prévenu.")
            db.log("proprietaire", "decision", f"Demande #{approval_id} ({a['action']}) : issue incertaine", a["task_id"])
            return outcome                       # pas de tâche à l'agent : il ne doit surtout pas refaire la demande
        if status == "executed":
            outcome = f"VALIDÉ et exécuté : {res}." + (f" (Modifié par le propriétaire : {', '.join(changed)}.)" if changed else "") + f" {note}".rstrip()
        else:
            outcome = f"VALIDÉ mais l'exécution a échoué : {res}"
    elif a["action"] == "agent_rule":
        from .audit import apply_rule
        res = apply_rule(db, payload, approval_id)
        db.set_approval(approval_id, status="approved", decided_at=iso(), result=res)
        outcome = f"VALIDÉ : {res}. {note}".strip()
    elif a["action"] == "offer_sale":
        from .offers import sale_request_error
        error = sale_request_error(db, payload)
        if error:
            db.set_approval(approval_id, status="rejected", decided_at=iso(), result=error)
            outcome = "Autorisation commerciale refusée : " + error
        else:
            db.kv_set(f"offer_sale:{payload['offer_id']}", json.dumps({"approval_id": approval_id}))
            db.set_approval(approval_id, status="approved", decided_at=iso(), result="Autorisation commerciale de la version examinée.")
            outcome = "VALIDÉ : offre autorisée commercialement. Aucune action externe exécutée."
    elif a["action"] == "offer":
        from .offers import decide as decide_offer
        res = decide_offer(db, payload, True)
        db.set_approval(approval_id, status="approved", decided_at=iso(), result=res)
        outcome = f"VALIDÉ : {res}. {note}".strip()
    else:
        db.set_approval(approval_id, status="approved", decided_at=iso(), result=note or "Validé")
        outcome = f"Réponse du propriétaire : {note or 'OK, validé.'}"
    state = db.approval(approval_id)["status"]
    category = {"rejected": "REFUSÉ", "executed": "VALIDÉ et exécuté",
                "error": "VALIDÉ, exécution en échec", "approved": "VALIDÉ"}.get(state, "État à vérifier")
    db.log("proprietaire", "decision", f"Demande #{approval_id} ({a['action']}) : {category}", a["task_id"])
    # On informe l'agent demandeur via une nouvelle tâche pour qu'il poursuive le travail.
    summary = payload.get("question") or payload.get("subject") or payload.get("product_name") or payload.get("title") or a["action"]
    if a["action"] == "send_email" and payload.get("order") and approve and "exécuté" in outcome:
        return outcome          # livraison faite : rien à poursuivre pour l'agent
    if a["action"] == "youtube_upload" and approve and "exécuté" in outcome and not note.strip():
        return outcome          # vidéo publiée sans consigne : pas de tâche (payante) à l'agent pour le lui dire
    if order and not (a["action"] == "send_email" and payload.get("order") and approve):
        from .commerce import delivery_brief
        outcome += "\n\nÉtat complet de la commande :\n" + delivery_brief(db, order)
    db.add_task(f"Suite à la demande #{approval_id} : {summary}"[:120], a["agent"],
                f"Ta demande #{approval_id} ({a['action']}) a reçu une réponse.\n{outcome}\n"
                f"Contexte initial : {a['reason']}\nPoursuis le travail en conséquence, puis termine la tâche.",
                priority=2, parent_id=a["task_id"], created_by="proprietaire")
    return outcome
