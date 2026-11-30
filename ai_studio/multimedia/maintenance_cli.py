"""Shared command seam for Creative-aware maintenance, before opening DB."""
from contextlib import closing
from datetime import datetime
from pathlib import Path
import sqlite3

from .contracts import Conflict
from .recovery_guard import evidence,assert_before_db_open,assert_legacy_restore_allowed,check_binding
from . import backup_bridge as bridge


def configure(sub):
    for name in ("sauvegarder","sauvegardes","verifier-sauvegarde","restaurer"):
        sub.choices[name].add_argument("--creative",action="store_true",help="périmètre Creative coordonné")
    save=sub.choices["sauvegarder"]
    if "--hors-ligne" not in save._option_string_actions:
        save.add_argument("--hors-ligne",action="store_true",help="capture exclusive Creative")
    save.add_argument("--nom",help="nom de capture Creative")
    sub.choices["restaurer"].add_argument("--confirmer",action="store_true",help="restaurer seulement le stockage Creative manquant")
    rec=sub.add_parser("recuperer-finances-creative",help="inspection seule d'une archive et du registre vivant")
    rec.add_argument("nom")


def inspect_recovery(cfg,name):
    """A missing ledger cannot be proven current. Verify archive, never reinject it."""
    backup,*_=bridge._contract()
    with bridge._offline(cfg):
        root=Path(cfg.data_dir)/"creative-snapshots"/bridge._name(name)
        manifest=bridge._verify(root,backup)
        if manifest["version"]!=2:
            return {"archive_verified":True,"ledger":"legacy_archive","recovery":"blocked"}
        live=Path(cfg.db_path)
        if not live.is_file() or live.is_symlink():
            return {"archive_verified":True,"ledger":"missing","recovery":"blocked"}
        try:
            with closing(bridge._open(live)) as conn:
                check_binding(cfg,conn)
                current=bridge._finance_state(conn)
            return {"archive_verified":True,"ledger":"identical" if current==manifest["finance"] else "different",
                    "recovery":"media_only" if current==manifest["finance"] else "blocked"}
        except (OSError,sqlite3.Error,Conflict):
            return {"archive_verified":True,"ledger":"unverified","recovery":"blocked"}


def dispatch(cfg,a,output=print):
    """Return True when command handled; never open/create a DB on recovery path."""
    cmd=a.cmd
    explicit=getattr(a,"creative",False)
    if cmd=="recuperer-finances-creative":
        result=inspect_recovery(cfg,a.nom)
        output("Archive vérifiée ; registre : "+result["ledger"]+" ; récupération : "+result["recovery"])
        return True
    if cmd=="sauvegarder" and (explicit or (getattr(a,"hors_ligne",False) and evidence(cfg))):
        assert_before_db_open(cfg)
        name=a.nom or datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        output("Sauvegarde Creative vérifiée : "+str(bridge.capture(cfg,name)))
        return True
    if cmd=="sauvegardes" and explicit:
        root=Path(cfg.data_dir)/"creative-snapshots"
        for p in sorted(root.iterdir()) if root.is_dir() else ():
            if p.is_dir() and bridge.NAME.fullmatch(p.name):
                output(p.name)
        return True
    if cmd=="verifier-sauvegarde" and explicit:
        if not a.nom:
            raise Conflict("creative_backup_name_required")
        bridge.verify(cfg,a.nom)
        output("Sauvegarde Creative vérifiée.")
        return True
    if cmd=="restaurer" and explicit:
        if not a.confirmer or a.forcer:
            raise Conflict("creative_restore_confirmation_required")
        assert_before_db_open(cfg)
        output("Stockage Creative restauré : "+str(bridge.restore_missing_media(cfg,a.nom)))
        return True
    if cmd in ("restaurer","recuperer-restauration"):
        assert_legacy_restore_allowed(cfg)
    assert_before_db_open(cfg)
    return False
