"""SQLite dédié : transactions courtes, journal durable, révisions immuables."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import uuid

from .models import Conflict, Missing, StudioError, ident, integer, new_document, label, validate
from .security import checked, directory
from .cooperation import access

SCHEMA = (
    "CREATE TABLE studio_projects(id TEXT PRIMARY KEY, head INTEGER NOT NULL, cursor INTEGER NOT NULL, redo TEXT NOT NULL, updated TEXT NOT NULL)",
    "CREATE TABLE studio_revisions(project_id TEXT NOT NULL REFERENCES studio_projects(id), revision INTEGER NOT NULL, parent_edit INTEGER, kind TEXT NOT NULL, target INTEGER NOT NULL, document TEXT NOT NULL, created TEXT NOT NULL, PRIMARY KEY(project_id, revision))",
    "CREATE TABLE studio_assets(id TEXT PRIMARY KEY, sha256 TEXT NOT NULL UNIQUE, filename TEXT NOT NULL, size INTEGER NOT NULL, kind TEXT NOT NULL, duration_ticks INTEGER NOT NULL, width INTEGER, height INTEGER, codec TEXT NOT NULL, suffix TEXT NOT NULL, created TEXT NOT NULL)",
)


def stamp():
    return datetime.now(timezone.utc).isoformat()


def uid():
    return uuid.uuid4().hex


class Store:
    def __init__(self, cfg):
        self.cfg=cfg
        with self.access():
            self._initialize(cfg)

    def access(self):
        return access(self.cfg)

    def _initialize(self, cfg):
        # Le répertoire data est déjà créé par Config. Aucun chemin issu d'une requête.
        base = checked(Path(cfg.data_dir), "dir")
        base.mkdir(mode=0o700, exist_ok=True)
        self.root = directory(base / "studio-arrangement")
        self.blobs = directory(self.root / "assets")
        self.staging = directory(self.root / "staging")
        self.path = self.root / "projects.sqlite3"

    @contextmanager
    def transaction(self, write=False):
        with self.access():
            checked(self.root, "dir")
            for p in (self.path, self.path.with_name(self.path.name + "-journal"),
                      self.path.with_name(self.path.name + "-wal"), self.path.with_name(self.path.name + "-shm")):
                checked(p, "file")
            conn = sqlite3.connect(self.path, timeout=10, isolation_level=None)
            conn.row_factory = sqlite3.Row
            try:
                conn.execute("PRAGMA foreign_keys=ON")
                conn.execute("PRAGMA synchronous=FULL")
                # Migration sous verrou d'écriture : pas de course au premier accès.
                conn.execute("BEGIN IMMEDIATE")
                version = conn.execute("PRAGMA user_version").fetchone()[0]
                if version == 0:
                    for sql in SCHEMA:
                        conn.execute(sql)
                    conn.execute("PRAGMA user_version=1")
                elif version not in (1, 2):
                    raise StudioError("Version de stockage non prise en charge")
                if version < 2:
                    conn.execute("CREATE TABLE studio_licenses(asset_id TEXT PRIMARY KEY REFERENCES studio_assets(id), document TEXT NOT NULL)")
                    conn.execute("PRAGMA user_version=2")
                if not write:
                    conn.commit()
                    conn.execute("BEGIN")
                yield conn
                conn.commit()
            except BaseException:
                conn.rollback()
                raise
            finally:
                conn.close()

    @staticmethod
    def assets(conn):
        return {r["id"]: dict(r) for r in conn.execute("SELECT * FROM studio_assets")}

    @staticmethod
    def row(conn, pid):
        r = conn.execute("SELECT * FROM studio_projects WHERE id=?", (ident(pid),)).fetchone()
        if r is None:
            raise Missing("Projet introuvable")
        return r

    @staticmethod
    def revision(conn, pid, rev):
        r = conn.execute("SELECT * FROM studio_revisions WHERE project_id=? AND revision=?", (pid, rev)).fetchone()
        if r is None:
            raise Missing("Révision introuvable")
        return r

    def current(self, conn, pid):
        p = self.row(conn, pid)
        r = self.revision(conn, pid, p["head"])
        return {"id": pid, "revision": p["head"], "document": json.loads(r["document"]),
                "can_undo": self.revision(conn, pid, p["cursor"])["parent_edit"] is not None,
                "can_redo": bool(json.loads(p["redo"])), "updated": p["updated"]}

    def _validate_document(self, document, assets):
        return validate(document, assets)

    def _create(self, conn, document):
        raw = self._validate_document(document, self.assets(conn))
        from .provenance import require_no_creative_use
        require_no_creative_use(conn,json.loads(raw)["asset_ids"])
        pid, now = uid(), stamp()
        conn.execute("INSERT INTO studio_projects VALUES(?,1,1,'[]',?)", (pid, now))
        conn.execute("INSERT INTO studio_revisions VALUES(?,1,NULL,'create',1,?,?)", (pid, raw, now))
        return self.current(conn, pid)

    def create(self, name, preset="16:9"):
        with self.transaction(True) as conn:
            return self._create(conn, new_document(name, preset))

    def get(self, pid):
        with self.transaction() as conn:
            return self.current(conn, pid)

    def list(self):
        with self.transaction() as conn:
            return [self.current(conn, p["id"]) for p in conn.execute("SELECT id FROM studio_projects ORDER BY updated DESC, id")]

    def duplicate(self, pid, name, expected):
        with self.transaction(True) as conn:
            p = self.row(conn, pid)
            self._expect(p, expected)
            doc = self.current(conn, pid)["document"]
            doc["name"], doc["archived"] = label(name), False
            result=self._create(conn, doc)
            from .automation_persistence import carry_revision
            carry_revision(self,conn,pid,p["head"],1,doc,target_pid=result["id"])
            return result

    @staticmethod
    def _expect(p, expected):
        integer(expected, 1, 2**63 - 2)
        if p["head"] != expected:
            raise Conflict("Révision obsolète : recharge le projet avant de réessayer")

    def change(self, pid, expected, action, document=None):
        with self.transaction(True) as conn:
            return self._change(conn,pid,expected,action,document)

    def _change(self,conn,pid,expected,action,document=None,*,_creative_guard=None):
        """Même mutation, sous transaction détenue par l'appelant Studio."""
        p = self.row(conn, pid)
        self._expect(p, expected)
        head, cursor, redo = p["head"] + 1, p["cursor"], json.loads(p["redo"])
        parent = None
        if action == "save":
            raw = self._validate_document(document, self.assets(conn))
            # Même validation, y compris pour un rejeu sans modification.
            from .provenance import require_no_creative_use
            if _creative_guard is None:
                require_no_creative_use(conn,json.loads(raw)["asset_ids"])
            else:
                _creative_guard(conn,json.loads(raw))
            if raw == self.revision(conn, pid, p["head"])["document"]:
                return self.current(conn, pid)
            parent, cursor, redo = cursor, head, []
        elif action == "undo":
            target = self.revision(conn, pid, cursor)["parent_edit"]
            if target is None:
                raise Conflict("Rien à annuler")
            redo.append(cursor)
            cursor = target
            raw = self.revision(conn, pid, cursor)["document"]
        elif action == "redo":
            if not redo:
                raise Conflict("Rien à rétablir")
            cursor = redo.pop()
            raw = self.revision(conn, pid, cursor)["document"]
        elif action == "restore":
            target = integer(document, 1, p["head"])
            raw = self.revision(conn, pid, target)["document"]
            parent, cursor, redo = cursor, head, []
        else:
            raise StudioError("Opération inconnue")
        if action != "save":
            self._validate_document(json.loads(raw), self.assets(conn))
            if _creative_guard is None:
                from .provenance import require_no_creative_use
                require_no_creative_use(conn,json.loads(raw)["asset_ids"])
            else:
                _creative_guard(conn,json.loads(raw))
        now = stamp()
        conn.execute("INSERT INTO studio_revisions VALUES(?,?,?,?,?,?,?)",
                     (pid, head, parent, action, cursor, raw, now))
        # Carry sidecar curves atomically; undo/redo/restore use historical state.
        from .automation_persistence import carry_revision
        source_revision=p["head"] if action=="save" else target if action=="restore" else cursor
        carry_revision(self,conn,pid,source_revision,head,json.loads(raw),structural=action=="save")
        conn.execute("UPDATE studio_projects SET head=?,cursor=?,redo=?,updated=? WHERE id=?",
                     (head, cursor, json.dumps(redo), now, pid))
        return self.current(conn, pid)

    def history(self, pid):
        with self.transaction() as conn:
            self.row(conn, pid)
            return [dict(r) for r in conn.execute(
                "SELECT revision,kind,target,created FROM studio_revisions WHERE project_id=? ORDER BY revision DESC", (pid,))]

    def media_list(self):
        with self.transaction() as conn:
            return [asset_with_license(conn, a) for a in self.assets(conn).values()]

    def set_license(self, aid, document, expected, *, expected_version=None):
        with self.transaction(True) as conn:
            return self._set_license(conn,aid,document,expected,expected_version=expected_version)

    def _set_license(self,conn,aid,document,expected,*,expected_version=None):
        if ident(aid) not in self.assets(conn):
            raise Missing("Média introuvable")
        current = asset_license(conn, aid)
        if current != expected:
            raise Conflict("Licence modifiée : recharge la médiathèque")
        value = license_document(document)
        from .provenance import advance
        advance(conn,aid,value,current,expected_version)
        conn.execute("INSERT INTO studio_licenses VALUES(?,?) ON CONFLICT(asset_id) DO UPDATE SET document=excluded.document",
                     (aid, json.dumps(value, ensure_ascii=True, sort_keys=True)))
        return value


def public_asset(a):
    return {k: a[k] for k in ("id", "sha256", "filename", "size", "kind", "duration_ticks", "width", "height", "codec", "created")}


LICENSE_STATES = {"unknown", "owned", "licensed", "public_domain", "restricted"}
EMPTY_LICENSE = {"status": "unknown", "holder": "", "reference": "", "notes": ""}


def license_document(value):
    from .models import fields, require
    fields(value, EMPTY_LICENSE)
    require(isinstance(value["status"], str) and value["status"] in LICENSE_STATES, "Statut de licence invalide")
    for key, limit in (("holder", 200), ("reference", 500), ("notes", 1000)):
        require(isinstance(value[key], str) and len(value[key]) <= limit
                and all(ord(c) >= 32 and ord(c) != 127 for c in value[key]), "Métadonnée de licence invalide")
    return dict(value)


def asset_license(conn, aid):
    row = conn.execute("SELECT document FROM studio_licenses WHERE asset_id=?", (aid,)).fetchone()
    return license_document(json.loads(row[0])) if row else dict(EMPTY_LICENSE)


def asset_with_license(conn, a):
    return {**public_asset(a), "license": asset_license(conn, a["id"])}
