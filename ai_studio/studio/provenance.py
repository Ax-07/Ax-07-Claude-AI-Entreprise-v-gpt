"""Provenance des médias transférés et versions locales des droits, sans droits implicites."""
import json
import re
from .models import fields, ident, integer, label, require, Conflict, Missing
from .repository import asset_license,license_document,stamp,EMPTY_LICENSE

SHA=re.compile(r"[0-9a-f]{64}\Z")
LIMIT=5000
MAX_VERSIONS=100
REVOKED_REFERENCE="studio:source-revoked:v1"
KEYS=("version","kind","id","sha256","updated_at")


def validate_source(source):
    fields(source,KEYS)
    require(type(source["version"]) is int and source["version"]==2 and source["kind"]=="socle_image",
            "Contrat de transfert incompatible")
    integer(source["id"],1,2**63-2)
    require(isinstance(source["sha256"],str) and SHA.fullmatch(source["sha256"]),"Empreinte invalide")
    label(source["updated_at"],100)
    return dict(source)


def _json(value):
    return json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(",",":"),allow_nan=False)


def _exists(conn):
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='studio_media_provenance'").fetchone())


def ensure(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS studio_media_provenance(
        asset_id TEXT PRIMARY KEY REFERENCES studio_assets(id),source TEXT NOT NULL,created TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS studio_license_versions(
        asset_id TEXT NOT NULL REFERENCES studio_media_provenance(asset_id),
        version INTEGER NOT NULL,document TEXT NOT NULL,created TEXT NOT NULL,
        PRIMARY KEY(asset_id,version))""")


def _validate_revocation_history(versions):
    revoked=False
    for v in versions:
        rights=v["license"]
        if rights["reference"]==REVOKED_REFERENCE:
            require(rights["status"]=="restricted","Marqueur de révocation invalide")
            revoked=True
        if revoked:
            require(rights["status"] in ("unknown","restricted"),
                    "Historique de révocation réactivé")


def history(conn,aid):
    if not _exists(conn):
        return None
    row=conn.execute("SELECT * FROM studio_media_provenance WHERE asset_id=?",(ident(aid),)).fetchone()
    if row is None:
        return None
    versions=[{"version":v["version"],"license":license_document(json.loads(v["document"])),"created":v["created"]}
              for v in conn.execute("SELECT * FROM studio_license_versions WHERE asset_id=? ORDER BY version",(aid,))]
    require(bool(versions) and len(versions)<=MAX_VERSIONS and
            all(v["version"]==i for i,v in enumerate(versions,1)) and
            versions[-1]["license"]==asset_license(conn,aid),"Historique de licence incohérent")
    _validate_revocation_history(versions)
    return {"asset_id":aid,"source":validate_source(json.loads(row["source"])),"created":row["created"],"versions":versions}


def version(conn,aid):
    record=history(conn,aid)
    return record["versions"][-1]["version"] if record else None


def attach(conn,aid,source):
    source=validate_source(source)
    ensure(conn)
    row=conn.execute("SELECT sha256,kind FROM studio_assets WHERE id=?",(ident(aid),)).fetchone()
    require(row is not None and row["sha256"]==source["sha256"] and row["kind"]=="image","Provenance incohérente")
    existing=history(conn,aid)
    if existing is not None:
        if existing["source"]!=source:
            raise Conflict("Provenance précédente différente : aucune réattribution silencieuse")
        return existing
    # La déduplication du blob ne vaut pas une attribution de droits source.
    require(asset_license(conn,aid)==EMPTY_LICENSE,"Licence locale préexistante : transfert refusé")
    require(conn.execute("SELECT COUNT(*) FROM studio_media_provenance").fetchone()[0]<LIMIT,"Limite de provenance")
    now=stamp()
    conn.execute("INSERT INTO studio_media_provenance VALUES(?,?,?)",(aid,_json(source),now))
    conn.execute("INSERT INTO studio_license_versions VALUES(?,1,?,?)",(aid,_json(asset_license(conn,aid)),now))
    return history(conn,aid)


def advance(conn,aid,value,current,expected_version=None):
    """Appelé AVANT écriture de la licence courante, dans la même transaction."""
    record=history(conn,aid)
    if record is None:
        require(expected_version is None,"Média sans provenance versionnée")
        return
    head=record["versions"][-1]["version"]
    if expected_version is not None and (type(expected_version) is not int or expected_version!=head):
        raise Conflict("Version de licence obsolète")
    if value["reference"]==REVOKED_REFERENCE:
        require(value["status"]=="restricted","Marqueur de révocation invalide")
    if any(v["license"]["reference"]==REVOKED_REFERENCE for v in record["versions"]):
        require(value["status"] in ("unknown","restricted"),"Source révoquée : nouvelle provenance propriétaire requise")
    if value==current:
        return
    require(head<MAX_VERSIONS,"Limite des versions de licence atteinte")
    conn.execute("INSERT INTO studio_license_versions VALUES(?,?,?,?)",(aid,head+1,_json(value),stamp()))


def snapshot(conn):
    if not _exists(conn):
        return []
    ids=[r[0] for r in conn.execute("SELECT asset_id FROM studio_media_provenance ORDER BY asset_id")]
    require(len(ids)<=LIMIT,"Provenance hors limites")
    return [history(conn,aid) for aid in ids]


def validate_records(records,assets):
    require(isinstance(records,list) and len(records)<=LIMIT,"Provenance invalide")
    seen=set()
    for record in records:
        fields(record,("asset_id","source","created","versions"))
        aid=ident(record["asset_id"]);source=validate_source(record["source"])
        require(aid in assets and aid not in seen and assets[aid]["kind"]=="image"
                and assets[aid]["sha256"]==source["sha256"],"Référence de provenance invalide")
        seen.add(aid);label(record["created"],100)
        versions=record["versions"]
        require(isinstance(versions,list) and 1<=len(versions)<=MAX_VERSIONS,"Versions de licence invalides")
        for i,v in enumerate(versions,1):
            fields(v,("version","license","created"))
            require(type(v["version"]) is int and v["version"]==i,"Version de licence incohérente")
            license_document(v["license"]);label(v["created"],100)
            if i>1:
                require(v["license"]!=versions[i-2]["license"],"Version de licence redondante")
        _validate_revocation_history(versions)
        require(versions[-1]["license"]==assets[aid]["license"],"Licence courante divergente")


def restore(conn,records):
    if not records:
        return
    ensure(conn)
    for r in records:
        conn.execute("INSERT INTO studio_media_provenance VALUES(?,?,?)",
                     (r["asset_id"],_json(r["source"]),r["created"]))
        for v in r["versions"]:
            conn.execute("INSERT INTO studio_license_versions VALUES(?,?,?,?)",
                         (r["asset_id"],v["version"],_json(v["license"]),v["created"]))
