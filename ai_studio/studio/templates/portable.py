"""Archive G2 : catalogue intégral ou un template (toutes ses versions)."""
import copy
import json

from ..models import fields, ident, integer, label, require, Missing
from ..repository import uid
from .models import MAX_TEMPLATES, MAX_VERSIONS, category, freeze
from .repository import ensure_schema

MAX_PAYLOAD=512*1024
MAX_CATALOG=48*1024*1024
ROW_KEYS=("template_id","version","name","category","source_project","source_revision","payload","created")


def canonical(value):
    return json.dumps(value,ensure_ascii=True,allow_nan=False,separators=(",",":"),sort_keys=True)


def strict_json(raw):
    def unique(pairs):
        obj={}
        for key,value in pairs:
            require(key not in obj,"Clé JSON dupliquée")
            obj[key]=value
        return obj
    try:
        return json.loads(raw,object_pairs_hook=unique)
    except (ValueError,TypeError,RecursionError) as exc:
        from ..models import StudioError
        if isinstance(exc,StudioError):
            raise
        raise StudioError("JSON d’archive invalide") from None


def snapshot(conn,tid=None):
    tables={r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('studio_templates','studio_template_versions')")}
    if not tables:
        if tid is not None:
            raise Missing("Template introuvable")
        return []
    require(len(tables)==2,"Catalogue incomplet")
    if tid is None:
        heads=conn.execute("SELECT * FROM studio_templates ORDER BY id")
    else:
        heads=conn.execute("SELECT * FROM studio_templates WHERE id=?",(ident(tid),))
    result=[]
    size=0
    for head in heads:
        item=dict(head)
        item["versions"]=[]
        for row in conn.execute("SELECT * FROM studio_template_versions WHERE template_id=? ORDER BY version",(head["id"],)):
            row=dict(row)
            size+=len(row["payload"])
            require(size<=MAX_CATALOG,"Catalogue trop volumineux")
            item["versions"].append(row)
        result.append(item)
    if tid is not None and not result:
        raise Missing("Template introuvable")
    return result


def validate_catalog(catalog,assets):
    require(isinstance(catalog,list) and len(catalog)<=MAX_TEMPLATES,"Catalogue de templates invalide")
    seen=set()
    used=set()
    total=0
    for item in catalog:
        fields(item,("id","head","created","versions"))
        tid=ident(item["id"])
        require(tid not in seen,"Template dupliqué")
        seen.add(tid)
        label(item["created"],100)
        head=integer(item["head"],1,MAX_VERSIONS)
        require(isinstance(item["versions"],list) and len(item["versions"])==head,"Historique de template incomplet")
        for n,row in enumerate(item["versions"],1):
            fields(row,ROW_KEYS)
            require(row["template_id"]==tid and type(row["version"]) is int and row["version"]==n,"Version de template incohérente")
            label(row["name"]);category(row["category"]);label(row["created"],100)
            # Provenance informative, pas une référence active vers un projet local.
            ident(row["source_project"]);integer(row["source_revision"],1,2**63-2)
            raw=row["payload"]
            require(isinstance(raw,str) and len(raw)<=MAX_PAYLOAD,"Version de template hors limites")
            total+=len(raw)
            require(total<=MAX_CATALOG,"Catalogue trop volumineux")
            payload=strict_json(raw)
            fields(payload,("schema","document","media","parameters"))
            rebuilt=freeze(payload["document"],assets)
            # Comparaison canonique typée, y compris valeurs, clés, ordre des paramètres et empreintes.
            require(canonical(payload)==canonical(rebuilt),"Contrat de template incohérent")
            used.update(rebuilt["media"])
    return used


def restore_catalog(conn,catalog):
    if not catalog:
        return
    ensure_schema(conn)
    for item in catalog:
        conn.execute("INSERT INTO studio_templates VALUES(?,?,?)",(item["id"],item["head"],item["created"]))
        for row in item["versions"]:
            conn.execute("INSERT INTO studio_template_versions VALUES(?,?,?,?,?,?,?,?)",tuple(row[k] for k in ROW_KEYS))


def import_catalog(conn,item,mapping,assets):
    ensure_schema(conn)
    require(conn.execute("SELECT COUNT(*) FROM studio_templates").fetchone()[0]<MAX_TEMPLATES,"Catalogue plein")
    clone=copy.deepcopy(item)
    tid=uid()
    clone["id"]=tid
    for row in clone["versions"]:
        row["template_id"]=tid
        doc=strict_json(row["payload"])["document"]
        doc["asset_ids"]=[mapping[a] for a in doc["asset_ids"]]
        for t in doc["tracks"]:
            for c in t["clips"]:
                if c["asset_id"] is not None:
                    c["asset_id"]=mapping[c["asset_id"]]
        # Les clés media_* et noms de médias sont reconstruits à partir du catalogue local.
        row["payload"]=canonical(freeze(doc,assets))
    validate_catalog([clone],assets)
    restore_catalog(conn,[clone])
    return tid
