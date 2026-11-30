"""File d'export persistante, atomique et indépendante du moteur métier."""
from contextlib import contextmanager
import json
import sqlite3

from ..models import Conflict, Missing, StudioError, ident, require
from ..repository import stamp, uid
from ..security import checked, directory
from .planner import snapshot
from ..cooperation import store_operation

TERMINAL={"succeeded","failed","cancelled","interrupted"}


class Queue:
    def __init__(self,store):
        self.store=store
        with store.access():
            self.root=directory(store.root/"exports")
        self.path=store.root/"exports.sqlite3"
        self.lock=store.root/"export-worker.sqlite3"

    @contextmanager
    def transaction(self):
        with self.store.access():
            for p in (self.path,self.path.with_name(self.path.name+"-journal"),
                      self.path.with_name(self.path.name+"-wal"),self.path.with_name(self.path.name+"-shm")):
                checked(p,"file")
            conn=sqlite3.connect(self.path,timeout=10,isolation_level=None)
            conn.row_factory=sqlite3.Row
            try:
                conn.execute("PRAGMA synchronous=FULL")
                conn.execute("BEGIN IMMEDIATE")
                version=conn.execute("PRAGMA user_version").fetchone()[0]
                if version==0:
                    conn.execute("""CREATE TABLE export_jobs(id TEXT PRIMARY KEY, project_id TEXT NOT NULL,
                        revision INTEGER NOT NULL, profile TEXT NOT NULL, plan TEXT NOT NULL, status TEXT NOT NULL,
                        progress INTEGER NOT NULL, created TEXT NOT NULL, started TEXT, finished TEXT,
                        error TEXT, result TEXT)""")
                    conn.execute("PRAGMA user_version=1")
                elif version!=1:
                    raise StudioError("Version de file d'export incompatible")
                yield conn
                conn.commit()
            except BaseException:
                conn.rollback()
                raise
            finally:
                conn.close()

    @staticmethod
    def row(conn,jid):
        row=conn.execute("SELECT * FROM export_jobs WHERE id=?",(ident(jid),)).fetchone()
        if row is None:
            raise Missing("Export introuvable")
        value=dict(row)
        value["plan"]=json.loads(value["plan"])
        value["result"]=json.loads(value["result"]) if value["result"] else None
        return value

    @staticmethod
    def public(value):
        return {k:v for k,v in value.items() if k!="plan"}

    @store_operation
    def enqueue(self,pid,expected,profile):
        from ..integration import source_scope
        data=snapshot(self.store,pid,expected,profile)
        ids={clip["asset_id"] for clip in data["clips"] if clip["asset_id"] is not None}
        with source_scope(self.store,ids):
            data=snapshot(self.store,pid,expected,profile)
            with self.transaction() as conn:
                require(conn.execute("SELECT COUNT(*) FROM export_jobs WHERE status IN ('queued','running','cancelling')").fetchone()[0]<32,
                        "File d'export pleine")
                jid=uid()
                conn.execute("INSERT INTO export_jobs VALUES(?,?,?,?,?,'queued',0,?,NULL,NULL,NULL,NULL)",
                             (jid,pid,expected,profile,json.dumps(data,separators=(",",":")),stamp()))
                return self.public(self.row(conn,jid))

    def get(self,jid):
        with self.transaction() as conn:
            return self.public(self.row(conn,jid))

    def list(self,pid=None):
        with self.transaction() as conn:
            if pid is None:
                rows=conn.execute("SELECT id FROM export_jobs ORDER BY created DESC,id LIMIT 200")
            else:
                rows=conn.execute("SELECT id FROM export_jobs WHERE project_id=? ORDER BY created DESC,id LIMIT 200",(ident(pid),))
            return [self.public(self.row(conn,r["id"])) for r in rows]

    @contextmanager
    def worker_gate(self):
        with self.store.access():
            checked(self.lock,"file")
            checked(self.lock.with_name(self.lock.name+"-journal"),"file")
            conn=sqlite3.connect(self.lock,timeout=0,isolation_level=None)
            try:
                try:
                    conn.execute("BEGIN EXCLUSIVE")
                except sqlite3.OperationalError:
                    raise Conflict("Un worker d'export est déjà actif") from None
                yield
            finally:
                conn.close()

    def claim(self):
        with self.transaction() as conn:
            if conn.execute("SELECT 1 FROM export_jobs WHERE status IN ('running','cancelling')").fetchone():
                raise Conflict("Export interrompu possible : vérifier les processus avant récupération")
            row=conn.execute("SELECT id FROM export_jobs WHERE status='queued' ORDER BY created,id LIMIT 1").fetchone()
            if row is None:
                return None
            jid=row["id"]
            conn.execute("UPDATE export_jobs SET status='running',started=? WHERE id=?",(stamp(),jid))
            return self.row(conn,jid)

    def cancel(self,jid):
        with self.transaction() as conn:
            row=self.row(conn,jid)
            if row["status"]=="queued":
                conn.execute("UPDATE export_jobs SET status='cancelled',finished=? WHERE id=?",(stamp(),jid))
            elif row["status"]=="running":
                conn.execute("UPDATE export_jobs SET status='cancelling' WHERE id=?",(jid,))
            return self.public(self.row(conn,jid))

    def progress(self,jid,value):
        with self.transaction() as conn:
            row=self.row(conn,jid)
            if row["status"]=="running":
                conn.execute("UPDATE export_jobs SET progress=MAX(progress,?) WHERE id=?",(min(99,max(0,int(value))),jid))
            return row["status"]=="cancelling"

    def block(self,jid,error):
        with self.transaction() as conn:
            row=self.row(conn,jid)
            require(row["status"] in ("running","cancelling"),"Export non actif")
            conn.execute("UPDATE export_jobs SET error=? WHERE id=?",(error,jid))

    def finish(self,jid,result=None,error=None,publish=None):
        with self.transaction() as conn:
            row=self.row(conn,jid)
            require(row["status"] in ("running","cancelling"),"Export non actif")
            status="cancelled" if row["status"]=="cancelling" else "succeeded" if result is not None else "failed"
            if status=="succeeded" and publish is not None:
                publish()
            conn.execute("UPDATE export_jobs SET status=?,progress=?,finished=?,error=?,result=? WHERE id=?",
                         (status,100 if status=="succeeded" else row["progress"],stamp(),
                          error if status=="failed" else None,json.dumps(result) if status=="succeeded" else None,jid))
            return self.public(self.row(conn,jid))

    def recover(self,confirmed_stopped):
        require(confirmed_stopped is True,"Confirmer manuellement l'arrêt de tous les anciens processus FFmpeg")
        with self.worker_gate(),self.transaction() as conn:
            count=conn.execute("UPDATE export_jobs SET status='interrupted',finished=?,error=? WHERE status IN ('running','cancelling')",
                               (stamp(),"Interruption confirmée ; aucune reprise automatique")).rowcount
            return count
