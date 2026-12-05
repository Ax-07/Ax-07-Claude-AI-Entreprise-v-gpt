"""Coordination P2: barrière P0 et refus des restaurations réactivant des droits.

Les stores métier dédiés ne sont PAS couverts par le backup historique.
Tant qu'un adaptateur commun validé manque, refuser une sauvegarde/restauration
globale qui prétendrait les couvrir. Aucun déplacement de données métier.
"""
import sqlite3
from pathlib import Path
from contextlib import contextmanager, closing

from .process_lock import acquire

# Noms réservés aux stores connus; aucun chemin arbitraire fourni par un module.
DEDICATED = ("automation.db", "automation.db-wal", "automation.db-shm", "automation.db-journal",
             "studio-arrangement", "multimedia", "business", "business.db", "crm.db",
             "creative-finance.bound", "creative-snapshots")


class CoordinationError(ValueError):
    pass


@contextmanager
def module_access(cfg):
    """Un module coopératif conserve la même barrière pendant tout accès."""
    with acquire(cfg.db_path):
        yield


def require_covered(cfg, *, covered=()):
    root = Path(cfg.data_dir)
    for name in DEDICATED:
        if name in covered:
            continue
        path = root / name
        if path.exists() or path.is_symlink():
            raise CoordinationError("Store métier dédié non couvert : recette de sauvegarde commune requise.")


def _snapshot(path):
    if not path.exists():
        return ((), (), ())
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        approvals = tuple(conn.execute("SELECT * FROM approvals WHERE action='module_finance_simulation' ORDER BY id")) if "approvals" in tables else ()
        ledger = tuple(conn.execute("SELECT * FROM budget_operations WHERE operation_key LIKE 'module:p2:%' ORDER BY reservation_id")) if "budget_operations" in tables else ()
        if "approvals" in tables and conn.execute(
                "SELECT 1 FROM approvals WHERE action='module_finance_simulation' AND status NOT IN ('consumed','rejected')").fetchone():
            raise CoordinationError("Autorisation P2 non terminale : restauration refusée.")
        if "budget_operations" in tables and conn.execute(
                "SELECT 1 FROM budget_operations WHERE operation_key LIKE 'module:p2:%' AND state NOT IN ('settled','released')").fetchone():
            raise CoordinationError("Réservation P2 non résolue : restauration refusée.")
        costs = tuple(conn.execute("SELECT c.* FROM costs c JOIN budget_operations o ON c.id=o.cost_id "
                                   "WHERE o.operation_key LIKE 'module:p2:%' ORDER BY c.id")) if ledger else ()
        if ledger and sum(row[0] == "settled" for row in conn.execute(
                "SELECT state FROM budget_operations WHERE operation_key LIKE 'module:p2:%'")) != len(costs):
            raise CoordinationError("Coût P2 manquant ou incohérent.")
        return approvals, ledger, costs


def require_safe_restore(cfg, archived_db, *, crm_override=False):
    """Sous verrou P0 exclusif et sans sidecars : pas de retour arrière du ledger P2.

    Retourne True si un CRM divergent a été accepté (crm_override) : l'appelant doit alors
    réappliquer les oppositions actuelles à la base restaurée.
    """
    require_covered(cfg)
    from .module_witness import before_open, check, WitnessError
    from .module_coordination import guard_shared_restore
    try:
        diverged = bool(guard_shared_restore(cfg, archived_db, crm_override=crm_override))
        before_open(cfg.db_path)
        for path in (Path(cfg.db_path), Path(archived_db)):
            if path.exists():
                with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
                    check(cfg.db_path, conn)
        if _snapshot(Path(cfg.db_path)) != _snapshot(Path(archived_db)):
            raise CoordinationError("Historique financier P2 différent : restauration refusée.")
    except (sqlite3.Error, WitnessError) as exc:
        raise CoordinationError("Historique financier P2 illisible ou témoin divergent.") from exc
    return diverged
