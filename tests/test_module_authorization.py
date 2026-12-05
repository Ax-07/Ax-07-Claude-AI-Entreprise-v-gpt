"""P2 autorisations exactes, reçus et coordination : uniquement fixtures."""
import copy
import subprocess
import sys
import json
from pathlib import Path
from unittest.mock import patch

from ai_studio import backup, module_authorization as ma, module_maintenance as mm
from ai_studio.db import DB
from ai_studio.llm import BudgetGuard, BudgetExceeded
from ai_studio.module_contracts import ModuleContractError
from ai_studio.process_lock import MaintenanceBusy, acquire
from test_core import Base
from test_server import ServerBase
from test_module_services import acquired


class AuthMixin:
    def init_case(self):
        self.ctx = acquired(self.cfg, self.db)
        self.content = b"fictif"
        self.ref = ma.fixture_reference("asset-test", 1, self.content)

    def propose(self, operation="operation", micros=20000):
        return ma.propose(self.ctx, module_id="demo_write", operation_id=operation,
                          micros=micros, reference=self.ref)

    def approve(self, req):
        # Appel interne de recette, frontière HTTP vérifiée séparément.
        return ma.decide_owner(self.cfg, self.db, req["id"],
                               {"decision": "approve", "digest": req["digest"]})

    def reserve(self, req, payload=None, **kw):
        args = {"asset_id": "asset-test", "revision": 1, "fixture_content": self.content}
        args.update(kw)
        return ma.reserve_authorized(self.ctx, req["id"], req["payload"] if payload is None else payload, **args)


class OwnerHTTPTest(AuthMixin, ServerBase):
    def test_exact_authenticated_decision_and_receipt(self):
        self.init_case()
        req = self.propose()
        url = "/api/module-finance/%d" % req["id"]
        body = {"decision": "approve", "digest": req["digest"]}
        origin = {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"}
        self.assertEqual(self.req("GET", url, session=False)[0], 401)
        self.assertEqual(self.req("POST", url, body, origin, session=False)[0], 401)
        self.assertEqual(self.post(url, body)[0], 403)
        self.assertEqual(self.req("POST", url, body, {"X-AI-Studio": "1", "Origin": "https://example.invalid"})[0], 403)
        self.assertEqual(self.post("/api/approvals/%d" % req["id"], {"decision": "approve"})[0], 400)
        self.assertEqual(self.req("POST", url, {"decision": "approve", "digest": "0"*64}, origin)[0], 409)
        self.assertEqual(self.req("GET", url)[1]["digest"], req["digest"])
        self.assertEqual(self.req("POST", url, body, origin)[0], 200)
        with self.reserve(req) as reservation:
            reservation.settle(.01)
        status, receipt, _ = self.req("GET", url)
        self.assertEqual(status, 200)
        self.assertEqual(receipt["status"], "consumed")
        self.assertEqual(receipt["reservation"]["state"], "settled")
        self.assertNotIn("owner_authorization", receipt)
        self.assertEqual(self.req("POST", url, body, origin)[0], 409)


class AuthorizationTest(AuthMixin, Base):
    def setUp(self):
        super().setUp()
        self.init_case()

    def test_pending_revoked_and_direct_bypass_refused(self):
        req = self.propose()
        with self.assertRaises(ModuleContractError):
            with self.reserve(req):
                self.fail("pending")
        self.approve(req)
        ma.decide_owner(self.cfg, self.db, req["id"], {"decision": "reject", "digest": req["digest"]})
        with self.assertRaises(ModuleContractError):
            with self.reserve(req):
                self.fail("revoked")
        with self.assertRaises(ModuleContractError):
            BudgetGuard(self.cfg, self.db).reserve_fixed("pdg", self.ctx.task["id"], ma.MODEL, .02,
                operation_key=ma.key(req["payload"]), expected_attempts=self.ctx.task["attempts"])
        with self.assertRaises(ValueError):
            BudgetGuard(self.cfg, self.db).reserve_fixed("pdg", self.ctx.task["id"], ma.MODEL, .02)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0], 0)

    def test_parameters_reference_and_task_change_refused(self):
        req = self.propose()
        self.approve(req)
        for field, value in (("micros", 10000), ("operation", "other"), ("module", "other"), ("mode", "real")):
            payload = dict(req["payload"], **{field: value})
            with self.assertRaises(ModuleContractError):
                with self.reserve(req, payload):
                    self.fail("modifié")
        for kw in ({"asset_id": "other"}, {"revision": 2}, {"fixture_content": b"changed"}):
            with self.assertRaises(ModuleContractError):
                with self.reserve(req, **kw):
                    self.fail("reference")
        self.db.set_task(self.ctx.task["id"], order_ref=88)
        with self.assertRaises(ModuleContractError):
            with self.reserve(req):
                self.fail("order")
        self.assertEqual(self.db.approval(req["id"])["status"], "approved")
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0], 0)

    def test_expired_and_legal_block_refused(self):
        req = self.propose()
        self.approve(req)
        with patch("ai_studio.module_authorization.time.time", return_value=req["payload"]["expires"]):
            with self.assertRaises(ModuleContractError):
                with self.reserve(req):
                    self.fail("expired")
        self.db.set_approval(req["id"], legal_block=1)
        with self.assertRaises(ModuleContractError):
            with self.reserve(req):
                self.fail("legal")
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0], 0)

    def test_budget_and_transaction_failure_preserve_approval(self):
        req = self.propose("expensive", 500000)
        self.approve(req)
        with self.assertRaises(BudgetExceeded):
            with self.reserve(req):
                self.fail("budget")
        self.assertEqual(self.db.approval(req["id"])["status"], "approved")
        req = self.propose("rollback")
        self.approve(req)
        self.db.run("CREATE TRIGGER fail_reserve BEFORE INSERT ON budget_operations BEGIN SELECT RAISE(ABORT,'fictif'); END")
        import sqlite3
        with self.assertRaises(sqlite3.IntegrityError):
            with self.reserve(req):
                self.fail("rollback")
        self.assertEqual(self.db.approval(req["id"])["status"], "approved")
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_reservations")[0], 0)
        self.db.run("DROP TRIGGER fail_reserve")
        with self.reserve(req) as reservation:
            reservation.confirmed_refusal()
        self.assertEqual(ma.receipt(self.cfg, self.db, req["id"])["reservation"]["state"], "released")

    def test_two_processes_same_authorization(self):
        req = self.propose()
        self.approve(req)
        script = """
import json,sys,time
from pathlib import Path
from ai_studio.config import load_config
from ai_studio.db import DB
from ai_studio.tools import ToolContext
from ai_studio.module_authorization import reserve_authorized
from ai_studio.module_contracts import ModuleContractError
from ai_studio.llm import BudgetExceeded,LLMError
cfg=load_config(Path(sys.argv[1])); db=DB(cfg.db_path)
req=json.loads(sys.argv[2]); ctx=ToolContext(cfg,db,'pdg',db.task(req['payload']['task_id']),['pdg'])
try:
    with reserve_authorized(ctx,req['id'],req['payload'],asset_id='asset-test',revision=1,fixture_content=b'fictif') as r:
        r.settle(.01)
    print('ok')
except (BudgetExceeded,LLMError,ModuleContractError):
    print('refus')
finally:
    db.conn.close()
"""
        procs = [subprocess.Popen([sys.executable, "-c", script, str(self.dir), json.dumps(req)],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(2)]
        try:
            values = []
            for p in procs:
                out, err = p.communicate(timeout=90)
                self.assertEqual(p.returncode, 0, err)
                values.append(out.strip())
            self.assertEqual(sorted(values), ["ok", "refus"])
        finally:
            for p in procs:
                if p.poll() is None:
                    p.kill()
                    p.communicate()
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0], 1)
        self.assertEqual(ma.receipt(self.cfg, self.db, req["id"])["status"], "consumed")

    def test_restore_cannot_reactivate_authorization_or_lose_receipt(self):
        req = self.propose()
        self.approve(req)
        backup.make_backup(self.cfg, self.db, "before")
        with self.reserve(req) as reservation:
            reservation.settle(.01)
        backup.make_backup(self.cfg, self.db, "after")
        self.db.conn.close()
        try:
            with self.assertRaisesRegex(backup.BackupError, "P2"):
                backup.restore(self.cfg, "before", force=True)
            backup.restore(self.cfg, "after", force=True)
        finally:
            self.db = DB(self.cfg.db_path)
        self.assertEqual(ma.receipt(self.cfg, self.db, req["id"])["status"], "consumed")
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0], 1)

    def test_dedicated_store_refusal_and_maintenance_barrier(self):
        backup.make_backup(self.cfg, self.db, "clean")
        self.db.conn.close()
        dedicated = self.cfg.data_dir / "automation.db"
        dedicated.write_bytes(b"fixture")
        try:
            with self.assertRaisesRegex(backup.BackupError, "Store"):
                backup.make_offline_backup(self.cfg, "refused")
            with self.assertRaisesRegex(backup.BackupError, "Store"):
                backup.restore(self.cfg, "clean", force=True)
            self.assertEqual(dedicated.read_bytes(), b"fixture")
            dedicated.unlink()
            with mm.module_access(self.cfg):
                with self.assertRaises(MaintenanceBusy):
                    acquire(self.cfg.db_path, exclusive=True)
                with self.assertRaises(backup.BackupError):
                    backup.restore(self.cfg, "clean", force=True)
        finally:
            self.db = DB(self.cfg.db_path)
