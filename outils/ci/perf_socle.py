"""Mesures P3 reproductibles, version de référence P2 et mêmes fixtures.

Exécuter depuis la racine avec le checkout indépendant .p3-baseline.
Les durées sont descriptives ; seuls l'équivalence et le nombre de lectures
sont des critères CI déterministes. Aucun réseau ni moteur métier démarré.
"""
import importlib.util
import json
import os
import platform
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from ai_studio import server, missions
from ai_studio.api import pilotage
from ai_studio.config import load_config
from ai_studio.db import DB

BASELINE="7e714b45ac0c1a68dae3f1456f0faa60b060e40e"
ROOT=Path(__file__).resolve().parents[2]
FIXED=datetime(2026,1,15,12,tzinfo=timezone.utc)
OBJECTIVES=250
TASKS=20000
REPEATS=5


def baseline(module="server"):
    checkout=ROOT/".p3-baseline"
    actual=subprocess.check_output(["git","-C",str(checkout),"rev-parse","HEAD"],text=True).strip()
    if actual!=BASELINE:
        raise RuntimeError("Référence P3 inattendue.")
    spec=importlib.util.spec_from_file_location("ai_studio._p3_baseline_"+module,checkout/"ai_studio"/(module+".py"))
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def seed(db):
    stamp=FIXED.isoformat()
    db.conn.executemany("INSERT INTO objectives(text,status,created_at,last_review_at) VALUES (?,?,?,?)",
        ((f"Objectif fictif {i}","active" if i%2 else "paused",stamp,stamp) for i in range(OBJECTIVES)))
    statuses=("done","failed","pending","running","blocked")
    outcomes=("verified","rejected","partial",None)
    db.conn.executemany("INSERT INTO tasks(title,agent,objective_id,status,outcome,created_at,updated_at,result) "
                        "VALUES (?,?,?,?,?,?,?,?)",
        ((f"Tâche fictive {i}","data",1+i%OBJECTIVES if i%17 else None,statuses[i%5],
          outcomes[(i//5)%4],stamp,(FIXED-timedelta(days=(i//7)%40)).isoformat(),"fixture"*64)
         for i in range(TASKS)))
    db.conn.executemany("INSERT INTO costs(ts,day,month,agent,model,usd) VALUES (?,?,?,?,?,?)",
        ((t.isoformat(),t.date().isoformat(),t.strftime("%Y-%m"),"data","fixture",0.125)
         for t in (FIXED-timedelta(days=i) for i in range(40))))
    db.conn.commit()


def counted(db,fn):
    statements=[]
    db.conn.set_trace_callback(statements.append)
    try:
        result=fn()
    finally:
        db.conn.set_trace_callback(None)
    return result,len(statements)


def timed(fn):
    start=time.perf_counter_ns()
    fn()
    return (time.perf_counter_ns()-start)/1_000_000


def compare(db,before,after):
    a,old_count=counted(db,before)
    b,new_count=counted(db,after)
    if a!=b or not new_count<old_count:
        raise AssertionError("Équivalence ou réduction des lectures non démontrée.")
    old,new=[],[]
    # Alternance de l'ordre pour limiter l'effet du cache de pages SQLite.
    for i in range(REPEATS):
        if i%2:
            new.append(timed(after));old.append(timed(before))
        else:
            old.append(timed(before));new.append(timed(after))
    return {"equal":True,"sql_before":old_count,"sql_after":new_count,
            "before_ms":[round(x,3) for x in old],"after_ms":[round(x,3) for x in new],
            "median_before_ms":round(statistics.median(old),3),
            "median_after_ms":round(statistics.median(new),3)}


def main():
    old=baseline()
    old_missions=baseline("missions")
    for key in ("ANTHROPIC_API_KEY","OPENAI_API_KEY","BRAVE_API_KEY","STRIPE_SECRET_KEY"):
        os.environ.pop(key,None)
    with tempfile.TemporaryDirectory() as tmp:
        cfg=load_config(Path(tmp))
        db=DB(cfg.db_path)
        try:
            seed(db)
            changes=db.conn.total_changes
            with patch.object(old,"now",return_value=FIXED),patch.object(pilotage,"now",return_value=FIXED):
                results={"objectives":compare(db,lambda:old.objectives(cfg,db),lambda:server.objectives(cfg,db)),
                         "insights_7":compare(db,lambda:old.insights(cfg,db,7),lambda:server.insights(cfg,db,7)),
                         "insights_30":compare(db,lambda:old.insights(cfg,db,30),lambda:server.insights(cfg,db,30))}
            assert db.conn.total_changes==changes
            # Same large fixture plus representative historical sales and dual
            # links, several roles and costs, without altering first-lot measures.
            stamp=FIXED.isoformat()
            for i,name in enumerate(pilotage.ROLES):
                db.conn.execute("UPDATE tasks SET agent=? WHERE id % ? = ?",(name,len(pilotage.ROLES),i))
            db.conn.execute("INSERT INTO sales(id,created_at,recorded_at,amount,currency,livemode,stage) VALUES (?,?,?,?,?,?,?)",
                            ("fixture-order",stamp,stamp,1,"EUR",0,"a_livrer"))
            order=db.one("SELECT rowid FROM sales WHERE id='fixture-order'")[0]
            db.conn.execute("UPDATE tasks SET order_ref=? WHERE id%11=0",(order,))
            db.conn.commit()
            changes=db.conn.total_changes
            with patch.object(old,"now",return_value=FIXED),patch.object(pilotage,"now",return_value=FIXED), \
                 patch.object(old_missions,"now",return_value=FIXED),patch.object(missions,"now",return_value=FIXED), \
                 patch.object(old_missions,"iso",return_value=stamp),patch.object(missions,"iso",return_value=stamp):
                results["agents"]=compare(db,lambda:old.agents(cfg,db),lambda:server.agents(cfg,db))
                results["missions"]=compare(db,lambda:old_missions.missions(db),lambda:missions.missions(db))
                results["missions_order"]=compare(db,lambda:old_missions.missions(db,order),lambda:missions.missions(db,order))
            assert db.conn.total_changes==changes
        finally:
            db.conn.close()
    report={"baseline":BASELINE,"python":sys.version.split()[0],"sqlite":sqlite3.sqlite_version,
            "platform":platform.system(),"fixture":{"objectives":OBJECTIVES,"tasks":TASKS,"repeats":REPEATS},
            "results":results}
    out=ROOT/"artifacts"/"ux-smoke"
    out.mkdir(parents=True,exist_ok=True)
    (out/"p3-sql-performance.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=True))


if __name__=="__main__":
    main()
