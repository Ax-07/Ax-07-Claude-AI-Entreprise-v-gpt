"""Durable revision-bound automation drafts in the real Studio SQLite database.

Do not publish schema v3 into the production revision stream until all consumers
are compatible. Drafts never silently rebase across a montage revision.
"""
import json
from copy import deepcopy
from .models import ident, integer, require, Conflict, Missing
from .automation_curves import validate_preview_document
from .provenance import require_no_creative_use


def _table(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS studio_automation_drafts(
        project_id TEXT NOT NULL, revision INTEGER NOT NULL, clip_id TEXT NOT NULL,
        version INTEGER NOT NULL, document TEXT NOT NULL,
        PRIMARY KEY(project_id, revision, clip_id),
        FOREIGN KEY(project_id, revision) REFERENCES studio_revisions(project_id, revision))""")


def _base(store,conn,pid,revision,cid):
    ident(pid)
    ident(cid)
    p=store.row(conn,pid)
    store._expect(p,revision)
    doc=store.current(conn,pid)["document"]
    for track in doc["tracks"]:
        for clip in track["clips"]:
            if clip["id"]==cid:
                return doc,track
    raise Missing("Clip introuvable")


def _read(conn,pid,revision,cid):
    row=conn.execute("SELECT version,document FROM studio_automation_drafts WHERE project_id=? AND revision=? AND clip_id=?",
                     (pid,revision,cid)).fetchone()
    return {"project_id":pid,"revision":revision,"clip_id":cid,
            "version":row["version"] if row else 0,
            "document":json.loads(row["document"]) if row else None}


def load(store,pid,revision,cid):
    with store.transaction(True) as conn:
        _base(store,conn,pid,revision,cid)
        _table(conn)
        return _read(conn,pid,revision,cid)


def save(store,pid,revision,cid,version,document):
    integer(version,0,2**53-2)
    with store.transaction(True) as conn:
        base,track=_base(store,conn,pid,revision,cid)
        require(not base["archived"] and not track["locked"] and not track["hidden"],"Clip non modifiable")
        raw=validate_preview_document(document,store.assets(conn))
        stripped=deepcopy(document)
        stripped["schema_version"]=base["schema_version"]
        for t in stripped["tracks"]:
            for c in t["clips"]:
                if c["id"]!=cid:
                    require("automation" not in c,"Un seul clip par brouillon")
                c.pop("automation",None)
        require(stripped==base,"Le brouillon ne peut pas modifier le montage")
        require_no_creative_use(conn,base["asset_ids"])
        _table(conn)
        old=_read(conn,pid,revision,cid)
        if old["version"]!=version:
            raise Conflict("Brouillon modifié : relis avant de sauvegarder")
        if old["document"]==document:
            return old
        conn.execute("""INSERT INTO studio_automation_drafts VALUES(?,?,?,?,?)
            ON CONFLICT(project_id,revision,clip_id) DO UPDATE SET version=excluded.version,document=excluded.document""",
            (pid,revision,cid,version+1,raw))
        return _read(conn,pid,revision,cid)
