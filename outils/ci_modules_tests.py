"""Toutes les suites propres aux modules, exécutées sur le code intégré, avec cliquet de quarantaine.

Les suites de studio, automation, multimedia (cloud) et business sont conservées dans
qualification/integration-v3/<module>/tests/ (copies des branches métier, plus les adaptations P0/P2
de adapted/tests/). Jusqu'ici, seule une sélection en était rejouée (recettes historiques B et CRM).
Ce lanceur les exécute toutes contre le code de la branche d'intégration.

Cliquet (qualification/integration-v3/quarantaine-modules.json) :
- un test hors quarantaine doit réussir ;
- un test en quarantaine doit encore échouer : s'il réussit, la commande échoue pour qu'il soit retiré
  (la quarantaine ne peut que diminuer) ;
- une entrée peut ne valoir que sous conditions (« windows », « posix », « root », « sans:<module> », « avec:<module> ») ;
  hors de ces conditions, le test doit réussir.

    python -m outils.ci_modules_tests            # local
    python -m outils.ci_modules_tests --strict   # CI : aucun test ignoré hors exclusion de plateforme
"""
import argparse
import importlib.util
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "qualification" / "integration-v3"
FOLDERS = ("automation", "business", "cloud", "studio", "adapted")
# Fichiers non exécutés, chacun avec sa raison (remplacés par une adaptation, ou hors périmètre).
EXCLUDED = {
    "test_studio_ci_guard.py": "garde CI propre à la branche Studio (outil absent de l'hôte intégré)",
    "test_studio_archive.py": "remplacé par adapted/tests/test_studio_archive_p0.py (fixture P0, 11 cas inchangés)",
    "test_studio_template_archives.py": "remplacé par adapted/tests/test_studio_template_archives_p0.py (fixture P0)",
    **{name: "remplacé par adapted/tests/test_studio_edit_hote.py (studio-edit ouvert, origine et session de l'hôte)"
       for name in ("test_studio_api.py", "test_studio_arrangement_api.py", "test_studio_render_api.py",
                    "test_studio_stream.py", "test_studio_templates_api.py")},
    "test_automation_http.py": "remplacé par adapted/tests/test_automation_http_hote.py (session de l'hôte pour les requêtes brutes)",
    "test_business_b2.py": "remplacé par adapted/tests/test_business_b2_hote.py (vraie configuration de l'hôte)",
    "test_business_demo_api.py": "exécuté par outils/recette_business_hote.py avec le lanceur de démonstration (18 tests)",
}
# Tests non exécutés, un par un, parce qu'ils décrivent une API ou un contrat que l'hôte n'a pas
# (décision produit) ou qu'un contrat plus récent a remplacé. Chaque identifiant doit exister.
CREATIVE_API = ("API Creative complète (réglages, catalogue, soumission, approbation, aperçus, fournisseur "
                "fictif « demo ») non exposée par l'hôte : Runway seul et en sommeil (décision du 05/12/2026). "
                "Port exposé testé par tests/test_creative_port_hote.py")
SUPERSEDED_R05 = ("Contrat R05 antérieur (adaptateur financier refusé, sauvegarde ordinaire du store Creative) "
                  "remplacé par l'adoption P2 : adapted/tests/test_cloud_backup_p2.py, "
                  "tests/test_maintenance_native.py, tests/test_creative_port_hote.py")
OUT_OF_SCOPE = {
    **{f"test_multimedia_creative.CreativeTests.{name}": CREATIVE_API for name in (
        "test_auth_csrf_and_live_refusal", "test_catalog_preferences_and_no_secret_leak",
        "test_concurrent_preview_waits_for_real_mutex_without_replay", "test_concurrent_requests_and_targeted_submit",
        "test_estimate_and_reference_validation", "test_human_approval_and_targeted_submission",
        "test_idempotent_creation_and_no_paths", "test_preview_bytes_integrity_and_auth",
        "test_preview_persistent_mutex_refusal_is_not_bypassed", "test_runway_cancel_remains_uncertain_no_replay",
        "test_runway_persistent_fixture_and_media", "test_server_restart_preserves_validation_preference_and_media",
        "test_strict_json_and_size_limits")},
    "test_multimedia_audio.AudioHTTP.test_catalog_consent_real_wav_range_and_no_charges": CREATIVE_API,
    "test_multimedia_audio.AudioHTTP.test_rejects_live_cloning_transcription_and_external_sources": CREATIVE_API,
    "test_multimedia_images.ImageHTTP.test_api_rejects_live_invalid_reference_and_wrong_model": CREATIVE_API,
    "test_multimedia_images.ImageHTTP.test_catalog_quote_confirmation_preview_and_no_finance": CREATIVE_API,
    "test_multimedia_transcript.TranscriptHTTP.test_owner_consent_persisted_json_and_no_cost": CREATIVE_API,
    "test_multimedia_finance.FinanceLegacyTests.test_legacy_guard_refused_without_any_financial_write": SUPERSEDED_R05,
    "test_multimedia_finance.FinanceOwnerRouteTests.test_owner_origin_and_legacy_refusal": SUPERSEDED_R05,
    "test_multimedia_finance.LegacyBackupCreativeTests.test_legacy_restore_refused_and_backup_scope_explicit":
        SUPERSEDED_R05,
}
QUARANTINE = BASE / "quarantaine-modules.json"
# Seules exclusions admises en CI : un test réservé à l'autre système d'exploitation, et sous Windows
# les liens symboliques ou physiques quand le compte n'a pas le droit d'en créer.
PLATFORM_SKIPS = (("spécifique à Windows",) if os.name != "nt"
                  else ("spécifique à POSIX", "symlink", "lien symbolique", "lien physique"))


def _flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _flatten(item)
        else:
            yield item


def _test_id(test) -> str:
    """Identifiant du test lui-même : un sous-test (paramétré) est rattaché à sa méthode."""
    return getattr(test, "test_case", test).id()


def _holds(condition: str) -> bool:
    if condition == "windows":
        return os.name == "nt"
    if condition == "posix":
        return os.name != "nt"
    if condition == "root":
        return hasattr(os, "geteuid") and os.geteuid() == 0
    if condition.startswith("sans:"):
        return importlib.util.find_spec(condition[5:]) is None
    if condition.startswith("avec:"):
        return importlib.util.find_spec(condition[5:]) is not None
    raise ValueError(f"Condition de quarantaine inconnue : {condition}")


def active_quarantine(entries: dict) -> dict:
    """Entrées applicables ici. Valeur : cause (texte) ou {"cause": …, "si": [conditions]}."""
    active = {}
    for test_id, entry in entries.items():
        if isinstance(entry, str):
            active[test_id] = entry
        elif all(_holds(c) for c in entry.get("si", [])):
            active[test_id] = entry["cause"]
    return active


def load_suite() -> unittest.TestSuite:
    for path in [ROOT, ROOT / "tests", *(BASE / f / "tests" for f in FOLDERS)]:
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    loader, suite = unittest.TestLoader(), unittest.TestSuite()
    for folder in FOLDERS:
        directory = BASE / folder / "tests"
        for path in sorted(directory.glob("test_*.py")):
            if path.name not in EXCLUDED:
                suite.addTests(loader.discover(str(directory), pattern=path.name, top_level_dir=str(directory)))
    return suite


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--strict", action="store_true", help="refuser tout test ignoré (CI)")
    parser.add_argument("--couverture", help="fichier JSON des lignes exécutées (Python 3.12+, outils/couverture.py)")
    args = parser.parse_args(argv)
    mesure = None
    if args.couverture:
        from outils import couverture
        mesure = couverture.start()
    entries = json.loads(QUARANTINE.read_text(encoding="utf-8"))
    quarantine = active_quarantine(entries)
    full = load_suite()
    all_ids = {_test_id(t) for t in _flatten(full)}
    suite = unittest.TestSuite(t for t in _flatten(full) if _test_id(t) not in OUT_OF_SCOPE)
    ids = {_test_id(t) for t in _flatten(suite)}
    missing_scope = sorted(set(OUT_OF_SCOPE) - all_ids)
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    if args.couverture:
        couverture.save(mesure, args.couverture)
    failed = {_test_id(t) for t, _ in result.failures + result.errors}
    failed |= {_test_id(t) for t in result.unexpectedSuccesses}
    unknown = sorted(set(quarantine) - ids)
    regressions = sorted(failed - set(quarantine))
    healed = sorted(set(quarantine) - failed - set(unknown))
    print(f"\nModules : {result.testsRun} tests, {len(failed)} en échec dont {len(failed & set(quarantine))} "
          f"en quarantaine, {len(result.skipped)} ignorés ; {len(OUT_OF_SCOPE)} hors périmètre non exécutés.")
    ok = True
    for title, items in (("Échecs hors quarantaine (régressions)", regressions),
                         ("Quarantaine à retirer (le test réussit désormais)", healed),
                         ("Quarantaine inconnue (test introuvable)", unknown),
                         ("Hors périmètre inconnu (test introuvable)", missing_scope)):
        if items:
            ok = False
            print(f"\n{title} :")
            for i in items:
                print("  -", i)
    refused = [(t, reason) for t, reason in result.skipped if not any(p in reason for p in PLATFORM_SKIPS)]
    if args.strict and refused:
        ok = False
        print("\nTests ignorés refusés en CI :")
        for t, reason in refused:
            print("  -", t.id(), ":", reason)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
