"""P3 : équivalence et nombre de lectures, sans seuil de temps fragile."""
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from ai_studio import server
from test_core import Base


class PerformanceReadTest(Base):
    def trace(self, operation):
        statements = []
        self.db.conn.set_trace_callback(statements.append)
        try:
            result = operation()
        finally:
            self.db.conn.set_trace_callback(None)
        return result, statements

    def test_objectives_single_query_and_complete_payload(self):
        empty = self.db.add_objective("Vide")
        active = self.db.add_objective("Active")
        archived = self.db.add_objective("Archivée")
        self.db.run("UPDATE objectives SET status='archived' WHERE id=?", (archived,))
        for oid,status in ((active,"done"),(active,"failed"),(active,"running"),
                           (archived,"done"),(None,"done"),(99999,"done")):
            tid = self.db.add_task("Tâche fictive","data",objective_id=oid)
            self.db.set_task(tid,status=status)
        expected = []
        for o in self.db.q("SELECT * FROM objectives ORDER BY id DESC"):
            total = self.db.one("SELECT COUNT(*) FROM tasks WHERE objective_id=?", (o["id"],))[0]
            done = self.db.one("SELECT COUNT(*) FROM tasks WHERE objective_id=? AND status='done'", (o["id"],))[0]
            expected.append(dict(o,tasks_total=total,tasks_done=done))
        result, sql = self.trace(lambda: server.objectives(self.cfg,self.db))
        self.assertEqual(result, expected)
        self.assertEqual(len(sql),1)
        self.assertEqual([(r["id"],r["tasks_total"],r["tasks_done"]) for r in result],
                         [(archived,1,1),(active,3,1),(empty,0,0)])

    def test_insights_daily_equivalence_and_one_task_scan(self):
        fixed = datetime(2026,1,15,12,tzinfo=timezone.utc)
        for offset,status,outcome in ((0,"done","verified"),(0,"done","rejected"),(0,"done","partial"),
                                      (0,"done",None),(0,"failed",None),(0,"running","verified"),
                                      (6,"done","verified"),(7,"failed",None),(29,"done","rejected"),
                                      (30,"done","verified"),(-1,"done","verified")):
            ts = (fixed-timedelta(days=offset)).isoformat()
            self.db.run("INSERT INTO tasks(title,agent,status,outcome,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                        ("Fixture","data",status,outcome,ts,ts))
        day=fixed.date().isoformat()
        self.db.run("INSERT INTO costs(ts,day,month,agent,model,usd) VALUES (?,?,?,?,?,?)",
                    (fixed.isoformat(),day,day[:7],"data","fixture",0.125))
        for days in (7,30):
            with patch.object(server,"now",return_value=fixed):
                report,sql = self.trace(lambda: server.insights(self.cfg,self.db,days))
            task_queries=[q for q in sql if "FROM tasks" in q]
            self.assertEqual(len(task_queries),1)
            self.assertEqual(len(report["days"]),days)
            for i,d in enumerate(report["days"]):
                rows=self.db.q("SELECT status,outcome FROM tasks WHERE substr(updated_at,1,10)=?",(d,))
                done=sum(row["status"]=="done" for row in rows)
                fail=sum(row["status"]=="failed" for row in rows)
                part=sum(row["status"]=="done" and row["outcome"] in ("partial","rejected") for row in rows)
                verified=sum(row["status"]=="done" and row["outcome"]=="verified" for row in rows)
                rejected=sum(row["status"]=="done" and row["outcome"]=="rejected" for row in rows)
                total=verified+rejected+fail
                self.assertEqual(tuple(report[k][i] for k in ("done","failed","partial","verified","evaluated")),
                                 (done,fail,part,verified,total))
                self.assertEqual(report["success_rate"][i],round(100*(done-part)/(done+fail)) if done+fail else None)
                self.assertEqual(report["verified_rate"][i],round(100*verified/total) if total else None)
                self.assertEqual(report["cost"][i],0.125 if d==day else 0)

    def test_no_cache_and_no_writes_from_optimized_reads(self):
        oid=self.db.add_objective("Fictif")
        tid=self.db.add_task("Fictif","data",objective_id=oid)
        before=self.db.conn.total_changes
        first=server.objectives(self.cfg,self.db)
        server.insights(self.cfg,self.db,7)
        self.assertEqual(self.db.conn.total_changes,before)
        self.db.set_task(tid,status="done",outcome="verified")
        after=self.db.conn.total_changes
        second=server.objectives(self.cfg,self.db)
        self.assertEqual((first[0]["tasks_done"],second[0]["tasks_done"]),(0,1))
        self.assertEqual(self.db.conn.total_changes,after)
