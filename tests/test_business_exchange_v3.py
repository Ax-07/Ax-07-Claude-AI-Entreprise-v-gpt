import unittest
from ai_studio.business.crm import CRM, Conflict, exchange_v3, excel
from ai_studio.db import DB
import test_business_crm

class ExchangeV3Test(unittest.TestCase):
    setUp=test_business_crm.CRMTest.setUp

    def test_archived_company_merge_and_unknown_stop_roundtrip(self):
        org=self.crm.organization("Archived fixture")
        a=self.crm.contact("a@example.invalid",organization_id=org)
        b=self.crm.contact("b@example.invalid",organization_id=org)
        self.crm.merge(a,1,b,1)
        self.crm.suppress("b@example.invalid")
        self.crm.suppress("unknown@example.invalid")
        self.crm.archive(a,2)
        self.crm.archive_organization(org,1)
        for fmt,data in (("csv",exchange_v3.export_csv(self.crm)),("xlsx",excel.to_csv(exchange_v3.export_xlsx(self.crm),columns=3))):
            db=DB(self.path.with_name(fmt+".sqlite"))
            try:
                c=CRM(db);r=exchange_v3.import_csv(c,data)
                self.assertEqual((r["count"],r["merges"]),(2,1))
                self.assertEqual(len(c.search(archived=True)),2)
                self.assertTrue(c.organizations()[0]["archived"])
                for email in ("a@example.invalid","b@example.invalid","unknown@example.invalid"):
                    self.assertTrue(c.is_suppressed(email))
                with self.assertRaises(Conflict): exchange_v3.import_csv(c,data)
                self.assertEqual(len(c.search(archived=True)),2)
            finally: db.conn.close()
