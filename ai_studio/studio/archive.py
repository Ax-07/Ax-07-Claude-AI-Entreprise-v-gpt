"""Archives locales v1, sans extraction de chemins ni écrasement de données."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
from types import SimpleNamespace
import zipfile

from .guard import import_gate
from .cooperation import cfg_operation
from .media import FORMATS, MAX_BYTES, MAX_TOTAL, filename, import_locked
from .models import StudioError, fields, ident, integer, label, require, validate
from .repository import Store, asset_with_license, asset_license, license_document
from .security import checked, sync_dir
from .templates import portable
from .arrangement import audit
from . import provenance
from .templates.models import ALLOWED_LICENSES
from .file_identity import OPEN_FLAGS, descriptor_identity, verify_path

MAX_MANIFEST = 64 * 1024 * 1024
MAX_ASSETS = 5000
MAX_REVISIONS = 10000
SHA = re.compile(r"[0-9a-f]{64}\Z")


def asset_entry(a):
    return "assets/" + a["sha256"] + a["suffix"]


def snapshot(store, pid=None, template_id=None):
    require(pid is None or template_id is None,"Type d’archive ambigu")
    with store.transaction() as conn:
        assets = store.assets(conn)
        catalog=[]
        if template_id is not None:
            catalog=portable.snapshot(conn,template_id)
            ids=sorted(portable.validate_catalog(catalog,assets))
            projects=[]
            kind="template"
        elif pid is not None:
            project = store.current(conn, pid)
            ids = project["document"]["asset_ids"]
            projects = [project["document"]]
            kind = "project"
        else:
            ids = list(assets)
            projects = []
            count = 0
            for row in conn.execute("SELECT * FROM studio_projects ORDER BY id"):
                data = dict(row)
                data["revisions"] = [dict(r) for r in conn.execute(
                    "SELECT * FROM studio_revisions WHERE project_id=? ORDER BY revision", (row["id"],))]
                count += len(data["revisions"])
                require(count <= MAX_REVISIONS, "Historique trop volumineux pour cette version")
                projects.append(data)
            kind = "backup"
            catalog=portable.snapshot(conn)
            portable.validate_catalog(catalog,assets)
        require(len(ids) <= MAX_ASSETS, "Trop de médias")
        if kind!="backup":
            provenance.require_no_creative_use(conn,ids)
        rows = [{**asset_with_license(conn, assets[aid]), "suffix": assets[aid]["suffix"]}
                for aid in ids]
        manifest={"version": 1, "kind": kind, "assets": rows, "projects": projects}
        if catalog:
            manifest.update(version=2,templates=catalog)
        if kind=="backup":
            records=audit.snapshot(conn)
            if records:
                manifest.update(version=3,templates=catalog,arrangement_audit=records)
            origins=provenance.snapshot(conn)
            if origins:
                manifest.update(version=4,templates=catalog,arrangement_audit=records,media_provenance=origins)
        return manifest


def export(store, path, pid=None, template_id=None):
    path = Path(path)
    with import_gate(store):
        manifest = snapshot(store, pid, template_id)
        validate_manifest(manifest)
        raw = json.dumps(manifest, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode()
        require(len(raw) <= MAX_MANIFEST, "Manifeste trop volumineux")
        # L'archive ne peut pas être créée dans le stockage actif.
        require(not path.resolve().is_relative_to(store.root.resolve()), "Destination dans le stockage actif")
        checked(path, "file")
        # Fichier provisoire exclusif, publication sans écrasement après validation.
        if path.exists():
            raise FileExistsError(path)
        fd,tmpname=tempfile.mkstemp(prefix=".studio-archive-",suffix=".pending",dir=path.parent)
        tmp=Path(tmpname)
        try:
            with os.fdopen(fd,"wb") as output:
                with zipfile.ZipFile(output,"w",compression=zipfile.ZIP_STORED,allowZip64=True) as z:
                    z.writestr("manifest.json",raw)
                    z.writestr("manifest.sha256",hashlib.sha256(raw).hexdigest())
                    for a in manifest["assets"]:
                        src=checked(store.blobs/Path(asset_entry(a)).name,"file")
                        require(src.is_file(),"Média manquant ou altéré")
                        with os.fdopen(os.open(src,OPEN_FLAGS),"rb") as source:
                            identity=descriptor_identity(source.fileno())
                            require(identity[2]==a["size"],"Média manquant ou altéré")
                            verify_path(src,identity)
                            h=hashlib.sha256()
                            remaining=a["size"]
                            with z.open(asset_entry(a),"w",force_zip64=True) as dest:
                                while remaining:
                                    data=source.read(min(remaining,128*1024))
                                    require(bool(data),"Média tronqué")
                                    h.update(data);dest.write(data);remaining-=len(data)
                            require(not source.read(1) and h.hexdigest()==a["sha256"]
                                    and descriptor_identity(source.fileno())==identity,"Média altéré")
                            verify_path(src,identity)
                output.flush()
                os.fsync(output.fileno())
            os.link(tmp,path)
        finally:
            tmp.unlink(missing_ok=True)  # uniquement le provisoire créé ici
        sync_dir(path.parent)
    return manifest["kind"]


def validate_manifest(m):
    require(isinstance(m,dict) and type(m.get("version")) is int,"Archive incompatible")
    version=m["version"]
    keys=("version","kind","assets","projects")
    fields(m,keys if version==1 else keys+("templates",) if version==2 else keys+("templates","arrangement_audit") if version==3 else keys+("templates","arrangement_audit","media_provenance"))
    require((version==1 and m["kind"] in ("project","backup")) or
            (version==2 and m["kind"] in ("backup","template")) or
            (version in (3,4) and m["kind"]=="backup"),"Archive incompatible")
    require(isinstance(m["assets"], list) and len(m["assets"]) <= MAX_ASSETS, "Catalogue invalide")
    assets, hashes = {}, set()
    for a in m["assets"]:
        fields(a, ("id","sha256","filename","size","kind","duration_ticks","width","height","codec","created","suffix","license"))
        aid = ident(a["id"])
        require(aid not in assets and isinstance(a["sha256"], str) and SHA.fullmatch(a["sha256"])
                and a["sha256"] not in hashes, "Identifiant ou empreinte invalide")
        _, suffix = filename(a["filename"])
        require(suffix == a["suffix"] and a["kind"] == FORMATS[suffix][1], "Type de média incohérent")
        integer(a["size"], 1, MAX_BYTES)
        from .models import MAX_TIME
        integer(a["duration_ticks"], 0 if a["kind"] == "image" else 1, 0 if a["kind"] == "image" else MAX_TIME)
        if a["kind"] == "audio":
            require(a["width"] is None and a["height"] is None, "Dimensions audio invalides")
        else:
            integer(a["width"], 1, 8192); integer(a["height"], 1, 8192)
        label(a["codec"], 64); label(a["created"], 100)
        license_document(a["license"])
        assets[aid] = a
        hashes.add(a["sha256"])
    require(sum(a["size"] for a in assets.values()) <= MAX_TOTAL, "Archive hors quota")
    require(isinstance(m["projects"], list) and len(m["projects"]) <= MAX_REVISIONS, "Projets invalides")
    if version in (2,3,4):
        used=portable.validate_catalog(m["templates"],assets)
        if m["kind"]=="template":
            require(len(m["templates"])==1 and not m["projects"] and used==set(assets),"Archive template incohérente")
            return assets
    if m["kind"] == "project":
        require(len(m["projects"]) == 1, "Archive de projet invalide")
        doc = m["projects"][0]
        validate(doc, assets)
        require(set(doc["asset_ids"]) == set(assets), "Catalogue de projet incohérent")
    else:
        seen, count = set(), 0
        for p in m["projects"]:
            fields(p, ("id","head","cursor","redo","updated","revisions"))
            pid = ident(p["id"])
            require(pid not in seen, "Projet en double")
            seen.add(pid)
            label(p["updated"], 100)
            head = integer(p["head"], 1, MAX_REVISIONS)
            require(isinstance(p["revisions"], list) and len(p["revisions"]) == head, "Historique incomplet")
            count += head
            require(count <= MAX_REVISIONS, "Historique hors limites")
            edits, cursor, redo, previous = {}, 0, [], None
            for n, row in enumerate(p["revisions"], 1):
                fields(row, ("project_id","revision","parent_edit","kind","target","document","created"))
                require(row["project_id"] == pid and type(row["revision"]) is int and row["revision"] == n, "Révision incohérente")
                label(row["created"], 100)
                require(isinstance(row["document"], str) and len(row["document"]) <= 80000, "Document invalide")
                doc = portable.strict_json(row["document"])
                canonical = validate(doc, assets)
                action = row["kind"]
                if n == 1:
                    require(action == "create" and row["parent_edit"] is None, "Création invalide")
                    cursor = 1
                    edits[n] = (None, canonical)
                elif action in ("save","restore"):
                    require(type(row["parent_edit"]) is int and row["parent_edit"] == cursor, "Parent invalide")
                    edits[n] = (cursor, canonical)
                    cursor, redo = n, []
                elif action == "undo":
                    require(row["parent_edit"] is None and edits[cursor][0] is not None, "Annulation invalide")
                    redo.append(cursor)
                    cursor = edits[cursor][0]
                    require(canonical == edits[cursor][1], "Annulation incohérente")
                elif action == "redo":
                    require(row["parent_edit"] is None and bool(redo), "Rétablissement invalide")
                    cursor = redo.pop()
                    require(canonical == edits[cursor][1], "Rétablissement incohérent")
                else:
                    raise StudioError("Action historique invalide")
                require(type(row["target"]) is int and row["target"] == cursor, "Cible historique invalide")
                previous = canonical
            require(type(p["cursor"]) is int and p["cursor"] == cursor and isinstance(p["redo"], str)
                    and json.loads(p["redo"]) == redo and previous == edits[cursor][1], "Curseur historique invalide")
    if version in (3,4):
        audit.validate_audit(m["arrangement_audit"],m["projects"])
    if version==4:
        provenance.validate_records(m["media_provenance"],assets)
        require(not (used & {r["asset_id"] for r in m["media_provenance"]
                             if provenance.is_creative(r["source"])}),
                "Template avec provenance Creative non qualifiée")
    return assets


@contextmanager
def read_archive(path, expected_kind):
    try:
        source = checked(path, "file")
        require(source.stat().st_size <= MAX_TOTAL + MAX_MANIFEST + 8 * 1024 * 1024, "Archive trop volumineuse")
        with zipfile.ZipFile(source, "r") as z:
            infos = z.infolist()
            require(len(infos) <= MAX_ASSETS + 2, "Archive trop complexe")
            names = {i.filename for i in infos}
            require(len(names) == len(infos) and {"manifest.json","manifest.sha256"} <= names, "Entrées invalides ou doubles")
            for i in infos:
                mode = i.external_attr >> 16
                require(not i.is_dir() and not stat.S_ISLNK(mode) and i.compress_type == zipfile.ZIP_STORED
                        and not i.flag_bits & 1 and i.file_size == i.compress_size, "Entrée ZIP non autorisée")
            require(z.getinfo("manifest.json").file_size <= MAX_MANIFEST
                    and z.getinfo("manifest.sha256").file_size == 64, "Manifeste hors limites")
            raw = z.read("manifest.json")
            require(hashlib.sha256(raw).hexdigest().encode() == z.read("manifest.sha256"), "Manifeste altéré")
            m = portable.strict_json(raw)
            assets = validate_manifest(m)
            require(m["kind"] == expected_kind, "Type d'archive inattendu")
            require(names == {"manifest.json","manifest.sha256"} | {asset_entry(a) for a in assets.values()}, "Entrées inattendues")
            for a in assets.values():
                require(z.getinfo(asset_entry(a)).file_size == a["size"], "Taille incohérente")
            yield z, m, assets
    except (zipfile.BadZipFile, UnicodeError, KeyError, TypeError, ValueError, RecursionError, EOFError) as e:
        if isinstance(e, StudioError):
            raise
        raise StudioError("Archive invalide ou endommagée") from None


def _license(conn, aid, value):
    conn.execute("INSERT INTO studio_licenses VALUES(?,?) ON CONFLICT(asset_id) DO UPDATE SET document=excluded.document",
                 (aid, json.dumps(value, ensure_ascii=True, sort_keys=True)))


def import_project(cfg, store, path):
    with read_archive(path, "project") as (z, m, assets), import_gate(store), store.transaction(True) as conn:
        mapping, conflicts = {}, []
        existing = {a["sha256"] for a in store.assets(conn).values()}
        for old, a in assets.items():
            with z.open(asset_entry(a)) as stream:
                result = import_locked(cfg, store, stream, a["filename"], a["size"], a["sha256"], conn)
            aid = result["id"]
            mapping[old] = aid
            if a["sha256"] not in existing:
                _license(conn, aid, a["license"])
            elif asset_license(conn, aid) != a["license"]:
                conflicts.append(aid)  # Jamais d'écrasement silencieux.
        doc = m["projects"][0]
        doc["asset_ids"] = [mapping[aid] for aid in doc["asset_ids"]]
        for track in doc["tracks"]:
            for clip in track["clips"]:
                if clip["asset_id"] is not None:
                    clip["asset_id"] = mapping[clip["asset_id"]]
        project = store._create(conn, doc)
        return {"project": project, "license_conflicts": conflicts}


@cfg_operation
def restore_backup(cfg, path, destination):
    """Restaurer vers un NOUVEAU data_dir. Aucun fichier actif écrasé."""
    dest = Path(destination)
    with read_archive(path, "backup") as (z, m, assets):
        require(not any(provenance.is_creative(r["source"]) for r in m.get("media_provenance",[])),
                "Provenance Creative : restauration multibase native obligatoire")
        require(not dest.exists() and not dest.is_symlink(), "La destination doit être inexistante")
        require(not dest.resolve().is_relative_to(Path(cfg.data_dir).resolve()), "Destination dans les données actives")
        dest.mkdir(mode=0o700)  # parent doit exister
        target = SimpleNamespace(data_dir=dest, get=cfg.get)
        store = Store(target)
        with import_gate(store), store.transaction(True) as conn:
            for old, a in assets.items():
                with z.open(asset_entry(a)) as stream:
                    result = import_locked(target, store, stream, a["filename"], a["size"], a["sha256"], conn)
                # Les métadonnées techniques sont recalculées, les identifiants et dates restaurés.
                for key in ("kind","duration_ticks","width","height","codec"):
                    require(result[key] == a[key], "Métadonnées techniques différentes : restauration refusée")
                conn.execute("UPDATE studio_assets SET id=?,created=? WHERE id=?", (old, a["created"], result["id"]))
                _license(conn, old, a["license"])
            for p in m["projects"]:
                conn.execute("INSERT INTO studio_projects VALUES(?,?,?,?,?)",
                             (p["id"],p["head"],p["cursor"],p["redo"],p["updated"]))
                for row in p["revisions"]:
                    conn.execute("INSERT INTO studio_revisions VALUES(?,?,?,?,?,?,?)",
                                 tuple(row[k] for k in ("project_id","revision","parent_edit","kind","target","document","created")))
            portable.restore_catalog(conn,m.get("templates",[]))
            audit.restore(conn,m.get("arrangement_audit",[]))
            provenance.restore(conn,m.get("media_provenance",[]))
        sync_dir(store.root)
        sync_dir(dest)
        sync_dir(dest.parent)
        result={"projects":len(m["projects"]),"assets":len(assets)}
        if m["version"] in (2,3,4):
            result["templates"]=len(m["templates"])
            result["template_versions"]=sum(t["head"] for t in m["templates"])
        if m["version"] in (3,4):
            result["arrangement_audit"]=len(m["arrangement_audit"])
        if m["version"]==4:
            result["media_provenance"]=len(m["media_provenance"])
        return result



def import_template(cfg,store,path):
    """Import portable : nouvelle identité, droits importés jamais considérés acquis."""
    with read_archive(path,"template") as (z,m,assets), import_gate(store), store.transaction(True) as conn:
        mapping={}
        review=[]
        for old,a in assets.items():
            with z.open(asset_entry(a)) as stream:
                result=import_locked(cfg,store,stream,a["filename"],a["size"],a["sha256"],conn)
            for key in ("kind","duration_ticks","width","height","codec","size","sha256"):
                require(result[key]==a[key],"Métadonnées techniques incompatibles")
            aid=result["id"]
            provenance.require_no_creative_use(conn,[aid])
            mapping[old]=aid
            local=asset_license(conn,aid)
            if local!=a["license"] or local["status"] not in ALLOWED_LICENSES:
                review.append({"asset_id":aid,"declared":a["license"],"local":local})
        tid=portable.import_catalog(conn,m["templates"][0],mapping,store.assets(conn))
        return {"template_id":tid,"versions":m["templates"][0]["head"],"license_review":review}
