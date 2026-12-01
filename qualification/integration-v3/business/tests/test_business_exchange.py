import unittest
import io
import csv
from ai_studio.db import DB
from ai_studio.business.crm import CRM, Conflict, exchange, excel, paging
import test_business_crm

class ExchangeTest(unittest.TestCase):
    setUp=test_business_crm.CRMTest.setUp

    def test_roundtrip_csv_and_xlsx(self):
        org=self.crm.organization("=Entreprise",{"sector":"Vidéo"})
        cid=self.crm.contact("a@example.invalid","=Nom",org,profile={"first_name":"Émile","notes":"=1+1"})
        self.crm.tags(cid,1,["VIP"])
        self.crm.suppress("a@example.invalid")
        for fmt,data in (("csv",exchange.export_csv(self.crm)),("xlsx",excel.to_csv(exchange.export_xlsx(self.crm),columns=3))):
            db=DB(self.path.with_name(fmt+".sqlite"))
            try:
                c=CRM(db)
                self.assertEqual(exchange.import_csv(c,data),{"count":1,"organizations":1})
                row=c._snapshot(c.search()[0]["id"])
                self.assertEqual((row["name"],row["notes"],row["tags"]),("=Nom","=1+1",["vip"]))
                self.assertTrue(c.is_suppressed("a@example.invalid"))
                self.assertEqual(c.organizations()[0]["name"],"=Entreprise")
                with self.assertRaises(Conflict): exchange.import_csv(c,data)
                self.assertEqual(len(c.search()),1)
            finally: db.conn.close()

    def test_import_atomic_unknown_org_and_bad_json(self):
        data=exchange.export_csv(self.crm)
        out=io.StringIO(newline="")
        w=csv.writer(out)
        w.writerow(exchange.HEADER)
        w.writerow(["2","organization",'{"name":"Fixture","profile":{}}'])
        w.writerow(["2","contact",'{"email":"a@example.invalid","name":"A","source":"fixture","organization":"Missing","profile":{},"tags":[],"opposed":false}'])
        with self.assertRaises(Conflict): exchange.import_csv(self.crm,out.getvalue().encode())
        self.assertEqual(self.crm.organizations(),[])
        with self.assertRaises(ValueError): exchange.read(data+b'2,contact,"{""email"":1,""email"":2}"\n')

    def test_global_page_filters_and_sort(self):
        for i in range(105):
            self.crm.contact(f"{i:03}@example.invalid",f"Contact {104-i:03}")
        self.crm.suppress("104@example.invalid")
        r=paging.page(self.crm,{"page":2,"size":100,"sort":"name"})
        self.assertEqual((r["total"],len(r["rows"])),(105,5))
        self.assertEqual(r["rows"][0]["email"],"004@example.invalid")
        self.assertEqual(paging.page(self.crm,{"opposed":"yes"})["rows"][0]["email"],"104@example.invalid")
        with self.assertRaises(ValueError): paging.page(self.crm,{"sort":"id; DROP TABLE crm_contacts"})
