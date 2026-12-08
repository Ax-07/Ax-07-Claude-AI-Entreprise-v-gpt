import io
import unittest
import zipfile
import openpyxl
from ai_studio.business.crm.excel import import_xlsx, export_xlsx
import test_business_crm

class ExcelTest(unittest.TestCase):
    setUp=test_business_crm.CRMTest.setUp

    def workbook(self, rows):
        book=openpyxl.Workbook()
        for row in rows: book.active.append(row)
        out=io.BytesIO()
        book.save(out); book.close()
        return out.getvalue()

    def test_roundtrip(self):
        self.crm.contact("demo@example.invalid","Démo")
        self.crm.suppress("demo@example.invalid")
        data=export_xlsx(self.crm)
        from ai_studio.db import DB
        from ai_studio.business.crm import CRM
        db=DB(self.path.with_name("roundtrip.sqlite"))
        try:
            crm=CRM(db)
            self.assertEqual(import_xlsx(crm,data),1)
            self.assertTrue(crm.is_suppressed("demo@example.invalid"))
            with self.assertRaises(ValueError): import_xlsx(crm,data)
        finally: db.conn.close()
        self.crm.contact("next@example.invalid","=1+1")
        book=openpyxl.load_workbook(io.BytesIO(export_xlsx(self.crm)))
        try:
            self.assertEqual(book.active["B3"].data_type,"s")
            self.assertEqual(book.active["B3"].value,"'=1+1")
        finally: book.close()
        data=self.workbook([["email","name","source","opposed"],["new@example.invalid","N","fixture",1]])
        self.assertEqual(import_xlsx(self.crm,data),1)
        self.assertTrue(self.crm.is_suppressed("new@example.invalid"))

    def test_formula_and_atomic_duplicate(self):
        header=["email","name","source","opposed"]
        with self.assertRaises(ValueError):
            import_xlsx(self.crm,self.workbook([header,["a@example.invalid","=1+1","fixture",0]]))
        with self.assertRaises(ValueError):
            import_xlsx(self.crm,self.workbook([header,["a@example.invalid","A","fixture",0],["a@example.invalid","B","fixture",0]]))
        self.assertEqual(self.crm.search(),[])

    def test_external_parts_and_bomb_refused(self):
        data=self.workbook([["email","name","source","opposed"]])
        for name,content in (("xl/externalLinks/externalLink1.xml",b"<x/>"),("xl/sharedStrings.xml",b"x"*4_000_001)):
            out=io.BytesIO()
            with zipfile.ZipFile(io.BytesIO(data)) as src,zipfile.ZipFile(out,"w",compression=zipfile.ZIP_DEFLATED) as dst:
                for n in src.namelist(): dst.writestr(n,src.read(n))
                dst.writestr(name,content)
            with self.assertRaises(ValueError): import_xlsx(self.crm,out.getvalue())

    def test_mismatched_row_coordinate_refused(self):
        data=self.workbook([["email","name","source","opposed"],["a@example.invalid","A","fixture",0]])
        out=io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(data)) as src,zipfile.ZipFile(out,"w") as dst:
            for n in src.namelist():
                payload=src.read(n)
                if n=="xl/worksheets/sheet1.xml":
                    self.assertIn(b'r="A2"',payload)
                    payload=payload.replace(b'r="A2"',b'r="A3"')
                dst.writestr(n,payload)
        with self.assertRaises(ValueError): import_xlsx(self.crm,out.getvalue())
        self.assertEqual(self.crm.search(),[])
