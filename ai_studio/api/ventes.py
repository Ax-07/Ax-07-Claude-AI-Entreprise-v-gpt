"""API du tableau de bord : ventes Stripe, commandes, boîte mail, coûts, finances simulées et livre des recettes.

Déplacé de server.py le 06/12/2026 (lot 10), sans changement de comportement."""

from __future__ import annotations

import base64

from ..db import now
from .common import ApiError, _query_int, _row


def revenue(db) -> dict:
    from ..commerce import revenue as rev
    return rev(db)


def sales(cfg, db) -> list[dict]:
    return [_row(r) for r in db.q("SELECT rowid AS n, * FROM sales ORDER BY created_at DESC LIMIT 100")]


def order_detail(cfg, db, order_id: int) -> dict:
    row = db.one("SELECT rowid AS n, * FROM sales WHERE rowid=?", (order_id,))
    if not row:
        raise ApiError(404, "Commande introuvable")
    keys = ("n", "created_at", "amount", "currency", "customer_email", "customer_name", "product", "livemode",
            "stage", "due_at", "delivered_at", "task_id", "feedback", "satisfied", "owner_notes")
    order = {k: row[k] for k in keys}
    email = (row["customer_email"] or "").strip().lower()
    messages = []
    orders = []
    if email:
        # Ne pas mélanger paiements d'essai et paiements réels dans l'historique d'un client.
        orders = [_row(r) for r in db.q("SELECT rowid AS n, created_at, amount, currency, product, stage FROM sales "
                                      "WHERE lower(trim(customer_email))=? AND livemode=? ORDER BY created_at DESC LIMIT 100", (email, row["livemode"]))]
        messages = [_row(r) for r in db.q("SELECT id, subject, received_at, status, task_id, substr(body,1,20000) AS body FROM inbox "
                                        "WHERE lower(trim(from_addr))=? ORDER BY id DESC LIMIT 50", (email,))]
    tasks = [_row(r) for r in db.q("SELECT id, title, agent, status, outcome FROM tasks WHERE order_ref=? ORDER BY id DESC LIMIT 100", (order_id,))]
    mission_available = bool(row["stage"] and (row["stage"] != "historique" or row["owner_check"] == "archived"))
    return {"order": order, "orders": orders, "messages": messages, "tasks": tasks, "mission_available": mission_available}


def inbox(cfg, db) -> list[dict]:
    return [_row(r) for r in db.q("SELECT id, from_addr, from_name, subject, received_at, body, status, reason, task_id "
                                  "FROM inbox ORDER BY id DESC LIMIT 100")]


def costs(cfg, db) -> dict:
    days = [_row(r) for r in db.q("SELECT day, ROUND(SUM(usd),4) usd, SUM(web_searches) searches FROM costs GROUP BY day ORDER BY day DESC LIMIT 14")]
    month = now().strftime("%Y-%m")
    by_agent = [_row(r) for r in db.q("SELECT agent, ROUND(SUM(usd),4) usd, SUM(input_tokens) input_tokens, SUM(output_tokens) output_tokens "
                                         "FROM costs WHERE month=? GROUP BY agent ORDER BY usd DESC", (month,))]
    # par mission : coût d'API, et pour une commande le chiffre d'affaires et la marge (en euros)
    from ..missions import missions
    rate = float(cfg["prices"].get("usd_to_eur", 0.92))
    sales = {r["n"]: r for r in db.q("SELECT rowid AS n, amount, currency, livemode FROM sales")}
    by_mission = []
    for m in missions(db):
        if not m["cost_usd"] and m["kind"] == "objectif" and not m["total"]:
            continue
        row = {"kind": m["kind"], "id": m["id"], "title": m["title"], "state": m["state"], "tasks": m["total"],
               "cost_usd": m["cost_usd"], "cost_eur": round(m["cost_usd"] * rate, 4), "test": m.get("test", False)}
        s = sales.get(m["id"]) if m["kind"] == "commande" else None
        if s and s["currency"] == "EUR":
            revenue_key = "revenue_eur" if s["livemode"] else "simulated_revenue_eur"
            margin_key = "margin_eur" if s["livemode"] else "simulated_margin_eur"
            row[revenue_key] = s["amount"]
            oc = cfg.get("offers", default={}) or {}       # même calcul que le bilan par offre : Stripe, cotisations, API
            fees = s["amount"] * float(oc.get("stripe_pct", 0.028)) + float(oc.get("stripe_fixed_eur", 0.25))
            row[margin_key] = round(s["amount"] - fees - s["amount"] * float(oc.get("social_rate", 0.256)) - row["cost_eur"], 2)
        by_mission.append(row)
    by_mission.sort(key=lambda r: -r["cost_usd"])
    outside = db.one("SELECT COALESCE(SUM(c.usd),0) FROM costs c LEFT JOIN tasks t ON t.id=c.task_id "
                     "WHERE c.month=? AND (t.id IS NULL OR (t.objective_id IS NULL AND t.order_ref IS NULL))", (month,))[0]
    return {"days": list(reversed(days)), "by_agent": by_agent, "by_mission": by_mission, "usd_to_eur": rate,
            "outside_missions_month_usd": round(outside, 4)}


def _get_module_finance_list(cfg, db, q):
    from ..module_authorization import receipt
    return [receipt(cfg, db, row[0]) for row in db.q(
        "SELECT id FROM approvals WHERE action='module_finance_simulation' ORDER BY id DESC LIMIT 100")]


def _get_module_finance(cfg, db, q, request_id):
    from ..module_authorization import receipt
    try:
        return receipt(cfg, db, request_id)
    except ValueError:
        raise ApiError(409, "Reçu financier indisponible")


def _get_costs_uncertain(cfg, db, q):
    from ..module_finance import uncertain_spend
    return uncertain_spend(cfg, db)


def _get_finances_receipts(cfg, db, q):
    from ..business import receipts
    year = _query_int(q("year"), now().year)
    if not 2000 <= year <= 2100:
        raise ApiError(400, "Année invalide")
    out = receipts.summary(cfg, db.conn, year)
    if q("format") == "csv":
        data = receipts.csv_text(out["entries"]).encode("utf-8")
        return {"filename": f"livre-des-recettes-{year}.csv", "data": base64.b64encode(data).decode("ascii")}
    return out


def _get_prospects(cfg, db, q):
    from .. import prospects
    return {"prospects": prospects.listing(db, limit=500), "counts": prospects.counts(db)}


def _post_costs_reconcile(cfg, db, body, **_):
    # Dépense d'IA incertaine : le propriétaire déclare le montant vérifié sur la facture du fournisseur.
    from ..module_finance import reconcile_from_dashboard
    try:
        return reconcile_from_dashboard(cfg, db, body)
    except ValueError as exc:
        raise ApiError(400, str(exc)[:200]) from None


def _post_module_finance(cfg, db, body, request_id, **_):
    from ..module_authorization import decide_owner
    from ..process_lock import MaintenanceBusy
    try:
        return decide_owner(cfg, db, request_id, body)
    except (ValueError, MaintenanceBusy):
        raise ApiError(409, "Décision financière refusée") from None
