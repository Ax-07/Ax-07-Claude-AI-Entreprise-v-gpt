"""08B.1 : projection paginée de la médiathèque commune, sans chemins."""
import re

from .models import integer, require, ident, Missing
from .native_projects import PAGE, MAX_OFFSET
from .repository import asset_with_license
from .provenance import history, is_creative


def catalog(store,offset="",locate=""):
    require(isinstance(offset,str) and (offset=="" or re.fullmatch(r"[0-9]{1,7}",offset)),
            "Page invalide")
    start=integer(int(offset or "0"),0,MAX_OFFSET)
    with store.transaction() as conn:
        if locate:
            aid=ident(locate)
            asset=conn.execute("SELECT id,created FROM studio_assets WHERE id=?",(aid,)).fetchone()
            if asset is None:
                raise Missing("Média introuvable")
            index=conn.execute("SELECT COUNT(*) FROM studio_assets WHERE created>? OR (created=? AND id<?)",
                                (asset["created"],asset["created"],aid)).fetchone()[0]
            start=integer(index//PAGE*PAGE,0,MAX_OFFSET)
        rows=conn.execute("SELECT * FROM studio_assets ORDER BY created DESC,id LIMIT ? OFFSET ?",
                          (PAGE+1,start)).fetchall()
        items=[]
        for row in rows[:PAGE]:
            a=asset_with_license(conn,row)
            record=history(conn,a["id"])
            items.append({k:a[k] for k in ("id","sha256","filename","size","kind","duration_ticks",
                                           "width","height","codec","created")} |
                         {"license_status":a["license"]["status"],
                          "creative_reserved":bool(record and is_creative(record["source"]))})
        return {"schema":1,"offset":start,"more":len(rows)>PAGE and start+PAGE<=MAX_OFFSET,
                "assets":items}
