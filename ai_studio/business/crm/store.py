"""Additive CRM storage on the existing DB connection. No network or send permission."""
import re
from contextlib import contextmanager

from ...db import iso


class Conflict(ValueError):
    pass


def clean(value, limit=200, required=False):
    if not isinstance(value, str) or len(value) > limit or any(ord(c) < 32 for c in value):
        raise ValueError("Invalid text")
    value = value.strip()
    if required and not value:
        raise ValueError("Required text")
    return value


def email_key(value):
    value = clean(value, 254, True).lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
        raise ValueError("Invalid email")
    return value


DDL = (
    "CREATE TABLE IF NOT EXISTS crm_schema (version INTEGER PRIMARY KEY CHECK(version=1))",
    """CREATE TABLE IF NOT EXISTS crm_organizations (
        id INTEGER PRIMARY KEY, name TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1,
        archived INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS crm_contacts (
        id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
        organization_id INTEGER REFERENCES crm_organizations(id), source TEXT NOT NULL,
        legacy_prospect_id INTEGER UNIQUE, revision INTEGER NOT NULL DEFAULT 1,
        archived INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS crm_suppressions (
        email TEXT PRIMARY KEY, created_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS crm_history (
        id INTEGER PRIMARY KEY, entity TEXT NOT NULL, entity_id INTEGER NOT NULL,
        revision INTEGER NOT NULL, action TEXT NOT NULL, created_at TEXT NOT NULL)""",
)


class CRM:
    def __init__(self, db):
        self.conn = db.conn
        if self.conn.in_transaction:
            raise RuntimeError("CRM requires an idle connection")
        self.conn.execute("PRAGMA foreign_keys=ON")
        with self.transaction():
            for sql in DDL:
                self.conn.execute(sql)
            self.conn.execute("INSERT OR IGNORE INTO crm_schema VALUES (1)")

    @contextmanager
    def transaction(self):
        if self.conn.in_transaction:
            raise RuntimeError("Nested CRM transaction")
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.conn.commit()
        except BaseException:
            self.conn.rollback()
            raise

    def _history(self, entity, entity_id, revision, action):
        self.conn.execute("INSERT INTO crm_history(entity,entity_id,revision,action,created_at) VALUES (?,?,?,?,?)",
                          (entity, entity_id, revision, action, iso()))

    def organization(self, name):
        name = clean(name, required=True)
        with self.transaction():
            cid = self.conn.execute("INSERT INTO crm_organizations(name,created_at) VALUES (?,?)",
                                    (name, iso())).lastrowid
            self._history("organization", cid, 1, "created")
            return cid

    def _check_org(self, organization_id):
        if organization_id is not None and (type(organization_id) is not int or not self.conn.execute(
                "SELECT 1 FROM crm_organizations WHERE id=? AND archived=0", (organization_id,)).fetchone()):
            raise ValueError("Unknown organization")

    def contact(self, email, name="", organization_id=None, source="manual"):
        email, name, source = email_key(email), clean(name), clean(source, 500, True)
        with self.transaction():
            self._check_org(organization_id)
            if self.conn.execute("SELECT 1 FROM crm_contacts WHERE email=?", (email,)).fetchone():
                raise Conflict("Contact already exists")
            legacy = self.conn.execute("SELECT id FROM prospects WHERE lower(trim(email))=? ORDER BY id LIMIT 2", (email,)).fetchall()
            if legacy:
                raise Conflict("Existing prospect: project legacy first")
            cid = self.conn.execute(
                "INSERT INTO crm_contacts(email,name,organization_id,source,created_at) VALUES (?,?,?,?,?)",
                (email, name, organization_id, source, iso())).lastrowid
            self._history("contact", cid, 1, "created")
            return cid

    def update_contact(self, cid, expected_revision, *, name, organization_id=None):
        name = clean(name)
        if type(cid) is not int or type(expected_revision) is not int or expected_revision < 1:
            raise ValueError("Invalid identity or revision")
        with self.transaction():
            self._check_org(organization_id)
            cur = self.conn.execute(
                "UPDATE crm_contacts SET name=?,organization_id=?,revision=revision+1 WHERE id=? AND revision=? AND archived=0",
                (name, organization_id, cid, expected_revision))
            if cur.rowcount != 1:
                raise Conflict("Missing, archived or stale contact")
            self._history("contact", cid, expected_revision+1, "updated")
            return expected_revision+1

    def archive(self, cid, expected_revision):
        if type(cid) is not int or type(expected_revision) is not int or expected_revision < 1:
            raise ValueError("Invalid identity or revision")
        with self.transaction():
            cur = self.conn.execute(
                "UPDATE crm_contacts SET archived=1,revision=revision+1 WHERE id=? AND revision=? AND archived=0",
                (cid, expected_revision))
            if cur.rowcount != 1:
                raise Conflict("Missing, archived or stale contact")
            self._history("contact", cid, expected_revision+1, "archived")

    def _suppress(self, email):
        self.conn.execute("INSERT OR IGNORE INTO crm_suppressions VALUES (?,?)", (email, iso()))

    def suppress(self, email):
        email = email_key(email)
        with self.transaction():
            self._suppress(email)
            # Preserve the legacy gate for known prospects, without enabling any send.
            self.conn.execute("UPDATE prospects SET status='stop',updated_at=? WHERE lower(trim(email))=?",
                              (iso(), email))

    def is_suppressed(self, email):
        email = email_key(email)
        return bool(self.conn.execute(
            "SELECT 1 FROM crm_suppressions WHERE email=? UNION ALL "
            "SELECT 1 FROM prospects WHERE lower(trim(email))=? AND status='stop' LIMIT 1",
            (email, email)).fetchone())

    def project_legacy(self):
        """Explicit, repeatable projection; never overwrite CRM edits or legacy history."""
        created = 0
        with self.transaction():
            rows = self.conn.execute("SELECT id,email,name,source,status FROM prospects ORDER BY id").fetchall()
            for row in rows:
                email = email_key(row["email"])
                if row["status"] == "stop":
                    self._suppress(email)
                existing = self.conn.execute("SELECT id,legacy_prospect_id FROM crm_contacts WHERE email=?", (email,)).fetchone()
                if existing:
                    if existing["legacy_prospect_id"] != row["id"]:
                        raise Conflict("Legacy identity collision")
                    continue
                cid = self.conn.execute(
                    "INSERT INTO crm_contacts(email,name,source,legacy_prospect_id,created_at) VALUES (?,?,?,?,?)",
                    (email, row["name"], row["source"], row["id"], iso())).lastrowid
                self._history("contact", cid, 1, "projected")
                created += 1
        return created

    def search(self, query="", limit=50):
        query = clean(query)
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("Invalid limit")
        return [dict(row) for row in self.conn.execute(
            "SELECT * FROM crm_contacts WHERE archived=0 AND (instr(lower(name),lower(?))>0 "
            "OR instr(email,lower(?))>0) ORDER BY id LIMIT ?", (query, query, limit))]
