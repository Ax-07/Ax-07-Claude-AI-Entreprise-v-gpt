"""Joue une recette (module de `outils/`) comme `python -m`, en mesurant la couverture des lignes.

Usage :
    python -m outils.ci.couverture_recette FICHIER.json outils.recettes.recette_integration_b [arguments...]

La recette tourne dans son propre processus, comme avant, avec le même code de sortie ; la mesure
(Python 3.12+, outils/ci/couverture.py) est écrite dans FICHIER.json même si la recette échoue, puis
fusionnée avec celles du socle et des modules par `python -m outils.ci.couverture`.
Avant Python 3.12, la recette tourne sans mesure. Les sous-processus lancés par la recette
(scénarios d'interruption) ne sont pas comptés.
"""
from __future__ import annotations

import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main(argv: list[str]) -> int:
    if len(argv) < 2 or not argv[1].startswith("outils.recettes."):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    path, module, rest = argv[0], argv[1], argv[2:]
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from outils.ci import couverture
    mesure = couverture.start()
    sys.argv = [module, *rest]
    code: int | str | None = 0
    try:
        runpy.run_module(module, run_name="__main__", alter_sys=True)
    except SystemExit as exit_:
        code = exit_.code
    finally:
        couverture.save(mesure, path)
    if code is None:
        return 0
    if isinstance(code, int):
        return code
    print(code, file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
