"""Read-only bounded views of pure offline simulation records."""
import hashlib
from .validation import require, identifier, integer
from .workflows import NotFound, Conflict
from .engine import Engine, TERMINAL

STATES=("queued","running","paused","succeeded","failed","cancelled")
STEP_STATES=("pending","succeeded","skipped","failed","cancelled")
PURE="""r.mode='simulation' AND r.fixture_approval=0 AND NOT EXISTS
    (SELECT 1 FROM automation_mock_contexts c WHERE c.run_id=r.id)"""
DIAGNOSTICS={
    "inactive_dependency":"Branche inactive ou dépendance ignorée.",
    "simulation_error":"Calcul fictif invalide ; examiner la définition. Aucun détail d'exception exposé.",
    "duration_limit":"Limite de durée active atteinte.",
    "run_failed":"Étape annulée après un échec.",
    "run_cancelled":"Étape annulée par le propriétaire.",
}

def visible(db,rid):
    require(identifier(rid),"invalid simulation id")
    row=db.execute("SELECT r.* FROM automation_runs r WHERE r.id=? AND "+PURE,(rid,)).fetchone()
    if row is None:
        raise NotFound(rid)
    return row

def overview(repo,state=None,workflow=None,offset=0):
    require(state is None or state in STATES,"invalid run state")
    require(workflow is None or identifier(workflow),"invalid workflow filter")
    require(integer(offset,0,1000000),"invalid offset")
    where=PURE
    args=[]
    if state is not None:
        where+=" AND r.state=?"
        args.append(state)
    if workflow is not None:
        where+=" AND r.workflow_id=?"
        args.append(workflow)
    with repo._transaction() as db:
        counts={k:0 for k in STATES}
        for row in db.execute("SELECT r.state,COUNT(*) n FROM automation_runs r WHERE "+where+" GROUP BY r.state",args):
            counts[row["state"]]=row["n"]
        steps={k:0 for k in STEP_STATES}
        for row in db.execute("SELECT s.state,COUNT(*) n FROM automation_steps s JOIN automation_runs r ON r.id=s.run_id WHERE "+where+" GROUP BY s.state",args):
            steps[row["state"]]=row["n"]
        rows=db.execute("""SELECT r.id,r.workflow_id,r.version,r.state,r.created_at,r.updated_at,r.elapsed_ms,
            (SELECT COUNT(*) FROM automation_steps s WHERE s.run_id=r.id AND s.state!='pending') completed,
            (SELECT COUNT(*) FROM automation_steps s WHERE s.run_id=r.id) total
            FROM automation_runs r WHERE """+where+" ORDER BY r.created_at DESC,r.id LIMIT 51 OFFSET ?",args+[offset]).fetchall()
        items=[]
        for row in rows[:50]:
            item=dict(row)
            rev=repo._revision(db,row["workflow_id"],row["version"])
            item["name"]=rev["document"]["name"]
            items.append(item)
        return {"items":items,"next_offset":offset+50 if len(rows)>50 else None,
                "counts":counts,"steps":steps,"total":sum(counts.values()),"real_cost_microusd":0}

def timeline(repo,rid,after=0):
    require(integer(after,0,2**63-1),"invalid event cursor")
    with repo._transaction() as db:
        visible(db,rid)
        rows=db.execute("""SELECT seq,kind,node_id,state,reason,at FROM automation_run_events
            WHERE run_id=? AND seq>? ORDER BY seq LIMIT 51""",(rid,after)).fetchall()
        items=[]
        for row in rows[:50]:
            event=dict(row)
            event["seq"]=str(event["seq"])
            event["diagnostic"]=DIAGNOSTICS.get(event["reason"])
            items.append(event)
        return {"items":items,"next_after":items[-1]["seq"] if len(rows)>50 else None}

def compare(repo,left,right):
    require(identifier(left) and identifier(right) and left!=right,"two distinct run ids required")
    with repo._transaction() as db:
        a,b=visible(db,left),visible(db,right)
        if a["workflow_id"]!=b["workflow_id"] or a["state"] not in TERMINAL or b["state"] not in TERMINAL:
            raise Conflict("compare terminal simulations of the same workflow")
        def summary(run):
            revision=repo._revision(db,run["workflow_id"],run["version"])
            if revision["digest"]!=run["version_digest"]:
                raise RuntimeError("run version integrity failure")
            nodes={n["id"]:n for n in revision["document"]["nodes"]}
            result={}
            for row in Engine._steps(db,run["id"]):
                raw=row["output"]
                result[row["node_id"]]={"type":nodes[row["node_id"]]["type"],"state":row["state"],
                    "reason":row["reason"],"output_digest":hashlib.sha256(raw).hexdigest() if raw is not None else None}
            return result
        A,B=summary(a),summary(b)
        items=[{"node_id":nid,"left":A.get(nid),"right":B.get(nid),"changed":A.get(nid)!=B.get(nid)}
               for nid in sorted(set(A)|set(B))]
        return {"left":{"id":left,"version":a["version"],"state":a["state"],"elapsed_ms":a["elapsed_ms"]},
                "right":{"id":right,"version":b["version"],"state":b["state"],"elapsed_ms":b["elapsed_ms"]},
                "items":items,"changed":sum(x["changed"] for x in items),"real_cost_microusd":0}
