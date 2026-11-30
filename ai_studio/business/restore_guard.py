"""Conservative offline restore guard: refuse loss of any current CRM evidence."""
import sqlite3

TABLES = ("crm_suppressions","crm_aliases","crm_identity_edges","crm_contacts","crm_organizations",
          "crm_history","crm_history_details","crm_merges","crm_tags","crm_legal_evidence","crm_retention_reviews","crm_pipeline_config","crm_pipeline_stages","crm_opportunities","crm_pipeline_history","crm_pipeline_reminders","crm_pipeline_documents","crm_catalog_items","crm_catalog_versions","crm_quotes","crm_quote_versions","crm_demo_orders","crm_commercial_history")

def connect_ro(path, immutable=False):
    return sqlite3.connect(path.resolve().as_uri()+"?mode=ro"+("&immutable=1" if immutable else ""), uri=True, timeout=30)

def rows(conn,table):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
        return set()
    return set(conn.execute("SELECT * FROM "+table))

def check(current, saved):
    if not current.exists():
        return
    live = connect_ro(current)
    old = None
    try:
        old = connect_ro(saved,immutable=True)
        for table in TABLES:
            if not rows(live,table).issubset(rows(old,table)):
                raise ValueError("Restauration refusée : preuves CRM plus récentes ou divergentes ("+table+")")
        stop=lambda c: set(c.execute("SELECT lower(trim(email)) FROM prospects WHERE status='stop'"))
        # Legacy STOP may also be represented by the durable register.
        known=stop(old)
        known.update((r[0],) for r in rows(old,"crm_suppressions"))
        if not stop(live).issubset(known):
            raise ValueError("Restauration refusée : opposition historique absente")
    finally:
        if old is not None:
            old.close()
        live.close()
