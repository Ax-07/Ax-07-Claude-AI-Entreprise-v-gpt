"""Cloud branch itself still has the legacy guard; it must refuse without writing."""
from pathlib import Path
import tempfile
import unittest

from ai_studio.config import load_config
from ai_studio.db import DB
from ai_studio.multimedia.contracts import PaidDisabled
from ai_studio.multimedia.finance import FinanceAdapter
from ai_studio.multimedia.repository import Repository


class FinanceLegacyTests(unittest.TestCase):
    def test_legacy_guard_refused_without_any_financial_write(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = load_config(Path(d))
            db = DB(cfg.db_path)
            try:
                repo = Repository(Path(d)/"cloud.sqlite")
                before = db.one("SELECT COUNT(*) FROM kv")[0]
                with self.assertRaisesRegex(PaidDisabled,"r05_required"):
                    FinanceAdapter(cfg,db,repo)
                self.assertEqual(db.one("SELECT COUNT(*) FROM kv")[0],before)
                self.assertEqual(db.one("SELECT COUNT(*) FROM budget_reservations")[0],0)
                self.assertEqual(db.one("SELECT COUNT(*) FROM costs")[0],0)
            finally:
                db.conn.close()


from test_server import ServerBase


class FinanceOwnerRouteTests(ServerBase):
    def test_owner_origin_and_legacy_refusal(self):
        path="/api/creative/finance/"+"0"*32+"/prepare"
        body={"task_id":1}
        headers={"X-AI-Studio":"1","Origin":f"http://127.0.0.1:{self.port}"}
        self.assertEqual(self.req("POST",path,body,headers,session=False)[0],401)
        self.assertEqual(self.req("POST",path,body,{"X-AI-Studio":"1"})[0],403)
        self.assertEqual(self.req("POST",path,body,{**headers,"Origin":"http://evil.invalid"})[0],403)
        status,result,_=self.req("POST",path,body,headers)
        self.assertEqual(status,403)
        self.assertEqual(result["error"],"r05_required")
        self.assertEqual(self.req("POST",path.replace("/prepare","/reserve"),{},headers)[0],400)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_reservations")[0],0)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0],0)


class LegacyBackupCreativeTests(unittest.TestCase):
    def test_legacy_restore_refused_and_backup_scope_explicit(self):
        import json
        from ai_studio import backup
        from ai_studio.multimedia.backup_bridge import capture
        with tempfile.TemporaryDirectory() as d:
            cfg=load_config(Path(d))
            db=DB(cfg.db_path)
            try:
                repo=Repository(cfg.data_dir/"multimedia"/"jobs.sqlite3")
                dest=backup.make_backup(cfg,db,"legacy")
                self.assertIs(json.loads((dest/"manifeste.json").read_text(encoding="utf-8"))["creative_included"],False)
                with self.assertRaises(backup.BackupError):
                    backup.restore(cfg,"legacy",force=True)
                with self.assertRaisesRegex(PaidDisabled,"r05_backup_contract_required"):
                    capture(cfg,"unavailable")
                self.assertTrue(repo.path.is_file())
            finally:
                db.conn.close()
