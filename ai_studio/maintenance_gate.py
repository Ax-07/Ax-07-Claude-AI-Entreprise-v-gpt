"""Barrière des opérations destructives (remise à zéro, suppression de mission).

Moteur, tâches et finances verrouillés en exclusif ; refus si une dépense d'IA n'est pas réglée.
(Extrait de l'ancien incident_maintenance, retiré avec le mode documentaire isolé, ADR-019.)
"""
from contextlib import contextmanager

from .process_lock import scheduler_gate, task_gate, finance_gate, MaintenanceBusy


class MaintenanceRefused(ValueError):
    pass


@contextmanager
def destructive_gate(cfg, db):
    try:
        with scheduler_gate(cfg.db_path), task_gate(cfg.db_path, exclusive=True), finance_gate(cfg.db_path, exclusive=True):
            if (db.one("SELECT 1 FROM budget_operations WHERE state IN ('active','uncertain') LIMIT 1")
                    or db.one("SELECT 1 FROM budget_reservations LIMIT 1")):
                raise MaintenanceRefused("Dépense non résolue : maintenance destructive refusée.")
            yield
    except MaintenanceBusy as exc:
        raise MaintenanceRefused("Accès actif : maintenance destructive différée.") from exc
