"""Persistent governance rehearsal. All identities, reservations and outcomes are mock fixtures.

Only trusted local test callers may instantiate this class. It is not authentication,
a real accounting service, or an external dispatch interface.
"""
from datetime import datetime, timezone
from .engine import Engine, ACTIVE
from .directory import directory_gate
from .workflows import Conflict, NotFound
from .validation import canonical, parse, identifier, integer, require, MAX_MONEY
from .governance_rules import (context_bytes, mock_context, policy_bytes, capabilities,
    allowed, binding, checked_payload, transition, stamp, digest, LIMITS)

class MockGovernance:
    def __init__(self, path, *, actor, role="operator"):
        require(identifier(actor) and actor!="engine", "invalid fixture identity")
        require(type(role) is str and role in ("owner","operator"), "invalid fixture role")
        self._engine = Engine(path)
        self._repo = self._engine._repo
        self._actor, self._role = actor, role

    @staticmethod
    def _policy(db):
        row = db.execute("SELECT * FROM automation_mock_policy WHERE singleton=1").fetchone()
        if row is None:
            raise PermissionError("no mock policy configured")
        data = parse(row["policy"])
        if policy_bytes(data["grants"], data["limits"]) != row["policy"]:
            raise RuntimeError("mock policy integrity failure")
        return row, data

    def _owner(self, db):
        row, _ = self._policy(db)
        if self._role!="owner" or self._actor!=row["owner"]:
            raise PermissionError("mock owner required")
        return row

    def configure(self, grants, limits, *, expected_revision):
        if self._role!="owner":
            raise PermissionError("mock owner required")
        require(integer(expected_revision,0,2**63-2), "invalid policy revision")
        raw = policy_bytes(grants,limits)
        with self._repo._transaction() as db:
            row = db.execute("SELECT * FROM automation_mock_policy WHERE singleton=1").fetchone()
            if row is None:
                if expected_revision!=0:
                    raise Conflict("stale policy revision")
                db.execute("INSERT INTO automation_mock_policy VALUES (1,?,1,?)",(self._actor,raw))
                return 1
            self._owner(db)
            if row["revision"]!=expected_revision:
                raise Conflict("stale policy revision")
            db.execute("UPDATE automation_mock_policy SET revision=?,policy=? WHERE singleton=1",
                       (expected_revision+1,raw))
            return expected_revision+1

    def start(self, workflow_id, *, version, request_key, activity, team, agent, mode="real"):
        if type(mode) is not str or mode!="simulation" or self._role!="operator":
            raise PermissionError("explicit operator mock simulation required")
        scope = {"actor":self._actor,"activity":activity,"team":team,"agent":agent}
        context_bytes(scope)
        with self._repo._transaction() as db:
            row, _ = self._policy(db)
            if row["owner"]==self._actor:
                raise PermissionError("owner and operator must be distinct fixtures")
        return self._engine.start(workflow_id,version=version,request_key=request_key,
                                  mode="simulation",mock_scope=scope)

    def _operator(self, db, scope):
        if self._role!="operator" or scope is None or scope["actor"]!=self._actor:
            raise PermissionError("mock run operator required")
        row, _ = self._policy(db)
        if row["owner"]==self._actor:
            raise PermissionError("owner and operator must be distinct fixtures")

    def _read(self, db, operation_id, expected_digest):
        require(identifier(operation_id) and type(expected_digest) is str, "invalid operation identity")
        row = db.execute("SELECT * FROM automation_mock_operations WHERE id=?",(operation_id,)).fetchone()
        if row is None:
            raise NotFound(operation_id)
        data = checked_payload(row)
        if row["digest"]!=expected_digest:
            raise Conflict("operation digest mismatch")
        scope = mock_context(db,row["run_id"])
        if scope is None or scope!=data["binding"]["scope"]:
            raise RuntimeError("mock scope integrity failure")
        return row,data,scope

    def _next(self, db, rid):
        run = self._engine._run(db,rid)
        scope = mock_context(db,rid)
        if scope is None or run["state"] not in ACTIVE:
            raise Conflict("run not active and mock governed")
        doc,node,inputs,blocked,_ = self._engine._next(db,run)
        if blocked or not capabilities(node):
            raise Conflict("no eligible protected step")
        return run,scope,doc,node,inputs

    def _current(self, db, row, data):
        run,scope,doc,node,inputs = self._next(db,row["run_id"])
        policy_row,policy = self._policy(db)
        workflow=self._repo._revision(db,run["workflow_id"],run["version"])
        directory_revision=directory_gate(db,workflow,node,scope,policy)
        if (data["binding"] != binding(run,node,inputs,scope,directory_revision) or
                data["policy_revision"] != policy_row["revision"]):
            raise Conflict("stale mock operation or policy")
        if stamp()>=row["expires_at"]:
            raise Conflict("mock approval expired")
        if not allowed(policy,run,node,scope):
            raise PermissionError("scope intersection denied")
        return run,doc,policy

    def prepare(self, rid, *, maximum_microusd, ttl_seconds=300):
        require(integer(maximum_microusd,0,MAX_MONEY) and integer(ttl_seconds,1,900), "invalid mock estimate or expiry")
        with self._repo._transaction() as db:
            run,scope,doc,node,inputs = self._next(db,rid)
            self._operator(db,scope)
            policy_row,policy = self._policy(db)
            if not allowed(policy,run,node,scope):
                raise PermissionError("scope intersection denied")
            old = db.execute("SELECT * FROM automation_mock_operations WHERE run_id=? AND node_id=?",
                             (rid,node["id"])).fetchone()
            workflow=self._repo._revision(db,run["workflow_id"],run["version"])
            directory_revision=directory_gate(db,workflow,node,scope,policy)
            exact = binding(run,node,inputs,scope,directory_revision)
            if old is not None:
                data = checked_payload(old)
                if (data["binding"],data["maximum"],data["policy_revision"]) != (exact,maximum_microusd,policy_row["revision"]):
                    raise Conflict("protected step already bound")
                # An idempotent read never extends the original expiry.
                return {"id":old["id"],"digest":old["digest"],"state":old["state"],"expires_at":old["expires_at"]}
            now=stamp()
            expires=now+ttl_seconds
            payload=canonical({"binding":exact,"maximum":maximum_microusd,
                               "policy_revision":policy_row["revision"],"expires_at":expires})
            oid=digest(canonical({"run":rid,"node":node["id"]}))
            h=digest(payload)
            db.execute("""INSERT INTO automation_mock_operations
                (id,run_id,node_id,workflow_id,payload,digest,maximum,state,expires_at,updated_at)
                VALUES (?,?,?,?,?,?,?,'awaiting',?,?)""",
                (oid,rid,node["id"],run["workflow_id"],payload,h,maximum_microusd,expires,now))
            db.execute("INSERT INTO automation_mock_events(operation_id,state,actor,at) VALUES (?,?,?,?)",
                       (oid,"awaiting",self._actor,now))
            return {"id":oid,"digest":h,"state":"awaiting","expires_at":expires}

    def inspect(self, oid, expected_digest):
        with self._repo._transaction() as db:
            row,data,scope=self._read(db,oid,expected_digest)
            if self._role=="owner":
                self._owner(db)
            else:
                self._operator(db,scope)
            result=dict(row)
            result["payload"]=data
            result["mock_only"]=True
            result["events"]=[dict(r) for r in db.execute(
                "SELECT state,actor,at FROM automation_mock_events WHERE operation_id=? ORDER BY seq",(oid,))]
            return result

    def decide(self, oid, expected_digest, *, approve):
        require(type(approve) is bool, "explicit mock decision required")
        with self._repo._transaction() as db:
            self._owner(db)
            row,data,scope=self._read(db,oid,expected_digest)
            if self._actor==scope["actor"]:
                raise PermissionError("self approval forbidden")
            if row["state"]!="awaiting":
                raise Conflict("mock decision already used")
            if approve:
                self._current(db,row,data)
            return transition(db,row,"approved" if approve else "denied",self._actor,approver=self._actor)

    @staticmethod
    def _budget(db, run, doc, policy, maximum):
        # Mock accounting only; the production adapter must reserve in the shared
        # socle ledger atomically, not copy these fixture rows into real accounting.
        now=datetime.fromtimestamp(stamp(),timezone.utc)
        day,month=now.date(),(now.year,now.month)
        global_totals=[maximum,maximum,maximum,maximum]
        workflow_totals=global_totals.copy()
        for row in db.execute("""SELECT workflow_id,run_id,state,maximum,actual,settled_at
            FROM automation_mock_operations WHERE state IN ('reserved','submitting','uncertain','settled')"""):
            active=row["state"]!="settled"
            cost=row["maximum"] if active else row["actual"]
            at=None if active else datetime.fromtimestamp(row["settled_at"],timezone.utc)
            scopes=(False,row["run_id"]==run["id"],active or at.date()==day,
                    active or (at.year,at.month)==month)
            for i, applies in enumerate(scopes):
                if applies:
                    global_totals[i]+=cost
                    if row["workflow_id"]==run["workflow_id"]:
                        workflow_totals[i]+=cost
        if any(total>policy["limits"][key] for total,key in zip(global_totals,LIMITS)) or any(
                total>doc["budget"][key] for total,key in zip(workflow_totals,LIMITS)):
            raise PermissionError("mock budget exhausted")

    def reserve(self, oid, expected_digest):
        with self._repo._transaction() as db:
            row,data,scope=self._read(db,oid,expected_digest)
            self._operator(db,scope)
            if row["state"]!="approved":
                raise Conflict("unused mock approval required")
            run,doc,policy=self._current(db,row,data)
            self._budget(db,run,doc,policy,row["maximum"])
            return transition(db,row,"reserved",self._actor)

    def claim(self, oid, expected_digest):
        with self._repo._transaction() as db:
            row,data,scope=self._read(db,oid,expected_digest)
            self._operator(db,scope)
            if row["state"]!="reserved":
                raise Conflict("mock operation not claimable")
            self._current(db,row,data)
            # Durable boundary. No effect or callback is invoked. Never re-claim.
            return transition(db,row,"submitting",self._actor)

    def settle(self, oid, expected_digest, *, actual_microusd):
        with self._repo._transaction() as db:
            row,_,scope=self._read(db,oid,expected_digest)
            self._operator(db,scope)
            require(integer(actual_microusd,0,row["maximum"]), "invalid mock actual cost")
            if row["state"]=="settled" and row["actual"]==actual_microusd:
                return "settled"
            if row["state"]!="submitting":
                raise Conflict("mock operation not submitting")
            return transition(db,row,"settled",self._actor,actual=actual_microusd)

    def uncertain(self, oid, expected_digest):
        # Explicit recovery signal after a lost response/restart. No automatic replay.
        with self._repo._transaction() as db:
            row,_,scope=self._read(db,oid,expected_digest)
            if self._role=="owner":
                self._owner(db)
            else:
                self._operator(db,scope)
            if row["state"]=="uncertain":
                return "uncertain"
            if row["state"]!="submitting":
                raise Conflict("only a claimed mock operation can be uncertain")
            return transition(db,row,"uncertain",self._actor)

    def reconcile(self, oid, expected_digest, *, outcome, actual_microusd):
        require(type(outcome) is str and outcome in ("settled","released"), "explicit mock reconciliation required")
        with self._repo._transaction() as db:
            self._owner(db)
            row,_,_=self._read(db,oid,expected_digest)
            require(integer(actual_microusd,0,row["maximum"]) and
                    (outcome!="released" or actual_microusd==0), "invalid mock reconciliation amount")
            if row["state"]==outcome and row["actual"]==actual_microusd:
                return outcome
            if row["state"]!="uncertain":
                raise Conflict("uncertain mock operation required")
            return transition(db,row,outcome,self._actor,actual=actual_microusd)

    def cancel(self, oid, expected_digest):
        with self._repo._transaction() as db:
            row,_,scope=self._read(db,oid,expected_digest)
            if self._role=="owner":
                self._owner(db)
            else:
                self._operator(db,scope)
            if row["state"] in ("awaiting","approved","reserved"):
                return transition(db,row,"released",self._actor,actual=0)
            if row["state"]=="submitting":
                return transition(db,row,"uncertain",self._actor)
            return row["state"]
