"""08D : déclarations de droits, garde de provenance et bilan avant diffusion."""
import re

from .models import ident, integer, label, require, validate, Conflict, Missing
from .repository import asset_license, license_document
from .provenance import history, is_creative, REVOKED_REFERENCE
from .templates.models import ALLOWED_LICENSES


def _detail(conn,aid):
    row=conn.execute("SELECT id,filename FROM studio_assets WHERE id=?",(ident(aid),)).fetchone()
    if row is None:
        raise Missing("Média introuvable")
    record=history(conn,aid)
    creative=bool(record and is_creative(record["source"]))
    revoked=bool(record and any(v["license"]["reference"]==REVOKED_REFERENCE for v in record["versions"]))
    license=asset_license(conn,aid)
    # Le marqueur interne n'est pas une référence que le dialogue peut créer.
    revoked=revoked or license["reference"]==REVOKED_REFERENCE
    return {"schema":1,"id":aid,"filename":label(row["filename"],255),"license":license,
            "version":record["versions"][-1]["version"] if record else None,
            "creative_reserved":creative,"revoked":revoked}


def detail(store,aid):
    with store.transaction() as conn:
        return _detail(conn,aid)


def update(store,aid,document,expected,expected_version):
    value=license_document(document)
    expected=license_document(expected)
    if expected_version is not None:
        integer(expected_version,1,100)
    require(value["reference"]!=REVOKED_REFERENCE,"Référence interne réservée")
    with store.transaction(True) as conn:
        before=_detail(conn,aid)
        if before["version"]!=expected_version or before["license"]!=expected:
            raise Conflict("Licence modifiée : recharge la médiathèque")
        require(not before["creative_reserved"] and not before["revoked"],"Provenance réservée ou révoquée : lecture seule")
        if value!=before["license"]:
            store._set_license(conn,aid,value,expected,expected_version=expected_version)
        return _detail(conn,aid)


def project_report(store,pid,revision):
    require(isinstance(revision,str) and re.fullmatch(r"[1-9][0-9]{0,18}",revision),"Révision invalide")
    expected=integer(int(revision),1,2**63-1)
    with store.transaction() as conn:
        current=store.current(conn,ident(pid))
        if current["revision"]!=expected:
            raise Conflict("Projet modifié : recharge la révision")
        doc=current["document"]
        validate(doc,store.assets(conn))
        # Tous les médias placés, même masqués/muets : bilan conservateur,
        # pas le plan d'un export précis ni une autorisation de publier.
        used=sorted({c["asset_id"] for t in doc["tracks"] for c in t["clips"] if c["asset_id"] is not None})
        items=[]
        for aid in used:
            row=_detail(conn,aid)
            status=row["license"]["status"]
            items.append({"id":aid,"filename":row["filename"],"status":status,
                          "creative_reserved":row["creative_reserved"],"revoked":row["revoked"],
                          "declared":status in ALLOWED_LICENSES and not row["creative_reserved"] and not row["revoked"]})
        return {"schema":1,"id":pid,"revision":expected,"assets":items,
                "all_declared":bool(items) and all(a["declared"] for a in items)}
