"""Pure mock governance helpers shared by the engine and rehearsal gateway."""
import hashlib
import time
from .registry import BLOCKS
from .validation import canonical, parse, fields, identifier, integer, require, MAX_MONEY

CAPABILITIES = frozenset(p for spec in BLOCKS.values() for p in spec.permissions)
ACTIONS = frozenset(kind for kind, _ in BLOCKS)
SCOPES = ("global","activity","team","agent","workflow","action")
LIMITS = ("max_step_microusd","max_run_microusd","max_day_microusd","max_month_microusd")

def stamp():
    return int(time.time())

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def context_bytes(scope):
    fields(scope, "actor activity team agent")
    require(all(identifier(v) for v in scope.values()), "invalid mock scope")
    return canonical(scope)

def mock_context(db, rid, *, raw=False):
    row = db.execute("SELECT scope FROM automation_mock_contexts WHERE run_id=?", (rid,)).fetchone()
    if row is None:
        return None
    data = parse(row["scope"])
    if context_bytes(data) != row["scope"]:
        raise RuntimeError("mock context integrity failure")
    return row["scope"] if raw else data

def policy_bytes(grants, limits):
    require(type(grants) is list and len(grants)<=500, "invalid mock grants")
    fields(limits, " ".join(LIMITS))
    require(all(integer(limits[k],0,MAX_MONEY) for k in LIMITS), "invalid mock limits")
    require([limits[k] for k in LIMITS] == sorted(limits.values()), "invalid mock budget hierarchy")
    entries = []
    for entry in grants:
        require(type(entry) is list and len(entry)==3 and all(type(v) is str for v in entry), "invalid grant")
        scope, subject, capability = entry
        require(scope in SCOPES and capability in CAPABILITIES, "unknown grant")
        require((scope=="action" and subject in ACTIONS) or
                (scope=="global" and subject=="local") or
                (scope not in ("action","global") and identifier(subject)), "invalid grant subject")
        entries.append(tuple(entry))
    require(len(entries)==len(set(entries)), "duplicate grants")
    return canonical({"grants":[list(x) for x in sorted(entries)],"limits":limits})

def capabilities(node):
    return BLOCKS[(node["type"],node["type_version"])].permissions

def allowed(policy, run, node, scope):
    grants = {tuple(x) for x in policy["grants"]}
    subjects = ("local",scope["activity"],scope["team"],scope["agent"],run["workflow_id"],node["type"])
    if not all((layer,subject,cap) in grants
               for cap in capabilities(node) for layer,subject in zip(SCOPES,subjects)):
        return False
    # Delegation additionally needs a grant for the actual target agent from the immutable node.
    if node["type"]=="agent.task":
        return ("agent",node["config"]["agent_id"],"agent.request") in grants
    return True

def binding(run, node, inputs, scope, directory_revision=None):
    result = {"run_id":run["id"],"workflow_id":run["workflow_id"],"version":run["version"],
            "version_digest":run["version_digest"],"node":node,"inputs":inputs,
            "scope":scope,"capabilities":list(capabilities(node)),"mode":"simulation"}
    if directory_revision is not None:
        result["directory_revision"]=directory_revision
    return result

def checked_payload(row):
    raw = row["payload"]
    if type(raw) is not bytes or digest(raw)!=row["digest"]:
        raise RuntimeError("mock operation integrity failure")
    data = parse(raw)
    fields(data,"binding maximum policy_revision expires_at")
    if (canonical(data)!=raw or data["maximum"]!=row["maximum"] or
        data["expires_at"]!=row["expires_at"] or data["binding"]["run_id"]!=row["run_id"] or
        data["binding"]["workflow_id"]!=row["workflow_id"] or data["binding"]["node"]["id"]!=row["node_id"]):
        raise RuntimeError("mock operation binding failure")
    return data

def gate_state(db, run, node, inputs, scope):
    if not capabilities(node):
        return None
    row = db.execute("SELECT * FROM automation_mock_operations WHERE run_id=? AND node_id=?",
                     (run["id"],node["id"])).fetchone()
    if row is None:
        return "awaiting_governance"
    exact=checked_payload(row)["binding"]
    if exact != binding(run,node,inputs,scope,exact.get("directory_revision")):
        raise RuntimeError("mock action does not match exact step")
    if row["state"] == "settled":
        return None
    return "governance_denied" if row["state"] in ("denied","released") else "awaiting_governance"

def transition(db, row, state, actor, *, approver=None, actual=None):
    now = stamp()
    approval = approver if approver is not None else row["approver"]
    approved_at = now if approver is not None else row["approved_at"]
    final_at = now if state in ("settled","released") else None
    result = db.execute("""UPDATE automation_mock_operations SET state=?,approver=?,approved_at=?,
        actual=?,updated_at=?,settled_at=? WHERE id=? AND state=?""",
        (state,approval,approved_at,actual,now,final_at,row["id"],row["state"]))
    if result.rowcount!=1:
        raise RuntimeError("mock transition conflict")
    db.execute("INSERT INTO automation_mock_events(operation_id,state,actor,at) VALUES (?,?,?,?)",
               (row["id"],state,actor,now))
    return state

def cancel_mock_operations(db,rid):
    for row in db.execute("SELECT * FROM automation_mock_operations WHERE run_id=?", (rid,)).fetchall():
        if row["state"] in ("awaiting","approved","reserved"):
            transition(db,row,"released","engine",actual=0)
        elif row["state"]=="submitting":
            transition(db,row,"uncertain","engine")
