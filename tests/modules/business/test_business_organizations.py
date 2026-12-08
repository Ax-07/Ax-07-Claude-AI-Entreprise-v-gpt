import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from ai_studio.db import DB
from ai_studio.business.crm import CRM, Conflict
import test_business_crm


class OrganizationsTest(unittest.TestCase):
    setUp=test_business_crm.CRMTest.setUp

    def test_create_update_search_archive_history_and_duplicate(self):
        org=self.crm.organization("Studio Exemple",{"sector":"Vidéo","kind":"fournisseur","website":"https://example.invalid"})
        with self.assertRaises(Conflict): self.crm.organization("  STUDIO   EXEMPLE ")
        self.assertEqual(self.crm.organizations("vidéo")[0]["id"],org)
        self.assertEqual(self.crm.update_organization(org,1,name="Studio Nova",profile={"kind":"partenaire"}),2)
        with self.assertRaises(Conflict): self.crm.update_organization(org,1,name="Stale")
        self.assertEqual(self.crm.archive_organization(org,2),3)
        self.assertEqual(self.crm.organizations(archived=False),[])
        self.assertEqual(self.crm.organizations(archived=True)[0]["name"],"Studio Nova")
        self.assertEqual([r["action"] for r in self.crm.history(org,"organization")],["created","updated","archived"])
        with self.assertRaises(Conflict): self.crm.organization("studio nova")

    def test_affiliation_preserved_and_archive_protected(self):
        org=self.crm.organization("Org")
        cid=self.crm.contact("a@example.invalid","A",org)
        self.crm.update_contact(cid,1,name="Renamed")
        self.assertEqual(self.crm.search()[0]["organization_id"],org)
        with self.assertRaises(Conflict): self.crm.archive_organization(org,1)
        self.crm.update_contact(cid,2,name="Renamed",organization_id=None)
        self.crm.archive_organization(org,1)
        with self.assertRaises(ValueError): self.crm.contact("b@example.invalid",organization_id=org)
        self.assertEqual(self.crm.organizations()[0]["active_contacts"],0)
        self.crm.archive(cid,3)
        self.assertEqual(self.crm.search(archived=True)[0]["id"],cid)

    def test_concurrent_archive_and_attach(self):
        org=self.crm.organization("Org")
        cid=self.crm.contact("race@example.invalid")
        barrier=Barrier(2)
        def run(action):
            db=DB(self.path)
            try:
                crm=CRM(db)
                barrier.wait(timeout=30)
                try:
                    if action=="archive": crm.archive_organization(org,1)
                    else: crm.update_contact(cid,1,name="",organization_id=org)
                    return True
                except (Conflict,ValueError): return False
            finally: db.conn.close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(run,("archive","attach"))),[False,True])
        self.assertFalse(self.crm.organizations()[0]["archived"] and self.crm.search()[0]["organization_id"]==org)

    def test_profile_validation_and_merge_conflict(self):
        a=self.crm.contact("a@example.invalid",profile={"kind":"client","first_name":"Alpha","preference":"email"})
        b=self.crm.contact("b@example.invalid",profile={"kind":"prospect","first_name":"Beta"})
        self.crm.suppress("b@example.invalid")
        with self.assertRaises(Conflict): self.crm.merge(a,1,b,1)
        self.assertEqual(len(self.crm.search()),2)
        self.assertTrue(self.crm.is_suppressed("b@example.invalid"))
        with self.assertRaises(ValueError): self.crm.update_contact(a,1,name="A",profile={"consent":True})
        with self.assertRaises(ValueError): self.crm.update_contact(a,1,name="A",profile={"website":"javascript:alert(1)"})
        self.assertEqual(self.crm.search("Alpha")[0]["id"],a)
        self.assertEqual(self.crm.update_contact(a,1,name="A",profile={"notes":"Note fictive"}),2)
        self.assertEqual(self.crm.search("Alpha")[0]["notes"],"Note fictive")

    def test_archived_company_keeps_historical_contact(self):
        org=self.crm.organization("Org")
        cid=self.crm.contact("a@example.invalid",organization_id=org)
        self.crm.suppress("a@example.invalid")
        self.crm.archive(cid,1)
        self.crm.archive_organization(org,1)
        self.assertEqual(self.crm.search(archived=True)[0]["organization_id"],org)
        self.assertTrue(self.crm.is_suppressed("a@example.invalid"))

    def test_reopen_preserves_profiles_and_schema(self):
        org=self.crm.organization("Org",{"sector":"Conseil"})
        cid=self.crm.contact("a@example.invalid",organization_id=org,profile={"function":"Direction"})
        d=DB(self.path)
        try:
            c=CRM(d)
            self.assertEqual(c.organizations()[0]["sector"],"Conseil")
            self.assertEqual(c.search("Direction")[0]["id"],cid)
            self.assertEqual(d.one("SELECT version FROM crm_schema_features WHERE name='b4'")[0],4)
        finally: d.conn.close()
