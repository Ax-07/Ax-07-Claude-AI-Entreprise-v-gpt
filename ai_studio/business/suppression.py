"""Shared conservative email opposition gate. No transport."""
import sqlite3
import re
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


def install(conn):
    for sql in DDL:
        conn.execute(sql)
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


def check_path(path, email):
    email = recipient_key(email)
    # Read-only: never create an empty DB to bypass the gate.
    with_connection = sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True, timeout=30)
    try:
        if blocked(with_connection, email):
            raise ValueError("Opposition commerciale : envoi bloqué")
    finally:
        with_connection.close()
