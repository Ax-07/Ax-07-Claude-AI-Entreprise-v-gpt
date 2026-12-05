"""Adaptateurs de coordination P2, en lecture seule et refus par défaut.

Le code métier natif n'est pas fusionné. Les précontrôles ne certifient pas
les références métier, ne remplacent pas les verrous natifs et n'autorisent
ni capture globale ni restauration d'un store dédié.
"""
from collections import Counter
from contextlib import closing, ExitStack
import json
from pathlib import Path
import re
import sqlite3
import stat

from .module_maintenance import CoordinationError
from .process_lock import acquire, journal_path

# Contrats audités aux têtes indiquées dans docs/socle/MODULES.md.
STORES = (
    ("automation", "automation.db", 10, ("automation_runs", "automation_steps", "automation_template_versions", "automation_template_instances", "automation_connector_receipts")),
    ("studio", "studio-arrangement/projects.sqlite3", 2,
     ("studio_projects", "studio_revisions", "studio_assets", "studio_licenses")),
    ("cloud", "multimedia/jobs.sqlite3", 3, ("jobs", "media_attempts")),
)
CREATIVE_KEY = "creative:profile-id"
CRM_NAME = re.compile(r"crm_[a-z0-9_]{1,80}\Z")


def _exists(path):
    return path.exists() or path.is_symlink()


def _regular(path, directory=False):
    st = path.lstat()
    if getattr(st, "st_file_attributes", 0) & 0x400 or not (
            stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode)):
        raise CoordinationError("Chemin de coordination non ordinaire.")
    return st


def _open(path):
    _regular(path)
    if any(_exists(Path(str(path) + suffix)) for suffix in ("-wal", "-shm", "-journal")):
        raise CoordinationError("Fichiers SQLite auxiliaires : arrêter et vérifier le store.")
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)


def _tables(conn):
    if conn is None:
        return set()
    return {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _creative(conn):
    tables = _tables(conn)
    return bool(("kv" in tables and conn.execute(
        "SELECT 1 FROM kv WHERE k=? OR k GLOB 'creative:r05:*' OR k GLOB 'creative:source:v1:*' OR k GLOB 'creative:render-review:v1:*' LIMIT 1", (CREATIVE_KEY,)).fetchone())
        or ("budget_operations" in tables and conn.execute(
            "SELECT 1 FROM budget_operations WHERE operation_key GLOB 'creative:r05:*' LIMIT 1").fetchone()))


def _crm_state(conn, tables):
    result = {}
    for table in sorted(tables):
        if not CRM_NAME.fullmatch(table):
            raise CoordinationError("Nom de table CRM inconnu.")
        # Identifiant ASCII vérifié, jamais d'identifiant provenant d'un payload.
        schema = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
        result[table] = (schema[0], Counter(conn.execute('SELECT * FROM "' + table + '"')))
    return result


BILLING_TABLES = frozenset(("crm_billing_plans","crm_billing_documents","crm_billing_versions",
                            "crm_billing_intents","crm_billing_events"))


def billing_evidence(conn):
    """Garde de persistance, pas un calcul de facture ou de solde."""
    tables = _tables(conn)
    billing = {t for t in tables if t.startswith("crm_billing_")}
    receipts = bool("sales" in tables and conn.execute(
        "SELECT 1 FROM sales WHERE id GLOB 'hq-demo-payment-*' LIMIT 1").fetchone())
    if not billing and not receipts:
        return None
    if billing != BILLING_TABLES or "sales" not in tables:
        raise CoordinationError("Preuves de facturation CRM incomplètes.")
    cols = tuple(tuple(row) for row in conn.execute("PRAGMA table_info(sales)"))
    if "amount_cents" not in {row[1] for row in cols}:
        raise CoordinationError("Centimes des reçus CRM absents.")
    if ("kv" not in tables or not conn.execute("SELECT 1 FROM kv WHERE k='crm_demo_initialized' AND v='1'").fetchone()
            or conn.execute("SELECT 1 FROM sales WHERE livemode IS NOT 0 OR id NOT GLOB 'hq-demo-payment-*'").fetchone()):
        raise CoordinationError("Facturation CRM hors profil fictif.")
    if conn.execute("SELECT 1 FROM crm_billing_intents WHERE state NOT IN ('succeeded','failed','rejected')").fetchone():
        raise CoordinationError("Intention de facturation CRM non terminale.")
    return cols, Counter(tuple(row) for row in conn.execute("SELECT * FROM sales WHERE id GLOB 'hq-demo-payment-*'"))


def require_legacy_stop_preserved(live, saved):
    """Refuse loss of historical STOP even when no CRM feature is installed."""
    def stops(conn):
        if "prospects" not in _tables(conn):
            return set()
        return set(conn.execute("SELECT lower(trim(email)) FROM prospects WHERE status='stop'"))
    known = stops(saved)
    if "crm_suppressions" in _tables(saved):
        known.update((row[0],) for row in saved.execute("SELECT * FROM crm_suppressions"))
    if not stops(live).issubset(known):
        raise CoordinationError("Opposition CRM historique absente.")


def issued_invoices(conn):
    """Factures et avoirs émis (série, numéro, empreinte) : pièces comptables qu'aucune restauration ne doit perdre."""
    tables = _tables(conn)
    found = set()
    if "crm_invoices" in tables:
        found |= {("FAC",) + tuple(r) for r in conn.execute("SELECT issue_seq,digest FROM crm_invoices WHERE issue_seq IS NOT NULL")}
    if "crm_credit_notes" in tables:
        found |= {("AV",) + tuple(r) for r in conn.execute("SELECT credit_seq,digest FROM crm_credit_notes")}
    return found


def _require_invoices_preserved(live, saved):
    if not issued_invoices(live) <= issued_invoices(saved):
        raise CoordinationError("Factures ou avoirs émis après la sauvegarde : restauration refusée, même forcée "
                                "(leurs numéros seraient réattribués).")


def guard_shared_restore(cfg, archived_db, *, crm_override=False):
    """Sous verrou P0 exclusif : veto pour Cloud, égalité stricte pour CRM.
    Plus conservateur que le garde CRM natif (aucune divergence acceptée).

    crm_override (restauration forcée, décision du 05/12/2026) : un CRM réel divergent n'interdit plus
    la restauration ; l'appelant DOIT alors réappliquer toutes les oppositions actuelles à la base
    restaurée (backup.reapply_oppositions). Retourne True si cette dérogation a été utilisée.
    Les reçus de facturation et le veto Cloud restent stricts.
    """
    live_path = Path(cfg.db_path)
    root = Path(cfg.data_dir)
    try:
        with ExitStack() as stack:
            live = stack.enter_context(closing(_open(live_path))) if _exists(live_path) else None
            saved = stack.enter_context(closing(_open(Path(archived_db))))
            if any(_exists(root / name) for name in ("creative-finance.bound", "creative-snapshots", "multimedia")) \
                    or _creative(live) or _creative(saved):
                raise CoordinationError("Historique Cloud : restauration globale interdite, bridge natif requis.")
            # Les reçus signés en centimes sont dans sales, hors des tables
            # crm_*. Même si toutes les tables CRM sont identiques, leur
            # perte ou divergence interdit la restauration historique.
            if billing_evidence(live) != billing_evidence(saved):
                raise CoordinationError("Reçus de facturation CRM divergents.")
            current = {t for t in _tables(live) if t.lower().startswith("crm_")}
            archived = {t for t in _tables(saved) if t.lower().startswith("crm_")}
            _require_invoices_preserved(live, saved)
            try:
                require_legacy_stop_preserved(live, saved)
            except CoordinationError as exc:
                if not crm_override:
                    raise CoordinationError(str(exc) + " (« restaurer --forcer » conserve toutes les "
                                            "oppositions actuelles).") from None
                return True
            if not current and not archived:
                return False
            if _crm_state(live, current) != _crm_state(saved, archived):
                if not crm_override:
                    raise CoordinationError("Preuves CRM divergentes : restauration refusée "
                                            "(« restaurer --forcer » conserve toutes les oppositions actuelles).")
                return True
            # Identité des références aux services communs, telle que documentée
            # par le garde CRM de la branche métier.
            for table, field, target in (("crm_catalog_items", "offer_id", "offers"),
                                         ("crm_demo_orders", "objective_id", "objectives")):
                if table not in current:
                    continue
                for (ident,) in live.execute(f"SELECT {field} FROM {table}"):
                    a = live.execute(f"SELECT * FROM {target} WHERE id=?", (ident,)).fetchone()
                    b = saved.execute(f"SELECT * FROM {target} WHERE id=?", (ident,)).fetchone()
                    if a is None or a != b:
                        raise CoordinationError("Référence CRM divergente : restauration refusée.")
    except (sqlite3.Error, OSError) as exc:
        raise CoordinationError("Historique métier illisible : restauration refusée.") from exc


def _binding(cfg, common):
    marker = Path(cfg.data_dir) / "creative-finance.bound"
    row = common.execute("SELECT v FROM kv WHERE k=?", (CREATIVE_KEY,)).fetchone() if "kv" in _tables(common) else None
    if not _exists(marker):
        if row or _creative(common):
            raise CoordinationError("Témoin Cloud absent.")
        return
    info = _regular(marker)
    if info.st_size != 33 or not row:
        raise CoordinationError("Témoin Cloud divergent.")
    value = marker.read_text(encoding="ascii")
    if not re.fullmatch(r"[0-9a-f]{32}\n", value) or row[0] != value[:-1]:
        raise CoordinationError("Témoin Cloud divergent.")


def inspect_profile(cfg):
    """Précontrôle local hors ligne, sans création de store ni migration.
    Retourne uniquement versions et statuts, aucune donnée métier ni secret.
    """
    root = Path(cfg.data_dir)
    result = {}
    try:
        with acquire(cfg.db_path, exclusive=True):
            if journal_path(cfg.db_path).exists():
                raise CoordinationError("Restauration interrompue.")
            with closing(_open(Path(cfg.db_path))) as common:
                from .module_witness import check
                check(cfg.db_path, common)
                _binding(cfg, common)
                result["crm"] = {"present": any(t.startswith("crm_") for t in _tables(common)),
                                 "restore": "guarded"}
                for ident, relative, version, required in STORES:
                    path = root / relative
                    store_root = path if ident == "automation" else path.parent
                    if not _exists(store_root):
                        result[ident] = {"present": False}
                        continue
                    if ident != "automation":
                        _regular(store_root, directory=True)
                    with closing(_open(path)) as db:
                        actual = db.execute("PRAGMA user_version").fetchone()[0]
                        expected = required
                        # Les archives historiques v9 restent inspectables sans migration.
                        if ident=="automation" and actual==9:
                            expected=required[:2]
                        elif actual!=version:
                            raise CoordinationError("Schéma métier incompatible : " + ident)
                        if not set(expected) <= _tables(db):
                            raise CoordinationError("Schéma métier incompatible : " + ident)
                        if db.execute("PRAGMA integrity_check").fetchone() != ("ok",) or db.execute("PRAGMA foreign_key_check").fetchone():
                            raise CoordinationError("Intégrité métier invalide : " + ident)
                        if ident == "automation" and db.execute(
                                "SELECT 1 FROM automation_runs WHERE state IN ('queued','running','paused') LIMIT 1").fetchone():
                            raise CoordinationError("Exécution Automation non terminale.")
                        if ident == "cloud" and (db.execute("SELECT 1 FROM jobs WHERE state IN ('submitting','accepted','running','uncertain') LIMIT 1").fetchone()
                                or db.execute("SELECT 1 FROM media_attempts WHERE state='downloading' LIMIT 1").fetchone()):
                            raise CoordinationError("Opération Cloud non terminale.")
                        result[ident] = {"present": True, "version": actual,
                                         "restore": "native_adapter_required"}
        return result
    except (sqlite3.Error, OSError, UnicodeError) as exc:
        raise CoordinationError("Précontrôle métier impossible.") from exc


def main():
    from .config import load_config
    from .process_lock import MaintenanceBusy
    try:
        print(json.dumps(inspect_profile(load_config()), ensure_ascii=False, sort_keys=True))
    except (ValueError, MaintenanceBusy):
        raise SystemExit("Précontrôle refusé : vérifier les accès et les historiques.")


if __name__ == "__main__":
    main()
