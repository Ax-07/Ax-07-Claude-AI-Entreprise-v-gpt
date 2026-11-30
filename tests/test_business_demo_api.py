from test_server import ServerBase

class DemoApiTest(ServerBase):
    def test_isolation_and_protection(self):
        path="/api/business/demo"
        self.assertEqual(self.req("GET",path,session=False)[0],401)
        self.assertEqual(self.req("POST",path,{"action":"create"})[0],403)
        self.assertEqual(self.post(path,{"action":"create","email":"real@example.com"})[0],400)
        self.assertEqual(self.post(path,{"action":"create","email":"local@example.invalid","name":"Fictif"})[0],200)
        st,d,_=self.req("GET",path)
        self.assertEqual(st,200)
        self.assertEqual(d["mode"],"demo")
        self.assertIn("local@example.invalid",[r["email"] for r in d["contacts"]])
        self.assertIsNone(self.db.one("SELECT 1 FROM sqlite_master WHERE name='crm_contacts'"))
        self.assertEqual(self.post(path,{"action":"send_email","to":"local@example.invalid"})[0],400)
        self.assertEqual(self.db.one("SELECT count(*) FROM approvals")[0],0)

    def test_import_only_fictitious(self):
        import base64
        path="/api/business/demo"
        data=base64.b64encode(b"email,name,source,opposed\na@example.invalid,A,fixture,0\nb@example.com,B,fixture,0\n").decode()
        self.assertEqual(self.post(path,{"action":"import_csv","data":data})[0],400)
        self.assertEqual(len(self.req("GET",path)[1]["contacts"]),1)

    def test_bad_csv_is_client_error_without_partial_import(self):
        import base64
        path="/api/business/demo"
        data=base64.b64encode(b'email,name,source,opposed\na@example.invalid,A,fixture,0\n"unterminated').decode()
        self.assertEqual(self.post(path,{"action":"import_csv","data":data})[0],400)
        self.assertEqual(len(self.req("GET",path)[1]["contacts"]),1)

    def test_organization_lifecycle_and_isolation(self):
        path="/api/business/demo"
        self.assertEqual(self.post(path,{"action":"organization_create","name":"Real","profile":{"website":"https://example.com"}})[0],400)
        st,r,_=self.post(path,{"action":"organization_create","name":"Entreprise fixture","profile":{"kind":"partenaire","website":"https://fixture.invalid"}})
        self.assertEqual(st,200)
        oid=r["id"]
        self.assertEqual(self.post(path,{"action":"organization_create","name":"ENTREPRISE FIXTURE"})[0],400)
        st,r,_=self.post(path,{"action":"create","email":"linked@example.invalid","organization_id":oid,"profile":{"first_name":"Fictif"}})
        self.assertEqual(st,200)
        cid=r["id"]
        self.assertEqual(self.post(path,{"action":"organization_archive","id":oid,"revision":1})[0],400)
        self.assertEqual(self.post(path,{"action":"organization_update","id":oid,"revision":1,"name":"Fixture renommée"})[0],200)
        self.assertEqual(self.post(path,{"action":"update","id":cid,"revision":1,"name":"Fictif","organization_id":None})[0],200)
        self.assertEqual(self.post(path,{"action":"organization_archive","id":oid,"revision":2})[0],200)
        self.assertEqual(len(self.post(path,{"action":"organization_history","id":oid})[1]["history"]),3)
        self.assertIsNone(self.db.one("SELECT 1 FROM sqlite_master WHERE name='crm_organizations'"))
        self.assertEqual(self.db.one("SELECT count(*) FROM approvals")[0],0)

    def test_paged_and_versioned_routes_are_isolated(self):
        import base64
        path="/api/business/demo"
        self.assertEqual(self.post(path,{"action":"page","options":{"size":1}})[1]["total"],1)
        self.assertEqual(self.post(path,{"action":"page","options":{"size":1000}})[0],400)
        r=self.post(path,{"action":"export_csv_v2"})[1]
        self.assertIn(b"payload_json",base64.b64decode(r["data"]))
        self.assertEqual(self.post(path,{"action":"import_csv_v2","data":r["data"]})[0],400)
        self.assertEqual(self.post(path,{"action":"references","id":1})[1]["messages"],[])
        self.assertEqual(self.post(path,{"action":"legal_review_queue"})[1]["reviews"],[])
        self.assertIsNone(self.db.one("SELECT 1 FROM sqlite_master WHERE name='crm_legal_evidence'"))

    def test_edit_later_page_and_exact_lookup(self):
        path="/api/business/demo"
        for i in range(26):
            self.assertEqual(self.post(path,{"action":"create","email":f"page{i:02}@example.invalid"})[0],200)
        r=self.post(path,{"action":"page","options":{"size":25,"page":2,"archived":False}})[1]
        self.assertEqual((r["total"],len(r["rows"])),(27,2))
        c=r["rows"][-1]
        self.assertEqual(self.post(path,{"action":"update","id":c["id"],"revision":c["revision"],"name":"Page finale","profile":{"kind":"client"}})[0],200)
        result=self.post(path,{"action":"page","options":{"kind":"client","query":"Page finale"}})[1]
        self.assertEqual(result["total"],1)
        self.assertEqual(self.post(path,{"action":"lookup","entity":"contact","key":c["email"]})[1]["row"]["name"],"Page finale")
        self.assertEqual(self.post(path,{"action":"lookup","entity":"contact","key":"real@example.com"})[0],400)

    def test_rights_export_routes_and_isolation(self):
        import json,base64
        path="/api/business/demo"
        p=self.post(path,{"action":"rights_page","id":1,"section":"contacts","size":1})
        self.assertEqual(p[0],200)
        self.assertEqual(p[1]["rows"][0]["email"],"demo@example.invalid")
        self.assertEqual(self.post(path,{"action":"rights_page","id":True})[0],400)
        self.assertEqual(self.post(path,{"action":"rights_page","id":1,"section":"costs"})[0],400)
        r=self.post(path,{"action":"rights_export","id":1})
        self.assertEqual(r[0],200)
        self.assertFalse(json.loads(base64.b64decode(r[1]["data"]))["authorization"])
        self.assertIsNone(self.db.one("SELECT 1 FROM sqlite_master WHERE name='crm_contacts'"))
        self.assertEqual(self.req("POST",path,{"action":"rights_export","id":1},session=False)[0],401)
        self.assertEqual(self.req("POST",path,{"action":"rights_export","id":1})[0],403)

    def test_pipeline_demo_lifecycle_and_isolation(self):
        path="/api/business/demo"
        fields={"title":"Fixture","agent":"ventes","amount_cents":10000,"close_on":"","priority":3,"next_action":"","notes":""}
        self.assertEqual(self.req("POST",path,{"action":"pipeline_board"},session=False)[0],401)
        self.assertEqual(self.req("POST",path,{"action":"pipeline_board"})[0],403)
        self.assertEqual(len(self.post(path,{"action":"pipeline_board"})[1]["stages"]),12)
        st,r,_=self.post(path,{"action":"pipeline_create","contact_id":1,"stage_id":1,"board_revision":1,"fields":fields})
        self.assertEqual(st,200);oid=r["id"]
        move={"action":"pipeline_move","id":oid,"revision":1,"stage_id":2,"board_revision":1}
        self.assertEqual(self.post(path,move)[0],200)
        self.assertEqual(self.post(path,move)[0],400)
        self.assertEqual(self.post(path,{"action":"pipeline_board"})[1]["stats"]["weighted_cents"],1500)
        self.assertEqual(self.post(path,{"action":"pipeline_send","id":oid})[0],400)
        self.assertIsNone(self.db.one("SELECT 1 FROM sqlite_master WHERE name='crm_opportunities'"))
        for table in ("sales","approvals","costs","tasks"):
            self.assertEqual(self.db.one("SELECT count(*) FROM "+table)[0],0)

    def test_pipeline_analytics_isolated_and_read_only(self):
        path="/api/business/demo"
        f={"title":"Prévision fixture","agent":"ventes","amount_cents":12345,"close_on":"","priority":3,"next_action":"","notes":""}
        self.assertEqual(self.post(path,{"action":"pipeline_create","contact_id":1,"stage_id":1,"board_revision":1,"fields":f})[0],200)
        result=self.post(path,{"action":"pipeline_board"})[1]
        a=result["analytics"]
        self.assertIs(a["authorization"],False)
        self.assertEqual(a["horizons"][-1]["weighted_cents"],617)
        self.assertEqual(a["cohorts"][0]["created"],1)
        self.assertIsNone(a["cohorts"][0]["closed_win_rate_bps"])
        self.assertEqual(self.post(path,{"action":"pipeline_board"})[1]["analytics"],a)
        self.assertIsNone(self.db.one("SELECT 1 FROM sqlite_master WHERE name='crm_opportunities'"))
