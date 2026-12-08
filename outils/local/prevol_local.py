"""Prévol local en lecture seule : ni moteur, ni DB, ni client fournisseur.

La présence d'une clé ou d'un tarif déclaré ne valide jamais le service réel.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import sys
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def prerequisites():
    checks = {
        "Python dans la matrice qualifiée (3.10/3.11/3.13)": sys.version_info[:2] in ((3, 10), (3, 11), (3, 13)),
        "FFmpeg détecté dans PATH": shutil.which("ffmpeg") is not None,
        "FFprobe détecté dans PATH": shutil.which("ffprobe") is not None,
        "Module cryptography détecté": importlib.util.find_spec("cryptography") is not None,
    }
    try:
        ZoneInfo("Europe/Paris")
        ZoneInfo("America/New_York")
        checks["Fuseaux IANA disponibles"] = True
    except (ZoneInfoNotFoundError, OSError, ValueError):
        checks["Fuseaux IANA disponibles"] = False
    return checks


def _positive_number(value):
    return type(value) in (float, int) and math.isfinite(value) and value > 0


def inspect_profile(root: Path):
    """Lire uniquement le profil explicitement choisi ; ne jamais afficher ses valeurs."""
    from ai_studio.config import Config, load_env, prepare_config
    from ai_studio.llm import models_for
    from ai_studio.provider_registry import PROVIDERS, provider_ids, resolve_llm_provider

    checks = {
        "Configuration JSON lisible et version acceptée": False,
        "Fournisseur LLM explicitement reconnu ou auto": False,
        "Clé du fournisseur résolu présente (non validée)": False,
        "Modèles et tarifs locaux déclarés": False,
        "Plafonds monétaires positifs et finis": False,
    }
    # Ne pas appeler load_config : cette fonction crée des répertoires et
    # acquiert les barrières natives. Aucun accès aux bases ou aux sessions ici.
    try:
        data = prepare_config(json.loads((root / "config.json").read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError, RecursionError):
        return checks
    checks["Configuration JSON lisible et version acceptée"] = True
    cfg = Config(data, root)
    # Le chargeur natif respecte la priorité de l'environnement hérité.
    # Rétablir celui-ci même sur erreur. Ce prévol est une commande CLI, non un service.
    original = dict(os.environ)
    try:
        requested = cfg.get("provider")
        if not isinstance(requested, str) or requested.lower() not in ("auto", *provider_ids("llm")):
            return checks
        checks["Fournisseur LLM explicitement reconnu ou auto"] = True
        load_env(root / ".env")
        provider = resolve_llm_provider(cfg)
        checks["Clé du fournisseur résolu présente (non validée)"] = bool(
            os.environ.get(PROVIDERS[provider].credential_env, "").strip()
        )
        models = models_for(cfg)
        prices = cfg["prices"]
        checks["Modèles et tarifs locaux déclarés"] = all(
            isinstance(models.get(role), str) and bool(models[role].strip())
            and isinstance(prices.get(models[role]), dict)
            and all(_positive_number(prices[models[role]].get(k)) for k in ("input", "output"))
            for role in ("default", "strong")
        )
        budget = cfg["budget"]
        checks["Plafonds monétaires positifs et finis"] = all(
            _positive_number(budget.get(k)) for k in ("monthly_usd", "daily_usd", "per_task_usd")
        )
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        # Ni exception brute, ni chemins, ni configuration, ni secret.
        return checks
    finally:
        os.environ.clear()
        os.environ.update(original)
    return checks


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profil", type=Path, help="Dossier existant explicitement choisi, lecture seule")
    args = parser.parse_args(argv)
    checks = prerequisites()
    if args.profil is not None:
        checks.update(inspect_profile(args.profil))
    for label, ok in checks.items():
        print(f"{'OK' if ok else 'À CORRIGER'} — {label}")
    print("Contrôle local uniquement : aucun appel fournisseur, aucune dépense, aucune autorisation d'exécution.")
    print("Les versions binaires, les hashes d'installation, les droits, les prix et les modèles réels restent à vérifier.")
    if args.profil is None:
        print("Aucun profil ni secret lu. Python 3.11 recommandé pour la recette Windows.")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
