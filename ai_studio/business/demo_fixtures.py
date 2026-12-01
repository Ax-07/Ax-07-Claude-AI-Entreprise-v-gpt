"""Deterministic legacy fixtures, only for newly created demonstration databases.

No reading from another profile, no cross-store IDs, no real migration.
Both demonstration stores get independent copies of these same synthetic rows.
"""

from .. import prospects
from .suppression import host_guard_present, host_blocked


def seed_legacy_prospects(db):
    if not host_guard_present(db.conn) or db.one("SELECT 1 FROM prospects LIMIT 1"):
        raise ValueError("Un store de recette neuf avec registre B3 est requis")
    prospects.save(db,"prospect@example.invalid","https://example.invalid",
                   name="Prospect fictif",company="Entreprise fictive",offer="Montage vidéo démo")
    prospects.save(db,"stop@example.invalid","https://example.invalid",
                   name="Opposition fictive",company="Entreprise fictive")
    prospects.set_status(db,"stop@example.invalid","stop",next_action_at=None)
    if not host_blocked(db.conn,"stop@example.invalid"):
        raise RuntimeError("Opposition fictive non enregistrée")
