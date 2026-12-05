"""Versioned reusable offline recipes. No activation, scheduling, or external effects."""
from .validation import canonical, parse, fields, require, identifier, integer, string, validate
from .design import candidate, sha, is_digest
from .workflows import Repository, Conflict, NotFound, ExchangeDisabled, now

RECIPES=("research","commerce","video","finance")
def simulation(mode):
    if type(mode) is not str or mode!="simulation":
        raise PermissionError("offline fixture only")

def parameters(values):
    fields(values,"name duration_seconds")
    require(string(values["name"],200,1) and values["name"].strip(),"invalid template name")
    require(integer(values["duration_seconds"],1,900),"invalid duration")

def template_bytes(doc):
    fields(doc,"schema_version enabled recipe defaults")
    require(integer(doc["schema_version"],1,1) and doc["enabled"] is False,"disabled template v1 required")
    require(type(doc["recipe"]) is str and doc["recipe"] in RECIPES,"unknown template recipe")
    parameters(doc["defaults"])
    return canonical(doc)

def catalogue():
    return {"schema_version":1,"recipes":list(RECIPES),"enabled":False,"mode":"simulation",
            "parameters":{"name":{"type":"text","min":1,"max":200},
                          "duration_seconds":{"type":"integer","min":1,"max":900}}}

def render(doc,values):
    template_bytes(doc)
    parameters(values)
    result=candidate(doc["recipe"],None)
    result["name"]=values["name"]
    result["limits"]["max_duration_seconds"]=values["duration_seconds"]
    _,permissions=validate(result)
    return {"document":result,"required_permissions":list(permissions),
            "authorization":False,"execution_authorized":False,"real_cost_microusd":0}

class Library:
    def __init__(self,path,*,exchange_enabled=False):
        self.repo=Repository(path,exchange_enabled=exchange_enabled)

    def _head(self,db,tid):
        require(identifier(tid),"invalid template identity")
        head,count=db.execute("SELECT COALESCE(MAX(revision),0),COUNT(*) FROM automation_template_versions WHERE template_id=?",(tid,)).fetchone()
        if head!=count:
            raise RuntimeError("template history integrity failure")
        return head

    def _get(self,db,tid,revision):
        head=self._head(db,tid)
        if not head:
            raise NotFound("template")
        require(integer(revision,1,2**53-1),"invalid template revision")
        row=db.execute("SELECT * FROM automation_template_versions WHERE template_id=? AND revision=?",(tid,revision)).fetchone()
        if row is None:
            raise NotFound("template revision")
        doc=parse(row["document"])
        if template_bytes(doc)!=row["document"] or sha(row["document"])!=row["digest"]:
            raise RuntimeError("template integrity failure")
        return {"template_id":tid,"revision":revision,"head":head,"digest":row["digest"],
                "document":doc,"created_at":row["created_at"]}

    def _save(self,db,tid,expected,raw):
        head=self._head(db,tid)
        if head!=expected:
            raise Conflict("stale template revision")
        if head:
            self._get(db,tid,head)
        db.execute("INSERT INTO automation_template_versions VALUES (?,?,?,?,?)",
                   (tid,head+1,raw,sha(raw),now()))
        return self._get(db,tid,head+1)

    def save(self,tid,expected,doc,*,mode):
        simulation(mode)
        require(integer(expected,0,2**53-2),"invalid expected revision")
        raw=template_bytes(doc)
        with self.repo._transaction() as db:
            return self._save(db,tid,expected,raw)

    def get(self,tid,revision):
        with self.repo._transaction() as db:
            return self._get(db,tid,revision)

    def list(self,offset=0):
        require(integer(offset,0,1000000),"invalid offset")
        with self.repo._transaction() as db:
            rows=db.execute("SELECT template_id,MAX(revision) revision FROM automation_template_versions GROUP BY template_id ORDER BY template_id LIMIT 51 OFFSET ?",(offset,)).fetchall()
            return {"items":[self._get(db,r["template_id"],r["revision"]) for r in rows[:50]],
                    "next_offset":offset+50 if len(rows)>50 else None}

    def history(self,tid,offset=0):
        require(integer(offset,0,1000000),"invalid offset")
        with self.repo._transaction() as db:
            if not self._head(db,tid):
                raise NotFound("template")
            rows=db.execute("SELECT revision FROM automation_template_versions WHERE template_id=? ORDER BY revision DESC LIMIT 51 OFFSET ?",(tid,offset)).fetchall()
            return {"items":[self._get(db,tid,r["revision"]) for r in rows[:50]],
                    "next_offset":offset+50 if len(rows)>50 else None}

    def duplicate(self,tid,revision,destination,*,mode):
        simulation(mode)
        with self.repo._transaction() as db:
            old=self._get(db,tid,revision)
            if old["head"]!=revision:
                raise Conflict("stale source template")
            return self._save(db,destination,0,template_bytes(old["document"]))

    def export_json(self,tid,revision,*,mode):
        simulation(mode)
        if not self.repo._exchange:
            raise ExchangeDisabled("exchange disabled")
        return canonical({"exchange_version":1,"template":self.get(tid,revision)["document"]})

    def import_json(self,tid,raw,*,mode):
        simulation(mode)
        if not self.repo._exchange:
            raise ExchangeDisabled("exchange disabled")
        payload=parse(raw)
        fields(payload,"exchange_version template")
        require(integer(payload["exchange_version"],1,1),"invalid template exchange version")
        return self.save(tid,0,payload["template"],mode=mode)

    def _preview(self,db,tid,revision,values):
        version=self._get(db,tid,revision)
        result=render(version["document"],values)
        binding={"template_id":tid,"revision":revision,"template_digest":version["digest"],
                 "parameters":values,"document":result["document"]}
        return dict(result,template_id=tid,revision=revision,head=version["head"],
                    template_digest=version["digest"],preview_digest=sha(canonical(binding)))

    def preview(self,tid,revision,values,*,mode):
        simulation(mode)
        with self.repo._transaction() as db:
            return self._preview(db,tid,revision,values)

    def instantiate(self,tid,revision,body):
        fields(body,"mode request_key parameters preview_digest confirmed")
        simulation(body["mode"])
        if body["confirmed"] is not True:
            raise PermissionError("explicit template confirmation required")
        require(identifier(body["request_key"]) and is_digest(body["preview_digest"]),"invalid instance identity")
        parameters(body["parameters"])
        request=canonical(dict(body,template_id=tid,revision=revision))
        with self.repo._transaction() as db:
            preview=self._preview(db,tid,revision,body["parameters"])
            if preview["preview_digest"]!=body["preview_digest"]:
                raise Conflict("preview digest mismatch")
            prior=db.execute("SELECT * FROM automation_template_instances WHERE request_key=?",(body["request_key"],)).fetchone()
            if prior:
                if prior["request"]!=request:
                    raise Conflict("instance key already bound")
                if prior["digest"]!=sha(request) or (prior["template_id"],prior["revision"])!=(tid,revision):
                    raise RuntimeError("instance integrity failure")
                wid=prior["workflow_id"]
                self.repo._head(db,wid)
                if self.repo._revision(db,wid,1)["document"]!=preview["document"]:
                    raise RuntimeError("instance document integrity failure")
            else:
                if preview["head"]!=revision:
                    raise Conflict("stale template revision")
                raw,digest=self.repo._prepare(preview["document"])
                wid=self.repo._create(db,raw,digest,"owner")
                db.execute("INSERT INTO automation_template_instances VALUES (?,?,?,?,?,?,?,?)",
                           (body["request_key"],tid,revision,request,sha(request),wid,1,now()))
            return {"workflow_id":wid,"version":1,"template_id":tid,"revision":revision,
                    "preview_digest":preview["preview_digest"],"authorization":False,"execution_authorized":False}
