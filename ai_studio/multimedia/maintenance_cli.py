"""Adaptateur CLI Creative sur le coordinateur multibase P2, sans second moteur.

La capture autonome historique reste inspectable via son API legacy mais
n'est jamais utilisée pour une restauration ou une sauvegarde commune.
"""
from datetime import datetime
from pathlib import Path
import sqlite3

from .contracts import Conflict
from .recovery_guard import assert_before_db_open,assert_legacy_restore_allowed
from .. import module_native_backup as native
from ..module_coordination import _regular
from ..module_maintenance import CoordinationError
from ..process_lock import MaintenanceBusy,journal_path


def configure(sub):
    for name in ("sauvegarder","sauvegardes","verifier-sauvegarde","restaurer"):
        sub.choices[name].add_argument("--creative",action="store_true",help="bundle multibase P2")
    sub.choices["sauvegarder"].add_argument("--nom",help="nom du bundle P2")
    for name in ("verifier-sauvegarde","restaurer"):
        sub.choices[name].add_argument("--empreinte",help="SHA-256 indépendant du manifeste P2")
    sub.choices["restaurer"].add_argument("--confirmer",action="store_true",
                                          help="restituer uniquement les stores manquants")
    rec=sub.add_parser("recuperer-finances-creative",help="inspection seule d'un bundle P2")
    rec.add_argument("nom")
    rec.add_argument("--empreinte",required=True)


def inspect_recovery(cfg,name,digest):
    """Vérifier l'archive et comparer le contenu commun entier ; jamais réinjecter."""
    manifest=native.verify(cfg,name,digest)
    if "multimedia" not in manifest["stores"]:
        raise Conflict("creative_backup_scope_required")
    result={"archive_verified":True,"ledger":"missing","recovery":"blocked"}
    path=Path(cfg.db_path)
    if not path.is_file() or path.is_symlink():
        return result
    try:
        with native._offline(cfg) as common:
            equal=native._common_hash(common)==manifest["common"]
            result["ledger"]="identical" if equal else "different"
            # Ce résultat n'est pas une autorisation ; restore_missing
            # refait tous les contrôles avec le digest indépendant.
            result["recovery"]="stores_only" if equal else "blocked"
    except (OSError,sqlite3.Error,CoordinationError,Conflict,MaintenanceBusy):
        result["ledger"]="unverified"
    return result


def dispatch(cfg,a,output=print):
    cmd=a.cmd
    explicit=getattr(a,"creative",False)
    digest=getattr(a,"empreinte",None)
    if not explicit and (digest is not None or getattr(a,"nom",None) and cmd=="sauvegarder") and cmd!="recuperer-finances-creative":
        raise Conflict("creative_explicit_scope_required")
    if cmd=="recuperer-finances-creative":
        result=inspect_recovery(cfg,a.nom,digest)
        output("Archive vérifiée ; registre : "+result["ledger"]+" ; récupération : "+result["recovery"])
        return True
    if cmd=="sauvegarder" and explicit:
        if not a.hors_ligne:
            raise Conflict("creative_offline_required")
        # native.capture ouvre en immutable sous P0 exclusif et vérifie
        # le témoin Cloud, P2 et les reçus. Une prélecture mode=ro du WAL
        # créerait elle-même des sidecars avant ce contrôle.
        name=a.nom or datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        path,actual=native.capture(cfg,name)
        output("Bundle P2 vérifié : "+path.name+" ; SHA-256 manifeste : "+actual)
        return True
    if cmd=="sauvegardes" and explicit:
        root=Path(cfg.data_dir)/native.ROOT
        if root.exists() or root.is_symlink():
            _regular(root,directory=True)
            for path in sorted(root.iterdir()):
                if native.NAME.fullmatch(path.name):
                    _regular(path,directory=True)
                    output(path.name+" (empreinte indépendante requise)")
        return True
    if cmd=="verifier-sauvegarde" and explicit:
        if not a.nom or not digest:
            raise Conflict("creative_backup_digest_required")
        native.verify(cfg,a.nom,digest)
        output("Bundle P2 vérifié.")
        return True
    if cmd=="restaurer" and explicit:
        if not a.confirmer or a.forcer or not digest:
            raise Conflict("creative_restore_confirmation_required")
        # Même garde sous P0 exclusif dans restore_missing ; pas de
        # préouverture SQLite concurrente ni suppression des sidecars.
        stores=native.restore_missing(cfg,a.nom,digest,confirmed=True)
        output("Stores manquants restitués : "+", ".join(stores)+" ; base commune inchangée.")
        return True
    if cmd=="restaurer":
        # Le garde natif P0 require_safe_restore vérifie la source et le
        # registre actuel sous le verrou exclusif, y compris les archives
        # entrantes d'un autre profil. Ne pas dupliquer ce moteur.
        return False
    if cmd=="recuperer-restauration":
        # Préserver le rollback P0 existant v1 et v2 sous son propre
        # verrou exclusif : ne pas interpréter le journal ici.
        marker=journal_path(cfg.db_path)
        if marker.exists() or marker.is_symlink():
            return False
        assert_legacy_restore_allowed(cfg)
        return False
    assert_before_db_open(cfg)
    return False
