"""Persistent calendar/event rehearsal. Explicit owner calls only, no worker or real dispatch."""
import hashlib
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from .engine import Engine
from .workflows import Conflict, NotFound
from .validation import canonical, parse, require, fields, identifier, integer

UTC=timezone.utc
GRACE_SECONDS=60
MIN_TIME=946684800  # 2000-01-01 UTC
MAX_TIME=4102358400 # 2099-12-31 UTC

def clock():
    return int(time.time())

def checked_time(value):
    require(integer(value,MIN_TIME,MAX_TIME),"invalid scheduler time")
    return value

def zone(name):
    require(type(name) is str and len(name)<=64 and
            re.fullmatch(r"[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*",name) is not None
            and not name.startswith(("posix/","right/")), "invalid timezone")
    if name=="UTC":
        return UTC
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError,ValueError):
        if name=="Europe/Paris":
            # Windows sans base IANA : règles françaises intégrées (voir fuseau_paris).
            from .fuseau_paris import PARIS
            return PARIS
        require(False,"timezone unavailable; install IANA tzdata")

def validate_definition(d):
    require(type(d) is dict,"invalid schedule")
    kind=d.get("kind")
    if kind=="daily":
        fields(d,"kind timezone hour minute")
        zone(d["timezone"])
        require(integer(d["hour"],0,23) and integer(d["minute"],0,59),"invalid local hour")
    elif kind=="event":
        fields(d,"kind topic")
        require(identifier(d["topic"]),"invalid fixture topic")
    elif kind=="once":
        fields(d,"kind due_at")
        checked_time(d["due_at"])
    else:
        require(False,"unknown trigger")
    return canonical(d)

def daily_after(d, timestamp):
    """First occurrence strictly after timestamp. Gaps skipped, folds use earlier instant only."""
    z=zone(d["timezone"])
    day=datetime.fromtimestamp(timestamp,UTC).astimezone(z).date()
    for delta in range(4):
        local=datetime.combine(day+timedelta(days=delta),
                               datetime.min.time().replace(hour=d["hour"],minute=d["minute"]))
        candidates=set()
        for fold in (0,1):
            instant=local.replace(tzinfo=z,fold=fold).astimezone(UTC)
            if instant.astimezone(z).replace(tzinfo=None)==local:
                candidates.add(int(instant.timestamp()))
        if candidates and min(candidates)>timestamp:
            return checked_time(min(candidates))
    raise RuntimeError("no bounded next calendar occurrence")

def next_after(d, timestamp):
    if d["kind"]=="daily":
        return daily_after(d,timestamp)
    if d["kind"]=="once" and d["due_at"]>timestamp:
        return d["due_at"]
    return None

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

class Scheduler:
    def __init__(self,path):
        self.engine=Engine(path)
        self.repo=self.engine._repo

    @staticmethod
    def _row(db,sid):
        require(identifier(sid),"invalid schedule id")
        row=db.execute("SELECT * FROM automation_schedules WHERE id=?",(sid,)).fetchone()
        if row is None:
            raise NotFound(sid)
        return row

    def _definition(self,db,row):
        d=parse(row["definition"])
        if validate_definition(d)!=row["definition"] or digest(row["definition"])!=row["digest"]:
            raise RuntimeError("schedule integrity failure")
        self.repo._head(db,row["workflow_id"])
        rev=self.repo._revision(db,row["workflow_id"],row["version"])
        if rev["digest"]!=row["version_digest"]:
            raise RuntimeError("schedule version integrity failure")
        return d

    def _snapshot(self,db,row):
        result=dict(row)
        result["definition"]=self._definition(db,row)
        result["mode"]="simulation"
        result["real_cost_microusd"]=0
        return result

    def create(self,wid,*,version,request_key,definition,mode="real"):
        if type(mode) is not str or mode!="simulation":
            raise PermissionError("only explicit simulation")
        require(identifier(request_key) and integer(version,1,2**63-1),"invalid schedule request")
        raw=validate_definition(definition)
        with self.repo._transaction() as db:
            now=checked_time(clock())
            self.repo._head(db,wid)
            rev=self.repo._revision(db,wid,version)
            old=db.execute("SELECT * FROM automation_schedules WHERE request_key=?",(request_key,)).fetchone()
            if old is not None:
                if (old["workflow_id"],old["version"],old["definition"])!=(wid,version,raw):
                    raise Conflict("schedule request already bound")
                return self._snapshot(db,old)
            sid=uuid.uuid4().hex
            db.execute("""INSERT INTO automation_schedules
                (id,request_key,workflow_id,version,version_digest,definition,digest,state,revision,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,'paused',1,?,?)""",
                (sid,request_key,wid,version,rev["digest"],raw,digest(raw),now,now))
            return self._snapshot(db,self._row(db,sid))

    @staticmethod
    def _update(db,row,state,due,now):
        db.execute("""UPDATE automation_schedules SET state=?,next_due=?,revision=revision+1,updated_at=?
                    WHERE id=? AND revision=?""",(state,due,now,row["id"],row["revision"]))

    def control(self,sid,*,action,expected_revision):
        require(action in ("resume","pause","disable") and integer(expected_revision,1,2**53-1),"invalid schedule command")
        with self.repo._transaction() as db:
            row=self._row(db,sid)
            d=self._definition(db,row)
            if row["revision"]!=expected_revision:
                raise Conflict("stale schedule revision")
            now=checked_time(clock())
            if row["state"]=="disabled":
                if action!="disable":
                    raise Conflict("schedule permanently disabled")
            elif action=="disable":
                self._update(db,row,"disabled",None,now)
            elif action=="pause" and row["state"]!="paused":
                self._update(db,row,"paused",None,now)
            elif action=="resume" and row["state"]=="paused":
                last=db.execute("SELECT MAX(due_at) FROM automation_schedule_occurrences WHERE schedule_id=?",(sid,)).fetchone()[0]
                due=next_after(d,max(now,last) if last is not None else now)
                if d["kind"]=="once" and due is None:
                    raise Conflict("single occurrence is no longer in the future")
                self._update(db,row,"ready",due,now)
            return self._snapshot(db,self._row(db,sid))

    def _occurrence(self,db,row,key,due,now,state):
        rid=None
        if state=="queued":
            if db.execute("""SELECT 1 FROM automation_runs WHERE workflow_id=?
                AND state IN ('queued','running','paused')""",(row["workflow_id"],)).fetchone():
                state="busy"
            else:
                request="sched_"+digest(canonical([row["id"],key]))[:58]
                if db.execute("SELECT 1 FROM automation_runs WHERE workflow_id=? AND request_key=?",
                              (row["workflow_id"],request)).fetchone():
                    raise RuntimeError("scheduler acquisition integrity failure")
                rid=self.engine._start_tx(db,row["workflow_id"],row["version"],request)
        db.execute("""INSERT INTO automation_schedule_occurrences
            (schedule_id,occurrence_key,due_at,observed_at,state,run_id) VALUES (?,?,?,?,?,?)""",
            (row["id"],key,due,now,state,rid))
        return dict(db.execute("""SELECT * FROM automation_schedule_occurrences
            WHERE schedule_id=? AND occurrence_key=?""",(row["id"],key)).fetchone())

    def tick(self,sid):
        """At most one due occurrence per explicit call; skip late work, never catch up."""
        with self.repo._transaction() as db:
            row=self._row(db,sid)
            d=self._definition(db,row)
            now=checked_time(clock())
            due=row["next_due"]
            occurrence=None
            if row["state"]=="ready" and d["kind"]!="event" and due is not None and due<=now:
                occurrence=self._occurrence(db,row,"time_"+str(due),due,now,
                                           "queued" if now-due<=GRACE_SECONDS else "missed")
                following=next_after(d,now)
                self._update(db,row,"ready" if following is not None else "disabled",following,now)
            return {"schedule":self._snapshot(db,self._row(db,sid)),"occurrence":occurrence}

    def event(self,sid,*,topic,event_id):
        """Explicit fictitious event only; dedupe also while paused or disabled."""
        require(identifier(topic) and identifier(event_id),"invalid fixture event")
        with self.repo._transaction() as db:
            row=self._row(db,sid)
            d=self._definition(db,row)
            if d["kind"]!="event" or d["topic"]!=topic:
                raise Conflict("event does not match trigger")
            key="event_"+event_id
            old=db.execute("""SELECT * FROM automation_schedule_occurrences
                WHERE schedule_id=? AND occurrence_key=?""",(sid,key)).fetchone()
            if old is not None:
                return dict(old)
            return self._occurrence(db,row,key,None,checked_time(clock()),
                                    "queued" if row["state"]=="ready" else "inactive")

    def get(self,sid):
        with self.repo._transaction() as db:
            return self._snapshot(db,self._row(db,sid))

    def list(self,offset=0):
        require(integer(offset,0,1000000),"invalid offset")
        with self.repo._transaction() as db:
            rows=db.execute("SELECT * FROM automation_schedules ORDER BY created_at DESC,id LIMIT 51 OFFSET ?",(offset,)).fetchall()
            return {"items":[self._snapshot(db,r) for r in rows[:50]],
                    "next_offset":offset+50 if len(rows)>50 else None,"mode":"simulation"}

    def calendar(self,sid):
        with self.repo._transaction() as db:
            row=self._row(db,sid)
            d=self._definition(db,row)
            cursor=checked_time(clock())
            last=db.execute("SELECT MAX(due_at) FROM automation_schedule_occurrences WHERE schedule_id=?",(sid,)).fetchone()[0]
            if last is not None:
                cursor=max(cursor,last)
            dates=[]
            if row["state"]!="disabled":
                for _ in range(7):
                    due=next_after(d,cursor)
                    if due is None:
                        break
                    z=zone(d["timezone"]) if d["kind"]=="daily" else UTC
                    dates.append({"due_at":due,"local":datetime.fromtimestamp(due,z).isoformat(),
                                  "utc":datetime.fromtimestamp(due,UTC).isoformat()})
                    cursor=due
            return {"items":dates,"state":row["state"],"preview_only":True}

    def occurrences(self,sid,offset=0):
        require(integer(offset,0,1000000),"invalid offset")
        with self.repo._transaction() as db:
            self._definition(db,self._row(db,sid))
            rows=db.execute("""SELECT * FROM automation_schedule_occurrences WHERE schedule_id=?
                ORDER BY observed_at DESC,occurrence_key LIMIT 51 OFFSET ?""",(sid,offset)).fetchall()
            return {"items":[dict(r) for r in rows[:50]],"next_offset":offset+50 if len(rows)>50 else None}
