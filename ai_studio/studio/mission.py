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


def require_scope(ctx,pid):
    """Restriction additionnelle à current_task et allowed_tools existants."""
    from ..module_contracts import current_task, ModuleContractError
    from ..tools import allowed_tools
    task=current_task(ctx)
    if "request_owner_decision" not in allowed_tools(ctx):
        raise ModuleContractError("Permission de relecture absente")
    objective=task["objective_id"]
    raw=ctx.db.kv_get(PREFIX+ident(pid))
    # Compatibilité I1 : tâche sans mission + projet non lié uniquement.
    if objective is None and raw is None:
        return
    try:
        binding=json.loads(raw)
        if (set(binding)!={"version","objective_id"} or type(binding["version"]) is not int
                or binding["version"]!=1 or type(binding["objective_id"]) is not int
                or binding["objective_id"]!=objective or ctx.task["objective_id"]!=objective
                or ctx.db.one("SELECT 1 FROM objectives WHERE id=? AND status='active'",(objective,)) is None):
            raise ValueError()
    except (ValueError,TypeError,KeyError,IndexError):
        raise ModuleContractError("Mission différente, inactive ou liaison absente") from None
