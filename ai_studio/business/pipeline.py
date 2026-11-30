"""Local commercial pipeline. No agent invocation, payment, notification or transport."""
import json
from datetime import date
from .crm.store import clean, Conflict, organization_key
from ..agents import ROLES
from ..db import iso
from . import pipeline_analytics

INITIAL=(
 ("Nouveau prospect","open",5),("Prospect qualifié","open",15),
 ("Premier contact préparé","open",20),("Premier contact envoyé","open",25),
 ("Réponse reçue","open",35),("Prospect intéressé","open",45),
 ("Rendez-vous","open",55),("Devis préparé","open",60),("Devis envoyé","open",70),
 ("Négociation","open",80),("Vente conclue","won",100),("Vente perdue","lost",0))
MAX_STAGES=30
MAX_OPPORTUNITIES=1000
DDL=(
 """CREATE TABLE IF NOT EXISTS crm_pipeline_config(id INTEGER PRIMARY KEY CHECK(id=1),revision INTEGER NOT NULL CHECK(revision>=1))""",
 """CREATE TABLE IF NOT EXISTS crm_pipeline_stages(id INTEGER PRIMARY KEY,name TEXT NOT NULL,kind TEXT NOT NULL CHECK(kind IN ('open','won','lost')),
 position INTEGER NOT NULL,probability INTEGER NOT NULL CHECK(probability BETWEEN 0 AND 100),archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN (0,1)))""",
 """CREATE TABLE IF NOT EXISTS crm_opportunities(id INTEGER PRIMARY KEY,contact_id INTEGER NOT NULL REFERENCES crm_contacts(id),
 stage_id INTEGER NOT NULL REFERENCES crm_pipeline_stages(id),title TEXT NOT NULL,agent TEXT NOT NULL,amount_cents INTEGER NOT NULL CHECK(amount_cents>=0),
 close_on TEXT NOT NULL,priority INTEGER NOT NULL CHECK(priority BETWEEN 1 AND 5),next_action TEXT NOT NULL,notes TEXT NOT NULL,
 loss_reason TEXT NOT NULL DEFAULT '',revision INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL)""",
 """CREATE TABLE IF NOT EXISTS crm_pipeline_history(id INTEGER PRIMARY KEY,entity TEXT NOT NULL,entity_id INTEGER NOT NULL,
 revision INTEGER NOT NULL,event TEXT NOT NULL,actor TEXT NOT NULL,created_at TEXT NOT NULL,before_json TEXT NOT NULL,after_json TEXT NOT NULL)""",
 """CREATE TABLE IF NOT EXISTS crm_pipeline_reminders(id INTEGER PRIMARY KEY,opportunity_id INTEGER NOT NULL REFERENCES crm_opportunities(id),
 due_on TEXT NOT NULL,label TEXT NOT NULL,state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','done','cancelled')),
 created_at TEXT NOT NULL,decided_at TEXT)""",
 """CREATE TABLE IF NOT EXISTS crm_pipeline_documents(id INTEGER PRIMARY KEY,opportunity_id INTEGER NOT NULL REFERENCES crm_opportunities(id),
 approval_id INTEGER NOT NULL,sha256 TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(opportunity_id,approval_id))""",
 "CREATE INDEX IF NOT EXISTS crm_pipeline_stage_idx ON crm_opportunities(stage_id,id)",
 "CREATE INDEX IF NOT EXISTS crm_pipeline_reminder_idx ON crm_pipeline_reminders(opportunity_id,state,due_on)",
 "CREATE INDEX IF NOT EXISTS crm_pipeline_history_idx ON crm_pipeline_history(entity,entity_id,id)",
)
def integer(value,lo=1,hi=9223372036854775807):
    if type(value) is not int or not lo<=value<=hi: raise ValueError("Invalid integer")
    return value

def day(value,optional=False):
    if optional and value=="": return ""
    if not isinstance(value,str): raise ValueError("Invalid date")
    parsed=date.fromisoformat(value)
    if parsed.isoformat()!=value: raise ValueError("Use YYYY-MM-DD")
    return value

def fields(data):
    if not isinstance(data,dict) or set(data)!={"title","agent","amount_cents","close_on","priority","next_action","notes"}:
        raise ValueError("Invalid opportunity fields")
    agent=data["agent"]
    if not isinstance(agent,str) or agent not in ("",*ROLES): raise ValueError("Unknown agent")
    return {"title":clean(data["title"],160,True),"agent":agent,"amount_cents":integer(data["amount_cents"],0,100_000_000_000),
            "close_on":day(data["close_on"],True),"priority":integer(data["priority"],1,5),
            "next_action":clean(data["next_action"],300),"notes":clean(data["notes"],2000)}

class Pipeline:
    def __init__(self,crm):
        self.crm=crm;self.conn=crm.conn
        with crm.transaction():
            for sql in DDL: self.conn.execute(sql)
            for table in ("crm_pipeline_history","crm_pipeline_stages","crm_opportunities","crm_pipeline_reminders","crm_pipeline_config","crm_pipeline_documents"):
                self.conn.execute("CREATE TRIGGER IF NOT EXISTS "+table+"_no_delete BEFORE DELETE ON "+table+" BEGIN SELECT RAISE(ABORT,'Pipeline evidence immutable'); END")
                self.conn.execute("CREATE TRIGGER IF NOT EXISTS "+table+"_no_replace BEFORE INSERT ON "+table+" WHEN EXISTS(SELECT 1 FROM "+table+" WHERE id=NEW.id) BEGIN SELECT RAISE(ABORT,'Pipeline identity immutable'); END")
                self.conn.execute("CREATE TRIGGER IF NOT EXISTS "+table+"_id_fixed BEFORE UPDATE OF id ON "+table+" WHEN NEW.id<>OLD.id BEGIN SELECT RAISE(ABORT,'Pipeline identity immutable'); END")
            self.conn.execute("CREATE TRIGGER IF NOT EXISTS crm_pipeline_documents_no_update BEFORE UPDATE ON crm_pipeline_documents BEGIN SELECT RAISE(ABORT,'Document reference immutable'); END")
            self.conn.execute("CREATE TRIGGER IF NOT EXISTS crm_pipeline_documents_unique BEFORE INSERT ON crm_pipeline_documents WHEN EXISTS(SELECT 1 FROM crm_pipeline_documents WHERE opportunity_id=NEW.opportunity_id AND approval_id=NEW.approval_id) BEGIN SELECT RAISE(ABORT,'Document reference already exists'); END")
            self.conn.execute("CREATE TRIGGER IF NOT EXISTS crm_pipeline_history_no_update BEFORE UPDATE ON crm_pipeline_history BEGIN SELECT RAISE(ABORT,'Pipeline history immutable'); END")
            self.conn.execute("CREATE TRIGGER IF NOT EXISTS crm_pipeline_stage_kind_fixed BEFORE UPDATE OF kind ON crm_pipeline_stages WHEN OLD.kind<>NEW.kind BEGIN SELECT RAISE(ABORT,'Stage kind immutable'); END")
            self.conn.execute("CREATE TRIGGER IF NOT EXISTS crm_pipeline_stage_archive_guard BEFORE UPDATE OF archived ON crm_pipeline_stages WHEN NEW.archived=1 AND (OLD.kind<>'open' OR EXISTS(SELECT 1 FROM crm_opportunities WHERE stage_id=OLD.id)) BEGIN SELECT RAISE(ABORT,'Stage occupied or terminal'); END")
            self.conn.execute("CREATE TRIGGER IF NOT EXISTS crm_pipeline_reminder_final BEFORE UPDATE ON crm_pipeline_reminders WHEN OLD.state<>'pending' OR NEW.opportunity_id<>OLD.opportunity_id OR NEW.due_on<>OLD.due_on OR NEW.label<>OLD.label OR NEW.created_at<>OLD.created_at OR NEW.state='pending' BEGIN SELECT RAISE(ABORT,'Reminder immutable'); END")
            self.conn.execute("CREATE TRIGGER IF NOT EXISTS crm_pipeline_stage_no_reactivate BEFORE UPDATE OF archived ON crm_pipeline_stages WHEN OLD.archived=1 AND NEW.archived<>1 BEGIN SELECT RAISE(ABORT,'Archived stage immutable'); END")
            self.conn.execute("CREATE TRIGGER IF NOT EXISTS crm_pipeline_contact_fixed BEFORE UPDATE OF contact_id ON crm_opportunities WHEN OLD.contact_id<>NEW.contact_id BEGIN SELECT RAISE(ABORT,'Opportunity contact immutable'); END")
            for op in ("INSERT","UPDATE OF stage_id"):
                self.conn.execute("CREATE TRIGGER IF NOT EXISTS crm_pipeline_valid_stage_"+op.split()[0].lower()+" BEFORE "+op+" ON crm_opportunities WHEN NOT EXISTS(SELECT 1 FROM crm_pipeline_stages WHERE id=NEW.stage_id AND archived=0) BEGIN SELECT RAISE(ABORT,'Inactive stage'); END")
            if not self.conn.execute("SELECT 1 FROM crm_pipeline_config").fetchone():
                self.conn.execute("INSERT INTO crm_pipeline_config VALUES (1,1)")
                self.conn.executemany("INSERT INTO crm_pipeline_stages(name,kind,position,probability) VALUES (?,?,?,?)",[(n,k,i,p) for i,(n,k,p) in enumerate(INITIAL)])
                self.log("board",1,1,"initialized",None,self.stages())
            self.conn.execute("INSERT OR IGNORE INTO crm_schema_features VALUES ('pipeline-c1',1)")

    def log(self,entity,eid,revision,event,before,after):
        self.conn.execute("INSERT INTO crm_pipeline_history(entity,entity_id,revision,event,actor,created_at,before_json,after_json) VALUES (?,?,?,?,?,?,?,?)",
                          (entity,eid,revision,event,"owner-demo",iso(),json.dumps(before,ensure_ascii=False),json.dumps(after,ensure_ascii=False)))

    def stages(self):
        return [dict(r) for r in self.conn.execute("SELECT * FROM crm_pipeline_stages ORDER BY position,id")]

    def version(self):
        return self.conn.execute("SELECT revision FROM crm_pipeline_config WHERE id=1").fetchone()[0]

    def check_version(self,revision):
        if integer(revision)!=self.version(): raise Conflict("Pipeline configuration changed")

    def stage(self,sid):
        row=self.conn.execute("SELECT * FROM crm_pipeline_stages WHERE id=? AND archived=0",(integer(sid),)).fetchone()
        if not row: raise Conflict("Unknown or archived stage")
        return dict(row)

    def unique_name(self,name,except_id=None):
        if any(s["id"]!=except_id and organization_key(s["name"])==organization_key(name) for s in self.stages()):
            raise Conflict("Duplicate stage name")

    def configure(self,revision,operation,*,sid=None,name=None,probability=None,order=None):
        with self.crm.transaction():
            self.check_version(revision);before=self.stages()
            if operation=="create":
                if len(before)>=MAX_STAGES: raise Conflict("Stage limit reached")
                name=clean(name,80,True);self.unique_name(name)
                probability=integer(probability,0,100)
                self.conn.execute("INSERT INTO crm_pipeline_stages(name,kind,position,probability) VALUES (?,'open',?,?)",
                                  (name,max(s["position"] for s in before)+1,probability))
            elif operation=="update":
                s=self.stage(sid);name=clean(name,80,True);self.unique_name(name,sid)
                probability=integer(probability,0,100)
                if s["kind"]!="open" and probability!=s["probability"]: raise Conflict("Terminal probability fixed")
                self.conn.execute("UPDATE crm_pipeline_stages SET name=?,probability=? WHERE id=?",(name,probability,sid))
            elif operation=="archive":
                s=self.stage(sid)
                if s["kind"]!="open" or self.conn.execute("SELECT 1 FROM crm_opportunities WHERE stage_id=?",(sid,)).fetchone(): raise Conflict("Occupied or terminal stage")
                if sum(t["kind"]=="open" and not t["archived"] for t in before)<=1: raise Conflict("Keep an open stage")
                self.conn.execute("UPDATE crm_pipeline_stages SET archived=1 WHERE id=?",(sid,))
            elif operation=="reorder":
                active={s["id"] for s in before if not s["archived"]}
                if not isinstance(order,list) or len(order)!=len(active) or any(type(i) is not int for i in order) or set(order)!=active: raise ValueError("Invalid stage order")
                self.conn.executemany("UPDATE crm_pipeline_stages SET position=? WHERE id=?",[(n,i) for n,i in enumerate(order)])
            else: raise ValueError("Unknown stage operation")
            self.conn.execute("UPDATE crm_pipeline_config SET revision=revision+1 WHERE id=1")
            self.log("board",1,revision+1,"stage_"+operation,before,self.stages())
            return revision+1

    def snapshot(self,oid):
        row=self.conn.execute("SELECT * FROM crm_opportunities WHERE id=?",(integer(oid),)).fetchone()
        if not row: raise Conflict("Unknown opportunity")
        return dict(row)

    def active(self,oid,revision):
        row=self.snapshot(oid)
        if row["revision"]!=integer(revision): raise Conflict("Stale opportunity")
        return row

    def create(self,cid,stage_id,board_revision,data):
        values=fields(data)
        with self.crm.transaction():
            self.check_version(board_revision);stage=self.stage(stage_id)
            if stage["kind"]!="open": raise Conflict("Create in an open stage")
            contact=self.crm._snapshot(integer(cid))
            if contact["archived"]: raise Conflict("Archived contact")
            if self.conn.execute("SELECT count(*) FROM crm_opportunities").fetchone()[0]>=MAX_OPPORTUNITIES: raise Conflict("Demo board limit")
            stamp=iso()
            oid=self.conn.execute("INSERT INTO crm_opportunities(contact_id,stage_id,title,agent,amount_cents,close_on,priority,next_action,notes,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (cid,stage_id,*values.values(),stamp,stamp)).lastrowid
            self.log("opportunity",oid,1,"created",None,self.snapshot(oid))
            return oid

    def update(self,oid,revision,data):
        values=fields(data)
        with self.crm.transaction():
            before=self.active(oid,revision)
            if self.stage(before["stage_id"])["kind"]!="open": raise Conflict("Closed opportunity")
            self.conn.execute("UPDATE crm_opportunities SET "+",".join(k+"=?" for k in values)+",revision=revision+1,updated_at=? WHERE id=?",
                              (*values.values(),iso(),oid))
            self.log("opportunity",oid,revision+1,"updated",before,self.snapshot(oid))
            return revision+1

    def move(self,oid,revision,stage_id,board_revision,loss_reason=""):
        loss_reason=clean(loss_reason,500)
        with self.crm.transaction():
            self.check_version(board_revision);before=self.active(oid,revision)
            source=self.stage(before["stage_id"]);target=self.stage(stage_id)
            if source["kind"]!="open" or source["id"]==target["id"]: raise Conflict("Closed or unchanged opportunity")
            if (target["kind"]=="lost")!=bool(loss_reason): raise ValueError("Loss reason required only for lost stage")
            if target["kind"]!="open" and self.conn.execute("SELECT 1 FROM crm_pipeline_reminders WHERE opportunity_id=? AND state='pending'",(oid,)).fetchone():
                raise Conflict("Resolve pending reminders before closing")
            self.conn.execute("UPDATE crm_opportunities SET stage_id=?,loss_reason=?,revision=revision+1,updated_at=? WHERE id=?",
                              (stage_id,loss_reason,iso(),oid))
            self.log("opportunity",oid,revision+1,"moved",before,self.snapshot(oid))
            return revision+1

    def reminder(self,oid,revision,label,due_on):
        label=clean(label,200,True);due_on=day(due_on)
        with self.crm.transaction():
            before=self.active(oid,revision)
            if self.stage(before["stage_id"])["kind"]!="open": raise Conflict("Closed opportunity")
            if self.conn.execute("SELECT count(*) FROM crm_pipeline_reminders WHERE opportunity_id=?",(oid,)).fetchone()[0]>=100: raise Conflict("Reminder limit")
            rid=self.conn.execute("INSERT INTO crm_pipeline_reminders(opportunity_id,due_on,label,created_at) VALUES (?,?,?,?)",(oid,due_on,label,iso())).lastrowid
            self.conn.execute("UPDATE crm_opportunities SET revision=revision+1,updated_at=? WHERE id=?",(iso(),oid))
            self.log("opportunity",oid,revision+1,"reminder_created",before,{"reminder_id":rid,"label":label,"due_on":due_on})
            return rid

    def resolve(self,oid,revision,rid,state):
        if state not in ("done","cancelled"): raise ValueError("Invalid reminder state")
        with self.crm.transaction():
            before=self.active(oid,revision)
            cur=self.conn.execute("UPDATE crm_pipeline_reminders SET state=?,decided_at=? WHERE id=? AND opportunity_id=? AND state='pending'",(state,iso(),integer(rid),oid))
            if cur.rowcount!=1: raise Conflict("Unknown or resolved reminder")
            self.conn.execute("UPDATE crm_opportunities SET revision=revision+1,updated_at=? WHERE id=?",(iso(),oid))
            self.log("opportunity",oid,revision+1,"reminder_"+state,before,{"reminder_id":rid})
            return revision+1

    def link_document(self,oid,revision,approval_id):
        import re
        from .crm.evidence import GROUP
        with self.crm.transaction():
            before=self.active(oid,revision)
            aid=integer(approval_id)
            r=self.conn.execute("SELECT payload FROM approvals WHERE id=? AND action='send_email' AND status='executed'",(aid,)).fetchone()
            if not r: raise Conflict("Unknown executed document reference")
            try: payload=json.loads(r["payload"])
            except (ValueError,TypeError,RecursionError) as e: raise ValueError("Invalid reference payload") from e
            if not isinstance(payload,dict): raise ValueError("Invalid reference payload")
            recipient=payload.get("to");digest=payload.get("attachment_sha256")
            emails={r[0] for r in self.conn.execute(GROUP+"SELECT email FROM crm_contacts WHERE id IN (SELECT id FROM linked)",(before["contact_id"],))}
            if not isinstance(recipient,str) or recipient.strip().lower() not in emails or not payload.get("attachment") or not isinstance(digest,str) or not re.fullmatch(r"[0-9a-f]{64}",digest):
                raise Conflict("Reference outside opportunity identity")
            if self.conn.execute("SELECT 1 FROM crm_pipeline_documents WHERE opportunity_id=? AND approval_id=?",(oid,aid)).fetchone():
                raise Conflict("Document already linked")
            if self.conn.execute("SELECT count(*) FROM crm_pipeline_documents WHERE opportunity_id=?",(oid,)).fetchone()[0]>=100:
                raise Conflict("Document reference limit")
            did=self.conn.execute("INSERT INTO crm_pipeline_documents(opportunity_id,approval_id,sha256,created_at) VALUES (?,?,?,?)",(oid,aid,digest,iso())).lastrowid
            self.conn.execute("UPDATE crm_opportunities SET revision=revision+1,updated_at=? WHERE id=?",(iso(),oid))
            self.log("opportunity",oid,revision+1,"document_linked",before,{"document_id":did,"approval_id":aid,"sha256":digest})
            return did

    def history(self,entity,eid,after=0):
        if entity not in ("board","opportunity"): raise ValueError("Invalid history entity")
        integer(eid);integer(after,0)
        if entity=="opportunity": self.snapshot(eid)
        elif eid!=1: raise ValueError("Invalid board")
        rows=[dict(r) for r in self.conn.execute("SELECT * FROM crm_pipeline_history WHERE entity=? AND entity_id=? AND id>? ORDER BY id LIMIT 101",(entity,eid,after))]
        return {"rows":rows[:100],"next_after":rows[99]["id"] if len(rows)>100 else None}

    def board(self):
        with self.crm.transaction():
            stages=self.stages();by_id={s["id"]:s for s in stages}
            rows=[];stats={"open_cents":0,"weighted_cents":0,"won_cents":0,"won":0,"lost":0,"open":0,"due":0}
            today=date.today().isoformat()
            for row in self.conn.execute("SELECT o.*,c.email,c.archived AS contact_archived FROM crm_opportunities o JOIN crm_contacts c ON c.id=o.contact_id ORDER BY o.priority,o.id"):
                item=dict(row);stage=by_id[item["stage_id"]];kind=stage["kind"]
                item["opposed"]=self.crm.is_suppressed(item["email"])
                item["reminders"]=[dict(r) for r in self.conn.execute("SELECT * FROM crm_pipeline_reminders WHERE opportunity_id=? ORDER BY due_on,id",(item["id"],))]
                item["documents"]=[dict(r) for r in self.conn.execute("SELECT * FROM crm_pipeline_documents WHERE opportunity_id=? ORDER BY id",(item["id"],))]
                stats["due"]+=sum(r["state"]=="pending" and r["due_on"]<=today for r in item["reminders"])
                stats[kind]+=1
                if kind=="open":
                    stats["open_cents"]+=item["amount_cents"]
                    stats["weighted_cents"]+=pipeline_analytics.weighted(item["amount_cents"],stage["probability"])
                if kind=="won": stats["won_cents"]+=item["amount_cents"]
                rows.append(item)
            analytics=pipeline_analytics.summarize(self.conn,rows,stages,today)
            return {"mode":"demo","authorization":False,"revision":self.version(),"stages":stages,"opportunities":rows,"agents":sorted(ROLES),"stats":stats,"currency":"EUR","today":today,"analytics":analytics}
