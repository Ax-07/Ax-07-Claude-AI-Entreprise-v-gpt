"""Versioned fictional staffing restrictions. Never an identity or execution service."""
import hashlib
from ..agents import ROLES, DIVISION_OF
from .governance_rules import CAPABILITIES, SCOPES, allowed, policy_bytes
from .validation import canonical, parse, fields, require, identifier, integer, string
from .workflows import Repository, Conflict, NotFound, now

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def catalogue():
    return [{"agent_id":aid,"title":role.title,"division":DIVISION_OF.get(aid,""),
             "can_delegate": "delegate_task" in role.granted_tools()} for aid,role in ROLES.items()]

def choices(value, valid, maximum):
    require(type(value) is list and len(value)<=maximum and
            all(type(x) is str and x in valid for x in value) and len(set(value))==len(value),
            "invalid or duplicate directory choices")

def restrictions(item):
    choices(item["capabilities"],CAPABILITIES,len(CAPABILITIES))
    require(integer(item["max_autonomy"],1,4),"invalid autonomy ceiling")
    require(string(item["responsibility"],1000,1) and item["responsibility"].strip(),"invalid responsibility")

def validate_directory(doc):
    fields(doc,"schema_version profiles teams assignments")
    require(integer(doc["schema_version"],1,1),"unknown directory schema")
    for k,maximum in (("profiles",len(ROLES)),("teams",50),("assignments",200)):
        require(type(doc[k]) is list and len(doc[k])<=maximum,"directory collection bounds")
    profiles,teams,assignments={},{},{}
    for p in doc["profiles"]:
        fields(p,"agent_id label responsibility capabilities max_autonomy enabled")
        aid=p["agent_id"]
        require(type(aid) is str and aid in ROLES and aid not in profiles,"unknown or duplicate agent")
        require(string(p["label"],100,1) and p["label"].strip() and type(p["enabled"]) is bool,"invalid profile")
        restrictions(p)
        profiles[aid]=p
    for t in doc["teams"]:
        fields(t,"id name responsibility capabilities max_autonomy members")
        tid=t["id"]
        require(identifier(tid) and tid not in teams,"invalid or duplicate team")
        require(string(t["name"],100,1) and t["name"].strip(),"invalid team name")
        restrictions(t)
        choices(t["members"],profiles,len(ROLES))
        teams[tid]=t
    for a in doc["assignments"]:
        fields(a,"activity team_id agent_id responsibility capabilities max_autonomy delegates_to")
        activity,tid,aid=a["activity"],a["team_id"],a["agent_id"]
        require(identifier(activity) and identifier(tid) and identifier(aid) and tid in teams and aid in teams[tid]["members"],
                "invalid assignment reference")
        key=(activity,tid,aid)
        require(key not in assignments,"duplicate assignment")
        restrictions(a)
        choices(a["delegates_to"],teams[tid]["members"],len(ROLES))
        require(aid not in a["delegates_to"],"self delegation forbidden")
        assignments[key]=a
    for (activity,tid,aid),a in assignments.items():
        require(all((activity,tid,target) in assignments for target in a["delegates_to"]),
                "delegation target must be assigned in same activity and team")
        require(not a["delegates_to"] or "delegate_task" in ROLES[aid].granted_tools(),
                "common role cannot delegate")
    return canonical(doc)

def load_directory(db,revision=None):
    head,count=db.execute("SELECT COALESCE(MAX(revision),0),COUNT(*) FROM automation_directory_versions").fetchone()
    if head!=count:
        raise RuntimeError("directory revision integrity failure")
    if revision is None:
        revision=head
    if revision==0 and head==0:
        return {"revision":0,"head":0,"digest":None,"document":{"schema_version":1,"profiles":[],"teams":[],"assignments":[]}}
    require(integer(revision,1,2**53-1),"invalid directory revision")
    row=db.execute("SELECT * FROM automation_directory_versions WHERE revision=?",(revision,)).fetchone()
    if row is None:
        raise NotFound("directory revision")
    doc=parse(row["document"])
    if validate_directory(doc)!=row["document"] or digest(row["document"])!=row["digest"]:
        raise RuntimeError("directory integrity failure")
    return {"revision":revision,"head":head,"digest":row["digest"],"document":doc,"created_at":row["created_at"]}

def evaluate(snapshot,workflow,node,scope,policy):
    """Intersection only. Missing scope, target or fixture policy denies."""
    doc=snapshot["document"]
    profiles={p["agent_id"]:p for p in doc["profiles"]}
    teams={t["id"]:t for t in doc["teams"]}
    assignments={(a["activity"],a["team_id"],a["agent_id"]):a for a in doc["assignments"]}
    src=scope["agent"]
    target=node["config"]["agent_id"] if node["type"]=="agent.task" else src
    team=teams.get(scope["team"])
    source=profiles.get(src)
    destination=profiles.get(target)
    a=assignments.get((scope["activity"],scope["team"],src))
    b=assignments.get((scope["activity"],scope["team"],target))
    layers=(source,destination,team,a,b)
    reasons=[]
    effective=set()
    ceiling=0
    if any(x is None for x in layers):
        reasons.append("missing_assignment_or_profile")
    else:
        effective=set.intersection(*(set(x["capabilities"]) for x in layers))
        ceiling=min(x["max_autonomy"] for x in layers)
        if not source["enabled"] or not destination["enabled"]:
            reasons.append("disabled_profile")
        if node["type"]=="agent.task" and (src==target or target not in a["delegates_to"] or
                "delegate_task" not in ROLES[src].granted_tools()):
            reasons.append("delegation_not_granted")
        from .governance_rules import capabilities
        if not set(capabilities(node))<=effective:
            reasons.append("capability_intersection_denied")
        if workflow["document"]["autonomy"]>ceiling:
            reasons.append("autonomy_ceiling")
    if policy is None or not allowed(policy,{"workflow_id":workflow["workflow_id"]},node,scope):
        reasons.append("shared_mock_policy_denied")
    grants={tuple(g) for g in policy["grants"]} if policy else set()
    subjects=("local",scope["activity"],scope["team"],src,workflow["workflow_id"],node["type"])
    effective={cap for cap in effective if all((layer,subject,cap) in grants for layer,subject in zip(SCOPES,subjects))
               and (node["type"]!="agent.task" or cap!="agent.request" or ("agent",target,cap) in grants)}
    return {"permitted":not reasons,"reasons":reasons,"effective_capabilities":sorted(effective),
            "max_autonomy":ceiling,"target":target,"directory_revision":snapshot["revision"],
            "mode":"simulation","execution_authorized":False}

def directory_gate(db,workflow,node,scope,policy):
    snapshot=load_directory(db)
    if snapshot["revision"]==0:
        # Legacy D fixtures remain valid without H; never production authorization.
        return None
    result=evaluate(snapshot,workflow,node,scope,policy)
    if not result["permitted"]:
        raise PermissionError("directory intersection denied")
    return snapshot["revision"]

class Directory:
    def __init__(self,path):
        self.repo=Repository(path)

    def get(self,revision=None):
        with self.repo._transaction() as db:
            return load_directory(db,revision)

    def save(self,document,*,expected_revision):
        require(integer(expected_revision,0,2**53-2),"invalid directory revision")
        raw=validate_directory(document)
        validate_directory(parse(raw))
        with self.repo._transaction() as db:
            current=load_directory(db)
            if current["revision"]!=expected_revision:
                raise Conflict("stale directory revision")
            db.execute("INSERT INTO automation_directory_versions VALUES (?,?,?,?)",
                       (expected_revision+1,raw,digest(raw),now()))
            return load_directory(db)

    def history(self,offset=0):
        require(integer(offset,0,1000000),"invalid offset")
        with self.repo._transaction() as db:
            rows=db.execute("SELECT revision,digest,created_at FROM automation_directory_versions ORDER BY revision DESC LIMIT 51 OFFSET ?",(offset,)).fetchall()
            return {"items":[dict(r) for r in rows[:50]],"next_offset":offset+50 if len(rows)>50 else None}

    def review(self,request,*,mode="real"):
        if type(mode) is not str or mode!="simulation":
            raise PermissionError("fictional review only")
        fields(request,"request_key workflow_id version node_id activity team agent expected_revision")
        require(all(identifier(request[k]) for k in ("request_key","workflow_id","node_id","activity","team","agent")) and
                integer(request["version"],1,2**53-1) and integer(request["expected_revision"],0,2**53-1),"invalid review")
        raw=canonical(request)
        with self.repo._transaction() as db:
            prior=db.execute("SELECT * FROM automation_directory_reviews WHERE request_key=?",(request["request_key"],)).fetchone()
            if prior is not None:
                if prior["request"]!=raw:
                    raise Conflict("review key already bound")
                return self._receipt(prior)
            snapshot=load_directory(db)
            if snapshot["revision"]!=request["expected_revision"]:
                raise Conflict("stale directory revision")
            wid=request["workflow_id"]
            self.repo._head(db,wid)
            workflow=self.repo._revision(db,wid,request["version"])
            node=next((n for n in workflow["document"]["nodes"] if n["id"]==request["node_id"]),None)
            require(node is not None and node["type"]=="agent.task","agent delegation block required")
            scope={k:request[k] for k in ("activity","team","agent")}
            row=db.execute("SELECT * FROM automation_mock_policy WHERE singleton=1").fetchone()
            policy=parse(row["policy"]) if row else None
            if row and policy_bytes(policy["grants"],policy["limits"])!=row["policy"]:
                raise RuntimeError("mock policy integrity failure")
            result=evaluate(snapshot,workflow,node,scope,policy)
            result.update({"workflow_digest":workflow["digest"],"policy_revision":row["revision"] if row else None,
                           "directory_digest":snapshot["digest"]})
            out=canonical(result)
            db.execute("INSERT INTO automation_directory_reviews VALUES (?,?,?,?,?,?,?,?)",
                       (request["request_key"],raw,out,digest(canonical([request,result])),now(),snapshot["revision"] or None,wid,request["version"]))
            return self._receipt(db.execute("SELECT * FROM automation_directory_reviews WHERE request_key=?",(request["request_key"],)).fetchone())

    @staticmethod
    def _receipt(row):
        request,result=parse(row["request"]),parse(row["result"])
        if (canonical(request)!=row["request"] or canonical(result)!=row["result"] or
                digest(canonical([request,result]))!=row["digest"] or request["request_key"]!=row["request_key"] or
                request["workflow_id"]!=row["workflow_id"] or request["version"]!=row["version"] or
                (result["directory_revision"] or None)!=row["directory_revision"]):
            raise RuntimeError("review integrity failure")
        return {"request":request,"result":result,"digest":row["digest"],
                "created_at":row["created_at"],"historical_only":True}

    def reviews(self,offset=0):
        require(integer(offset,0,1000000),"invalid offset")
        with self.repo._transaction() as db:
            rows=db.execute("SELECT * FROM automation_directory_reviews ORDER BY created_at DESC,request_key LIMIT 51 OFFSET ?",(offset,)).fetchall()
            return {"items":[self._receipt(r) for r in rows[:50]],"next_offset":offset+50 if len(rows)>50 else None}
