"""Closed connector contract rehearsal using existing offline business receipts."""
from types import MappingProxyType
from dataclasses import dataclass
from .validation import canonical, parse, fields, require, integer
from .design import sha, is_digest
from .library import simulation
from .business_exchange import BusinessExchange
from .workflows import NotFound, Conflict, now

@dataclass(frozen=True)
class Contract:
    action: str
    source_action: str
    result_kind: str
    permission: str
    risk: str

CATALOGUE=MappingProxyType({
    "fixture.mail":Contract("preview_draft","commerce.dossier","mail_draft","notification.prepare","No recipient, contact or send."),
    "fixture.drive":Contract("preview_archive","core.deliverable","document_reference","deliverable.prepare","No file read or upload."),
    "fixture.github":Contract("preview_issue","core.mission","issue_draft","agent.request","No repository access or issue creation."),
    "fixture.media":Contract("preview_catalogue","studio.media_reference","media_reference","studio.render.request","No verified media bytes or publication."),
})

def catalogue():
    return {"schema_version":1,"mode":"simulation","connectors":[
        {"id":name,"contract_version":1,"action":c.action,"source_action":c.source_action,
         "capabilities":[c.action],"required_permissions":[c.permission],
         "inputs":{"source_id":"immutable business receipt SHA256"},
         "outputs":{"reference":c.result_kind,"authorization":"false","external_effect":"false"},
         "authentication":"none_fixture","real_cost_microusd":0,
         "rate_limit":"one immutable receipt per source and connector",
         "risk":c.risk,"validation":"explicit owner preview confirmation, matching source receipt",
         "enabled":False} for name,c in CATALOGUE.items()]}

def request_bytes(req):
    fields(req,"schema_version contract_version mode connector action source_id confirmed")
    simulation(req["mode"])
    if req["confirmed"] is not True:
        raise PermissionError("explicit fictional connector confirmation required")
    require(integer(req["schema_version"],1,1) and integer(req["contract_version"],1,1),
            "unsupported connector version")
    require(type(req["connector"]) is str and req["connector"] in CATALOGUE,"unknown connector")
    require(type(req["action"]) is str and req["action"]==CATALOGUE[req["connector"]].action,
            "unknown connector action")
    require(is_digest(req["source_id"]),"invalid source receipt")
    return canonical(req)

def adapt(contract,source,identity):
    """Fixed metadata only; never forwards the contents of the source."""
    return {"kind":contract.result_kind,"id":"fixture_"+identity[:40],
            "source_reference":source["reference"]["id"],
            "exists_in_real_module":False,"verified_bytes":False,
            "contact_permitted":False}

class Connectors:
    def __init__(self,path):
        self.business=BusinessExchange(path)
        self.repo=self.business.repo

    def _result(self,db,req):
        contract=CATALOGUE[req["connector"]]
        row=db.execute("SELECT * FROM automation_business_exchanges WHERE id=?",(req["source_id"],)).fetchone()
        if row is None or row["action"]!=contract.source_action:
            raise NotFound("compatible fictional source")
        source=self.business._receipt(db,row)
        identity=sha(canonical([req["source_id"],req["connector"],req["contract_version"],req["action"]]))
        return {"schema_version":1,"contract_version":1,"id":identity,"mode":"simulation",
                "state":"simulated","connector":req["connector"],"action":req["action"],
                "source_id":source["id"],"source_digest":source["receipt_digest"],
                "run_id":source["run_id"],"node_id":source["node_id"],
                "workflow_id":source["workflow_id"],"version":source["version"],
                "reference":adapt(contract,source,identity),
                "authorization":False,"external_effect":False,"real_cost_microusd":0}

    def _receipt(self,db,row):
        request,result=parse(row["request"]),parse(row["result"])
        if (request_bytes(request)!=row["request"] or canonical(result)!=row["result"]
                or sha(canonical([request,result]))!=row["digest"]
                or (request["source_id"],request["connector"])!=(row["source_id"],row["connector"])
                or result["id"]!=row["id"] or self._result(db,request)!=result):
            raise RuntimeError("connector receipt integrity failure")
        return dict(result,receipt_digest=row["digest"],created_at=row["created_at"])

    def submit(self,req):
        raw=request_bytes(req)
        req=parse(raw)
        with self.repo._transaction() as db:
            result=self._result(db,req)
            row=db.execute("SELECT * FROM automation_connector_receipts WHERE id=?",(result["id"],)).fetchone()
            if row:
                if row["request"]!=raw:
                    raise Conflict("connector receipt already bound")
                return self._receipt(db,row)
            db.execute("INSERT INTO automation_connector_receipts VALUES (?,?,?,?,?,?,?)",
                       (result["id"],req["source_id"],req["connector"],raw,canonical(result),
                        sha(canonical([req,result])),now()))
            return self._receipt(db,db.execute("SELECT * FROM automation_connector_receipts WHERE id=?",(result["id"],)).fetchone())

    def get(self,identity):
        require(is_digest(identity),"invalid connector receipt")
        with self.repo._transaction() as db:
            row=db.execute("SELECT * FROM automation_connector_receipts WHERE id=?",(identity,)).fetchone()
            if row is None:
                raise NotFound("connector receipt")
            return self._receipt(db,row)

    def list(self,offset=0):
        require(integer(offset,0,1000000),"invalid offset")
        with self.repo._transaction() as db:
            rows=db.execute("SELECT * FROM automation_connector_receipts ORDER BY created_at DESC,id LIMIT 51 OFFSET ?",(offset,)).fetchall()
            return {"items":[self._receipt(db,row) for row in rows[:50]],
                    "next_offset":offset+50 if len(rows)>50 else None,"mode":"simulation"}
