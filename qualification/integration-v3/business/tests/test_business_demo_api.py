from test_server import ServerBase

class DemoApiTest(ServerBase):
    def post(self,path,body):
        if isinstance(body.get('action'),str) and body['action'].startswith(('billing_','support_','marketing_')):
            return self.req('POST',path,body,{'X-AI-Studio':'1','Origin':f'http://127.0.0.1:{self.port}'})
        return super().post(path,body)

    def test_marketing_owner_origin_closed_actions(self):
        path="/api/business/demo"
        request={"action":"marketing_board"}
        self.assertEqual(self.req("POST",path,request,session=False)[0],401)
        self.assertEqual(self.req("POST",path,request)[0],403)
        self.assertEqual(self.req("POST",path,request,{"X-AI-Studio":"1","Origin":"https://foreign.invalid"})[0],403)
        st,board,_=self.post(path,request)
        self.assertEqual(st,200)
        self.assertFalse(board["authorization"])
        self.assertEqual(board["brands"],[])
        payload={"action":"marketing_save","kind":"brand","key":"brand-demo","revision":0,"digest":None,"state":"draft","data":{"name":"Marque fictive","positioning":"Démo","tone":"Clair","language":"fr"},"confirm":True}
        self.assertEqual(self.post(path,{**payload,"confirm":False})[0],400)
        st,b,_=self.post(path,payload)
        self.assertEqual(st,200)
        self.assertEqual(b["revision"],1)
        self.assertEqual(self.post(path,{"action":"marketing_publish","key":"brand-demo"})[0],400)
        self.assertEqual(self.post(path,{"action":"marketing_history","kind":[],"key":"brand-demo"})[0],400)
        self.assertEqual(self.post(path,{**payload,"kind":[]})[0],400)
        self.assertEqual(self.post(path,{**request,"mode":"live"})[0],400)
        self.assertIsNone(self.db.one("SELECT 1 FROM sqlite_master WHERE name='crm_marketing_brands'"))
        for table in ("sales","tasks","costs","approvals","objectives"):
            self.assertEqual(self.db.one("SELECT count(*) FROM "+table)[0],0)

    def test_marketing_calendar_and_review_boundary(self):
        path="/api/business/demo"
        request={"action":"marketing_calendar","start":"2026-11-01","end":"2026-12-31","campaign_key":None,"state":None}
        self.assertEqual(self.req("POST",path,request,session=False)[0],401)
        self.assertEqual(self.req("POST",path,request)[0],403)
        self.assertEqual(self.req("POST",path,request,{"X-AI-Studio":"1","Origin":"https://foreign.invalid"})[0],403)
        st,result,_=self.post(path,request)
        self.assertEqual(st,200);self.assertEqual(result["items"],[])
        self.assertEqual(self.post(path,{**request,"state":"live"})[0],400)
        self.assertEqual(self.post(path,{**request,"start":"2027-01-01"})[0],400)
        self.assertEqual(self.post(path,{"action":"marketing_handoff","key":"item-missing"})[0],400)
        self.assertEqual(self.post(path,{"action":"marketing_attach_media","path":"outside"})[0],400)
        self.assertIsNone(self.db.one("SELECT 1 FROM sqlite_master WHERE name='crm_marketing_content_reviews'"))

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

    def test_commercial_api_cycle_and_no_real_effect(self):
        from test_business_commercial import offer,quote
        path="/api/business/demo"
        self.assertEqual(self.req("POST",path,{"action":"commercial_board"},session=False)[0],401)
        self.assertEqual(self.req("POST",path,{"action":"commercial_board"})[0],403)
        i=self.post(path,{"action":"commercial_offer","reference":"FIXTURE","fields":offer()})[1]
        decision={"action":"commercial_offer_decide","id":i["offer_id"],"revision":i["revision"],"digest":i["pending_version"]["digest"],"decision":"approve","confirm":True}
        self.assertEqual(self.post(path,{**decision,"confirm":False})[0],400)
        st,i,_=self.post(path,decision);self.assertEqual(st,200)
        st,q,_=self.post(path,{"action":"commercial_quote","contact_id":1,"contact_revision":1,"fields":quote(i["offer_id"],i["current_version"]["id"])})
        self.assertEqual(st,200)
        self.assertEqual(q["version"]["data"]["total_cents"],358)
        for action in ("submit","validate","accept"):
            st,q,_=self.post(path,{"action":"commercial_quote_decide","id":q["id"],"revision":q["revision"],"digest":q["version"]["digest"],"decision":action,"confirm":True})
            self.assertEqual(st,200)
        cmd={"action":"commercial_convert","id":q["id"],"revision":q["revision"],"digest":q["version"]["digest"],"confirm":True}
        st,o,_=self.post(path,cmd);self.assertEqual(st,200)
        self.assertEqual(self.post(path,cmd)[1],o)
        self.assertEqual(self.post(path,{"action":"commercial_mission","id":o["id"]})[1]["status"],"paused")
        self.assertEqual(self.post(path,{"action":"commercial_pay","id":o["id"]})[0],400)
        self.assertEqual(self.post(path,{"action":"commercial_send","id":q["id"]})[0],400)
        self.assertEqual(self.post(path,{"action":"commercial_pdf","id":q["id"],"version_id":999})[0],400)
        self.assertIsNone(self.db.one("SELECT 1 FROM sqlite_master WHERE name='crm_quotes'"))
        for table in ("sales","tasks","costs","approvals","objectives"):
            self.assertEqual(self.db.one("SELECT count(*) FROM "+table)[0],0)

    def test_commercial_extended_api_and_quality(self):
        from test_business_commercial_extended import extended_offer
        from test_business_commercial import quote
        path="/api/business/demo"
        p=self.post(path,{"action":"commercial_offer","reference":"EXTENDED","fields":extended_offer()})[1]
        i=self.post(path,{"action":"commercial_offer_decide","id":p["offer_id"],"revision":p["revision"],"digest":p["pending_version"]["digest"],"decision":"approve","confirm":True})[1]
        d=quote(i["offer_id"],i["current_version"]["id"],fee_cents=0,fee_tax_bps=0)
        d["lines"]=[{"offer_id":i["offer_id"],"version_id":i["current_version"]["id"],"quantity":2,"discount_bps":0,"variant":"PLUS","options":["EXTRA"],"promotion":"DEMO10"}]
        st,q,_=self.post(path,{"action":"commercial_quote","contact_id":1,"contact_revision":1,"fields":d})
        self.assertEqual(st,200);self.assertEqual(q["version"]["data"]["estimated_margin_cents"],210)
        for decision in ("submit","validate","accept"):
            st,q,_=self.post(path,{"action":"commercial_quote_decide","id":q["id"],"revision":q["revision"],"digest":q["version"]["digest"],"decision":decision,"confirm":True})
            self.assertEqual(st,200)
        st,o,_=self.post(path,{"action":"commercial_convert","id":q["id"],"revision":q["revision"],"digest":q["version"]["digest"],"confirm":True})
        self.assertEqual(st,200)
        payload={"action":"commercial_deliverable","id":o["id"],"previous":0,"title":"Fixture","text":"# Rapport fictif"}
        self.assertEqual(self.req("POST",path,payload)[0],403)
        st,r,_=self.post(path,payload);self.assertEqual(st,200)
        self.assertEqual(self.post(path,payload)[0],400)
        self.assertEqual(self.post(path,{"action":"commercial_deliverable_read","id":999,"deliverable_id":r["id"]})[0],400)
        decision={"action":"commercial_deliverable_decide","id":o["id"],"deliverable_id":r["id"],"digest":r["digest"],"verdict":"approve","reason":"Fixture","confirm":True}
        self.assertEqual(self.post(path,{**decision,"confirm":False})[0],400)
        self.assertEqual(self.post(path,decision)[0],200)
        self.assertEqual(self.post(path,decision)[0],400)
        self.assertIsNone(self.db.one("SELECT 1 FROM sqlite_master WHERE name='crm_demo_deliverables'"))

    def test_billing_demo_cycle_api_permissions_and_no_real_effect(self):
        from test_business_commercial import offer,quote
        from test_business_billing import due
        path="/api/business/demo"
        self.assertEqual(self.req("POST",path,{"action":"billing_board"},session=False)[0],401)
        self.assertEqual(self.req("POST",path,{"action":"billing_board"})[0],403)
        p=self.post(path,{"action":"commercial_offer","reference":"BILLING","fields":offer()})[1]
        i=self.post(path,{"action":"commercial_offer_decide","id":p["offer_id"],"revision":p["revision"],"digest":p["pending_version"]["digest"],"decision":"approve","confirm":True})[1]
        st,q,_=self.post(path,{"action":"commercial_quote","contact_id":1,"contact_revision":1,"fields":quote(i["offer_id"],i["current_version"]["id"])})
        self.assertEqual(st,200)
        for decision in ("submit","validate","accept"):
            st,q,_=self.post(path,{"action":"commercial_quote_decide","id":q["id"],"revision":q["revision"],"digest":q["version"]["digest"],"decision":decision,"confirm":True})
            self.assertEqual(st,200)
        st,o,_=self.post(path,{"action":"commercial_convert","id":q["id"],"revision":q["revision"],"digest":q["version"]["digest"],"confirm":True})
        self.assertEqual(st,200)
        st,result,_=self.post(path,{"action":"billing_plan","id":o["id"],"digest":o["digest"],"deposit_bps":0,"due_on":due(),"balance_due_on":due(60),"terms":"Fixture"})
        self.assertEqual(st,200);d=result["documents"][0]
        issue={"action":"billing_issue","id":d["id"],"revision":d["revision"],"digest":d["version"]["digest"],"confirm":True}
        self.assertEqual(self.post(path,{**issue,"confirm":False})[0],400)
        st,d,_=self.post(path,issue);self.assertEqual(st,200)
        st,i,_=self.post(path,{"action":"billing_propose_payment","id":d["id"],"digest":d["version"]["digest"],"amount_cents":358,"request_key":"api-fixture"})
        self.assertEqual(st,200)
        event=self.post(path,{"action":"billing_event_fixture","id":i["id"],"kind":"succeeded"})[1]
        apply={"action":"billing_event_apply","id":i["id"],"event":event,"confirm":True}
        self.assertEqual(self.post(path,apply)[0],400)
        self.assertEqual(self.post(path,{"action":"billing_decide_payment","id":i["id"],"revision":i["revision"],"digest":i["digest"],"decision":"approve","confirm":True})[0],200)
        self.assertEqual(self.post(path,{**apply,"event":{**event,"currency":"USD"}})[0],400)
        self.assertEqual(self.post(path,apply)[0],200)
        self.assertEqual(self.post(path,apply)[0],200)
        board=self.post(path,{"action":"billing_board"})[1]
        self.assertEqual(board["documents"][0]["balance"]["received_cents"],358)
        self.assertEqual(board["documents"][0]["balance"]["due_cents"],0)
        self.assertEqual(len(board["events"]),1)
        paid_credit={"action":"billing_credit_paid","id":d["id"],"digest":d["version"]["digest"],"amount_cents":58,"reason":"Avoir fictif après règlement","confirm":True}
        self.assertEqual(self.post(path,{**paid_credit,"confirm":False})[0],400)
        st,credit,_=self.post(path,paid_credit);self.assertEqual(st,200)
        st,credit,_=self.post(path,{"action":"billing_issue","id":credit["id"],"revision":credit["revision"],"digest":credit["version"]["digest"],"confirm":True});self.assertEqual(st,200)
        proposal={"action":"billing_propose_refund","id":d["id"],"digest":d["version"]["digest"],"receipt_intent_id":i["id"],"credit_id":credit["id"],"amount_cents":58,"request_key":"refund-api"}
        self.assertEqual(self.post(path,{**proposal,"credit_id":999})[0],400)
        st,r,_=self.post(path,proposal);self.assertEqual(st,200)
        event=self.post(path,{"action":"billing_event_fixture","id":r["id"],"kind":"succeeded"})[1]
        apply={"action":"billing_event_apply","id":r["id"],"event":event,"confirm":True}
        self.assertEqual(self.post(path,apply)[0],400)
        self.assertEqual(self.post(path,{"action":"billing_decide_payment","id":r["id"],"revision":r["revision"],"digest":r["digest"],"decision":"approve","confirm":True})[0],200)
        self.assertEqual(self.post(path,{**apply,"event":{**event,"receipt_intent_id":999}})[0],400)
        self.assertEqual(self.post(path,apply)[0],200)
        self.assertEqual(self.post(path,apply)[0],200)
        summary=self.post(path,{"action":"billing_reconcile"})[1]["orders"][0]["summary"]
        self.assertEqual((summary["received_cents"],summary["refunded_cents"],summary["net_received_cents"],summary["due_cents"],summary["refund_due_cents"]),(358,58,300,0,0))
        self.assertEqual(self.post(path,{"action":"billing_pay_real","id":i["id"]})[0],400)
        self.assertEqual(self.post(path,{"action":"billing_pdf","id":d["id"],"version_id":999})[0],400)
        self.assertIsNone(self.db.one("SELECT 1 FROM sqlite_master WHERE name='crm_billing_documents'"))
        for table in ("sales","tasks","costs","approvals","objectives"):
            self.assertEqual(self.db.one("SELECT count(*) FROM "+table)[0],0)

    def test_business_indicators_permissions_and_isolation(self):
        path="/api/business/demo"
        request={"action":"billing_indicators"}
        self.assertEqual(self.req("POST",path,request,session=False)[0],401)
        self.assertEqual(self.req("POST",path,request)[0],403)
        self.assertEqual(self.req("POST",path,request,{"X-AI-Studio":"1","Origin":"https://foreign.invalid"})[0],403)
        st,report,_=self.post(path,request)
        self.assertEqual(st,200)
        self.assertIs(report["authorization"],False)
        self.assertIs(report["reconciled"],True)
        self.assertEqual(report["finance"]["net_received_cents"],0)
        self.assertEqual(self.post(path,request)[1],report)
        self.assertEqual(self.post(path,{**request,"mode":"live"})[0],400)
        self.assertIsNone(self.db.one("SELECT 1 FROM sqlite_master WHERE name='crm_billing_documents'"))
        for table in ("sales","tasks","costs","approvals","objectives"):
            self.assertEqual(self.db.one("SELECT count(*) FROM "+table)[0],0)

    def test_indicator_period_export_permissions(self):
        import base64,json
        from datetime import date
        path="/api/business/demo"
        day=date.today().isoformat()
        query={"action":"billing_indicators","start":day,"end":day}
        st,report,_=self.post(path,query)
        self.assertEqual(st,200)
        self.assertEqual(report["periods"]["current"]["start"],day)
        exp={**query,"action":"billing_indicators_export","format":"json"}
        self.assertEqual(self.req("POST",path,exp,session=False)[0],401)
        self.assertEqual(self.req("POST",path,exp)[0],403)
        self.assertEqual(self.req("POST",path,exp,{"X-AI-Studio":"1","Origin":"https://foreign.invalid"})[0],403)
        st,result,_=self.post(path,exp)
        self.assertEqual(st,200)
        self.assertEqual(json.loads(base64.b64decode(result["data"])),report)
        self.assertEqual(self.post(path,{**exp,"format":"xlsx"})[0],400)
        self.assertEqual(self.post(path,{**query,"end":None})[0],400)
        self.assertEqual(self.post(path,{**query,"start":"2000-01-01"})[0],400)
        self.assertIsNone(self.db.one("SELECT 1 FROM sqlite_master WHERE name='crm_billing_documents'"))

    def test_billing_owner_origin_exports_and_closed_actions(self):
        path="/api/business/demo"
        request={"action":"billing_history","kind":"events","size":1}
        self.assertEqual(self.req("POST",path,request,{"X-AI-Studio":"1"},session=False)[0],401)
        self.assertEqual(self.req("POST",path,request,{"X-AI-Studio":"1"})[0],403)
        self.assertEqual(self.req("POST",path,request,{"X-AI-Studio":"1","Origin":"https://foreign.invalid"})[0],403)
        self.assertEqual(self.req("POST",path,request,{"X-AI-Studio":"1","Origin":f"http://127.0.0.1:{self.port}","Sec-Fetch-Site":"cross-site"})[0],403)
        st,page,_=self.post(path,request);self.assertEqual(st,200);self.assertEqual(page["rows"],[])
        self.assertEqual(self.post(path,{"action":"billing_export","kind":"events","format":"xlsx"})[0],400)
        self.assertEqual(self.post(path,{"action":"billing_history","kind":"sales"})[0],400)
        self.assertEqual(self.post(path,{"action":"billing_credit_paid","confirm":1})[0],400)
        self.assertEqual(self.post(path,{"action":"billing_refund_real"})[0],400)
        self.assertIsNone(self.db.one("SELECT 1 FROM sqlite_master WHERE name='crm_billing_documents'"))

    def test_support_owner_exact_origin_and_isolation(self):
        path="/api/business/demo"
        request={"action":"support_board"}
        self.assertEqual(self.req("POST",path,request,session=False)[0],401)
        self.assertEqual(self.req("POST",path,request)[0],403)
        self.assertEqual(self.req("POST",path,request,{"X-AI-Studio":"1","Origin":"https://foreign.invalid"})[0],403)
        st,report,_=self.post(path,request)
        self.assertEqual(st,200)
        self.assertEqual(report["orders"],[])
        self.assertIs(report["authorization"],False)
        self.assertEqual(self.post(path,{**request,"limit":26})[0],400)
        self.assertEqual(self.post(path,{**request,"mode":"live"})[0],400)
        self.assertEqual(self.post(path,{"action":"support_send_real"})[0],400)
        revise={"action":"support_revise","order_id":1,"revision":0,"digest":"bad","kind":"feedback","data":{"satisfied":True,"note":"Fictif","reason":"Correction"},"confirm":True}
        self.assertEqual(self.req("POST",path,revise,session=False)[0],401)
        self.assertEqual(self.req("POST",path,revise)[0],403)
        self.assertEqual(self.req("POST",path,revise,{"X-AI-Studio":"1","Origin":"https://foreign.invalid"})[0],403)
        self.assertEqual(self.post(path,{**revise,"mode":"live"})[0],400)
        self.assertEqual(self.post(path,{**revise,"confirm":False})[0],400)
        self.assertIsNone(self.db.one("SELECT 1 FROM sqlite_master WHERE name='crm_support_deliveries'"))
        for table in ("sales","tasks","costs","approvals","objectives"):
            self.assertEqual(self.db.one("SELECT count(*) FROM "+table)[0],0)
