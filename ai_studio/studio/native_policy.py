"""Précontrôle E1 hors ligne, sans création ni effacement de données.

Ce rapport est un contrat proposé au coordinateur, pas une autorisation de
capture. La barrière exclusive appartient exclusivement au socle.
"""
from contextlib import closing
import json
from pathlib import Path
from .models import require,ident,StudioError
from .security import checked
from .render.planner import plan
from .render.ffmpeg import validate_output

VERSION=1
TERMINAL={"succeeded","failed","cancelled","interrupted"}


def _inspect(cfg,root):
    from ..module_coordination import _open
    dbpath=root/"exports.sqlite3"
    exports=checked(root/"exports","dir")
    if not dbpath.exists():
        require(not exports.exists() or not any(exports.iterdir()),"Exports orphelins")
        return {"version":VERSION,"jobs":0,"results":0}
    with closing(_open(dbpath)) as jobs,closing(_open(root/"projects.sqlite3")) as projects:
        jobs.row_factory=projects.row_factory=__import__("sqlite3").Row
        require(jobs.execute("PRAGMA user_version").fetchone()[0]==1
                and jobs.execute("PRAGMA integrity_check").fetchone()[0]=="ok","File E1 incohérente")
        rows=jobs.execute("SELECT * FROM export_jobs").fetchall()
        assets={a["id"]:dict(a) for a in projects.execute("SELECT * FROM studio_assets")}
        known=set();results=0
        for row in rows:
            jid=ident(row["id"]);known.add(jid)
            require(row["status"] in TERMINAL,"Export non terminal")
            require(row["finished"] is not None,"Export terminal sans date")
            rev=projects.execute("SELECT document FROM studio_revisions WHERE project_id=? AND revision=?",
                                 (row["project_id"],row["revision"])).fetchone()
            require(rev is not None,"Révision d'export absente")
            expected=plan(json.loads(rev[0]),assets,row["profile"])
            stored=json.loads(row["plan"])
            versions=stored.pop("license_versions",{})
            require(stored==expected and isinstance(versions,dict),"Plan E1 divergent")
            # Les résultats terminaux restent des preuves historiques. Ne pas
            # exiger que leurs anciennes licences soient encore utilisables.
            from .provenance import history
            from .templates.models import ALLOWED_LICENSES
            used={c["asset_id"] for c in expected["clips"] if c["asset_id"] is not None}
            for aid,v in versions.items():
                require(aid in used and type(v) is int and v>0,"Version E1 invalide")
                record=history(projects,aid)
                require(record is not None and v<=len(record["versions"])
                        and record["versions"][v-1]["license"]["status"] in ALLOWED_LICENSES,
                        "Preuve historique E1 absente")
            folder=checked(exports/jid,"dir")
            if folder.exists():
                for path in folder.iterdir():
                    checked(path,"file")
                    require(path.name in ("progress.txt","errors.txt","result.mp4") and path.is_file()
                            and path.stat().st_nlink==1,"Résidu E1 non couvert")
                    if path.suffix==".txt":
                        require(path.stat().st_size<=4*1024*1024,"Journal E1 hors quota")
            if row["status"]=="succeeded":
                require(row["progress"]==100 and row["result"] is not None,"Résultat E1 incohérent")
                result=validate_output(cfg,expected,folder/"result.mp4")
                result["filename"]=jid+"/result.mp4"
                require(json.loads(row["result"])==result,"Résultat E1 divergent")
                results+=1
            else:
                require(row["result"] is None and not (folder/"result.mp4").exists(),"Résultat non publié incohérent")
        if exports.exists():
            require(all(p.name in known for p in exports.iterdir()),"Dossier E1 orphelin")
    return {"version":VERSION,"jobs":len(rows),"results":results}


def inspect_exports(cfg):
    """Appel propriétaire hors ligne, sous la vraie barrière exclusive P0."""
    from ..process_lock import acquire,journal_path
    from ..module_coordination import _open
    from ..module_witness import check
    root=checked(Path(cfg.data_dir)/"studio-arrangement","dir")
    require(root.is_dir(),"Store Studio absent")
    with acquire(cfg.db_path,exclusive=True):
        require(not journal_path(cfg.db_path).exists(),"Restauration interrompue")
        with closing(_open(Path(cfg.db_path))) as db:
            check(cfg.db_path,db)
        return _inspect(cfg,root)
