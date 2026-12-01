"""Additive CRM storage on the existing DB connection. No network or send permission."""
import re
import csv
import io
import json
import unicodedata
from urllib.parse import urlsplit
from .. import suppression
from contextlib import contextmanager

from ...db import iso


class Conflict(ValueError):
    pass


def unsafe_cell(value):
    normalized = unicodedata.normalize("NFKC", value)
    return normalized.lstrip().startswith(("=","+","-","@","\x27")) or any(unicodedata.category(c) in {"Cc","Cf"} for c in value)


def clean(value, limit=200, required=False):
    if not isinstance(value, str) or len(value) > limit or any(unicodedata.category(c) in {"Cc","Cf"} for c in value):
        raise ValueError("Invalid text")
    value = value.strip()
    if required and not value:
        raise ValueError("Required text")
    return value


def email_key(value):
    value = clean(value, 254, True).lower()
    if not re.fullmatch(r"[a-z0-9.!#$%&\x27*+/=?^_\x60{|}~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+", value, re.ASCII):
        raise ValueError("Invalid email")
    return value


# Static column definitions only; user-supplied keys are never interpolated.
ORG_FIELDS = {
    "kind": (30, "entreprise"), "sector": (120, ""), "website": (254, ""),
    "professional_address": (300, ""),
}
CONTACT_FIELDS = {
    "kind": (30, "contact"), "first_name": (100, ""), "function": (120, ""),
    "phone": (60, ""), "website": (254, ""), "sector": (120, ""),
    "professional_address": (300, ""), "responsible_agent": (80, ""),
    "notes": (2000, ""), "status": (30, "nouveau"), "preference": (30, ""),
}
ORG_KINDS = {"entreprise", "client", "prospect", "fournisseur", "partenaire"}
CONTACT_KINDS = {"contact", "client", "prospect", "fournisseur", "partenaire", "interlocuteur"}
UNSET = object()


def profile_values(data, spec):
    if data is None:
        return {}
    if not isinstance(data, dict) or not data.keys() <= spec.keys():
        raise ValueError("Invalid profile fields")
    out = {k: clean(v, spec[k][0]) for k,v in data.items()}
    for key, allowed in (("kind", ORG_KINDS if spec is ORG_FIELDS else CONTACT_KINDS),
                         ("status", {"nouveau","qualifie","actif","inactif"}),
                         ("preference", {"","email","telephone","aucune"})):
        if key in out and out[key] not in allowed:
            raise ValueError("Invalid profile value: "+key)
    if out.get("website"):
        url = urlsplit(out["website"])
        if url.scheme not in ("http","https") or not url.hostname or url.username is not None or url.password is not None:
            raise ValueError("Invalid website")
    return out


def organization_key(name):
    return " ".join(unicodedata.normalize("NFKC",name).casefold().split())


DDL = (
    "CREATE TABLE IF NOT EXISTS crm_schema (version INTEGER PRIMARY KEY CHECK(version=1))",
    "CREATE TABLE IF NOT EXISTS crm_schema_features (name TEXT PRIMARY KEY, version INTEGER NOT NULL)",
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
    """CREATE TABLE IF NOT EXISTS crm_tags (contact_id INTEGER NOT NULL REFERENCES crm_contacts(id), tag TEXT NOT NULL, PRIMARY KEY(contact_id,tag))""",
    """CREATE TABLE IF NOT EXISTS crm_merges (source_id INTEGER PRIMARY KEY REFERENCES crm_contacts(id), target_id INTEGER NOT NULL REFERENCES crm_contacts(id), created_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS crm_history_details (id INTEGER PRIMARY KEY REFERENCES crm_history(id), before_json TEXT NOT NULL, after_json TEXT NOT NULL)""",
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
            self.conn.execute("INSERT OR IGNORE INTO crm_schema_features VALUES ('b2',2)")
            for table in ("crm_history","crm_history_details","crm_merges"):
                for op in ("UPDATE","DELETE"):
                    self.conn.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_no_{op.lower()} BEFORE {op} ON {table} "
                                      "BEGIN SELECT RAISE(ABORT,'CRM evidence immutable'); END")
            for table, key in (("crm_history","id"),("crm_history_details","id"),("crm_merges","source_id")):
                self.conn.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_no_replace BEFORE INSERT ON {table} "
                                  f"WHEN EXISTS(SELECT 1 FROM {table} WHERE {key}=NEW.{key}) "
                                  "BEGIN SELECT RAISE(ABORT,'CRM evidence immutable'); END")
            self.conn.execute("CREATE TRIGGER IF NOT EXISTS crm_contact_no_delete BEFORE DELETE ON crm_contacts "
                              "BEGIN SELECT RAISE(ABORT,'CRM identity immutable'); END")
            self.conn.execute("CREATE TRIGGER IF NOT EXISTS crm_contact_no_replace BEFORE INSERT ON crm_contacts "
                              "WHEN EXISTS(SELECT 1 FROM crm_contacts WHERE id=NEW.id OR email=NEW.email) "
                              "BEGIN SELECT RAISE(ABORT,'CRM identity immutable'); END")
            self.conn.execute("CREATE TRIGGER IF NOT EXISTS crm_contact_identity BEFORE UPDATE OF email,legacy_prospect_id,archived ON crm_contacts "
                              "WHEN NEW.email<>OLD.email OR (OLD.legacy_prospect_id IS NOT NULL AND NEW.legacy_prospect_id IS NOT OLD.legacy_prospect_id) "
                              "OR (OLD.archived=1 AND NEW.archived<>1) BEGIN SELECT RAISE(ABORT,'CRM identity immutable'); END")
            self.conn.execute("CREATE TRIGGER IF NOT EXISTS crm_contact_legacy_no_replace BEFORE INSERT ON crm_contacts "
                              "WHEN NEW.legacy_prospect_id IS NOT NULL AND EXISTS(SELECT 1 FROM crm_contacts WHERE legacy_prospect_id=NEW.legacy_prospect_id) "
                              "BEGIN SELECT RAISE(ABORT,'CRM legacy identity immutable'); END")
            self.conn.execute("CREATE TRIGGER IF NOT EXISTS crm_contact_id_immutable BEFORE UPDATE OF id ON crm_contacts "
                              "WHEN NEW.id<>OLD.id BEGIN SELECT RAISE(ABORT,'CRM identity immutable'); END")
            self.conn.execute("CREATE TRIGGER IF NOT EXISTS crm_contact_legacy_unique BEFORE UPDATE OF legacy_prospect_id ON crm_contacts "
                              "WHEN NEW.legacy_prospect_id IS NOT NULL AND EXISTS(SELECT 1 FROM crm_contacts WHERE legacy_prospect_id=NEW.legacy_prospect_id AND id<>OLD.id) "
                              "BEGIN SELECT RAISE(ABORT,'CRM legacy identity conflict'); END")
            self.conn.execute("INSERT OR IGNORE INTO crm_schema_features VALUES ('b3',3)")
            for table, spec in (("crm_organizations",ORG_FIELDS),("crm_contacts",CONTACT_FIELDS)):
                columns = {r[1] for r in self.conn.execute("PRAGMA table_info("+table+")")}
                for field, (_, default) in spec.items():
                    if field not in columns:
                        # Both identifier and default are compile-time constants.
                        self.conn.execute("ALTER TABLE "+table+" ADD COLUMN "+field+" TEXT NOT NULL DEFAULT '"+default+"'")
            for sql in (
                "CREATE TRIGGER IF NOT EXISTS crm_org_no_delete BEFORE DELETE ON crm_organizations BEGIN SELECT RAISE(ABORT,'Organization identity immutable'); END",
                "CREATE TRIGGER IF NOT EXISTS crm_org_no_replace BEFORE INSERT ON crm_organizations WHEN EXISTS(SELECT 1 FROM crm_organizations WHERE id=NEW.id) BEGIN SELECT RAISE(ABORT,'Organization identity immutable'); END",
                "CREATE TRIGGER IF NOT EXISTS crm_org_identity BEFORE UPDATE OF id,archived ON crm_organizations WHEN NEW.id<>OLD.id OR (OLD.archived=1 AND NEW.archived<>1) BEGIN SELECT RAISE(ABORT,'Organization identity immutable'); END",
                "CREATE TRIGGER IF NOT EXISTS crm_org_active_contacts BEFORE UPDATE OF archived ON crm_organizations WHEN NEW.archived=1 AND EXISTS(SELECT 1 FROM crm_contacts WHERE organization_id=OLD.id AND archived=0) BEGIN SELECT RAISE(ABORT,'Active contacts linked'); END",
            ):
                self.conn.execute(sql)
            for op in ("INSERT","UPDATE OF organization_id,archived"):
                name = "crm_contact_active_org_"+op.split()[0].lower()
                self.conn.execute("CREATE TRIGGER IF NOT EXISTS "+name+" BEFORE "+op+" ON crm_contacts "
                    "WHEN NEW.archived=0 AND NEW.organization_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM crm_organizations WHERE id=NEW.organization_id AND archived=0) "
                    "BEGIN SELECT RAISE(ABORT,'Unknown or archived organization'); END")
            self.conn.execute("INSERT OR IGNORE INTO crm_schema_features VALUES ('b4',4)")
            from .evidence import install
            install(self.conn)
            self.conn.execute("INSERT OR IGNORE INTO crm_schema_features VALUES ('b5',5)")
            from .retention import install as install_retention
            install_retention(self.conn)
            self.conn.execute("INSERT OR IGNORE INTO crm_schema_features VALUES ('b6',6)")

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

    def _history(self, entity, entity_id, revision, action, before=None, after=None):
        hid = self.conn.execute("INSERT INTO crm_history(entity,entity_id,revision,action,created_at) VALUES (?,?,?,?,?)",
                          (entity, entity_id, revision, action, iso())).lastrowid
        self.conn.execute("INSERT INTO crm_history_details VALUES (?,?,?)", (hid, json.dumps(before, ensure_ascii=False), json.dumps(after, ensure_ascii=False)))

    def _org_snapshot(self, oid):
        if type(oid) is not int:
            raise ValueError("Invalid organization identity")
        row=self.conn.execute("SELECT * FROM crm_organizations WHERE id=?",(oid,)).fetchone()
        if row is None:
            raise Conflict("Unknown organization")
        return dict(row)

    def _unique_organization(self, name, except_id=None):
        key=organization_key(name)
        for row in self.conn.execute("SELECT id,name FROM crm_organizations"):
            if row["id"]!=except_id and organization_key(row["name"])==key:
                raise Conflict("Organization name already exists (including archived records)")

    def _organization(self, name, profile=None):
        name=clean(name,required=True)
        values=profile_values(profile,ORG_FIELDS)
        self._unique_organization(name)
        fields=["name","created_at"]+list(values)
        cid=self.conn.execute("INSERT INTO crm_organizations("+",".join(fields)+") VALUES ("+
            ",".join("?" for _ in fields)+")",[name,iso(),*values.values()]).lastrowid
        self._history("organization",cid,1,"created",after=self._org_snapshot(cid))
        return cid

    def organization(self, name, profile=None):
        with self.transaction():
            return self._organization(name,profile)

    def organizations(self, query="", limit=200, archived=None):
        query=clean(query).casefold()
        if type(limit) is not int or not 1<=limit<=200 or (archived is not None and type(archived) is not bool):
            raise ValueError("Invalid organization filter")
        rows=self.conn.execute("SELECT o.*, (SELECT count(*) FROM crm_contacts c WHERE c.organization_id=o.id AND c.archived=0) AS active_contacts "
                               "FROM crm_organizations o ORDER BY o.id")
        result=[]
        for row in rows:
            if archived is not None and bool(row["archived"])!=archived:
                continue
            if query not in " ".join(str(row[k]) for k in ("name","kind","sector","website")).casefold():
                continue
            result.append(dict(row))
            if len(result)==limit:
                break
        return result

    def update_organization(self, oid, revision, *, name, profile=None):
        name=clean(name,required=True)
        values=profile_values(profile,ORG_FIELDS)
        if type(revision) is not int or revision<1:
            raise ValueError("Invalid revision")
        with self.transaction():
            before=self._org_snapshot(oid)
            if before["archived"] or before["revision"]!=revision:
                raise Conflict("Archived or stale organization")
            self._unique_organization(name,oid)
            fields={"name":name,**values}
            self.conn.execute("UPDATE crm_organizations SET "+",".join(k+"=?" for k in fields)+
                ",revision=revision+1 WHERE id=? AND revision=?",[*fields.values(),oid,revision])
            self._history("organization",oid,revision+1,"updated",before,self._org_snapshot(oid))
            return revision+1

    def archive_organization(self, oid, revision):
        if type(revision) is not int or revision<1:
            raise ValueError("Invalid revision")
        with self.transaction():
            before=self._org_snapshot(oid)
            if before["archived"] or before["revision"]!=revision:
                raise Conflict("Archived or stale organization")
            if self.conn.execute("SELECT 1 FROM crm_contacts WHERE organization_id=? AND archived=0",(oid,)).fetchone():
                raise Conflict("Detach active contacts before archiving the organization")
            self.conn.execute("UPDATE crm_organizations SET archived=1,revision=revision+1 WHERE id=? AND revision=?",(oid,revision))
            self._history("organization",oid,revision+1,"archived",before,self._org_snapshot(oid))
            return revision+1

    def _check_org(self, organization_id):
        if organization_id is not None and (type(organization_id) is not int or not self.conn.execute(
                "SELECT 1 FROM crm_organizations WHERE id=? AND archived=0", (organization_id,)).fetchone()):
            raise ValueError("Unknown organization")

    def contact(self, email, name="", organization_id=None, source="manual", profile=None):
        with self.transaction():
            return self._contact(email, name, organization_id, source, profile)

    def _contact(self, email, name, organization_id, source, profile=None):
        email, name, source = email_key(email), clean(name), clean(source, 500, True)
        values=profile_values(profile,CONTACT_FIELDS)
        self._check_org(organization_id)
        if self.conn.execute("SELECT 1 FROM crm_contacts WHERE email=?", (email,)).fetchone():
            raise Conflict("Contact already exists")
        legacy = self.conn.execute("SELECT id FROM prospects WHERE lower(trim(email))=? ORDER BY id LIMIT 2", (email,)).fetchall()
        if legacy:
            raise Conflict("Existing prospect: project legacy first")
        fields=["email","name","organization_id","source","created_at"]+list(values)
        cid=self.conn.execute("INSERT INTO crm_contacts("+",".join(fields)+") VALUES ("+
            ",".join("?" for _ in fields)+")",[email,name,organization_id,source,iso(),*values.values()]).lastrowid
        self._history("contact", cid, 1, "created", after=self._snapshot(cid))
        return cid

    def update_contact(self, cid, expected_revision, *, name, organization_id=UNSET, profile=None):
        name=clean(name)
        values=profile_values(profile,CONTACT_FIELDS)
        if type(cid) is not int or type(expected_revision) is not int or expected_revision<1:
            raise ValueError("Invalid identity or revision")
        with self.transaction():
            before=self._active(cid,expected_revision)
            oid=before["organization_id"] if organization_id is UNSET else organization_id
            self._check_org(oid)
            fields={"name":name,"organization_id":oid,**values}
            cur=self.conn.execute("UPDATE crm_contacts SET "+",".join(k+"=?" for k in fields)+
                ",revision=revision+1 WHERE id=? AND revision=? AND archived=0",[*fields.values(),cid,expected_revision])
            if cur.rowcount!=1:
                raise Conflict("Missing, archived or stale contact")
            self._history("contact",cid,expected_revision+1,"updated",before,self._snapshot(cid))
            return expected_revision+1

    def archive(self, cid, expected_revision):
        if type(cid) is not int or type(expected_revision) is not int or expected_revision < 1:
            raise ValueError("Invalid identity or revision")
        with self.transaction():
            before = self._snapshot(cid)
            cur = self.conn.execute(
                "UPDATE crm_contacts SET archived=1,revision=revision+1 WHERE id=? AND revision=? AND archived=0",
                (cid, expected_revision))
            if cur.rowcount != 1:
                raise Conflict("Missing, archived or stale contact")
            self._history("contact", cid, expected_revision+1, "archived", before, self._snapshot(cid))

    def _suppress(self, email):
        inserted = self.conn.execute("INSERT OR IGNORE INTO crm_suppressions VALUES (?,?)", (email, iso())).rowcount
        if inserted:
            row = self.conn.execute("SELECT id,revision FROM crm_contacts WHERE email=?", (email,)).fetchone()
            if row:
                self._history("contact",row["id"],row["revision"],"opposition",{"opposed":False},{"opposed":True})

    def suppress(self, email):
        email = email_key(email)
        with self.transaction():
            self._suppress(email)
            # Preserve the legacy gate for known prospects, without enabling any send.
            self.conn.execute("UPDATE prospects SET status='stop',updated_at=? WHERE lower(trim(email))=?",
                              (iso(), email))

    def is_suppressed(self, email):
        return suppression.blocked(self.conn, email_key(email))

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
                    if existing["legacy_prospect_id"] is None:
                        before = self._snapshot(existing["id"])
                        self.conn.execute("UPDATE crm_contacts SET legacy_prospect_id=?,revision=revision+1 WHERE id=?", (row["id"],existing["id"]))
                        self._history("contact",existing["id"],before["revision"]+1,"legacy_link",before,self._snapshot(existing["id"]))
                    elif existing["legacy_prospect_id"] != row["id"]:
                        raise Conflict("Legacy identity collision")
                    continue
                cid = self.conn.execute(
                    "INSERT INTO crm_contacts(email,name,source,legacy_prospect_id,created_at) VALUES (?,?,?,?,?)",
                    (email, row["name"], row["source"], row["id"], iso())).lastrowid
                self._history("contact", cid, 1, "projected", after=self._snapshot(cid))
                created += 1
        return created

    def search(self, query="", limit=50, *, archived=False):
        query=clean(query)
        if type(limit) is not int or not 1<=limit<=200 or type(archived) is not bool:
            raise ValueError("Invalid filter")
        return [dict(row) for row in self.conn.execute(
            "SELECT c.* FROM crm_contacts c LEFT JOIN crm_organizations o ON o.id=c.organization_id "
            "WHERE c.archived=? AND (instr(lower(c.name),lower(?))>0 OR instr(c.email,lower(?))>0 "
            "OR instr(lower(c.first_name),lower(?))>0 OR instr(lower(c.function),lower(?))>0 "
            "OR instr(lower(COALESCE(o.name,'')),lower(?))>0 OR EXISTS(SELECT 1 FROM crm_tags t "
            "WHERE t.contact_id=c.id AND instr(lower(t.tag),lower(?))>0)) ORDER BY c.id LIMIT ?",
            (int(archived),query,query,query,query,query,query,limit))]

    def _snapshot(self, cid):
        row = self.conn.execute("SELECT * FROM crm_contacts WHERE id=?", (cid,)).fetchone()
        if row is None:
            raise Conflict("Unknown contact")
        return {**dict(row), "tags": [r[0] for r in self.conn.execute(
            "SELECT tag FROM crm_tags WHERE contact_id=? ORDER BY tag", (cid,))]}

    def _active(self, cid, revision):
        if type(cid) is not int or type(revision) is not int or revision < 1:
            raise ValueError("Invalid identity or revision")
        row = self._snapshot(cid)
        if row["archived"] or row["revision"] != revision:
            raise Conflict("Archived or stale contact")
        return row

    def tags(self, cid, revision, tags):
        if not isinstance(tags, (list, tuple)) or len(tags)>30:
            raise ValueError("Invalid tags")
        values = sorted({clean(t, 50, True).casefold() for t in tags})
        with self.transaction():
            before = self._active(cid, revision)
            self.conn.execute("DELETE FROM crm_tags WHERE contact_id=?", (cid,))
            self.conn.executemany("INSERT INTO crm_tags VALUES (?,?)", [(cid,t) for t in values])
            self.conn.execute("UPDATE crm_contacts SET revision=revision+1 WHERE id=?", (cid,))
            self._history("contact", cid, revision+1, "tags", before, self._snapshot(cid))
            return revision+1

    def segment(self, tag):
        tag = clean(tag, 50, True).casefold()
        return [dict(r) for r in self.conn.execute("SELECT c.* FROM crm_contacts c JOIN crm_tags t "
            "ON c.id=t.contact_id WHERE c.archived=0 AND t.tag=? ORDER BY c.id LIMIT 200", (tag,))]

    def merge(self, target, target_revision, source, source_revision):
        if target == source:
            raise ValueError("Same contact")
        with self.transaction():
            dst, src = self._active(target,target_revision), self._active(source,source_revision)
            if len(set(dst["tags"]) | set(src["tags"])) > 30:
                raise Conflict("Merged tag limit exceeded")
            if dst["organization_id"] and src["organization_id"] and dst["organization_id"] != src["organization_id"]:
                raise Conflict("Organization conflict; resolve explicitly")
            values={}
            for key,(_,default) in CONTACT_FIELDS.items():
                a,b=dst[key],src[key]
                if a!=b and a!=default and b!=default:
                    raise Conflict("Contact profile conflict: "+key)
                values[key]=b if a==default else a
            # No deletion/reassignment of legacy sales, prospects, or inbox. Archive source with all identifiers.
            self.conn.execute("INSERT INTO crm_merges VALUES (?,?,?)", (source,target,iso()))
            self.conn.execute("UPDATE crm_aliases SET root_email=? WHERE root_email=?", (dst["email"],src["email"]))
            self.conn.execute("INSERT INTO crm_aliases VALUES (?,?)", (src["email"],dst["email"]))
            self.conn.execute("INSERT OR IGNORE INTO crm_tags SELECT ?,tag FROM crm_tags WHERE contact_id=?", (target,source))
            self.conn.execute("UPDATE crm_contacts SET name=?,organization_id=?,revision=revision+1,"+
                ",".join(k+"=?" for k in values)+" WHERE id=?",
                [dst["name"] or src["name"],dst["organization_id"] or src["organization_id"],*values.values(),target])
            self.conn.execute("UPDATE crm_contacts SET archived=1,revision=revision+1 WHERE id=?", (source,))
            suppression.enforce(self.conn)
            self._history("contact",target,target_revision+1,"merge_target",dst,self._snapshot(target))
            self._history("contact",source,source_revision+1,"merge_source",src,self._snapshot(source))
            return target_revision+1

    def history(self, cid, entity="contact"):
        if type(cid) is not int or entity not in ("contact","organization"):
            raise ValueError("Invalid identity")
        return [dict(r) for r in self.conn.execute("SELECT h.*,d.before_json,d.after_json FROM crm_history h "
            "LEFT JOIN crm_history_details d ON h.id=d.id WHERE entity=? AND entity_id=? ORDER BY h.id", (entity,cid))]

    def import_csv(self, data):
        """Strict UTF-8 bytes, bounded, all-or-nothing, no update or consent inferred."""
        if not isinstance(data, bytes) or len(data)>1_000_000:
            raise ValueError("Invalid CSV size")
        reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        if next(reader, None) != ["email","name","source","opposed"]:
            raise ValueError("Invalid CSV header")
        rows = []
        for row in reader:
            if len(rows)>=1000 or len(row)!=4 or row[3] not in ("0","1"):
                raise ValueError("Invalid CSV row")
            if any(unsafe_cell(v) for v in row):
                raise ValueError("Unsafe CSV cell")
            rows.append((email_key(row[0]),clean(row[1]),clean(row[2],500,True),row[3]))
        with self.transaction():
            for email,name,source,opposed in rows:
                self._contact(email,name,None,source)
                if opposed=="1":
                    self._suppress(email)
        return len(rows)

    def export_csv(self):
        def safe(value):
            if unsafe_cell(value):
                return "'"+value
            return value
        with self.transaction():
            rows = self.conn.execute("SELECT email,name,source FROM crm_contacts WHERE archived=0 ORDER BY id LIMIT 1001").fetchall()
            if len(rows)>1000:
                raise ValueError("Export limit exceeded")
            output = io.StringIO(newline="")
            writer = csv.writer(output, quoting=csv.QUOTE_ALL)
            writer.writerow(["email","name","source","opposed"])
            for row in rows:
                writer.writerow([safe(v) for v in row]+["1" if self.is_suppressed(row["email"]) else "0"])
            data = output.getvalue().encode("utf-8")
            if len(data)>1_000_000:
                raise ValueError("Export size exceeded")
            return data
