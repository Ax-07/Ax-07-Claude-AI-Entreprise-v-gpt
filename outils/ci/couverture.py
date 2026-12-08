"""Couverture des lignes de ai_studio/ par les tests, sans dépendance (sys.monitoring, Python 3.12+).

Usage dans un lanceur de tests (même processus) :
    from outils.ci import couverture
    mesure = couverture.start()          # None avant Python 3.12 : rien n'est mesuré
    ... exécuter les tests ...
    couverture.save(mesure, "couverture-socle.json")

Rapport (fusion de plusieurs mesures, seuils facultatifs, total et par zone) :
    python -m outils.ci.couverture couverture-socle.json couverture-modules.json --minimum 70 --minimum-zone studio/=70

Les recettes jouées chacune dans leur processus sont mesurées par outils/ci/couverture_recette.py.

Limites : le code exécuté dans des sous-processus n'est pas compté ; une ligne compte dès sa première
exécution (événement LINE désactivé ensuite à cet endroit, coût négligeable). Les lignes exécutables
sont celles que le compilateur associe à du code (co_lines), docstrings de module comprises.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "ai_studio"
TOOL_NAME = "couverture-command-hq"

# Zones du plan d'audit : préfixe relatif à ai_studio/ → libellé. Le reste du paquet forme le socle.
ZONES = (("business/", "business/"), ("studio/", "studio/"), ("multimedia/", "multimedia/"),
         ("automation/", "automation/"), ("tools/", "Outils des agents (tools/)"), ("", "Socle"))


class Mesure:
    def __init__(self):
        self.hits: dict[str, set[int]] = {}
        self.root = str(PACKAGE) + os.sep

    def on_line(self, code, line):
        name = code.co_filename
        if name.startswith(self.root):
            self.hits.setdefault(name, set()).add(line)
        return sys.monitoring.DISABLE


def start() -> Mesure | None:
    if not hasattr(sys, "monitoring"):
        return None
    mon = sys.monitoring
    tool = next(i for i in (mon.COVERAGE_ID, 4, 3) if mon.get_tool(i) is None)
    mon.use_tool_id(tool, TOOL_NAME)
    mesure = Mesure()
    mesure.tool = tool
    mon.register_callback(tool, mon.events.LINE, mesure.on_line)
    mon.set_events(tool, mon.events.LINE)
    return mesure


def stop(mesure: Mesure | None) -> None:
    if mesure is None:
        return
    mon = sys.monitoring
    mon.set_events(mesure.tool, 0)
    mon.register_callback(mesure.tool, mon.events.LINE, None)
    mon.free_tool_id(mesure.tool)


def save(mesure: Mesure | None, path) -> None:
    if mesure is None:
        print("Couverture : non mesurée (Python 3.12 ou plus requis).")
        return
    stop(mesure)
    data = {str(Path(f).relative_to(PACKAGE)).replace(os.sep, "/"): sorted(lines) for f, lines in mesure.hits.items()}
    Path(path).write_text(json.dumps(data, sort_keys=True), encoding="utf-8")


def executable_lines(path: Path) -> set[int]:
    try:
        code = compile(path.read_bytes(), str(path), "exec")
    except SyntaxError:
        return set()
    lines, stack = set(), [code]
    while stack:
        c = stack.pop()
        lines.update(line for _, _, line in c.co_lines() if line)
        stack.extend(k for k in c.co_consts if hasattr(k, "co_lines"))
    return lines


def zone(rel: str) -> str:
    return next(label for prefix, label in ZONES if rel.startswith(prefix))


def report(files: list, minimum: float | None = None, zones: dict[str, float] | None = None) -> int:
    hits: dict[str, set[int]] = {}
    for f in files:
        for rel, lines in json.loads(Path(f).read_text(encoding="utf-8")).items():
            hits.setdefault(rel, set()).update(lines)
    totals: dict[str, list[int]] = {}
    for path in sorted(PACKAGE.rglob("*.py")):
        rel = str(path.relative_to(PACKAGE)).replace(os.sep, "/")
        if "__pycache__" in rel or rel.startswith("distribution_"):
            continue                      # composition P4 (fichiers épinglés, testés par leur propre job)
        exe = executable_lines(path)
        covered = len(exe & hits.get(rel, set()))
        t = totals.setdefault(zone(rel), [0, 0])
        t[0] += covered
        t[1] += len(exe)
    pct = lambda c, n: 100 * c / n if n else 100.0
    covered, total = sum(t[0] for t in totals.values()), sum(t[1] for t in totals.values())
    rows = ["| Zone | Lignes couvertes | Lignes exécutables | Couverture |", "|---|---:|---:|---:|"]
    for _, label in ZONES:
        if label in totals:
            c, n = totals[label]
            rows.append(f"| {label} | {c} | {n} | {pct(c, n):.1f} % |")
    rows.append(f"| **Total** | **{covered}** | **{total}** | **{pct(covered, total):.1f} %** |")
    text = "\n".join(["### Couverture des tests (ai_studio/)", "",
                      "Tests du socle, des modules et des recettes natives (chacune dans son processus) ; "
                      "sous-processus lancés par les tests non comptés.", "", *rows])
    print(text)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as out:
            out.write(text + "\n")
    failed = 0
    if minimum is not None and pct(covered, total) < minimum:
        print(f"Couverture totale {pct(covered, total):.1f} % sous le seuil de {minimum} %.")
        failed = 1
    for label, floor in (zones or {}).items():
        c, n = totals.get(label, (0, 0))
        if pct(c, n) < floor:
            print(f"Couverture de {label} {pct(c, n):.1f} % sous le seuil de {floor} %.")
            failed = 1
    return failed


def zone_minimum(text: str) -> tuple[str, float]:
    label, sep, value = text.rpartition("=")
    if not sep or label not in {lbl for _, lbl in ZONES}:
        raise argparse.ArgumentTypeError(f"zone inconnue : {text!r} (attendu ZONE=POURCENTAGE, par ex. studio/=70)")
    return label, float(value)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mesures", nargs="+", help="fichiers JSON écrits par les lanceurs de tests")
    parser.add_argument("--minimum", type=float, help="couverture totale minimale en %% (échec en dessous)")
    parser.add_argument("--minimum-zone", type=zone_minimum, action="append", default=[], metavar="ZONE=POURCENTAGE",
                        help="couverture minimale d'une zone (répétable), par ex. studio/=70")
    args = parser.parse_args(argv)
    return report(args.mesures, args.minimum, dict(args.minimum_zone))


if __name__ == "__main__":
    raise SystemExit(main())
