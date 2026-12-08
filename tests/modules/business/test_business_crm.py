import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ai_studio.db import DB
from ai_studio import prospects
from ai_studio.business.crm import CRM, Conflict


class CRMTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "demo.sqlite"
        self.db = DB(self.path)
        self.addCleanup(self.db.conn.close)
        self.crm = CRM(self.db)

    def test_create_search_update_archive(self):
        org = self.crm.organization("Example Studio")
        cid = self.crm.contact(" Demo@Example.invalid ", "Demo", org)
        self.assertEqual(self.crm.search("demo")[0]["email"], "demo@example.invalid")
        self.assertEqual(self.crm.update_contact(cid, 1, name="New", organization_id=org), 2)
        with self.assertRaises(Conflict):
            self.crm.update_contact(cid, 1, name="Stale")
        self.crm.archive(cid, 2)
        self.assertEqual(self.crm.search(), [])
        self.assertEqual(self.db.one("SELECT count(*) FROM crm_history")[0], 4)
        with self.assertRaises(Conflict):
            self.crm.contact("demo@example.invalid")

    def test_legacy_and_stop(self):
        pid, _ = prospects.save(self.db, "legacy@example.invalid", "fixture", name="Legacy")
        prospects.set_status(self.db, "legacy@example.invalid", "stop")
        with self.assertRaises(Conflict):
            self.crm.contact("legacy@example.invalid")
        self.assertEqual(self.crm.project_legacy(), 1)
        self.assertEqual(self.crm.project_legacy(), 0)
        row = self.crm.search()[0]
        self.assertEqual(row["legacy_prospect_id"], pid)
        self.crm.archive(row["id"], 1)
        self.assertTrue(self.crm.is_suppressed("LEGACY@example.invalid"))
        self.assertEqual(prospects.get(self.db, "legacy@example.invalid")["status"], "stop")
        self.assertEqual(CRM(self.db).project_legacy(), 0)

    def test_suppress_known_and_unknown(self):
        prospects.save(self.db, "known@example.invalid", "fixture")
        self.crm.suppress("known@example.invalid")
        self.crm.suppress("future@example.invalid")
        self.crm.contact("future@example.invalid")
        self.assertTrue(self.crm.is_suppressed("future@example.invalid"))
        self.assertEqual(prospects.get(self.db, "known@example.invalid")["status"], "stop")

    def test_validation(self):
        for value in ("bad", "a@b", "a\n@example.invalid"):
            with self.assertRaises(ValueError):
                self.crm.contact(value)
        with self.assertRaises(ValueError):
            self.crm.contact("a@example.invalid", organization_id=999)
        with self.assertRaises(ValueError):
            self.crm.search(limit=True)
        self.assertEqual(self.crm.search("' OR 1=1 --"), [])

    def test_concurrent_update(self):
        cid = self.crm.contact("race@example.invalid")
        def update(name):
            db = DB(self.path)
            try:
                crm = CRM(db)
                try:
                    crm.update_contact(cid, 1, name=name)
                    return True
                except Conflict:
                    return False
            finally:
                db.conn.close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(update, ("One", "Two")))
        self.assertEqual(sorted(result), [False, True])
        self.assertEqual(self.crm.search()[0]["revision"], 2)
