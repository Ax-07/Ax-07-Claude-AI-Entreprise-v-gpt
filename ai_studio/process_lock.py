"""Barrière de maintenance coopérative, sans dépendance ni verrou orphelin."""
import os
import threading
from contextlib import contextmanager
from pathlib import Path


class MaintenanceBusy(RuntimeError):
    pass


def journal_path(db_path):
    return Path(db_path).resolve().with_name("restauration-en-cours.json")


def acquire(db_path, *, exclusive=False, lock_name="studio.maintenance.lock"):
    """Retourne un descripteur à conserver jusqu'à la fin de l'accès.
    Windows : chaque lecteur détient un octet exclusif distinct ; la maintenance
    verrouille la plage entière. Linux : flock partagé/exclusif.
    """
    path = Path(db_path).resolve().with_name(lock_name)
    handle = path.open("a+b")
    try:
        if os.name == "nt":
            import msvcrt
            if exclusive:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 256)
            else:
                for slot in range(256):
                    try:
                        handle.seek(slot)
                        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError:
                        continue
                else:
                    raise OSError("aucun emplacement de verrou disponible")
        else:
            import fcntl
            fcntl.flock(handle.fileno(), (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        if not exclusive and journal_path(db_path).exists():
            raise MaintenanceBusy("Restauration interrompue : utiliser recuperer-restauration avant de redémarrer.")
        return handle
    except OSError as exc:
        handle.close()
        raise MaintenanceBusy("Maintenance ou moteur/serveur actif : arrêter les accès (SQLite auxiliaires possibles).") from exc
    except BaseException:
        handle.close()
        raise


def task_gate(db_path, *, exclusive=False):
    """Exécution partagée, récupération exclusive ; jamais de suppression du fichier."""
    return acquire(db_path, exclusive=exclusive, lock_name="studio.tasks.lock")


def execution_mode_gate(db_path, *, individual=False):
    """Serveur individuel exclusif, moteur/serveur historiques partagés.
    Verrou coopératif de durée de vie ; distinct des verrous R05 et de tâches.
    """
    if type(individual) is not bool:
        raise ValueError("Mode d'exécution invalide")
    return acquire(db_path, exclusive=individual, lock_name="studio.execution-mode.lock")


def scheduler_gate(db_path):
    """Un seul cycle d'orchestration ou une seule récupération à la fois."""
    return acquire(db_path, exclusive=True, lock_name="studio.scheduler.lock")


def finance_gate(db_path, *, exclusive=False):
    """Appels facturables partagés, réconciliation manuelle exclusive."""
    return acquire(db_path, exclusive=exclusive, lock_name="studio.finance.lock")


_approval_state = threading.local()


@contextmanager
def approval_gate(db_path):
    """Sérialise décisions, exécution et relecture/reprise (réentrant dans le même thread)."""
    path = Path(db_path).resolve()
    held = getattr(_approval_state, "paths", None)
    if held is None:
        held = _approval_state.paths = set()
    if path in held:
        yield
        return
    with acquire(path, exclusive=True, lock_name="studio.approvals.lock"):
        held.add(path)
        try:
            yield
        finally:
            held.remove(path)
