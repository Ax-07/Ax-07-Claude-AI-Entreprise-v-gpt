"""Conservative offline restore guard: refuse loss of any current CRM evidence."""
import sqlite3

TABLES = ("crm_suppressions","crm_aliases","crm_identity_edges","crm_contacts","crm_organizations",
          "crm_history","crm_history_details","crm_merges","crm_tags","crm_legal_evidence","crm_retention_reviews","crm_pipeline_config","crm_pipeline_stages","crm_opportunities","crm_pipeline_history","crm_pipeline_reminders","crm_pipeline_documents","crm_catalog_items","crm_catalog_versions","crm_quotes","crm_quote_versions","crm_demo_orders","crm_commercial_history","crm_demo_deliverables","crm_demo_deliverable_decisions","crm_billing_plans","crm_billing_documents","crm_billing_versions","crm_billing_intents","crm_billing_events","crm_support_deliveries","crm_support_feedback","crm_support_tickets","crm_support_ticket_events","crm_support_revisions","crm_marketing_brands","crm_marketing_campaigns","crm_marketing_editorial_items","crm_marketing_content_reviews")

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
        # The commercial anchors are existing offers and paused objectives, not a second ledger.
        # Only references actually used by this module are checked; unrelated historical rows are untouched.
        if rows(live,"crm_catalog_items"):
            for (oid,) in live.execute("SELECT offer_id FROM crm_catalog_items"):
                if not old.execute("SELECT 1 FROM offers WHERE id=?",(oid,)).fetchone():
                    raise ValueError("Restauration refusée : identité offre absente")
        if rows(live,"crm_demo_orders"):
            for (mid,) in live.execute("SELECT objective_id FROM crm_demo_orders"):
                original=live.execute("SELECT id,text,status,created_at FROM objectives WHERE id=?",(mid,)).fetchone()
                restored=old.execute("SELECT id,text,status,created_at FROM objectives WHERE id=?",(mid,)).fetchone()
                if original is None or original!=restored:
                    raise ValueError("Restauration refusée : référence mission absente ou divergente")
        # Existing sales is the only receipt store. Protect exact demo receipts as well as their evidence.
        if rows(live,"crm_billing_intents"):
            def demo_sales(conn):
                cols={r[1] for r in conn.execute("PRAGMA table_info(sales)")}
                if "amount_cents" not in cols: raise ValueError("Restauration refusée : centimes fictifs absents")
                return set(conn.execute("SELECT id,amount,amount_cents,currency,customer_email,customer_name,product,payment_link,livemode,task_id,stage,created_at,recorded_at FROM sales WHERE id LIKE 'hq-demo-payment-%'"))
            if demo_sales(live)!=demo_sales(old): raise ValueError("Restauration refusée : règlements fictifs divergents")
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
