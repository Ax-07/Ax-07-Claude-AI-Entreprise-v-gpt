"""Deterministic local design assistant. No model client, tool execution, or grant."""
import copy
import hashlib
import re
import unicodedata
from types import MappingProxyType
from .validation import canonical, parse, fields, require, identifier, integer, string, validate, MAX_BYTES
from .workflows import Repository, Conflict, NotFound, now

PROVIDER="fixture-design-v1"
INTENTS=MappingProxyType({
    "crée un workflow de recherche avec livrable":"research",
    "créer un workflow de recherche avec livrable":"research",
    "crée un workflow commercial":"commerce",
    "crée un workflow vidéo":"video",
    "crée un workflow de rapport financier":"finance",
    "ajoute un livrable":"add_deliverable",
    "ajoute une validation":"add_approval",
    "optimise la présentation du workflow":"layout",
})
EXPLANATIONS=MappingProxyType({
    "research":"Recherche fictive, livrable et étape de décision sans effet.",
    "commerce":"Préparation commerciale fictive, sans contact ni envoi.",
    "video":"Deux branches fictives de rendu et génération, sans transfert de média.",
    "finance":"Rapport financier fictif, sans lecture des comptes ni réservation.",
    "add_deliverable":"Ajoute une sortie documentaire à un seul bloc agent existant.",
    "add_approval":"Ajoute une étape de validation fictive sans accorder de droit.",
    "layout":"Réorganise uniquement les positions selon l'ordre topologique.",
})
LIMIT=MAX_BYTES+8192

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def is_digest(value):
    return type(value) is str and re.fullmatch(r"[0-9a-f]{64}",value) is not None

def interpret(text):
    require(string(text,500,1) and not any(unicodedata.category(c).startswith("C") for c in text),
            "invalid instruction")
    phrase=" ".join(unicodedata.normalize("NFC",text).casefold().strip().split(" "))
    phrase=" ".join(phrase.split())
    require(phrase in INTENTS,"instruction not supported by offline fixture")
    return INTENTS[phrase]

def catalogue():
    return {"provider":PROVIDER,"mode":"simulation","instructions":list(INTENTS),
            "authorization":False,"real_cost_microusd":0}

def _node(nid,kind,config,index):
    return {"id":nid,"type":kind,"type_version":1,"config":config,
            "position":{"x":50+(index%3)*220,"y":50+(index//3)*150}}

def _edge(a,out,b,inp):
    return {"from":a,"output":out,"to":b,"input":inp}

def _new(intent):
    doc={"schema_version":1,"name":"Conception fictive — "+intent,"description":"",
         "autonomy":1,"enabled":False,"nodes":[_node("start","trigger.manual",{},0)],"edges":[],
         "budget":{"currency":"USD","max_run_microusd":0,"max_day_microusd":0,
                   "max_month_microusd":0,"max_step_microusd":0},
         "limits":{"max_steps":50,"max_iterations":0,"max_parallel_steps":1,
                   "max_duration_seconds":300,"max_retries":0}}
    if intent=="video":
        doc["nodes"] += [_node("render","studio.render",{"project_id":"fixture_project"},1),
                         _node("cloud","cloud.generate",{"model_id":"fixture_video","prompt":"Vidéo fictive"},2)]
        doc["edges"] += [_edge("start","event",n,"trigger") for n in ("render","cloud")]
    else:
        agent,task={"research":("recherche","Préparer une synthèse fictive"),
                    "commerce":("ventes","Préparer un dossier fictif sans contacter"),
                    "finance":("finance","Préparer un rapport fictif sans lire les comptes")}[intent]
        doc["nodes"] += [_node("task","agent.task",{"agent_id":agent,"instruction":task},1),
                         _node("deliver","internal.deliverable",{"title":"Livrable fictif"},2),
                         _node("review","control.approval",{"action":"accept_draft"},3)]
        doc["edges"] += [_edge("start","event","task","trigger"),
                         _edge("task","result","deliver","document"),
                         _edge("task","result","review","document")]
    return doc

def _edit(intent,before):
    doc=copy.deepcopy(before)
    if intent=="layout":
        order,_=validate(doc)
        positions={nid:{"x":50,"y":50+150*i} for i,nid in enumerate(order)}
        for node in doc["nodes"]:
            node["position"]=positions[node["id"]]
    else:
        agents=[n for n in doc["nodes"] if n["type"]=="agent.task"]
        require(len(agents)==1,"one unambiguous agent block required")
        kind,config=("internal.deliverable",{"title":"Livrable fictif"}) if intent=="add_deliverable" else (
            "control.approval",{"action":"accept_draft"})
        source=agents[0]["id"]
        existing={n["id"]:n for n in doc["nodes"]}
        require(not any(e["from"]==source and existing[e["to"]]["type"]==kind for e in doc["edges"]),
                "equivalent block already present")
        nid=next(("design_"+str(i) for i in range(1,51) if "design_"+str(i) not in existing),None)
        require(nid is not None,"node capacity")
        doc["nodes"].append(_node(nid,kind,config,len(doc["nodes"])))
        doc["edges"].append(_edge(source,"result",nid,"document"))
    return doc

def generate_json(intent,before):
    """Fixed provider output: only JSON, no user text in executable fields."""
    require(intent in EXPLANATIONS,"unknown intent")
    creating=intent in ("research","commerce","video","finance")
    require((before is None)==creating,"instruction incompatible with selected target")
    return canonical(_new(intent) if creating else _edit(intent,before))

def candidate(intent,before):
    raw=generate_json(intent,copy.deepcopy(before))
    doc=parse(raw)
    validate(doc)
    require(canonical(doc)==raw,"provider output is not canonical")
    if before is None:
        require(doc["autonomy"]==1 and all(v==0 for k,v in doc["budget"].items() if k!="currency"),
                "fictional provider cannot increase autonomy or budget")
    else:
        require(all(doc[k]==before[k] for k in ("enabled","budget","limits","autonomy")),
                "protected fields cannot change")
    # Second independent boundary: only the exact fixed transformation is allowed.
    expected=_new(intent) if before is None else _edit(intent,before)
    require(doc==expected,"provider output does not match allowed transformation")
    return doc

def comparison(before,after):
    a={n["id"]:n for n in before["nodes"]} if before else {}
    b={n["id"]:n for n in after["nodes"]}
    before_edges={canonical(e) for e in before["edges"]} if before else set()
    after_edges={canonical(e) for e in after["edges"]}
    old_permissions=set(validate(before)[1]) if before else set()
    permissions=set(validate(after)[1])
    return {"added_nodes":sorted(b.keys()-a.keys()),"removed_nodes":sorted(a.keys()-b.keys()),
            "changed_nodes":sorted(k for k in a.keys()&b.keys() if a[k]!=b[k]),
            "added_edges":[parse(e) for e in sorted(after_edges-before_edges)],
            "removed_edges":[parse(e) for e in sorted(before_edges-after_edges)],
            "required_permissions":sorted(permissions),"added_permissions":sorted(permissions-old_permissions),
            "removed_permissions":sorted(old_permissions-permissions),
            "changed_fields":sorted(k for k in after if k not in ("nodes","edges") and
                                    (before is None or before[k]!=after[k])),
            "authorization":False,"real_cost_microusd":0}

def _request(req):
    fields(req,"schema_version mode series_id expected_revision workflow_id expected_version instruction")
    require(integer(req["schema_version"],1,1),"unsupported design version")
    if type(req["mode"]) is not str or req["mode"]!="simulation":
        raise PermissionError("offline design only")
    require(identifier(req["series_id"]) and integer(req["expected_revision"],0,2**53-2),"invalid proposal identity")
    wid,ver=req["workflow_id"],req["expected_version"]
    require((wid is None and ver is None) or (identifier(wid) and integer(ver,1,2**53-2)),
            "invalid workflow target")
    intent=interpret(req["instruction"])
    return {"schema_version":1,"mode":"simulation","series_id":req["series_id"],
            "expected_revision":req["expected_revision"],"workflow_id":wid,"expected_version":ver,
            "intent":intent,"instruction_digest":sha(req["instruction"].encode("utf-8"))}

class Design:
    def __init__(self,path):
        self.repo=Repository(path)

    @staticmethod
    def _head(db,sid):
        require(identifier(sid),"invalid series")
        head,count=db.execute("SELECT COALESCE(MAX(revision),0),COUNT(*) FROM automation_design_proposals WHERE series_id=?",(sid,)).fetchone()
        if head!=count:
            raise RuntimeError("proposal history integrity failure")
        return head

    def _base(self,db,request,*,current=False):
        wid,ver=request["workflow_id"],request["expected_version"]
        if wid is None:
            return None,None
        head=self.repo._head(db,wid)
        if current and head["head"]!=ver:
            raise Conflict("stale workflow target")
        base=self.repo._revision(db,wid,ver)
        return base["document"],base["digest"]

    def _payload(self,db,request):
        before,base_digest=self._base(db,request)
        return {"schema_version":1,"provider":PROVIDER,"base_digest":base_digest,
                "after":candidate(request["intent"],before)}

    def _read(self,db,row):
        request,payload=parse(row["request"]),parse(row["proposal"],max_bytes=LIMIT)
        fields(request,"schema_version mode series_id expected_revision workflow_id expected_version intent instruction_digest")
        if (request["series_id"]!=row["series_id"] or request["expected_revision"]!=row["revision"]-1 or
                not integer(request["schema_version"],1,1) or request["mode"]!="simulation" or
                not is_digest(request["instruction_digest"]) or canonical(request)!=row["request"] or
                canonical(payload,max_bytes=LIMIT)!=row["proposal"] or
                sha(canonical([request,payload],max_bytes=LIMIT))!=row["digest"] or payload!=self._payload(db,request)):
            raise RuntimeError("proposal integrity failure")
        before,_=self._base(db,request)
        head=self._head(db,row["series_id"])
        decision=db.execute("SELECT * FROM automation_design_decisions WHERE series_id=?",(row["series_id"],)).fetchone()
        state="superseded" if row["revision"]!=head else "pending"
        if decision and decision["revision"]==row["revision"]:
            self._check_decision(db,decision,row,payload,request)
            state="accepted" if decision["decision"]=="accept" else "rejected"
        return {"series_id":row["series_id"],"revision":row["revision"],"head":head,
                "digest":row["digest"],"created_at":row["created_at"],"state":state,
                "provider":PROVIDER,"schema_version":1,"mode":"simulation","intent":request["intent"],
                "workflow_id":request["workflow_id"],"expected_version":request["expected_version"],
                "base_digest":payload["base_digest"],"before":before,"after":payload["after"],
                "comparison":comparison(before,payload["after"]),
                "explanation":EXPLANATIONS[request["intent"]],
                "recommendations":["Examiner les permissions déclarées et les actions sensibles.",
                                   "Tester le brouillon désactivé dans le simulateur après sauvegarde."],
                "authorization":False,"execution_authorized":False,"real_cost_microusd":0}

    def _row(self,db,sid,revision):
        head=self._head(db,sid)
        if not head:
            raise NotFound("proposal series")
        require(integer(revision,1,2**53-1),"invalid proposal revision")
        row=db.execute("SELECT * FROM automation_design_proposals WHERE series_id=? AND revision=?",(sid,revision)).fetchone()
        if row is None:
            raise NotFound("proposal")
        return row

    def propose(self,req):
        request=_request(req)
        raw=canonical(request)
        sid,revision=request["series_id"],request["expected_revision"]+1
        with self.repo._transaction() as db:
            head=self._head(db,sid)
            existing=db.execute("SELECT * FROM automation_design_proposals WHERE series_id=? AND revision=?",(sid,revision)).fetchone()
            if existing is not None:
                if existing["request"]!=raw:
                    raise Conflict("proposal revision already bound")
                return self._read(db,existing)
            if revision!=head+1 or db.execute("SELECT 1 FROM automation_design_decisions WHERE series_id=?",(sid,)).fetchone():
                raise Conflict("stale or decided proposal series")
            if head:
                previous=parse(self._row(db,sid,head)["request"])
                if (previous["workflow_id"],previous["expected_version"])!=(request["workflow_id"],request["expected_version"]):
                    raise Conflict("series target is immutable")
                self._read(db,self._row(db,sid,head))
            self._base(db,request,current=True)
            payload=self._payload(db,request)
            packed=canonical(payload,max_bytes=LIMIT)
            fingerprint=sha(canonical([request,payload],max_bytes=LIMIT))
            db.execute("INSERT INTO automation_design_proposals VALUES (?,?,?,?,?,?)",
                       (sid,revision,raw,packed,fingerprint,now()))
            return self._read(db,self._row(db,sid,revision))

    def get(self,sid,revision):
        with self.repo._transaction() as db:
            return self._read(db,self._row(db,sid,revision))

    def list(self,offset=0):
        require(integer(offset,0,1000000),"invalid offset")
        with self.repo._transaction() as db:
            rows=db.execute("SELECT * FROM automation_design_proposals ORDER BY created_at DESC,series_id,revision DESC LIMIT 51 OFFSET ?",(offset,)).fetchall()
            keys=("series_id","revision","head","digest","created_at","state","intent","workflow_id","expected_version")
            return {"items":[{k:v[k] for k in keys} for v in (self._read(db,r) for r in rows[:50])],
                    "next_offset":offset+50 if len(rows)>50 else None,"mode":"simulation"}

    def _check_decision(self,db,decision,row,payload,request):
        if (decision["proposal_digest"]!=row["digest"] or decision["revision"]!=row["revision"]
                or self._head(db,row["series_id"])!=row["revision"]):
            raise RuntimeError("decision integrity failure")
        if decision["decision"]=="accept":
            wid,version=decision["workflow_id"],decision["workflow_version"]
            expected=request["expected_version"]
            if ((request["workflow_id"] is not None and (wid!=request["workflow_id"] or version!=expected+1))
                    or (request["workflow_id"] is None and version!=1)):
                raise RuntimeError("decision target integrity failure")
            self.repo._head(db,wid)
            saved=self.repo._revision(db,wid,version)
            if saved["document"]!=payload["after"]:
                raise RuntimeError("decision document integrity failure")

    def decide(self,sid,revision,body):
        fields(body,"mode digest decision confirmed")
        if type(body["mode"]) is not str or body["mode"]!="simulation" or body["confirmed"] is not True:
            raise PermissionError("explicit owner design confirmation required")
        require(is_digest(body["digest"]) and type(body["decision"]) is str and body["decision"] in ("accept","reject"),
                "invalid design decision")
        with self.repo._transaction() as db:
            row=self._row(db,sid,revision)
            view=self._read(db,row)
            if row["digest"]!=body["digest"]:
                raise Conflict("proposal digest mismatch")
            prior=db.execute("SELECT * FROM automation_design_decisions WHERE series_id=?",(sid,)).fetchone()
            if prior is not None:
                if (prior["revision"],prior["proposal_digest"],prior["decision"])!=(revision,body["digest"],body["decision"]):
                    raise Conflict("series already decided")
                return dict(prior,authorization=False,execution_authorized=False)
            if view["state"]!="pending":
                raise Conflict("proposal superseded")
            request=parse(row["request"])
            wid=version=None
            if body["decision"]=="accept":
                self._base(db,request,current=True)
                raw,digest=self.repo._prepare(view["after"])
                if request["workflow_id"] is None:
                    wid=self.repo._create(db,raw,digest,"owner")
                    version=1
                else:
                    wid=request["workflow_id"]
                    version=self.repo._save_tx(db,wid,raw,digest,request["expected_version"],"owner")
            db.execute("INSERT INTO automation_design_decisions VALUES (?,?,?,?,?,?,?)",
                       (sid,revision,row["digest"],body["decision"],wid,version,now()))
            result=db.execute("SELECT * FROM automation_design_decisions WHERE series_id=?",(sid,)).fetchone()
            self._check_decision(db,result,row,parse(row["proposal"],max_bytes=LIMIT),request)
            return dict(result,authorization=False,execution_authorized=False)
