"""Shared conservative email opposition gate. No transport."""
import sqlite3
import re
from contextlib import contextmanager
from pathlib import Path

DDL = (
    "CREATE TABLE IF NOT EXISTS crm_suppressions (email TEXT PRIMARY KEY, created_at TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS crm_aliases (email TEXT PRIMARY KEY, root_email TEXT NOT NULL CHECK(email<>root_email))",
    """CREATE VIEW IF NOT EXISTS crm_blocked_emails AS
    WITH roots AS (
        SELECT COALESCE(a.root_email,s.email) AS root
        FROM crm_suppressions s LEFT JOIN crm_aliases a ON a.email=s.email
    )
    SELECT email FROM crm_suppressions UNION SELECT root FROM roots
    UNION SELECT a.email FROM crm_aliases a JOIN roots r ON a.root_email=r.root""",
    """CREATE TRIGGER IF NOT EXISTS crm_stop_insert AFTER INSERT ON prospects
    BEGIN
      INSERT OR IGNORE INTO crm_suppressions SELECT lower(trim(NEW.email)), NEW.updated_at WHERE NEW.status='stop';
      UPDATE prospects SET status='stop',next_action_at=NULL WHERE id=NEW.id AND status<>'stop'
        AND lower(trim(email)) IN (SELECT email FROM crm_blocked_emails);
    END""",
    """CREATE TRIGGER IF NOT EXISTS crm_stop_update AFTER UPDATE OF status,email ON prospects
    BEGIN
      INSERT OR IGNORE INTO crm_suppressions SELECT lower(trim(OLD.email)), OLD.updated_at WHERE OLD.status='stop';
      INSERT OR IGNORE INTO crm_suppressions SELECT lower(trim(NEW.email)), NEW.updated_at WHERE NEW.status='stop';
      UPDATE prospects SET status='stop',next_action_at=NULL WHERE id=NEW.id AND status<>'stop'
        AND lower(trim(email)) IN (SELECT email FROM crm_blocked_emails);
    END""",
    """CREATE TRIGGER IF NOT EXISTS crm_stop_propagate AFTER INSERT ON crm_suppressions
    BEGIN
      UPDATE prospects SET status='stop',next_action_at=NULL
        WHERE status<>'stop' AND lower(trim(email)) IN (SELECT email FROM crm_blocked_emails);
    END""",
    """CREATE TRIGGER IF NOT EXISTS crm_stop_keep BEFORE DELETE ON crm_suppressions
    BEGIN SELECT RAISE(ABORT,'Opposition cannot be deleted'); END""",
    """CREATE TRIGGER IF NOT EXISTS crm_stop_immutable BEFORE UPDATE ON crm_suppressions
    BEGIN SELECT RAISE(ABORT,'Opposition cannot be changed'); END""",
)


B3 = (
    "CREATE TABLE IF NOT EXISTS crm_identity_edges (email TEXT NOT NULL, peer TEXT NOT NULL, PRIMARY KEY(email,peer), CHECK(email<>peer))",
    "CREATE TRIGGER IF NOT EXISTS crm_edges_no_delete BEFORE DELETE ON crm_identity_edges BEGIN SELECT RAISE(ABORT,'Identity edge immutable'); END",
    "CREATE TRIGGER IF NOT EXISTS crm_edges_no_update BEFORE UPDATE ON crm_identity_edges BEGIN SELECT RAISE(ABORT,'Identity edge immutable'); END",
    "CREATE TRIGGER IF NOT EXISTS crm_alias_no_delete BEFORE DELETE ON crm_aliases BEGIN SELECT RAISE(ABORT,'Alias immutable'); END",
    """CREATE TRIGGER IF NOT EXISTS crm_alias_edge_insert AFTER INSERT ON crm_aliases
    BEGIN INSERT OR IGNORE INTO crm_identity_edges VALUES (NEW.email,NEW.root_email); END""",
    """CREATE TRIGGER IF NOT EXISTS crm_alias_edge_update AFTER UPDATE ON crm_aliases
    BEGIN INSERT OR IGNORE INTO crm_identity_edges VALUES (OLD.email,OLD.root_email);
          INSERT OR IGNORE INTO crm_identity_edges VALUES (NEW.email,NEW.root_email); END""",
    "CREATE TABLE IF NOT EXISTS crm_guard_version (version INTEGER PRIMARY KEY CHECK(version=3))",
    """CREATE TRIGGER IF NOT EXISTS crm_stop_no_replace BEFORE INSERT ON crm_suppressions
    WHEN EXISTS(SELECT 1 FROM crm_suppressions WHERE email=NEW.email)
    BEGIN SELECT RAISE(IGNORE); END""",
    """CREATE TRIGGER IF NOT EXISTS crm_edges_no_replace BEFORE INSERT ON crm_identity_edges
    WHEN EXISTS(SELECT 1 FROM crm_identity_edges WHERE email=NEW.email AND peer=NEW.peer)
    BEGIN SELECT RAISE(IGNORE); END""",
    """CREATE TRIGGER IF NOT EXISTS crm_alias_no_replace BEFORE INSERT ON crm_aliases
    WHEN EXISTS(SELECT 1 FROM crm_aliases WHERE email=NEW.email)
    BEGIN SELECT RAISE(ABORT,'Alias already exists'); END""",
    "CREATE INDEX IF NOT EXISTS crm_edges_peer_idx ON crm_identity_edges(peer)",
    """CREATE TRIGGER IF NOT EXISTS crm_alias_key_immutable BEFORE UPDATE OF email ON crm_aliases
    WHEN NEW.email<>OLD.email BEGIN SELECT RAISE(ABORT,'Alias identity immutable'); END""",
    """CREATE TRIGGER IF NOT EXISTS crm_edge_propagate AFTER INSERT ON crm_identity_edges
    BEGIN UPDATE prospects SET status='stop',next_action_at=NULL WHERE status<>'stop'
    AND lower(trim(email)) IN (SELECT email FROM crm_blocked_emails); END""",
)

def install(conn):
    if not conn.in_transaction:
        raise RuntimeError("Guard migration requires a transaction")
    for sql in DDL+B3:
        conn.execute(sql)
    conn.execute("INSERT OR IGNORE INTO crm_identity_edges SELECT email,root_email FROM crm_aliases")
    if not conn.execute("SELECT 1 FROM crm_guard_version WHERE version=3").fetchone():
        conn.execute("DROP VIEW crm_blocked_emails")
        conn.execute("""CREATE VIEW crm_blocked_emails AS
            WITH RECURSIVE blocked(email) AS (
                SELECT email FROM crm_suppressions
                UNION SELECT e.peer FROM crm_identity_edges e JOIN blocked b ON e.email=b.email
                UNION SELECT e.email FROM crm_identity_edges e JOIN blocked b ON e.peer=b.email
            ) SELECT email FROM blocked""")
        conn.execute("INSERT INTO crm_guard_version VALUES (3)")
    conn.execute("INSERT OR IGNORE INTO crm_suppressions SELECT lower(trim(email)),updated_at FROM prospects WHERE status='stop'")
    enforce(conn)


def enforce(conn):
    conn.execute("UPDATE prospects SET status='stop',next_action_at=NULL WHERE status<>'stop' "
                 "AND lower(trim(email)) IN (SELECT email FROM crm_blocked_emails)")


def blocked(conn, email):
    if not isinstance(email, str) or not email.strip():
        raise ValueError("Invalid recipient")
    return bool(conn.execute("SELECT 1 FROM crm_blocked_emails WHERE email=? UNION ALL "
                             "SELECT 1 FROM prospects WHERE lower(trim(email))=? AND status='stop' LIMIT 1",
                             (email.strip().lower(), email.strip().lower())).fetchone())


def recipient_key(email):
    # A single bare mailbox only; do not let the header parser expand a list or display name.
    if not isinstance(email, str) or len(email)>254 or not re.fullmatch(
            r"[A-Za-z0-9.!#$%&'*/+=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", email.strip(), re.ASCII):
        raise ValueError("Invalid single recipient")
    if any(ord(c)<32 or ord(c)==127 for c in email):
        raise ValueError("Invalid single recipient")
    return email.strip().lower()


def host_guard_present(conn):
    """Distinguish a historical R09 profile from an adopted native B3 guard.

    No installation or schema writes here. A partial CRM registry is never
    treated as an empty historical database.
    """
    objects = dict(conn.execute("SELECT lower(name),type FROM sqlite_master WHERE lower(name) GLOB 'crm_*'"))
    if not objects:
        return False
    required = {"crm_suppressions":"table", "crm_aliases":"table",
                "crm_identity_edges":"table", "crm_guard_version":"table",
                "crm_blocked_emails":"view",
                "crm_stop_insert":"trigger", "crm_stop_update":"trigger",
                "crm_stop_propagate":"trigger", "crm_stop_keep":"trigger",
                "crm_stop_immutable":"trigger", "crm_stop_no_replace":"trigger",
                "crm_edges_no_delete":"trigger", "crm_edges_no_update":"trigger",
                "crm_alias_no_delete":"trigger", "crm_alias_edge_insert":"trigger",
                "crm_alias_edge_update":"trigger", "crm_edges_no_replace":"trigger",
                "crm_alias_no_replace":"trigger", "crm_alias_key_immutable":"trigger",
                "crm_edge_propagate":"trigger"}
    if any(objects.get(k)!=v for k,v in required.items()) or [
            tuple(row) for row in conn.execute("SELECT version FROM crm_guard_version")] != [(3,)]:
        raise ValueError("Registre d'opposition CRM incomplet : intervention propriétaire requise")
    return True


def host_blocked(conn, email):
    """Same native B3 check when installed; historical STOP otherwise.

    The historical branch has no alias graph or durable unknown STOP table.
    Never claim that it has migrated. The native CRM blocked() stays strict.
    """
    email = recipient_key(email)
    if host_guard_present(conn):
        return blocked(conn,email)
    return bool(conn.execute("SELECT 1 FROM prospects WHERE lower(trim(email))=? AND status='stop' LIMIT 1",
                             (email,)).fetchone())


def check_path(path, email, *, host_legacy=False):
    email = recipient_key(email)
    # Read-only: never create an empty DB to bypass the gate.
    with_connection = sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True, timeout=30)
    try:
        check = host_blocked if host_legacy else blocked
        if check(with_connection, email):
            raise ValueError("Opposition commerciale : envoi bloqué")
    finally:
        with_connection.close()


@contextmanager
def send_gate(path, email, prospect=None, *, host_legacy=False):
    """Serialize final DATA admission with committed STOP and merge writes.
    No retry of an uncertain transport; the caller owns existing reconciliation.
    """
    email = recipient_key(email)
    original = recipient_key(prospect) if prospect else None
    conn = sqlite3.connect(Path(path).resolve().as_uri()+"?mode=rw", uri=True, timeout=30)
    try:
        conn.execute("BEGIN IMMEDIATE")
        check = host_blocked if host_legacy else blocked
        if check(conn,email) or (original is not None and check(conn,original)):
            raise ValueError("Opposition commerciale : envoi bloqué")
        yield
    finally:
        conn.rollback()
        conn.close()
