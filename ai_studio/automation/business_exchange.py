"""Closed offline contract rehearsals. No import of business services, no transport or money."""
import hashlib
import re
from types import MappingProxyType
from .validation import canonical, parse, fields, require, identifier, integer
from .workflows import Repository, Conflict, NotFound, now
from .supervision import visible
from .simulation import validate_output

# Explicit action -> compatible block; no dynamic handlers from data.
ACTIONS=MappingProxyType({
    "core.mission": "agent.task",
    "core.deliverable": "internal.deliverable",
    "studio.render": "studio.render",
    "cloud.generate": "cloud.generate",
    "commerce.dossier": "agent.task",
    "studio.media_reference": "cloud.generate",
})
REFS=MappingProxyType({
    "core.mission":"mission", "core.deliverable":"deliverable",
    "studio.render":"media", "cloud.generate":"media",
    "commerce.dossier":"dossier", "studio.media_reference":"media_reference",
})
def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def hex_digest(value):
    return type(value) is str and re.fullmatch(r"[0-9a-f]{64}",value) is not None

def request_bytes(req):
    fields(req,"schema_version mode run_id node_id action source_id")
    require(integer(req["schema_version"],1,1),"unsupported exchange version")
    if type(req["mode"]) is not str or req["mode"]!="simulation":
        raise PermissionError("only fictional exchange")
    require(identifier(req["run_id"]) and identifier(req["node_id"]),"invalid exchange identity")
    require(type(req["action"]) is str and req["action"] in ACTIONS,"unknown exchange action")
    require(hex_digest(req["source_id"]) if req["action"]=="studio.media_reference"
            else req["source_id"] is None,"invalid source receipt")
    return canonical(req)

def contract_catalogue():
    return [{"action":a,"block":b,"reference_kind":REFS[a],"schema_version":1,
             "source_required":a=="studio.media_reference"} for a,b in ACTIONS.items()]

def mock_adapter(action,node,identity,source):
    """Fixed fixture metadata, never a project, contact, mission or media in another module."""
    cfg=node["config"]
    if action=="studio.render" and cfg["project_id"]!="fixture_project":
        raise PermissionError("fictional project required")
    if action=="cloud.generate" and cfg["model_id"]!="fixture_video":
        raise PermissionError("fictional model required")
    if action=="commerce.dossier" and cfg["agent_id"] not in ("ventes","marketing","support"):
        raise PermissionError("fictional commercial role required")
    metadata={"kind":REFS[action],"id":"fixture_"+identity[:40],"exists_in_real_module":False}
    if action=="core.mission":
        metadata["agent_id"]=cfg["agent_id"]
    if action=="commerce.dossier":
        metadata["opposition"]="unknown"
        metadata["contact_permitted"]=False
    if action in ("studio.render","cloud.generate","studio.media_reference"):
        metadata["media_kind"]="video"
        metadata["verified_bytes"]=False
        metadata["license"]="unknown"
    if action=="studio.media_reference":
        metadata["source_receipt"]=source["id"]
        metadata["source_reference"]=source["reference"]["id"]
    return metadata

class BusinessExchange:
    def __init__(self,path):
        self.repo=Repository(path)

    def _context(self,db,req):
        run=visible(db,req["run_id"])
        if run["state"]!="succeeded":
            raise Conflict("completed pure simulation required")
        self.repo._head(db,run["workflow_id"])
        rev=self.repo._revision(db,run["workflow_id"],run["version"])
        if rev["digest"]!=run["version_digest"]:
            raise RuntimeError("exchange workflow integrity failure")
        node=next((n for n in rev["document"]["nodes"] if n["id"]==req["node_id"]),None)
        require(node is not None and node["type"]==ACTIONS[req["action"]],"incompatible exchange block")
        step=db.execute("SELECT state,output FROM automation_steps WHERE run_id=? AND node_id=?",
                        (run["id"],node["id"])).fetchone()
        if step is None or step["state"]!="succeeded" or step["output"] is None:
            raise Conflict("successful step required")
        raw=step["output"]
        output=parse(raw)
        validate_output(node,output)
        if canonical(output)!=raw:
            raise RuntimeError("exchange output integrity failure")
        return run,rev,node,digest(raw)

    def _result(self,db,req):
        run,rev,node,out_digest=self._context(db,req)
        identity=digest(canonical([run["id"],node["id"],req["action"]]))
        source=None
        if req["source_id"] is not None:
            source_row=db.execute("SELECT * FROM automation_business_exchanges WHERE id=?",
                                  (req["source_id"],)).fetchone()
            if source_row is None or (source_row["run_id"],source_row["node_id"],source_row["action"])!=(run["id"],node["id"],"cloud.generate"):
                raise NotFound("source fixture receipt")
            source=self._receipt(db,source_row)
        return {"schema_version":1,"id":identity,"mode":"simulation","state":"simulated",
                "action":req["action"],"run_id":run["id"],"node_id":node["id"],
                "workflow_id":run["workflow_id"],"version":run["version"],
                "workflow_digest":rev["digest"],"output_digest":out_digest,
                "reference":mock_adapter(req["action"],node,identity,source),
                "authorization":False,"external_effect":False,"real_cost_microusd":0}

    def _receipt(self,db,row):
        req,result=parse(row["request"]),parse(row["receipt"])
        if (request_bytes(req)!=row["request"] or canonical(result)!=row["receipt"] or
                digest(canonical([req,result]))!=row["digest"] or
                (req["run_id"],req["node_id"],req["action"])!=(row["run_id"],row["node_id"],row["action"]) or
                result["id"]!=row["id"] or result!=self._result(db,req)):
            raise RuntimeError("exchange receipt integrity failure")
        return dict(result,receipt_digest=row["digest"],created_at=row["created_at"])

    def submit(self,req):
        raw=request_bytes(req)
        req=parse(raw)
        with self.repo._transaction() as db:
            result=self._result(db,req)
            row=db.execute("SELECT * FROM automation_business_exchanges WHERE id=?",(result["id"],)).fetchone()
            if row:
                if row["request"]!=raw:
                    raise Conflict("exchange identity already bound")
                return self._receipt(db,row)
            db.execute("INSERT INTO automation_business_exchanges VALUES (?,?,?,?,?,?,?,?)",
                       (result["id"],req["run_id"],req["node_id"],req["action"],raw,canonical(result),
                        digest(canonical([req,result])),now()))
            return self._receipt(db,db.execute("SELECT * FROM automation_business_exchanges WHERE id=?",(result["id"],)).fetchone())

    def get(self,identity):
        require(hex_digest(identity),"invalid receipt id")
        with self.repo._transaction() as db:
            row=db.execute("SELECT * FROM automation_business_exchanges WHERE id=?",(identity,)).fetchone()
            if row is None:
                raise NotFound("receipt")
            return self._receipt(db,row)

    def list(self,run_id=None,offset=0):
        require(run_id is None or identifier(run_id),"invalid run filter")
        require(integer(offset,0,1000000),"invalid offset")
        with self.repo._transaction() as db:
            if run_id is not None:
                visible(db,run_id)
            where=" WHERE run_id=?" if run_id is not None else ""
            args=[run_id] if run_id is not None else []
            rows=db.execute("SELECT * FROM automation_business_exchanges"+where+
                            " ORDER BY created_at DESC,id LIMIT 51 OFFSET ?",args+[offset]).fetchall()
            return {"items":[self._receipt(db,row) for row in rows[:50]],
                    "next_offset":offset+50 if len(rows)>50 else None,"mode":"simulation"}
