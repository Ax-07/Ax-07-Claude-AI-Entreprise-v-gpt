"""Référence métier, pas de nouveau registre de permissions ni d'outil agent."""
import json
from pathlib import Path
from .models import ident, integer, require, Conflict
from .integration import _same_store

PREFIX="studio:mission:v1:"


def bind_owner(cfg,store,db,pid,objective_id,*,confirmed):
    """Hôte propriétaire de confiance. Liaison unique, sans réattribution implicite."""
    from ..module_maintenance import module_access
    require(confirmed is True,"Confirmation propriétaire requise")
    pid=ident(pid);integer(objective_id,1,2**63-2)
    _same_store(cfg,store)
    require(Path(db.path).resolve()==Path(cfg.db_path).resolve(),"Base commune différente")
    with module_access(cfg),store.access():
        require(not db.conn.in_transaction,"Transaction hôte ouverte")
        db.conn.execute("BEGIN IMMEDIATE")
        try:
            require(db.one("SELECT 1 FROM objectives WHERE id=? AND status='active'",(objective_id,)) is not None,
                    "Mission absente ou inactive")
            require(not store.get(pid)["document"]["archived"],"Montage archivé")
            key=PREFIX+pid
            value=json.dumps({"version":1,"objective_id":objective_id},sort_keys=True,separators=(",",":"))
            old=db.kv_get(key)
            if old is not None and old!=value:
                raise Conflict("Projet déjà lié à une autre mission")
            if old is None:
                db.conn.execute("INSERT INTO kv(k,v) VALUES(?,?)",(key,value))
            db.conn.commit()
            return json.loads(value)
        except BaseException:
            db.conn.rollback()
            raise


MEDIA_PREFIX="studio:mission-media:v1:"
OPEN_ORDER_STAGES={"nouvelle","a_livrer","attente_client"}


def _decode(db,raw):
    binding=json.loads(raw)
    if not isinstance(binding,dict) or type(binding.get("version")) is not int:
        raise ValueError()
    if binding["version"]==1:
        if (set(binding)!={"version","objective_id"} or type(binding["objective_id"]) is not int
                or db.one("SELECT 1 FROM objectives WHERE id=? AND status='active'",(binding["objective_id"],)) is None):
            raise ValueError()
    elif binding["version"]==2:
        from ..commerce import get_order
        if (set(binding)!={"version","order_ref","sale_id"} or type(binding["order_ref"]) is not int
                or binding["order_ref"]<=0 or not isinstance(binding["sale_id"],str)):
            raise ValueError()
        order=get_order(db,binding["order_ref"])
        if order is None or order["id"]!=binding["sale_id"] or order["stage"] not in OPEN_ORDER_STAGES:
            raise ValueError()
    else:
        raise ValueError()
    return binding


def _write_binding(db,key,binding):
    value=json.dumps(binding,sort_keys=True,separators=(",",":"))
    old=db.kv_get(key)
    if old is not None and old!=value:
        raise Conflict("Référence déjà liée à une autre mission")
    if old is None:
        db.conn.execute("INSERT INTO kv(k,v) VALUES(?,?)",(key,value))
    return binding


def bind_order_owner(cfg,store,db,pid,order_ref,*,confirmed):
    """Référence unique vers la commande native, sans livraison ni paiement."""
    from ..commerce import get_order
    from ..module_maintenance import module_access
    require(confirmed is True,"Confirmation propriétaire requise")
    pid=ident(pid);integer(order_ref,1,2**63-2)
    _same_store(cfg,store)
    require(Path(db.path).resolve()==Path(cfg.db_path).resolve(),"Base commune différente")
    with module_access(cfg),store.access():
        require(not db.conn.in_transaction,"Transaction hôte ouverte")
        db.conn.execute("BEGIN IMMEDIATE")
        try:
            order=get_order(db,order_ref)
            require(order is not None and order["stage"] in OPEN_ORDER_STAGES,"Commande absente ou terminale")
            require(not store.get(pid)["document"]["archived"],"Montage archivé")
            value=_write_binding(db,PREFIX+pid,{"version":2,"order_ref":order_ref,"sale_id":order["id"]})
            db.conn.commit()
            return value
        except BaseException:
            db.conn.rollback()
            raise


def bind_media_owner(cfg,store,db,pid,aid,*,confirmed):
    """Restriction d'un média au périmètre déjà lié au projet (aucun droit d'usage)."""
    from ..module_maintenance import module_access
    require(confirmed is True,"Confirmation propriétaire requise")
    pid=ident(pid);aid=ident(aid)
    _same_store(cfg,store)
    require(Path(db.path).resolve()==Path(cfg.db_path).resolve(),"Base commune différente")
    with module_access(cfg),store.access():
        require(not db.conn.in_transaction,"Transaction hôte ouverte")
        db.conn.execute("BEGIN IMMEDIATE")
        try:
            require(not store.get(pid)["document"]["archived"],"Montage archivé")
            raw=db.kv_get(PREFIX+pid)
            require(raw is not None,"Mission non liée")
            try:
                binding=_decode(db,raw)
            except (ValueError,TypeError,KeyError,IndexError):
                require(False,"Mission invalide ou terminale")
            with store.transaction() as conn:
                require(aid in store.assets(conn),"Média inconnu")
            value=_write_binding(db,MEDIA_PREFIX+aid,binding)
            db.conn.commit()
            return value
        except BaseException:
            db.conn.rollback()
            raise


def require_scope(ctx,pid):
    """Restriction additionnelle à current_task et allowed_tools existants."""
    from ..module_contracts import current_task, ModuleContractError
    from ..tools import allowed_tools
    task=current_task(ctx)
    if "request_owner_decision" not in allowed_tools(ctx):
        raise ModuleContractError("Permission de relecture absente")
    objective=task["objective_id"];order=task["order_ref"]
    raw=ctx.db.kv_get(PREFIX+ident(pid))
    try:
        if ctx.task["objective_id"]!=objective or ctx.task["order_ref"]!=order:
            raise ValueError()
        if objective is None and order is None and raw is None:
            return None
        binding=_decode(ctx.db,raw)
        if binding["version"]==1 and (objective!=binding["objective_id"] or order is not None):
            raise ValueError()
        if binding["version"]==2 and (order!=binding["order_ref"] or objective is not None):
            raise ValueError()
        return binding
    except (ValueError,TypeError,KeyError,IndexError):
        raise ModuleContractError("Mission différente, inactive ou liaison absente") from None


def require_review_scope(ctx,store,pid,proposal_id):
    """Le port ne transmet qu'une demande de décision, jamais des fichiers."""
    from ..module_contracts import ModuleContractError
    from .arrangement.repository import Arrangement
    binding=require_scope(ctx,pid)
    proposal=Arrangement(store).get(pid,proposal_id)
    ids=set(proposal["media"])|{row["id"] for row in proposal["analysis"]}
    for aid in ids:
        raw=ctx.db.kv_get(MEDIA_PREFIX+ident(aid))
        try:
            if raw is None and binding is None:
                continue
            if _decode(ctx.db,raw)!=binding:
                raise ValueError()
        except (ValueError,TypeError,KeyError,IndexError):
            raise ModuleContractError("Média hors mission ou liaison absente") from None
