"""Owner-session-only dashboard adapter. No real or mock-governance dispatch."""
import sqlite3
import time
from .registry import BLOCKS
from .validation import (parse, canonical, validate, fields, identifier, integer,
                         require, InvalidWorkflow, MAX_EXCHANGE_BYTES)
from .workflows import Repository, Conflict, NotFound, ExchangeDisabled
from .engine import Engine
from .supervision import overview, timeline, compare
from .scheduler import Scheduler
from .directory import Directory, catalogue as agent_catalogue
from .business_exchange import BusinessExchange, contract_catalogue
from .design import Design, catalogue as design_catalogue
from .library import Library, catalogue as template_catalogue
from .connectors import Connectors, catalogue as connector_catalogue
from .offline_recovery import readiness
from .native_contract import profile_access, HostMaintenance
from .governance_rules import CAPABILITIES

MAX_REQUEST = 100512
OWNER = "owner"

class HttpError(Exception):
    def __init__(self,status,message):
        self.status,self.message=status,message

def fail(status,message):
    raise HttpError(status,message)

def storage(cfg):
    # Fixed trusted local path, not a workflow parameter or user-supplied path.
    return cfg.data_dir / "automation.db"

def exchange_enabled(cfg):
    options=cfg.data.get("automation",{})
    return type(options) is dict and options.get("exchange_enabled") is True

def discard_rejected_body(handler):
    """Bounded raw discard only; no JSON, authorization, DB or business effects."""
    if getattr(handler, "_automation_body_consumed", False):
        return
    handler._automation_body_consumed = True
    headers=handler.headers
    lengths=headers.get_all("Content-Length") or []
    if (headers.get("Transfer-Encoding") is not None or len(lengths)!=1
            or not lengths[0].isascii() or not lengths[0].isdigit() or len(lengths[0])>9):
        return
    remaining=int(lengths[0])
    if not 0<remaining<=MAX_REQUEST:
        return
    connection=handler.connection
    previous=connection.gettimeout()
    deadline=time.monotonic()+1.0
    try:
        while remaining:
            left=deadline-time.monotonic()
            if left<=0:
                break
            connection.settimeout(left)
            chunk=handler.rfile.read1(min(8192,remaining))
            if not chunk:
                break
            remaining-=len(chunk)
    except OSError:
        # Incomplete/disconnected peer: still deny; never attempt dispatch.
        pass
    finally:
        connection.settimeout(previous)

def read_body(handler, maximum=MAX_REQUEST):
    headers=handler.headers
    if headers.get("Transfer-Encoding") is not None:
        fail(400,"Transfert non accepté")
    lengths=headers.get_all("Content-Length") or []
    if len(lengths)!=1 or not lengths[0].isascii() or not lengths[0].isdigit() or len(lengths[0])>9:
        fail(400,"Longueur invalide")
    length=int(lengths[0])
    if not 0<length<=maximum:
        fail(413,"Requête trop grande ou vide")
    types=headers.get_all("Content-Type") or []
    if len(types)!=1 or types[0].split(";")[0].strip().lower()!="application/json":
        fail(415,"JSON requis")
    raw=handler.rfile.read(length)
    handler._automation_body_consumed=True
    if len(raw)!=length:
        fail(400,"Requête incomplète")
    return parse(raw,max_bytes=maximum)

def catalogue():
    return [{"type":kind,"type_version":version,"inputs":dict(spec.inputs),
             "outputs":dict(spec.outputs),"permissions":list(spec.permissions),
             "fields":{name:{"kind":field.kind,"maximum":field.maximum,"choices":list(field.choices)}
                       for name,field in spec.fields}}
            for (kind,version),spec in BLOCKS.items()]

def page_number(qs,key,default,maximum=1000000):
    values=qs.get(key)
    if values is None:
        return default
    require(len(values)==1 and values[0].isascii() and values[0].isdigit() and len(values[0])<=19,
            "invalid page parameter")
    number=int(values[0])
    require(integer(number,0,maximum),"invalid page parameter")
    return number

def list_workflows(repo,offset):
    with repo._transaction() as db:
        rows=db.execute("SELECT id,head FROM automation_workflows ORDER BY created_at DESC,id LIMIT 51 OFFSET ?",(offset,)).fetchall()
        items=[]
        for row in rows[:50]:
            repo._head(db,row["id"])
            rev=repo._revision(db,row["id"],row["head"])
            items.append({"id":row["id"],"version":row["head"],"name":rev["document"]["name"],
                          "created_at":rev["created_at"]})
        return {"items":items,"next_offset":offset+50 if len(rows)>50 else None}

def history(repo,wid,offset):
    with repo._transaction() as db:
        repo._head(db,wid)
        rows=db.execute("SELECT version,digest,author,created_at FROM automation_versions WHERE workflow_id=? ORDER BY version DESC LIMIT 51 OFFSET ?",(wid,offset)).fetchall()
        return {"items":[dict(r) for r in rows[:50]],"next_offset":offset+50 if len(rows)>50 else None}

def runs(repo,wid,offset):
    with repo._transaction() as db:
        repo._head(db,wid)
        rows=db.execute("""SELECT r.id,r.version,r.state,r.created_at FROM automation_runs r
            WHERE r.workflow_id=? AND r.mode='simulation' AND r.fixture_approval=0 AND NOT EXISTS
            (SELECT 1 FROM automation_mock_contexts c WHERE c.run_id=r.id)
            ORDER BY r.created_at DESC,r.id LIMIT 51 OFFSET ?""",(wid,offset)).fetchall()
        return {"items":[dict(r) for r in rows[:50]],"next_offset":offset+50 if len(rows)>50 else None}

def pure_run(engine,rid):
    run=engine.get(rid)
    if run["mock_guarded"] or run["fixture_approval"]:
        raise NotFound(rid)
    return run

def one_filter(qs,key):
    values=qs.get(key)
    if values is None:
        return None
    require(len(values)==1 and identifier(values[0]), "invalid filter")
    return values[0]

def dispatch(cfg,method,parts,qs,body):
    repo=Repository(storage(cfg),exchange_enabled=exchange_enabled(cfg))
    if method=="GET":
        if parts==["integration-readiness"]:
            require(not qs,"unknown readiness parameter")
            with repo._transaction() as db:
                return readiness(db)
        if parts==["templates","catalogue"]:
            require(not qs,"unknown template parameter")
            return dict(template_catalogue(),exchange_enabled=exchange_enabled(cfg))
        if parts==["templates"]:
            require(set(qs)<= {"offset"},"unknown template filter")
            return Library(storage(cfg)).list(page_number(qs,"offset",0))
        if len(parts)==3 and parts[0]=="templates" and parts[2]=="history":
            require(set(qs)<= {"offset"},"unknown template filter")
            return Library(storage(cfg)).history(parts[1],page_number(qs,"offset",0))
        if len(parts)==4 and parts[0]=="templates" and parts[2]=="versions":
            require(not qs,"unknown template parameter")
            revision=page_number({"revision":[parts[3]]},"revision",0,2**53-1)
            return Library(storage(cfg)).get(parts[1],revision)
        if parts==["connectors","catalogue"]:
            require(not qs,"unknown connector parameter")
            return connector_catalogue()
        if parts==["connectors","receipts"]:
            require(set(qs)<= {"offset"},"unknown connector filter")
            return Connectors(storage(cfg)).list(page_number(qs,"offset",0))
        if len(parts)==3 and parts[:2]==["connectors","receipts"]:
            require(not qs,"unknown connector parameter")
            return Connectors(storage(cfg)).get(parts[2])
        if parts==["design","catalogue"]:
            require(not qs,"unknown design parameter")
            return design_catalogue()
        if parts==["design","proposals"]:
            require(set(qs)<= {"offset"},"unknown design filter")
            return Design(storage(cfg)).list(page_number(qs,"offset",0))
        if len(parts)==4 and parts[:2]==["design","proposals"]:
            require(not qs,"unknown design parameter")
            revision=page_number({"revision":[parts[3]]},"revision",0,2**53-1)
            require(revision>0,"invalid proposal revision")
            return Design(storage(cfg)).get(parts[2],revision)
        if parts==["business-exchanges","catalogue"]:
            require(not qs,"unknown exchange parameter")
            return {"actions":contract_catalogue(),"mode":"simulation","authorization":False}
        if parts==["business-exchanges"]:
            require(set(qs)<= {"run","offset"},"unknown exchange filter")
            return BusinessExchange(storage(cfg)).list(one_filter(qs,"run"),page_number(qs,"offset",0))
        if len(parts)==2 and parts[0]=="business-exchanges":
            require(not qs,"unknown exchange parameter")
            return BusinessExchange(storage(cfg)).get(parts[1])
        if parts==["directory"]:
            require(not qs,"unknown directory parameter")
            return {"snapshot":Directory(storage(cfg)).get(),"agents":agent_catalogue(),
                    "capabilities":sorted(CAPABILITIES),"mode":"simulation"}
        if parts in (["directory","history"],["directory","reviews"]):
            require(set(qs)<= {"offset"},"unknown directory filter")
            directory=Directory(storage(cfg))
            return (directory.history if parts[1]=="history" else directory.reviews)(page_number(qs,"offset",0))
        if len(parts)==3 and parts[:2]==["directory","versions"]:
            require(not qs,"unknown directory parameter")
            revision=page_number({"revision":[parts[2]]},"revision",0,2**53-1)
            require(revision>0,"invalid directory revision")
            return Directory(storage(cfg)).get(revision)
        if parts==["schedules"]:
            require(set(qs)<= {"offset"},"unknown schedule filter")
            return Scheduler(storage(cfg)).list(page_number(qs,"offset",0))
        if len(parts) in (2,3) and parts[0]=="schedules" and identifier(parts[1]):
            scheduler=Scheduler(storage(cfg))
            if len(parts)==2:
                require(not qs,"unknown schedule parameter")
                return scheduler.get(parts[1])
            if parts[2]=="occurrences":
                require(set(qs)<= {"offset"},"unknown occurrence filter")
                return scheduler.occurrences(parts[1],page_number(qs,"offset",0))
            if parts[2]=="calendar":
                require(not qs,"unknown calendar parameter")
                return scheduler.calendar(parts[1])
        if parts==["supervision"]:
            require(set(qs)<= {"offset","state","workflow"}, "unknown supervision filter")
            state=one_filter(qs,"state")
            workflow=one_filter(qs,"workflow")
            return overview(repo,state,workflow,page_number(qs,"offset",0))
        if parts==["compare"]:
            require(set(qs)=={"left","right"}, "two simulations required")
            return compare(repo,one_filter(qs,"left"),one_filter(qs,"right"))
        if len(parts)==3 and parts[0]=="runs" and parts[2]=="events":
            require(set(qs)<= {"after"}, "unknown timeline parameter")
            return timeline(repo,parts[1],page_number(qs,"after",0,2**63-1))
        if parts==[]:
            return {"blocks":catalogue(),"exchange_enabled":exchange_enabled(cfg),
                    "mode":"simulation","workflows":list_workflows(repo,page_number(qs,"offset",0))}
        if len(parts)>=2 and parts[0]=="workflows" and identifier(parts[1]):
            wid=parts[1]
            if len(parts)==2:
                return repo.get(wid)
            if parts[2:]==["history"]:
                return history(repo,wid,page_number(qs,"offset",0))
            if parts[2:]==["runs"]:
                return runs(repo,wid,page_number(qs,"offset",0))
            if len(parts)==4 and parts[2]=="versions":
                version=page_number({"version":[parts[3]]},"version",0,2**63-1)
                return repo.get(wid,version)
        if len(parts)==2 and parts[0]=="runs" and identifier(parts[1]):
            return pure_run(Engine(storage(cfg)),parts[1])
    if method=="POST":
        if parts==["templates","save"]:
            require(not qs,"unknown template parameter")
            fields(body,"mode template_id expected_revision document")
            return Library(storage(cfg)).save(body["template_id"],body["expected_revision"],body["document"],mode=body["mode"])
        if parts==["templates","import"]:
            require(not qs,"unknown template parameter")
            fields(body,"mode template_id exchange_json")
            require(type(body["exchange_json"]) is str,"template JSON text required")
            try:
                raw=body["exchange_json"].encode("utf-8")
            except UnicodeError as exc:
                raise InvalidWorkflow("invalid template JSON") from exc
            return Library(storage(cfg),exchange_enabled=exchange_enabled(cfg)).import_json(
                body["template_id"],raw,mode=body["mode"])
        if len(parts)==5 and parts[0]=="templates" and parts[2]=="versions":
            require(not qs,"unknown template parameter")
            revision=page_number({"revision":[parts[3]]},"revision",0,2**53-1)
            lib=Library(storage(cfg),exchange_enabled=exchange_enabled(cfg))
            tid=parts[1]
            if parts[4]=="duplicate":
                fields(body,"mode destination")
                return lib.duplicate(tid,revision,body["destination"],mode=body["mode"])
            if parts[4]=="export":
                fields(body,"mode")
                return parse(lib.export_json(tid,revision,mode=body["mode"]))
            if parts[4]=="preview":
                fields(body,"mode parameters")
                return lib.preview(tid,revision,body["parameters"],mode=body["mode"])
            if parts[4]=="instantiate":
                return lib.instantiate(tid,revision,body)
        if parts==["connectors","receipts"]:
            require(not qs,"unknown connector parameter")
            return Connectors(storage(cfg)).submit(body)
        if parts==["design","proposals"]:
            require(not qs,"unknown design parameter")
            return Design(storage(cfg)).propose(body)
        if len(parts)==5 and parts[:2]==["design","proposals"] and parts[4]=="decision":
            require(not qs,"unknown design parameter")
            revision=page_number({"revision":[parts[3]]},"revision",0,2**53-1)
            require(revision>0,"invalid proposal revision")
            return Design(storage(cfg)).decide(parts[2],revision,body)
        if parts==["business-exchanges"]:
            require(not qs,"unknown exchange parameter")
            return BusinessExchange(storage(cfg)).submit(body)
        if parts==["directory","save"]:
            require(not qs,"unknown directory parameter")
            fields(body,"document expected_revision mode")
            if type(body["mode"]) is not str or body["mode"]!="simulation":
                raise PermissionError("fictional directory only")
            return Directory(storage(cfg)).save(body["document"],expected_revision=body["expected_revision"])
        if parts==["directory","review"]:
            require(not qs,"unknown directory parameter")
            fields(body,"request mode")
            return Directory(storage(cfg)).review(body["request"],mode=body["mode"])
        if parts==["schedules"]:
            fields(body,"workflow_id version request_key definition mode")
            require(not qs,"unknown schedule parameter")
            return Scheduler(storage(cfg)).create(body["workflow_id"],version=body["version"],
                request_key=body["request_key"],definition=body["definition"],mode=body["mode"])
        if len(parts)==3 and parts[0]=="schedules" and identifier(parts[1]):
            require(not qs,"unknown schedule parameter")
            scheduler=Scheduler(storage(cfg))
            sid,action=parts[1:]
            if action in ("resume","pause","disable"):
                fields(body,"expected_revision")
                return scheduler.control(sid,action=action,expected_revision=body["expected_revision"])
            if action=="tick":
                fields(body,"")
                return scheduler.tick(sid)
            if action=="event":
                fields(body,"topic event_id")
                return scheduler.event(sid,topic=body["topic"],event_id=body["event_id"])
        if parts==["validate"]:
            fields(body,"document")
            order,permissions=validate(body["document"])
            return {"valid":True,"order":list(order),"required_permissions":list(permissions)}
        if parts==["workflows"]:
            fields(body,"document")
            return repo.get(repo.create(body["document"],author=OWNER))
        if parts==["import"]:
            return repo.get(repo.import_json(canonical(body,max_bytes=MAX_EXCHANGE_BYTES),author=OWNER))
        if len(parts)==3 and parts[0]=="workflows" and identifier(parts[1]):
            wid,action=parts[1:]
            if action=="save":
                fields(body,"document expected_version")
                version=repo.save(wid,body["document"],expected_version=body["expected_version"],author=OWNER)
                return repo.get(wid,version)
            if action=="duplicate":
                fields(body,"name expected_version")
                return repo.get(repo.duplicate(wid,name=body["name"],expected_version=body["expected_version"],author=OWNER))
            if action=="export":
                fields(body,"version")
                require(integer(body["version"],1,2**63-1),"explicit version required")
                return parse(repo.export_json(wid,body["version"]),max_bytes=MAX_EXCHANGE_BYTES)
            if action=="simulate":
                fields(body,"version request_key mode")
                if type(body["mode"]) is not str or body["mode"]!="simulation":
                    raise PermissionError("simulation uniquement")
                engine=Engine(storage(cfg))
                rid=engine.start(wid,version=body["version"],request_key=body["request_key"],mode="simulation")
                return pure_run(engine,rid)
        if len(parts)==3 and parts[0]=="runs" and identifier(parts[1]) and parts[2] in ("advance","pause","resume","cancel"):
            engine=Engine(storage(cfg))
            pure_run(engine,parts[1])
            fields(body,"expected_event")
            require(type(body["expected_event"]) is str, "expected event revision required")
            action={"advance":engine.advance,"pause":engine.pause,"resume":engine.resume,"cancel":engine.cancel}[parts[2]]
            action(parts[1],expected_event=body["expected_event"])
            return pure_run(engine,parts[1])
    fail(404,"Route Automation inconnue")

def handle(cfg,handler,method,path,qs,*,native=False):
    # Defense in depth: server already verifies Host and owner session.
    from .. import auth
    try:
        if not handler._host_ok() or not auth.valid(cfg,auth.cookie_value(handler.headers)):
            fail(403,"Accès refusé")
        site=handler.headers.get("Sec-Fetch-Site")
        if site is not None and site not in ("same-origin","none"):
            fail(403,"Requête intersite refusée")
        origin=handler.headers.get_all("Origin") or []
        expected="http://"+str(handler.headers.get("Host"))
        if origin and origin!=[expected]:
            fail(403,"Origine refusée")
        body=None
        if method=="POST":
            if origin!=[expected] or handler.headers.get_all("X-AI-Studio")!=["1"]:
                fail(403,"Origine et protection CSRF requises")
            body=read_body(handler, MAX_EXCHANGE_BYTES if path == '/api/automation/import' else MAX_REQUEST)
        elif method!="GET":
            fail(405,"Méthode refusée")
        parts=path.split("/")[3:]
        if native:
            from .native_entry import native_profile
            guard=native_profile(cfg,create=True)
        else:
            guard=profile_access(cfg)
        with guard:
            return 200,dispatch(cfg,method,parts,qs,body)
    except HttpError as exc:
        return exc.status,{"error":exc.message}
    except InvalidWorkflow as exc:
        return 400,{"error":str(exc)}
    except NotFound:
        return 404,{"error":"Ressource Automation introuvable"}
    except Conflict:
        return 409,{"error":"Conflit de révision ou d'exécution : rechargez les données"}
    except (ExchangeDisabled,PermissionError):
        return 403,{"error":"Opération désactivée ou interdite"}
    except (sqlite3.OperationalError, HostMaintenance):
        return 503,{"error":"Stockage Automation indisponible"}
    except Exception:
        return 500,{"error":"Erreur interne Automation"}
