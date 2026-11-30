"""Barrière P0 du socle, si ce dernier est présent ; aucune activation de module."""
from contextlib import contextmanager
from functools import wraps
from importlib.util import find_spec
from pathlib import Path
from threading import local
from types import SimpleNamespace
from .models import Conflict, require
from .security import checked

_state=local()


@contextmanager
def access(cfg):
    # Le Studio autonome conserve ses verrous natifs ; l'assemblage consolidé
    # utilise le vrai service P0, jamais un verrou de substitution.
    if find_spec("ai_studio.module_maintenance") is None:
        yield
        return
    from ..module_maintenance import module_access
    from ..process_lock import MaintenanceBusy
    root=checked(Path(cfg.data_dir),"dir")
    require(root.is_dir(),"Répertoire data introuvable")
    db=Path(getattr(cfg,"db_path",root/"studio.db"))
    require(db.absolute()==(root/"studio.db").absolute(),"Base P0 incohérente")
    checked(db,"file")
    key=db.resolve()
    held=getattr(_state,"paths",None)
    if held is None:
        held=_state.paths=set()
    if key in held:
        yield
        return
    try:
        with module_access(SimpleNamespace(db_path=db)):
            held.add(key)
            try:
                yield
            finally:
                held.remove(key)
    except MaintenanceBusy:
        raise Conflict("Maintenance P0 active : accès Studio refusé") from None


def store_operation(fn):
    @wraps(fn)
    def wrapped(self,*args,**kwargs):
        store=getattr(self,"store",self)
        with store.access():
            return fn(self,*args,**kwargs)
    return wrapped


def cfg_operation(fn):
    @wraps(fn)
    def wrapped(cfg,*args,**kwargs):
        with access(cfg):
            return fn(cfg,*args,**kwargs)
    return wrapped
