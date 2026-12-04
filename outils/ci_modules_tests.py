"""Tests propres aux modules (studio, automation, multimedia, business) exécutés sur le code intégré.

Ces suites viennent des branches métier épinglées par la CI. Elles tournent ici contre le code de la
branche d'intégration, pas contre les sources épinglées.

Cliquet : un test absent de la quarantaine doit réussir ; un test en quarantaine doit encore échouer.
Un test de quarantaine qui réussit fait échouer la commande, pour qu'il soit retiré de la liste
(la quarantaine ne peut que diminuer). Chaque entrée porte sa cause, à traiter dans un lot ultérieur.

    python -m outils.ci_modules_tests            # local
    python -m outils.ci_modules_tests --strict   # CI : aucun test ignoré admis
"""
import argparse
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "tests_modules"
QUARANTINE = SUITE / "quarantaine.json"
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


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--strict", action="store_true", help="refuser tout test ignoré (CI)")
    parser.add_argument("--lister-echecs", action="store_true",
                        help="afficher en JSON les tests en échec (aide à la mise à jour de la quarantaine)")
    args = parser.parse_args(argv)
    for path in (ROOT, ROOT / "tests", SUITE):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    quarantine = json.loads(QUARANTINE.read_text(encoding="utf-8"))
    suite = unittest.defaultTestLoader.discover(str(SUITE), top_level_dir=str(SUITE))
    ids = {t.id() for t in _flatten(suite)}
    unknown = sorted(set(quarantine) - ids)
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    failed = {_test_id(t) for t, _ in result.failures + result.errors}
    failed |= {_test_id(t) for t in result.unexpectedSuccesses}
    # Échec de chargement d'un module de test : toujours bloquant.
    broken_imports = sorted(i for i in failed if i.startswith("unittest.loader."))
    regressions = sorted(failed - set(quarantine))
    healed = sorted(set(quarantine) - failed - set(unknown))
    if args.lister_echecs:
        print(json.dumps(sorted(failed), ensure_ascii=False, indent=1))
    print(f"\nModules : {result.testsRun} tests, {len(failed)} en échec dont {len(failed & set(quarantine))} "
          f"en quarantaine, {len(result.skipped)} ignorés.")
    ok = True
    for title, items in (("Échecs hors quarantaine (régressions)", regressions),
                         ("Quarantaine à retirer (le test réussit désormais)", healed),
                         ("Quarantaine inconnue (test introuvable)", unknown),
                         ("Modules de test non importables", broken_imports)):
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
