"""Executed against the exact, read-only checked-out socle source in dedicated CI."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
import tempfile
import threading
import sqlite3
import subprocess
import sys
import os
import unittest
from unittest.mock import patch

from ai_studio.config import load_config
from ai_studio.db import DB
from ai_studio.llm import BudgetGuard, BudgetExceeded
from ai_studio.multimedia.contracts import Conflict, InvalidRequest, Request
from ai_studio.multimedia.finance import FinanceAdapter
from ai_studio.multimedia.repository import Repository


class RealContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.cfg = load_config(Path(self.temp.name))
        self.cfg.data["budget"].update(daily_usd=5,monthly_usd=5,per_task_usd=5)
        self.cfg.data["missions"]["max_usd_per_mission"]=5
        self.db=DB(self.cfg.db_path)
        self.addCleanup(self.db.conn.close)
        self.repo=Repository(Path(self.temp.name)/"cloud.sqlite")
        self.adapter=FinanceAdapter(self.cfg,self.db,self.repo)
        from ai_studio.auth import get_key
        self.session=get_key(self.cfg)
        self.oid=self.db.add_objective("Fictional mission")
        self.task=self.db.add_task("Fictional task","creative",objective_id=self.oid)

    def quote(self,key="one",task=None):
        row=self.repo.create_runway_simulation(key,Request("runway","gen4.5","text_to_video","Fixture",2,"16:9"))
        return self.adapter.prepare(row["id"],task or self.task)

    def authorize(self,q):
        self.adapter.authorize(q.job_id,q.fingerprint,confirmed=True,session=self.session)
        return q

    def reserve(self,q):
        return self.adapter.reserve(q.job_id,q.fingerprint)

    def state(self,q):
        return self.adapter.status(q.job_id,q.fingerprint)["financial_state"]

    def test_immutable_quote_and_distinct_consent(self):
        q=self.quote()
        self.assertEqual(q.upper_microusd,240000)
        with self.assertRaises(FrozenInstanceError):
            q.upper_microusd=1
        self.repo.request_approval(q.job_id)
        self.repo.approve_demo(q.job_id,self.repo.get(q.job_id)["request_hash"],"demo-only")
        with self.assertRaises(Conflict):
            self.reserve(q)
        with self.assertRaises(Conflict):
            self.adapter.authorize(q.job_id,q.fingerprint,confirmed=False,session=self.session)
        with self.assertRaises(Conflict):
            self.adapter.authorize(q.job_id,"stale",confirmed=True,session=self.session)
        other=self.db.add_task("Other","creative")
        with self.assertRaises(Conflict):
            self.adapter.prepare(q.job_id,other)
        self.authorize(q)
        rid=self.reserve(q)
        self.assertEqual(self.state(q),"active")
        self.assertEqual(self.db.one("SELECT units FROM budget_search_reservations WHERE reservation_id=?",(rid,))[0],0)
        self.adapter.release(q.job_id,q.fingerprint,confirmed_refusal=True)
        self.assertEqual(self.state(q),"released")
        for fn in (lambda:self.reserve(q),lambda:self.authorize(q),lambda:self.adapter.prepare(q.job_id,self.task)):
            with self.assertRaises(Conflict):
                fn()

    def test_stale_mission_refused(self):
        q=self.authorize(self.quote())
        self.db.set_task(self.task,objective_id=self.db.add_objective("Changed"))
        with self.assertRaisesRegex(Conflict,"stale_quote"):
            self.reserve(q)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0],0)

    def test_stale_price_refused(self):
        q=self.authorize(self.quote())
        from ai_studio.multimedia.runway import estimate_runway
        actual=estimate_runway(Request("runway","gen4.5","text_to_video","Fixture",2,"16:9"))
        with patch("ai_studio.multimedia.finance.estimate_runway",return_value=replace(actual,version="new")):
            with self.assertRaises(Conflict):
                self.reserve(q)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_reservations")[0],0)

    def test_real_four_caps(self):
        for cap in ("daily_usd","monthly_usd","per_task_usd","mission"):
            with self.subTest(cap=cap):
                self.cfg.data["budget"].update(daily_usd=5,monthly_usd=5,per_task_usd=5)
                self.cfg.data["missions"]["max_usd_per_mission"]=5
                if cap=="mission":
                    self.cfg.data["missions"]["max_usd_per_mission"]=.23
                else:
                    self.cfg.data["budget"][cap]=.23
                q=self.authorize(self.quote(cap))
                with self.assertRaises(BudgetExceeded):
                    self.reserve(q)
                self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_reservations")[0],0)
                # Refusal consumes authorization too: no automatic replay.
                with self.assertRaises(Conflict):
                    self.reserve(q)

    def test_existing_common_costs_and_reserves_count(self):
        self.cfg.data["missions"]["max_usd_per_mission"]=.30
        sibling=self.db.add_task("Sibling","creative",objective_id=self.oid)
        guard=BudgetGuard(self.cfg,self.db)
        rid=guard.reserve_fixed("creative",sibling,"tts",.10,operation_key="other",searches=0)
        try:
            q=self.authorize(self.quote())
            with self.assertRaises(BudgetExceeded):
                self.reserve(q)
        finally:
            guard.release(rid)

    def test_uncertain_never_expires_and_invoice_reconciliation(self):
        q=self.authorize(self.quote())
        rid=self.reserve(q)
        self.adapter.mark_uncertain(q.job_id,q.fingerprint)
        self.assertEqual(self.state(q),"uncertain")
        self.db.run("UPDATE budget_reservations SET created_at='2000-01-01T00:00:00Z' WHERE id=?",(rid,))
        self.cfg.data["budget"]["daily_usd"]=.25
        other=self.db.add_task("Other","creative")
        second=self.authorize(self.quote("second",other))
        with self.assertRaises(BudgetExceeded):
            self.reserve(second)
        with self.assertRaises(Conflict):
            self.adapter.reconcile(q.job_id,q.fingerprint,120000)
        with self.assertRaises(ValueError):
            self.adapter.release(q.job_id,q.fingerprint,confirmed_refusal=True)
        self.assertEqual(self.adapter.reconcile(q.job_id,q.fingerprint,120000,invoice_checked=True,session=self.session),.12)
        self.assertEqual(self.adapter.reconcile(q.job_id,q.fingerprint,120000,invoice_checked=True,session=self.session),.12)
        with self.assertRaises(ValueError):
            self.adapter.reconcile(q.job_id,q.fingerprint,130000,invoice_checked=True,session=self.session)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0],1)
        self.assertEqual(self.state(q),"settled")
        with self.assertRaises(Conflict):
            self.reserve(q)

    def test_settlement_idempotent_and_overrun_recorded(self):
        q=self.authorize(self.quote())
        self.reserve(q)
        with self.assertRaises(InvalidRequest):
            self.adapter.settle(q.job_id,q.fingerprint,True)
        self.assertEqual(self.adapter.settle(q.job_id,q.fingerprint,300000),.30)
        self.assertEqual(self.adapter.settle(q.job_id,q.fingerprint,300000),.30)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0],1)
        self.assertEqual(self.db.spent("day"),.30)
        with self.assertRaises(Conflict):
            self.reserve(q)

    def test_crash_between_consent_and_reservation_consumes_once(self):
        q=self.authorize(self.quote())
        with patch.object(self.adapter.guard,"reserve_fixed",side_effect=RuntimeError("fixture crash")):
            with self.assertRaises(RuntimeError):
                self.reserve(q)
        other=DB(self.cfg.db_path)
        try:
            restarted=FinanceAdapter(self.cfg,other,Repository(self.repo.path))
            self.assertEqual(restarted.status(q.job_id,q.fingerprint),{"consent":"consumed","financial_state":None})
            with self.assertRaises(Conflict):
                restarted.reserve(q.job_id,q.fingerprint)
            self.assertEqual(other.one("SELECT COUNT(*) FROM budget_operations")[0],0)
        finally:
            other.conn.close()

    def test_concurrent_same_operation_one_winner_and_no_reuse(self):
        q=self.authorize(self.quote())
        barrier=threading.Barrier(2,timeout=10)
        def worker(_):
            db=DB(self.cfg.db_path)
            try:
                adapter=FinanceAdapter(self.cfg,db,Repository(self.repo.path))
                barrier.wait()
                try:
                    adapter.reserve(q.job_id,q.fingerprint)
                except Conflict:
                    return False
                adapter.mark_uncertain(q.job_id,q.fingerprint)
                return True
            finally:
                db.conn.close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            result=list(pool.map(worker,range(2)))
        self.assertEqual(sum(result),1)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations WHERE operation_key=?",(q.operation_key,))[0],1)
        self.adapter.reconcile(q.job_id,q.fingerprint,0,invoice_checked=True,session=self.session)
        self.assertEqual(self.state(q),"released")
        with self.assertRaises(Conflict):
            self.reserve(q)

    def test_owner_consent_revocation_and_rotation(self):
        q=self.quote()
        with self.assertRaisesRegex(Conflict,"owner_session_required"):
            self.adapter.authorize(q.job_id,q.fingerprint,confirmed=True)
        with self.assertRaisesRegex(Conflict,"owner_session_required"):
            self.adapter.authorize(q.job_id,q.fingerprint,confirmed=True,session="invalid")
        self.authorize(q)
        self.adapter.revoke(q.job_id,q.fingerprint,confirmed=True,session=self.session)
        with self.assertRaises(Conflict):
            self.reserve(q)
        with self.assertRaises(Conflict):
            self.authorize(q)
        second=self.authorize(self.quote("rotation"))
        from ai_studio import auth
        with patch.object(auth,"get_key",return_value="x"*43):
            with self.assertRaises(Conflict):
                self.reserve(second)

    def test_direct_terminal_replay_and_scope_lock(self):
        q=self.authorize(self.quote())
        rid=self.reserve(q)
        self.adapter.release(q.job_id,q.fingerprint,confirmed_refusal=True)
        with self.assertRaises(sqlite3.IntegrityError):
            self.adapter.guard.reserve_fixed("creative",q.task_id,"runway/gen4.5",.24,
                                             operation_key=q.operation_key,searches=0)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_reservations")[0],0)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.set_task(self.task,objective_id=self.db.add_objective("Moved"))
        self.db.conn.rollback()
        self.assertEqual(self.db.task(self.task)["objective_id"],self.oid)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0],1)

    def test_scope_change_between_commits_rolls_back_reservation(self):
        q=self.authorize(self.quote())
        real=self.adapter.guard.reserve_fixed
        def move_then_reserve(*args,**kwargs):
            other=DB(self.cfg.db_path)
            try:
                other.set_task(self.task,objective_id=other.add_objective("Moved between commits"))
            finally:
                other.conn.close()
            return real(*args,**kwargs)
        with patch.object(self.adapter.guard,"reserve_fixed",side_effect=move_then_reserve):
            with self.assertRaises(sqlite3.IntegrityError):
                self.reserve(q)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_reservations")[0],0)
        with self.assertRaises(Conflict):
            self.reserve(q)

    def test_common_maintenance_exclusive_refused(self):
        from ai_studio.process_lock import acquire, MaintenanceBusy
        with self.assertRaises(MaintenanceBusy):
            acquire(self.cfg.db_path,exclusive=True)
        self.db.conn.close()
        with acquire(self.cfg.db_path,exclusive=True):
            with self.assertRaises(MaintenanceBusy):
                DB(self.cfg.db_path)

    def child(self,q,mode):
        script = """
import os,sys
from pathlib import Path
from ai_studio.config import load_config
from ai_studio.db import DB
from ai_studio.multimedia.finance import FinanceAdapter
from ai_studio.multimedia.repository import Repository
from ai_studio.multimedia.contracts import Conflict
cfg=load_config(Path(sys.argv[1]))
cfg.data["budget"].update(daily_usd=5,monthly_usd=5,per_task_usd=5)
cfg.data["missions"]["max_usd_per_mission"]=5
db=DB(cfg.db_path)
a=FinanceAdapter(cfg,db,Repository(Path(sys.argv[1])/"cloud.sqlite"))
try:
    if sys.argv[4]=="before":
        a.guard.reserve_fixed=lambda *args,**kwargs: os._exit(73)
    a.reserve(sys.argv[2],sys.argv[3])
    if sys.argv[4]=="after":
        os._exit(74)
    a.mark_uncertain(sys.argv[2],sys.argv[3])
except Conflict:
    sys.exit(7)
finally:
    db.conn.close()
"""
        return subprocess.Popen([sys.executable,"-c",script,self.temp.name,q.job_id,q.fingerprint,mode],
                                stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)

    def finish_child(self,p):
        try:
            _,err=p.communicate(timeout=30)
            return p.returncode
        finally:
            if p.poll() is None:
                p.kill()
                p.communicate()

    def test_real_process_race_one_winner(self):
        q=self.authorize(self.quote())
        a=self.child(q,"race")
        b=self.child(q,"race")
        try:
            result=sorted((self.finish_child(a),self.finish_child(b)))
            self.assertEqual(result,[0,7])
        finally:
            for p in (a,b):
                if p.poll() is None:
                    p.kill();p.communicate()
        self.assertEqual(self.state(q),"uncertain")
        self.adapter.reconcile(q.job_id,q.fingerprint,0,invoice_checked=True,session=self.session)
        with self.assertRaises(Conflict):
            self.reserve(q)

    def test_abrupt_exit_before_and_after_reservation(self):
        q=self.authorize(self.quote("before"))
        self.assertEqual(self.finish_child(self.child(q,"before")),73)
        self.assertIsNone(self.state(q))
        with self.assertRaises(Conflict):
            self.reserve(q)
        z=self.authorize(self.quote("after"))
        self.assertEqual(self.finish_child(self.child(z,"after")),74)
        self.assertEqual(self.state(z),"active")
        with self.assertRaises(Conflict):
            self.reserve(z)
        with self.assertRaisesRegex(Conflict,"owner_session_required"):
            self.adapter.reconcile(z.job_id,z.fingerprint,0,invoice_checked=True)
        self.adapter.reconcile(z.job_id,z.fingerprint,0,invoice_checked=True,session=self.session)
        self.assertEqual(self.state(z),"released")

    def test_mission_and_order_identity_preserved_after_receipt(self):
        q=self.authorize(self.quote())
        self.reserve(q)
        self.adapter.release(q.job_id,q.fingerprint,confirmed_refusal=True)
        for sql,args in (("DELETE FROM objectives WHERE id=?",(self.oid,)),
                         ("UPDATE objectives SET id=id+100 WHERE id=?",(self.oid,)),
                         ("UPDATE tasks SET id=id+100 WHERE id=?",(self.task,))):
            with self.assertRaises(sqlite3.IntegrityError):
                self.db.conn.execute(sql,args)
            self.db.conn.rollback()
        from ai_studio.db import iso
        stamp=iso()
        order=self.db.run("INSERT INTO sales(id,created_at,amount,currency,recorded_at) VALUES (?,?,?,?,?)",
                          ("fixture-order",stamp,1,"USD",stamp))
        task=self.db.add_task("Order fixture","creative",order_ref=order)
        z=self.authorize(self.quote("order",task))
        self.reserve(z)
        self.adapter.release(z.job_id,z.fingerprint,confirmed_refusal=True)
        for sql in ("DELETE FROM sales WHERE rowid=?","UPDATE sales SET rowid=rowid+100 WHERE rowid=?",
                    "UPDATE sales SET id='other' WHERE rowid=?"):
            with self.assertRaises(sqlite3.IntegrityError):
                self.db.conn.execute(sql,(order,))
            self.db.conn.rollback()
        self.assertEqual(self.state(q),"released")
        self.assertEqual(self.state(z),"released")

    def test_foreign_handle_cannot_settle_active(self):
        q=self.authorize(self.quote())
        self.reserve(q)
        other=DB(self.cfg.db_path)
        try:
            foreign=FinanceAdapter(self.cfg,other,Repository(self.repo.path))
            with self.assertRaises(ValueError):
                foreign.settle(q.job_id,q.fingerprint,100000)
            with self.assertRaises(Conflict):
                foreign.mark_uncertain(q.job_id,q.fingerprint)
            self.assertEqual(self.state(q),"active")
        finally:
            other.conn.close()
        self.adapter.mark_uncertain(q.job_id,q.fingerprint)
        self.adapter.reconcile(q.job_id,q.fingerprint,0,invoice_checked=True,session=self.session)


if __name__=="__main__":
    unittest.main()
