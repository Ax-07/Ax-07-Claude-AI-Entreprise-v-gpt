"""Port financier P2, exclusivement côté hôte Python de confiance.

Aucun transport, aucune activation, aucune permission propriétaire déduite d'un
manifeste. Les reçus sont les lignes R05. Le raccordement d'une opération réelle
exige encore une autorisation exacte, distincte et atomiquement consommée.
"""
from __future__ import annotations

import hashlib
import re
from contextlib import contextmanager
from pathlib import Path

from .llm import BudgetGuard
from .module_contracts import ModuleContractError, current_task

_ID = re.compile(r"[a-z][a-z0-9_]{0,63}\Z")
_OPERATION = re.compile(r"[A-Za-z0-9_.:-]{1,128}\Z")


def operation_key(module_id, operation_id):
    if (not isinstance(module_id, str) or not _ID.fullmatch(module_id)
            or not isinstance(operation_id, str) or not _OPERATION.fullmatch(operation_id)):
        raise ModuleContractError("Identifiant financier P2 invalide.")
    digest = hashlib.sha256(operation_id.encode("ascii")).hexdigest()
    return f"module:p2:{module_id}:{digest}"


def _check_db(cfg, db):
    if Path(db.path).resolve() != Path(cfg.db_path).resolve():
        raise ModuleContractError("Base du socle incohérente.")


class Reservation:
    """Réservation locale, sans mécanisme de facturation propre."""
    def __init__(self, guard, rid, agent, task_id, model):
        self._guard = guard
        self.id = rid
        self._identity = (agent, task_id, model)

    def settle(self, usd, *, units_in=0, searches=0):
        if type(units_in) is not int or units_in < 0:
            raise ModuleContractError("Usage invalide.")
        return self._guard.settle_fixed(self.id, *self._identity, usd,
                                        units_in=units_in, searches=searches)

    def confirmed_refusal(self):
        return self._guard.release(self.id)

    def uncertain(self):
        return self._guard.mark_uncertain(self.id)


@contextmanager
def reserve_fixed(ctx, *, module_id, operation_id, model, usd, searches=0):
    """Réserver avant un effet (uniquement simulé dans les recettes P2).
    Le code hôte, pas un payload agent, choisit le devis, modèle et identité.
    À la sortie sans reçu certain, conserver l'incertitude et fermer le verrou.
    """
    from .agents import ROLES
    _check_db(ctx.cfg, ctx.db)
    row = current_task(ctx)
    if ctx.agent not in ROLES or not isinstance(model, str) or not 1 <= len(model) <= 128:
        raise ModuleContractError("Identité financière P2 invalide.")
    key = operation_key(module_id, operation_id)
    guard = BudgetGuard(ctx.cfg, ctx.db)
    rid = guard.reserve_fixed(ctx.agent, row["id"], model, usd, operation_key=key,
                              searches=searches, expected_attempts=row["attempts"])
    reservation = Reservation(guard, rid, ctx.agent, row["id"], model)
    try:
        yield reservation
    finally:
        reservation.uncertain()


def receipt(cfg, db, module_id, operation_id):
    """Projection en lecture seule du reçu existant (hôte de confiance)."""
    _check_db(cfg, db)
    row = db.one("SELECT reservation_id,task_id,model,reserved_usd,actual_usd,state,cost_id,resolution "
                 "FROM budget_operations WHERE operation_key=?", (operation_key(module_id, operation_id),))
    return dict(row) if row is not None else None


def reconcile_owner(cfg, db, rid, usd, *, confirmed, searches=None):
    """Appel réservé aux points d'entrée propriétaire : CLI locale et tableau de bord (session propriétaire,
    en-tête X-AI-Studio et Origin exacte vérifiés par le serveur). confirmed est une confirmation, PAS une
    authentification.
    """
    _check_db(cfg, db)
    if confirmed is not True:
        raise ValueError("Vérifier la facture fournisseur puis indiquer --confirmer.")
    return BudgetGuard(cfg, db).reconcile(rid, usd, searches=searches)


def uncertain_spend(cfg, db):
    """Dépenses d'IA dont l'issue est inconnue (coupure, réponse sans usage) : à vérifier sur la facture du
    fournisseur. S'y ajoutent les réservations restées actives au-delà de leur durée de vie (moteur arrêté
    pendant l'appel) ; un appel actif récent, peut-être en cours, n'apparaît pas."""
    from datetime import timedelta
    from .db import iso, now
    from .llm import RESERVATION_TTL_MIN
    _check_db(cfg, db)
    cutoff = iso(now() - timedelta(minutes=RESERVATION_TTL_MIN))
    rows = [dict(r) for r in BudgetGuard(cfg, db).unresolved()
            if r["state"] == "uncertain" or (r["state"] == "active" and r["updated_at"] < cutoff)]
    for r in rows:
        task = db.one("SELECT title,status FROM tasks WHERE id=?", (r["task_id"],)) if r["task_id"] else None
        r["task_title"], r["task_status"] = (task[0], task[1]) if task else (None, None)
    return {"items": rows}


def reconcile_from_dashboard(cfg, db, body):
    if not isinstance(body, dict) or set(body) - {"id", "usd", "searches", "confirm"}:
        raise ValueError("Champs inattendus")
    rid, usd, searches = body.get("id"), body.get("usd"), body.get("searches")
    if type(rid) is not int or rid <= 0:
        raise ValueError("Réservation invalide")
    if not isinstance(usd, str) or not re.fullmatch(r"\d{1,4}(\.\d{1,6})?", usd.strip()):
        raise ValueError("Montant en dollars attendu, par exemple 0.0123 (0 si rien n'a été facturé)")
    if searches is not None and (type(searches) is not int or not 0 <= searches <= 1000):
        raise ValueError("Nombre de recherches invalide")
    if rid not in {r["reservation_id"] for r in uncertain_spend(cfg, db)["items"]}:
        raise ValueError("Cette dépense n'est plus incertaine")
    from .process_lock import MaintenanceBusy
    try:
        amount = reconcile_owner(cfg, db, rid, usd.strip(), confirmed=body.get("confirm") is True, searches=searches)
    except MaintenanceBusy:
        raise ValueError("Un appel au modèle ou une maintenance est en cours : réessaie dans un instant.") from None
    db.log("systeme", "budget", f"Dépense incertaine #{rid} réconciliée depuis le tableau de bord : {amount:.6f} USD")
    return {"id": rid, "usd": amount}
