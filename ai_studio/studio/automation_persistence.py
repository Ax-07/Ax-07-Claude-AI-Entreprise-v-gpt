"""Durable revision-bound automation drafts in the real Studio SQLite database.

Do not publish schema v3 into the production revision stream until all consumers
are compatible. Safe revision changes carry curves transactionally; ambiguous
structural edits are refused rather than silently dropping automation.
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


def save(store,pid,revision,cid,version,document,*,history=False):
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
            return {**old,"project":store.current(conn,pid)} if history else old
        # Enforce the aggregate budget before committing any individual draft.
        combined=deepcopy(base)
        combined["schema_version"]=3
        clips=_clips(combined)
        for row in conn.execute("SELECT clip_id,document FROM studio_automation_drafts WHERE project_id=? AND revision=? AND clip_id<>?",
                                (pid,revision,cid)):
            other=_clips(json.loads(row["document"]))[row["clip_id"]]
            if other.get("automation"):
                clips[row["clip_id"]]["automation"]=deepcopy(other["automation"])
        curves=_clips(document)[cid].get("automation")
        if curves:
            clips[cid]["automation"]=deepcopy(curves)
        validate_preview_document(combined,store.assets(conn))
        if history:
            # Keep the legacy document and history kind compatible with all readers.
            # Only the sidecar differs between the two immutable revisions.
            from .repository import stamp
            project=store.row(conn,pid)
            head=revision+1
            now=stamp()
            conn.execute("INSERT INTO studio_revisions VALUES(?,?,?,?,?,?,?)",
                         (pid,head,project["cursor"],"save",head,store.revision(conn,pid,revision)["document"],now))
            carry_revision(store,conn,pid,revision,head,base)
            conn.execute("DELETE FROM studio_automation_drafts WHERE project_id=? AND revision=? AND clip_id=?",
                         (pid,head,cid))
            conn.execute("INSERT INTO studio_automation_drafts VALUES(?,?,?,?,?)",(pid,head,cid,1,raw))
            conn.execute("UPDATE studio_projects SET head=?,cursor=?,redo='[]',updated=? WHERE id=?",
                         (head,head,now,pid))
            return {**_read(conn,pid,head,cid),"project":store.current(conn,pid)}
        conn.execute("""INSERT INTO studio_automation_drafts VALUES(?,?,?,?,?)
            ON CONFLICT(project_id,revision,clip_id) DO UPDATE SET version=excluded.version,document=excluded.document""",
            (pid,revision,cid,version+1,raw))
        return _read(conn,pid,revision,cid)


def _exists(conn):
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='studio_automation_drafts'").fetchone() is not None


def _clips(doc):
    return {c["id"]:c for t in doc["tracks"] for c in t["clips"]}


def carry_revision(store,conn,pid,source_revision,new_revision,base,*,structural=False,target_pid=None):
    """Copy the automation snapshot in the same transaction as the revision.

    On ordinary saves preserve clip-local timing. Video/audio trims use source
    offsets. Still trims and split/copy lineage cannot be inferred reliably
    from two arbitrary documents; refuse ambiguous edits until commands carry
    explicit lineage. History copies the exact target revision.
    """
    if not _exists(conn):
        return
    rows=list(conn.execute("SELECT clip_id,version,document FROM studio_automation_drafts WHERE project_id=? AND revision=?",
                           (pid,source_revision)))
    if not rows:
        return
    from .automation_curves import slice_envelopes
    old=json.loads(store.revision(conn,pid,source_revision)["document"])
    originals,targets=_clips(old),_clips(base)
    assets=store.assets(conn)
    combined=deepcopy(base)
    combined["schema_version"]=3
    combined_clips=_clips(combined)
    pending=[]
    for row in rows:
        cid=row["clip_id"]
        saved=_clips(json.loads(row["document"]))[cid]
        curves=saved.get("automation")
        if not curves:
            continue
        source=originals[cid]
        target=targets.get(cid)
        if target is None:
            # Explicit removal is supported, except ambiguous replacement by
            # newly created clips using the same media.
            require(not structural or not any(c["asset_id"]==source["asset_id"] and k not in originals
                        for k,c in targets.items()),"Remplacement de clip animé ambigu")
            continue
        require(source["asset_id"]==target["asset_id"],"Remplacement de média animé non qualifié")
        if structural:
            # New clips with the same asset could be split fragments or copies.
            require(not any(c["asset_id"]==source["asset_id"] and k not in originals
                        for k,c in targets.items()),"Scission ou copie de clip animé : commande dédiée requise")
            delta=target["source_in"]-source["source_in"]
            if assets[source["asset_id"]]["kind"]=="image" and target["duration"]!=source["duration"]:
                raise Conflict("Trim d'image animée : commande dédiée requise")
            if delta or target["duration"]!=source["duration"]:
                curves=slice_envelopes(curves,source["duration"],delta,target["duration"])
        combined_clips[cid]["automation"]=deepcopy(curves)
        pending.append((cid,curves))
    # Validate combined point budget, not only individual clip documents.
    validate_preview_document(combined,assets)
    for cid,curves in pending:
        doc=deepcopy(base)
        doc["schema_version"]=3
        _clips(doc)[cid]["automation"]=curves
        raw=validate_preview_document(doc,assets)
        conn.execute("INSERT INTO studio_automation_drafts VALUES(?,?,?,?,?)",
                     (target_pid or pid,new_revision,cid,1,raw))


def monitor_curve_token(conn,pid,revision):
    """Cheap exact revision/sidecar version key; no JSON decoding."""
    if not _exists(conn):
        return ()
    return tuple((r["clip_id"],r["version"]) for r in conn.execute(
        "SELECT clip_id,version FROM studio_automation_drafts WHERE project_id=? AND revision=? ORDER BY clip_id",
        (pid,revision)))


def _monitor_curves(conn,pid,revision,document,assets):
    if not _exists(conn):
        return {}
    base=deepcopy(document)
    base["schema_version"]=3
    clips=_clips(base)
    result={}
    for row in conn.execute("SELECT clip_id,document FROM studio_automation_drafts WHERE project_id=? AND revision=?",
                            (pid,revision)):
        cid=row["clip_id"]
        doc=json.loads(row["document"])
        validate_preview_document(doc,assets)
        saved=_clips(doc)[cid]
        curves=saved.get("automation")
        if curves:
            clips[cid]["automation"]=curves
            result[cid]=curves
    validate_preview_document(base,assets)
    return result


def monitor_curves(store,pid,revision):
    """Read a validated audiovisual automation map without changing the legacy snapshot."""
    with store.transaction() as conn:
        current=store.current(conn,pid)
        store._expect(store.row(conn,pid),revision)
        return _monitor_curves(conn,pid,revision,current["document"],store.assets(conn))


def require_static_export(conn,pid,revision,active_ids):
    """E1 cannot consume saved automation: reject active curves in its snapshot."""
    if not _exists(conn):
        return
    for row in conn.execute("SELECT clip_id,document FROM studio_automation_drafts WHERE project_id=? AND revision=?",
                            (pid,revision)):
        if row["clip_id"] not in active_ids:
            continue
        saved=_clips(json.loads(row["document"]))[row["clip_id"]]
        if saved.get("automation"):
            raise Conflict("Export E1 indisponible : ce montage contient des automations actives. Le rendu animé de production n'est pas encore qualifié.")


def export_curves(conn,pid,revision,clips,assets):
    """Freeze supported curves in the same read transaction as the E1 plan."""
    if not _exists(conn):
        return
    active={c["id"]:c for c in clips}
    for row in conn.execute("SELECT clip_id,document FROM studio_automation_drafts WHERE project_id=? AND revision=?",
                            (pid,revision)):
        c=active.get(row["clip_id"])
        if c is None:
            continue
        doc=json.loads(row["document"])
        validate_preview_document(doc,assets)
        curves=_clips(doc)[row["clip_id"]].get("automation")
        if not curves:
            continue
        allowed={"volume","gain_db"} if c["kind"]=="audio" else {"x","y","scale","opacity"} if c["kind"] in ("video","image") else set()
        require(set(curves)<=allowed,"Propriété animée incompatible avec le rendu")
        c["automation"]=deepcopy(curves)
        if c["kind"] in ("image","video"):
            c["width"]=assets[c["asset_id"]]["width"]
            c["height"]=assets[c["asset_id"]]["height"]
