"""Briques communes de l'API du tableau de bord (erreurs HTTP, paramètres, chemins de prévisualisation).

Déplacé de server.py le 06/12/2026 (lot 10), sans changement de comportement."""

from __future__ import annotations

from pathlib import Path



POLE_COLORS = {"pdg": "#818CF8", "recherche": "#34D399", "marketing": "#60A5FA", "ventes": "#A78BFA",
               "support": "#FBBF24", "data": "#F1F5F9", "finance": "#F472B6",
               "atelier": "#FB923C", "developpement": "#22D3EE", "chef_projet": "#A5B4FC", "juridique": "#CBD5E1",
               "securite": "#F87171", "rh": "#E879F9", "video": "#F43F5E"}


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _query_int(value, default: int) -> int:
    try:
        # Borne compatible SQLite, sans conversion flottante ni valeur brute dans l'erreur.
        n = int(value or default)
        if not -(2**63) <= n < 2**63:
            raise ValueError
        return n
    except (ValueError, TypeError):
        raise ApiError(400, "Paramètre numérique invalide") from None


def _preview_file(cfg, value, directory: str) -> Path:
    base = Path(cfg.data_dir).resolve() / directory
    try:
        path = Path(value or "").resolve()
        if base.resolve() != base or base not in path.parents or not path.is_file():
            raise ApiError(404, "Média hors du répertoire autorisé ou introuvable")
        return path
    except (OSError, RuntimeError, ValueError):
        raise ApiError(404, "Média introuvable") from None


def _row(r) -> dict:
    return {k: r[k] for k in r.keys()}
