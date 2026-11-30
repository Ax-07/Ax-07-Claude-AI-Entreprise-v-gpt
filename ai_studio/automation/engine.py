"""Local deterministic simulation only; atomic transaction per bounded pure step."""
import math
import time
import uuid
from .workflows import Repository, Conflict, NotFound, now
from .validation import canonical, parse, validate, require, identifier, integer
from .simulation import simulate, validate_output
from .supervision_schema import event_revision
from .governance_rules import (context_bytes, mock_context, gate_state, cancel_mock_operations)

ACTIVE = ("queued", "running")
TERMINAL = ("succeeded", "failed", "cancelled")

class Engine:
    def __init__(self, path):
        # Trusted private local path only. No injected dispatchers or real-mode switches.
        self._repo = Repository(path)

    def start(self, workflow_id, *, version, request_key, mode="real", fixture_approval=False, mock_scope=None):
        if type(mode) is not str or mode != "simulation":
            raise PermissionError("only explicit simulation is permitted")
        require(identifier(request_key) and not request_key.startswith("sched_") and type(fixture_approval) is bool, "invalid simulation request")
        require(integer(version, 1, 2**63-1), "explicit immutable version required")
        scope = context_bytes(mock_scope) if mock_scope is not None else None
        require(scope is None or fixture_approval is False, "guarded run cannot use C approval fixture")
        with self._repo._transaction() as db:
            return self._start_tx(db,workflow_id,version,request_key,fixture_approval,scope)

    def _start_tx(self, db, workflow_id, version, request_key, fixture_approval=False, scope=None):
        """Private shared acquisition, caller owns the write transaction."""
        self._repo._head(db, workflow_id)
        revision = self._repo._revision(db, workflow_id, version)
        old = db.execute("SELECT * FROM automation_runs WHERE workflow_id=? AND request_key=?",
                         (workflow_id, request_key)).fetchone()
        if old is not None:
            if (old["version"], old["version_digest"], old["fixture_approval"]) != (version, revision["digest"], int(fixture_approval)):
                raise Conflict("request key already bound to another simulation")
            if mock_context(db, old["id"], raw=True) != scope:
                raise Conflict("request key already bound to another mock scope")
            return old["id"]
        if db.execute("SELECT 1 FROM automation_runs WHERE workflow_id=? AND state IN ('queued','running','paused')",
                      (workflow_id,)).fetchone():
            raise Conflict("workflow already has an active simulation")
        order, _ = validate(revision["document"])
        rid, stamp = uuid.uuid4().hex, now()
        db.execute("""INSERT INTO automation_runs
            (id,workflow_id,version,version_digest,request_key,mode,fixture_approval,state,created_at,updated_at)
            VALUES (?,?,?,?,?,'simulation',?,'queued',?,?)""",
            (rid, workflow_id, version, revision["digest"], request_key, int(fixture_approval), stamp, stamp))
        db.executemany("INSERT INTO automation_steps (run_id,node_id,ordinal,state) VALUES (?,?,?,'pending')",
                       [(rid, nid, i) for i, nid in enumerate(order)])
        if scope is not None:
            db.execute("INSERT INTO automation_mock_contexts VALUES (?,?)", (rid,scope))
        return rid


    @staticmethod
    def _run(db, rid):
        require(identifier(rid), "invalid run id")
        row = db.execute("SELECT * FROM automation_runs WHERE id=?", (rid,)).fetchone()
        if row is None:
            raise NotFound(rid)
        if row["mode"] != "simulation":
            raise PermissionError("only simulation is permitted")
        return row

    @staticmethod
    def _steps(db, rid):
        return db.execute("SELECT * FROM automation_steps WHERE run_id=? ORDER BY ordinal", (rid,)).fetchall()

    @staticmethod
    def _state(db, rid, state, elapsed):
        db.execute("UPDATE automation_runs SET state=?,elapsed_ms=?,updated_at=? WHERE id=?",
                   (state, elapsed, now(), rid))

    @staticmethod
    def _finish_step(db, rid, nid, state, output=None, reason=None):
        raw = canonical(output) if output is not None else None
        cursor = db.execute("""UPDATE automation_steps SET state=?,output=?,reason=?,finished_at=?
            WHERE run_id=? AND node_id=? AND state='pending'""", (state, raw, reason, now(), rid, nid))
        if cursor.rowcount != 1:
            raise Conflict("step already committed")

    @staticmethod
    def _cancel_pending(db, rid, reason):
        db.execute("""UPDATE automation_steps SET state='cancelled',reason=?,finished_at=?
            WHERE run_id=? AND state='pending'""", (reason, now(), rid))

    def get(self, rid):
        with self._repo._transaction() as db:
            run = dict(self._run(db, rid))
            steps = []
            for row in self._steps(db, rid):
                step = dict(row)
                step["output"] = parse(step["output"]) if step["output"] is not None else None
                steps.append(step)
            run["steps"] = steps
            run["event_revision"] = event_revision(db,rid)
            run["mock_guarded"] = mock_context(db,rid) is not None
            run["simulated_cost_microusd"] = 0
            return run

    @staticmethod
    def _check_revision(db, rid, expected_event):
        if expected_event is not None:
            require(type(expected_event) is str and expected_event.isascii() and
                    expected_event.isdigit() and 0<len(expected_event)<=19, "invalid event revision")
            if expected_event != event_revision(db,rid):
                raise Conflict("stale simulation command")

    def pause(self, rid, *, expected_event=None):
        with self._repo._transaction() as db:
            run = self._run(db, rid)
            self._check_revision(db,rid,expected_event)
            if run["state"] in ACTIVE:
                self._state(db, rid, "paused", run["elapsed_ms"])
                return "paused"
            return run["state"]

    def resume(self, rid, *, expected_event=None):
        with self._repo._transaction() as db:
            run = self._run(db, rid)
            self._check_revision(db,rid,expected_event)
            if run["state"] == "paused":
                self._state(db, rid, "queued", run["elapsed_ms"])
                return "queued"
            return run["state"]

    def cancel(self, rid, *, expected_event=None):
        with self._repo._transaction() as db:
            run = self._run(db, rid)
            self._check_revision(db,rid,expected_event)
            if run["state"] in TERMINAL:
                return run["state"]
            cancel_mock_operations(db, rid)
            self._cancel_pending(db, rid, "run_cancelled")
            self._state(db, rid, "cancelled", run["elapsed_ms"])
            return "cancelled"

    def _next(self, db, run):
        """Read the exact next step and inputs under the caller's transaction."""
        rid = run["id"]
        self._repo._head(db, run["workflow_id"])
        rev = self._repo._revision(db, run["workflow_id"], run["version"])
        if rev["digest"] != run["version_digest"]:
            raise RuntimeError("run version integrity failure")
        doc = rev["document"]
        order, _ = validate(doc)
        rows = self._steps(db, rid)
        if tuple((row["ordinal"],row["node_id"]) for row in rows) != tuple(enumerate(order)):
            raise RuntimeError("step plan integrity failure")
        pending = [row for row in rows if row["state"] == "pending"]
        if not pending or any(row["state"] not in ("pending","succeeded","skipped") for row in rows):
            raise RuntimeError("run state integrity failure")
        index = pending[0]["ordinal"]
        if any(row["state"] != "pending" for row in rows[index:]):
            raise RuntimeError("step order integrity failure")
        nid = pending[0]["node_id"]
        nodes = {node["id"]: node for node in doc["nodes"]}
        node = nodes[nid]
        by_id = {row["node_id"]: row for row in rows}
        inputs, blocked = {}, False
        for edge in doc["edges"]:
            if edge["to"] != nid:
                continue
            source = by_id[edge["from"]]
            if source["state"] == "skipped":
                blocked = True
                continue
            if source["state"] != "succeeded":
                raise RuntimeError("dependency not committed")
            output = validate_output(nodes[edge["from"]], parse(source["output"]))
            if edge["output"] not in output:
                blocked = True
            else:
                inputs[edge["input"]] = output[edge["output"]]
        return doc, node, inputs, blocked, pending

    def advance(self, rid, *, expected_event=None):
        # BEGIN IMMEDIATE is the acquisition. Keep it until pure computation AND
        # result commit; no durable lease to expire, no outside effect to duplicate.
        with self._repo._transaction() as db:
            started = time.monotonic()
            run = self._run(db, rid)
            self._check_revision(db,rid,expected_event)
            if run["state"] not in ACTIVE:
                return run["state"]
            doc, node, inputs, blocked, pending = self._next(db, run)
            nid = node["id"]
            scope = mock_context(db,rid)
            if scope is not None and not blocked:
                gate = gate_state(db, run, node, inputs, scope)
                if gate is not None:
                    return gate
            def elapsed():
                return run["elapsed_ms"] + math.ceil((time.monotonic()-started)*1000)
            limit = doc["limits"]["max_duration_seconds"] * 1000
            state, output, reason = "succeeded", None, None
            if elapsed() >= limit:
                state, reason = "failed", "duration_limit"
            elif blocked:
                state, reason = "skipped", "inactive_dependency"
            else:
                try:
                    output = validate_output(node, simulate(node, inputs, bool(run["fixture_approval"]) or scope is not None))
                    canonical(output)
                except Exception:
                    # No exception text or provider data in history.
                    state, output, reason = "failed", None, "simulation_error"
            spent = elapsed()
            if spent >= limit:
                state, output, reason = "failed", None, "duration_limit"
            self._finish_step(db, rid, nid, state, output, reason)
            if state == "failed":
                cancel_mock_operations(db, rid)
                self._cancel_pending(db, rid, "run_failed")
                final = "failed"
            else:
                final = "succeeded" if len(pending) == 1 else "running"
            self._state(db, rid, final, spent)
            return final

    def run_until_blocked(self, rid):
        # Finite: each successful active advance commits exactly one pending step.
        while True:
            state = self.advance(rid)
            if state not in ACTIVE:
                return state
