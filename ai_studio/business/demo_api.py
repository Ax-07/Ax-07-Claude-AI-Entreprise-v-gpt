"""Only fictitious CRM data, scoped to a server-owned temporary DB."""
import base64
import csv
import io
from urllib.parse import urlsplit
from .crm import CRM, Conflict
from .crm.store import email_key, clean, organization_key
from .crm import excel, exchange, exchange_v3, paging, evidence, retention, rights
from ..db import DB

def fictional(email):
    email=email_key(email)
    if not email.endswith(".invalid"):
        raise ValueError("Adresse fictive .invalid obligatoire")
    return email

def fictional_profile(data):
    if data is None:
        return None
    if not isinstance(data,dict):
        raise ValueError("Profil invalide")
    website=data.get("website","")
    if not isinstance(website,str):
        raise ValueError("Site fictif invalide")
    if website and not (urlsplit(website).hostname or "").lower().endswith(".invalid"):
        raise ValueError("Site fictif .invalid obligatoire")
    return data


def commercial_action(c, action, body, cfg=None, *, allowed=None):
    """Opérations catalogue et devis communes à la démonstration et au mode réel (c : Commercial).
    allowed : sous-ensemble autorisé (mode réel : pas de commande, livrable ni mission)."""
    from . import quote_pdf, deliverable_review
    operations={"commercial_board","commercial_offer","commercial_offer_decide","commercial_quote","commercial_quote_decide",
                "commercial_convert","commercial_pdf","commercial_quality","commercial_mission","commercial_history","commercial_versions","commercial_duplicate","commercial_deliverable","commercial_deliverable_decide","commercial_deliverable_read"}
    if action not in operations or (allowed is not None and action not in allowed): raise ValueError("Unknown commercial action")
    if action=="commercial_board": return c.board()
    if action=="commercial_offer": return c.propose_offer(body.get("reference"),body.get("fields"),body.get("id"),body.get("revision"),body.get("legacy_id"))
    if action=="commercial_duplicate": return c.duplicate_offer(body.get("id"),body.get("revision"),body.get("digest"),body.get("reference"),body.get("confirm"))
    if action=="commercial_offer_decide": return c.decide_offer(body.get("id"),body.get("revision"),body.get("digest"),body.get("decision"),body.get("confirm"))
    if action=="commercial_quote": return c.save_quote(body.get("contact_id"),body.get("contact_revision"),body.get("fields"),body.get("id"),body.get("revision"))
    if action=="commercial_quote_decide": return c.decide_quote(body.get("id"),body.get("revision"),body.get("digest"),body.get("decision"),body.get("confirm"))
    if action=="commercial_convert": return c.convert(body.get("id"),body.get("revision"),body.get("digest"),body.get("confirm"))
    if action=="commercial_deliverable": return deliverable_review.submit(c,body.get("id"),body.get("previous"),body.get("title"),body.get("text"))
    if action=="commercial_deliverable_decide": return deliverable_review.decide(c,body.get("id"),body.get("deliverable_id"),body.get("digest"),body.get("verdict"),body.get("reason"),body.get("confirm"))
    if action=="commercial_deliverable_read": return deliverable_review.read(c,body.get("id"),body.get("deliverable_id"))
    if action=="commercial_mission": return c.mission(body.get("id"))
    if action=="commercial_history": return c.history(body.get("entity"),body.get("id"),body.get("after",0))
    if action=="commercial_versions": return {"versions":c.versions(body.get("entity"),body.get("id"))}
    if action in ("commercial_pdf","commercial_quality"):
        number,v=c.quote_document(body.get("id"),body.get("version_id"))
        if action=="commercial_quality": return quote_pdf.inspect(number,v["seq"],v["data"])
        raw=quote_pdf.render(number,v["seq"],v["data"],cfg)
        return {"data":base64.b64encode(raw).decode("ascii"),"filename":number+"-v"+str(v["seq"])+".pdf"}
    raise ValueError("Unknown commercial action")


def crm_action(crm, action, body, *, email, profile, source):
    """Opérations CRM communes à la démonstration et à la vraie base.

    email/profile : validateurs (fictifs .invalid en démonstration, CRM natif sur la vraie base).
    Renvoie NotImplemented si l'action n'est pas une opération CRM.
    """
    if action=="retention_decide":
        return retention.decide(crm,body.get("id"),body.get("revision"),body.get("category"),body.get("decision"),body.get("reason"))
    if action=="retention_due":
        return {"reviews":retention.due(crm)}
    if action=="retention_list":
        return {"reviews":retention.listing(crm,body.get("id"))}
    if action=="rights_page":
        return rights.page(crm,body.get("id"),body.get("section","contacts"),body.get("after",0),body.get("size",25))
    if action=="rights_export":
        return {"data":base64.b64encode(rights.export(crm,body.get("id"))).decode("ascii")}
    if action=="dossier":
        return retention.dossier(crm,body.get("id"))
    if action=="references":
        return evidence.references(crm,body.get("id"),message_before=body.get("message_before"),document_before=body.get("document_before"))
    if action=="legal_list":
        return {"evidence":evidence.listing(crm,body.get("id"))}
    if action=="legal_review_queue":
        return {"reviews":evidence.review_queue(crm)}
    if action=="legal_record":
        return {"id":evidence.record(crm,body.get("id"),body.get("revision"),purpose=body.get("purpose"),channel=body.get("channel"),basis=body.get("basis"),evidence_ref=body.get("evidence_ref"),review_on=body.get("review_on"))}
    if action=="legal_withdraw":
        return {"id":evidence.withdraw(crm,body.get("id"),body.get("revision"),body.get("evidence_id"))}
    if action=="lookup":
        entity=body.get("entity")
        if entity=="contact":
            row=crm.conn.execute("SELECT id FROM crm_contacts WHERE email=? AND archived=0",(email(body.get("key")),)).fetchone()
            if not row: raise ValueError("Contact actif introuvable")
            return {"row":crm._snapshot(row["id"])}
        if entity=="organization":
            key=organization_key(clean(body.get("key"),required=True))
            rows=[dict(r) for r in crm.conn.execute("SELECT * FROM crm_organizations WHERE archived=0") if organization_key(r["name"])==key]
            if len(rows)!=1: raise ValueError("Entreprise active introuvable ou ambiguë")
            return {"row":rows[0]}
        raise ValueError("Invalid lookup entity")
    if action=="page":
        return paging.page(crm,body.get("options",{}))
    if action in ("export_csv_v2","export_xlsx_v2","export_csv_v3","export_xlsx_v3"):
        engine=exchange_v3 if action.endswith("_v3") else exchange
        data=engine.export_xlsx(crm) if "xlsx" in action else engine.export_csv(crm)
        return {"data":base64.b64encode(data).decode("ascii")}
    if action in ("import_csv_v2","import_xlsx_v2","import_csv_v3","import_xlsx_v3"):
        encoded=body.get("data")
        if not isinstance(encoded,str) or len(encoded)>80_000: raise ValueError("Fichier limité à 60 ko")
        data=base64.b64decode(encoded,validate=True)
        if "xlsx" in action: data=excel.to_csv(data,columns=3)
        engine=exchange_v3 if action.endswith("_v3") else exchange
        return engine.import_csv(crm,data,email,profile)
    if action=="create":
        return {"id":crm.contact(email(body.get("email")),body.get("name",""),
                organization_id=body.get("organization_id"),source=source,profile=profile(body.get("profile")))}
    if action=="update":
        args={"name":body.get("name"),"profile":profile(body.get("profile"))}
        if "organization_id" in body:
            args["organization_id"]=body["organization_id"]
        return {"revision":crm.update_contact(body.get("id"),body.get("revision"),**args)}
    if action=="organization_create":
        return {"id":crm.organization(body.get("name"),profile(body.get("profile")))}
    if action=="organization_update":
        return {"revision":crm.update_organization(body.get("id"),body.get("revision"),name=body.get("name"),
                profile=profile(body.get("profile")))}
    if action=="organization_archive":
        return {"revision":crm.archive_organization(body.get("id"),body.get("revision"))}
    if action=="organization_history":
        return {"history":crm.history(body.get("id"),"organization")}
    if action=="tags":
        return {"revision":crm.tags(body.get("id"),body.get("revision"),body.get("tags"))}
    if action=="suppress":
        crm.suppress(email(body.get("email")))
        return {"ok":True}
    if action=="archive":
        crm.archive(body.get("id"),body.get("revision"))
        return {"ok":True}
    if action=="merge":
        return {"revision":crm.merge(body.get("target"),body.get("target_revision"),body.get("source"),body.get("source_revision"))}
    if action=="history":
        return {"history":crm.history(body.get("id"))}
    if action in ("import_csv","import_xlsx"):
        encoded=body.get("data")
        if not isinstance(encoded,str) or len(encoded)>80_000:
            raise ValueError("Fichier limité à 60 ko")
        data=base64.b64decode(encoded,validate=True)
        if action=="import_xlsx":
            data=excel.to_csv(data)
        try:
            reader=csv.reader(io.StringIO(data.decode("utf-8-sig"),newline=""),strict=True)
            next(reader,None)
            for row in reader:
                if not row: raise ValueError("Invalid row")
                email(row[0])
            return {"count":crm.import_csv(data)}
        except csv.Error as e:
            raise ValueError("CSV invalide") from e
    if action in ("export_csv","export_xlsx"):
        data=excel.export_xlsx(crm) if action=="export_xlsx" else crm.export_csv()
        return {"data":base64.b64encode(data).decode("ascii")}
    return NotImplemented


def dispatch(path, method, query, body, cfg=None):
    db=DB(path)
    try:
        crm=CRM(db)
        if not db.kv_get("crm_demo_initialized"):
            with crm.transaction():
                oid=crm._organization("Entreprise fictive",{"sector":"Démonstration","website":"https://example.invalid"})
                crm._contact("demo@example.invalid","Contact fictif",oid,"demo")
                db.conn.execute("INSERT INTO kv(k,v) VALUES ('crm_demo_initialized','1')")
        if method=="GET":
            def entries(archived):
                return [{**crm._snapshot(r["id"]),"opposed":crm.is_suppressed(r["email"])}
                        for r in crm.search(query,200,archived=archived)]
            return {"mode":"demo","contacts":entries(False),"archived_contacts":entries(True),
                    "organizations":crm.organizations(),"limit":200}
        action=body.get("action")
        if isinstance(action,str) and action.startswith("marketing_"):
            from .marketing import Marketing
            fields={"marketing_board":{"action"},
                    "marketing_history":{"action","kind","key"},
                    "marketing_save":{"action","kind","key","revision","digest","state","data","confirm"},
                    "marketing_calendar":{"action","start","end","campaign_key","state"},
                    "marketing_review":{"action","key","item_revision","item_digest","revision","digest","state","text","reason","confirm"},
                    "marketing_review_history":{"action","key"},
                    "marketing_handoff":{"action","key"}}
            if action not in fields or set(body)!=fields[action]: raise ValueError("Action ou paramètres marketing invalides")
            service=Marketing(db,crm)
            if action=="marketing_board": return service.board()
            if action=="marketing_history": return service.history(body["kind"],body["key"])
            if action=="marketing_calendar": return service.calendar(body["start"],body["end"],body["campaign_key"],body["state"])
            if action=="marketing_review": return service.review(body["key"],body["item_revision"],body["item_digest"],body["revision"],body["digest"],body["state"],body["text"],body["reason"],body["confirm"])
            if action=="marketing_review_history": return service.review_history(body["key"])
            if action=="marketing_handoff": return service.handoff(body["key"])
            return service.save(body["kind"],body["key"],body["revision"],body["digest"],body["state"],body["data"],body["confirm"])
        if isinstance(action,str) and action.startswith("support_"):
            from .support import Support
            fields={"support_board":({"action"},{"after","limit"}),
                    "support_deliver":({"action","order_id","order_digest","deliverable_id","deliverable_digest","confirm"},set()),
                    "support_feedback":({"action","delivery_id","digest","satisfied","note","confirm"},set()),
                    "support_ticket":({"action","order_id","order_digest","request_key","title","confirm"},set()),
                    "support_transition":({"action","id","revision","digest","state","reason","confirm"},set()),
                    "support_revise":({"action","order_id","revision","digest","kind","data","confirm"},set())}
            if action not in fields: raise ValueError("Action support fictive inconnue")
            required,optional=fields[action]
            if not required<=set(body) or set(body)-required-optional: raise ValueError("Paramètres support invalides")
            service=Support(db,crm)
            if action=="support_board": return service.board(body.get("after",0),body.get("limit",25))
            if action=="support_deliver": return service.deliver(body["order_id"],body["order_digest"],body["deliverable_id"],body["deliverable_digest"],body["confirm"])
            if action=="support_feedback": return service.feedback(body["delivery_id"],body["digest"],body["satisfied"],body["note"],body["confirm"])
            if action=="support_ticket": return service.create_ticket(body["order_id"],body["order_digest"],body["request_key"],body["title"],body["confirm"])
            if action=="support_transition": return service.transition(body["id"],body["revision"],body["digest"],body["state"],body["reason"],body["confirm"])
            if action=="support_revise": return service.revise(body["order_id"],body["revision"],body["digest"],body["kind"],body["data"],body["confirm"])
        if action in ("billing_indicators","billing_indicators_export"):
            from .indicators import summarize
            from .indicator_export import export_report
            allowed={"action","start","end"} | ({"format"} if action=="billing_indicators_export" else set())
            if set(body)-allowed or ("start" in body)!=("end" in body): raise ValueError("Paramètres indicateurs inconnus")
            if "start" in body and (not isinstance(body["start"],str) or not isinstance(body["end"],str)): raise ValueError("Dates requises")
            if action=="billing_indicators_export" and body.get("format") not in ("csv","json"): raise ValueError("Format indicateurs inconnu")
            result=summarize(db,body.get("start"),body.get("end"))
            return export_report(result,body["format"]) if action=="billing_indicators_export" else result
        if isinstance(action,str) and action.startswith("billing_"):
            from .billing import Billing
            from . import billing_pdf
            operations={"billing_board","billing_plan","billing_revise","billing_issue","billing_credit","billing_propose_payment","billing_propose_refund","billing_credit_paid","billing_history","billing_export",
                        "billing_decide_payment","billing_event_fixture","billing_event_apply","billing_reconcile","billing_versions","billing_pdf","billing_quality"}
            if action not in operations: raise ValueError("Unknown billing action")
            service=Billing(db,crm)
            if action=="billing_board": return service.board()
            if action=="billing_reconcile":
                result=service.board()
                return {"mode":"demo","authorization":False,"orders":[{"id":o["id"],"summary":o["billing_summary"]} for o in result["orders"]]}
            if action=="billing_plan": return {"documents":service.plan(body.get("id"),body.get("digest"),body.get("deposit_bps"),body.get("due_on"),body.get("balance_due_on"),body.get("terms"))}
            if action=="billing_revise": return service.revise(body.get("id"),body.get("revision"),body.get("digest"),body.get("due_on"),body.get("terms"))
            if action=="billing_issue": return service.issue(body.get("id"),body.get("revision"),body.get("digest"),body.get("confirm"))
            if action=="billing_credit": return service.credit(body.get("id"),body.get("digest"),body.get("amount_cents"),body.get("reason"))
            if action=="billing_credit_paid":
                from .commercial import confirmed
                confirmed(body.get("confirm"))
                return service.credit(body.get("id"),body.get("digest"),body.get("amount_cents"),body.get("reason"),True)
            if action=="billing_propose_refund": return service.propose_refund(body.get("id"),body.get("digest"),body.get("receipt_intent_id"),body.get("credit_id"),body.get("amount_cents"),body.get("request_key"))
            if action in ("billing_history","billing_export"):
                from .billing_history import history,export_page
                page=history(service,body.get("kind"),body.get("after",0),body.get("until"),body.get("size",50))
                if action=="billing_history": return page
                return export_page(page,body.get("format"))
            if action=="billing_propose_payment": return service.propose_payment(body.get("id"),body.get("digest"),body.get("amount_cents"),body.get("request_key"))
            if action=="billing_decide_payment": return service.decide_payment(body.get("id"),body.get("revision"),body.get("digest"),body.get("decision"),body.get("confirm"))
            if action=="billing_event_fixture": return service.fixture_event(body.get("id"),body.get("kind"))
            if action=="billing_event_apply": return service.apply_event(body.get("id"),body.get("event"),body.get("confirm"))
            if action=="billing_versions": return {"versions":service.versions(body.get("id"))}
            if action in ("billing_pdf","billing_quality"):
                doc,v=service.document_version(body.get("id"),body.get("version_id"))
                if action=="billing_quality": return billing_pdf.inspect(doc,v)
                raw=billing_pdf.render(doc,v,cfg)
                name=doc["number"] if doc["state"]=="issued" and doc["version"]["id"]==v["id"] else "BROUILLON-DEMO-"+str(doc["id"])
                return {"data":base64.b64encode(raw).decode("ascii"),"filename":name+"-v"+str(v["seq"])+".pdf"}
        if isinstance(action,str) and action.startswith("commercial_"):
            from .commercial import Commercial
            return commercial_action(Commercial(db,crm),action,body,cfg)
        if isinstance(action,str) and action.startswith("pipeline_"):
            from .pipeline import Pipeline
            operations={"pipeline_board","pipeline_configure","pipeline_create","pipeline_update","pipeline_move","pipeline_reminder","pipeline_resolve","pipeline_history","pipeline_link_document"}
            if action not in operations: raise ValueError("Unknown pipeline action")
            p=Pipeline(crm)
            if action=="pipeline_board": return p.board()
            if action=="pipeline_configure":
                return {"revision":p.configure(body.get("revision"),body.get("operation"),sid=body.get("stage_id"),name=body.get("name"),probability=body.get("probability"),order=body.get("order"))}
            if action=="pipeline_create":
                return {"id":p.create(body.get("contact_id"),body.get("stage_id"),body.get("board_revision"),body.get("fields"))}
            if action=="pipeline_update": return {"revision":p.update(body.get("id"),body.get("revision"),body.get("fields"))}
            if action=="pipeline_move": return {"revision":p.move(body.get("id"),body.get("revision"),body.get("stage_id"),body.get("board_revision"),body.get("loss_reason",""))}
            if action=="pipeline_reminder": return {"id":p.reminder(body.get("id"),body.get("revision"),body.get("label"),body.get("due_on"))}
            if action=="pipeline_resolve": return {"revision":p.resolve(body.get("id"),body.get("revision"),body.get("reminder_id"),body.get("state"))}
            if action=="pipeline_link_document": return {"id":p.link_document(body.get("id"),body.get("revision"),body.get("approval_id"))}
            if action=="pipeline_history": return p.history(body.get("entity"),body.get("id"),body.get("after",0))
        result=crm_action(crm,action,body,email=fictional,profile=fictional_profile,source="demo")
        if result is not NotImplemented:
            return result
        raise ValueError("Opération de démonstration inconnue")
    finally:
        db.conn.close()


def seed_local_legacy_pipeline(path):
    """Native legacy projection and pipeline on the fresh server-owned fixture.

    Not an HTTP route. Never import from the common or an existing installation.
    """
    from .demo_fixtures import seed_legacy_prospects
    from .pipeline import Pipeline
    dispatch(path,"GET","",{})
    db=DB(path)
    try:
        seed_legacy_prospects(db)
        crm=CRM(db)
        if crm.project_legacy()!=2:
            raise RuntimeError("Projection fictive incomplète")
        contacts={r["email"]:r for r in crm.search("",200)}
        active=contacts["prospect@example.invalid"]
        stopped=contacts["stop@example.invalid"]
        if (active["legacy_prospect_id"] is None or stopped["legacy_prospect_id"] is None
                or crm.is_suppressed(active["email"]) or not crm.is_suppressed(stopped["email"])):
            raise RuntimeError("Identités ou opposition fictives divergentes")
        # Projection repeatable without replacing CRM edits or append-only evidence.
        before=[crm._snapshot(active["id"]),crm._snapshot(stopped["id"])]
        if crm.project_legacy()!=0 or before!=[crm._snapshot(active["id"]),crm._snapshot(stopped["id"])]:
            raise RuntimeError("Projection fictive non idempotente")
        pipeline=Pipeline(crm)
        stage=next(s for s in pipeline.stages() if s["kind"]=="open" and not s["archived"])
        pipeline.create(active["id"],stage["id"],pipeline.version(),{
            "title":"Opportunité montage fictif","agent":"ventes","amount_cents":12000,
            "close_on":"","priority":3,"next_action":"Préparer un brief fictif sans envoi",
            "notes":"Exemple local relié à un prospect historique projeté. Aucun contact externe."})
    finally:
        db.conn.close()


def seed_local_marketing(path):
    """Brouillons natifs uniquement dans le store neuf du lanceur, hors HTTP."""
    from datetime import date, timedelta
    from .marketing import Marketing
    dispatch(path,"GET","",{})
    db=DB(path)
    try:
        service=Marketing(db,CRM(db))
        def prepared(kind,key,value):
            draft=service.save(kind,key,0,None,"draft",value,True)
            return service.save(kind,key,draft["revision"],draft["digest"],"prepared",value,True)
        start=date.today()
        brand=prepared("brand","brand-local",{"name":"Marque fictive","positioning":"Démonstration",
                       "tone":"Clair","language":"fr"})
        campaign=prepared("campaign","campaign-local",{"name":"Campagne fictive",
            "objective":"Préparer un contenu de démonstration","channel":"email",
            "start_on":start.isoformat(),"end_on":(start+timedelta(days=14)).isoformat(),
            "segment_tag":"","brand_key":brand["entity_key"],
            "brand_revision":brand["revision"],"brand_digest":brand["digest"]})
        service.save("item","item-local",0,None,"draft",{"title":"Contenu fictif",
            "brief":"Préparer et faire relire un dossier fictif ; aucune publication",
            "planned_on":start.isoformat(),"campaign_key":campaign["entity_key"],
            "campaign_revision":campaign["revision"],"campaign_digest":campaign["digest"]},True)
    finally:
        db.conn.close()
