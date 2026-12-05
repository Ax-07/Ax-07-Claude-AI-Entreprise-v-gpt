"""Inventaire statique et preuve de checkout, sans import du moteur ni accès aux données."""
from __future__ import annotations

import argparse
import ast
import json
import os
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
INTEGRATION_BRANCHES = {"consolidation-socle-v3", "integration-command-hq-v3"}
# Qualification P4 aussi pour main (05/12/2026) : PR internes vers main et push sur main.
P4_PR_BASES = {"main"}
P4_PUSH_REFS = {"refs/heads/integration-command-hq-v3", "refs/heads/main"}
GENERATED = (
    ".venv/Scripts/python.exe", ".native-p2/studio/.git",
    ".p3-baseline/ai_studio/server.py", ".p4-distribution/distribution/packaging/entry.py",
    "artifacts/ux-smoke/test.json", "build/CommandHQ-Development/Analysis-00.toc",
    "dist/CommandHQ-Development/CommandHQ-Development.exe",
    "dist-installer/CommandHQ-Development-Setup.exe", "p4-composition.json",
    "p4-installer-input.json", "p4-payload.zip",
)
KEPT = (
    "docs/integration-v3/STABILISATION_08_00.md", "docs/integration-v3/PREUVES_B8_CI.md",
    "qualification/integration-v3/requirements-crypto.txt",
    "qualification/integration-v3/requirements-recette.txt", "ai_studio/server.py",
    "tests/test_server.py", "outils/tableau/compose_distribution_p4.py",
    "docs/p4-composition.json", "tests/fixtures/artifacts/example.json", "p4-proof.json",
    "docs/dist/example.md",
)
ROUTE_FILES = (
    "ai_studio/server.py", "ai_studio/automation/http_api.py", "ai_studio/automation/native_entry.py",
    "ai_studio/studio/api.py", "ai_studio/studio/arrangement/api.py",
    "ai_studio/studio/templates/api.py", "ai_studio/studio/creative_api.py",
    "ai_studio/multimedia/owner_http.py", "ai_studio/multimedia/demo_http.py",
    "ai_studio/business/demo_api.py",
)


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True, encoding="utf-8").strip()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def checkout(kind: str) -> dict:
    actual = git("rev-parse", "HEAD")
    tree = git("rev-parse", "HEAD^{tree}")
    expected = os.environ["GITHUB_SHA"]
    event = os.environ["GITHUB_EVENT_NAME"]
    result = {"checkout": kind, "head": actual, "tree": tree, "event": event}
    if event == "pull_request":
        pr = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))["pull_request"]
        head, base = pr["head"]["sha"], pr["base"]["sha"]
        same_repo = pr["head"]["repo"]["full_name"] == os.environ["GITHUB_REPOSITORY"]
        integration = same_repo and pr["head"]["ref"] in INTEGRATION_BRANCHES
        result.update(pr_head=head, pr_base=base, integration=integration)
        if kind == "p4":
            p4_allowed = integration or (same_repo and pr["base"]["ref"] in P4_PR_BASES)
            require(p4_allowed and actual == head, "P4 : référence hôte divergente")
        else:
            require(actual == expected, "Checkout du commit de test divergent")
            if integration:
                require(git("rev-parse", "HEAD^1") == base and git("rev-parse", "HEAD^2") == head,
                        "Parents du merge de test divergents")
                head_tree = git("rev-parse", f"{head}^{{tree}}")
                result["head_tree"] = head_tree
                require(tree == head_tree, "Arbre de test différent de la tête : revue d'intégration requise")
    elif kind == "p4":
        # Aucun build P4 hors PR interne autorisée ou push de l'intégration.
        # L'empreinte doit être celle de l'événement, jamais une branche flottante.
        require(event == "push" and os.environ.get("GITHUB_REF") in P4_PUSH_REFS
                and actual == expected and os.environ.get("COMMANDHQ_HEAD_SHA") == expected,
                "P4 : référence hôte du push divergente")
        result["integration"] = True
    else:
        require(kind == "source" and actual == expected, "Référence de test divergente")
    print("COMMANDHQ CHECKOUT " + json.dumps(result, sort_keys=True))
    return result


def ignore_inventory() -> dict:
    for paths, expected in ((GENERATED, 0), (KEPT, 1)):
        for path in paths:
            result = subprocess.run(["git", "check-ignore", "--no-index", "--", path], cwd=ROOT,
                                    capture_output=True, check=False)
            require(result.returncode == expected, "Politique gitignore divergente : " + path)
    tracked = git("ls-files", "-z").split("\0")
    roots = (".venv/", ".native-p2/", ".p3-baseline/", ".p4-distribution/", "artifacts/",
             "build/", "dist/", "dist-installer/")
    require(not any(p.startswith(roots) or p in GENERATED[-3:] for p in tracked),
            "Une sortie générée est déjà versionnée")
    return {"ignored": list(GENERATED), "kept": list(KEPT), "tracked_generated": 0}


def static_inventory() -> dict:
    tracked = git("ls-files", "-z", "ai_studio", "outils").split("\0")
    functions, imports, selectors = [], [], []
    files = sorted(p for p in tracked if p.endswith(".py"))
    require(set(ROUTE_FILES).issubset(files), "Dispatchers de référence manquants")
    for path in files:
        source = (ROOT / path).read_text(encoding="utf-8")
        tree = ast.parse(source, filename=path)
        nodes = list(ast.walk(tree))
        used = {n.id for n in nodes if isinstance(n, ast.Name)}
        used.update(n.value for n in nodes if isinstance(n, ast.Constant) and isinstance(n.value, str))
        for n in nodes:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                length = n.end_lineno - n.lineno + 1
                if length >= 100:
                    functions.append({"path": path, "line": n.lineno, "name": n.name, "lines": length})
            if path in ROUTE_FILES and isinstance(n, ast.If):
                names = {x.id for x in ast.walk(n.test) if isinstance(x, ast.Name)}
                if names & {"parts", "path", "method", "action", "origin", "session_ok"}:
                    selectors.append({"path": path, "line": n.lineno, "condition": ast.unparse(n.test)})
        if not path.endswith("/__init__.py"):
            for n in tree.body:
                if not isinstance(n, (ast.Import, ast.ImportFrom)) or getattr(n, "module", None) == "__future__":
                    continue
                for a in n.names:
                    name = a.asname or a.name.split(".")[0]
                    if name != "*" and name not in used:
                        imports.append({"path": path, "line": n.lineno, "name": name})
    return {"python_files": len(files), "functions_ge_100_lines": sorted(functions, key=lambda x: (-x["lines"], x["path"], x["line"])),
            "unused_import_candidates": imports, "route_conditions": selectors,
            "limitations": "AST indicatif : conditions statiques, pas de preuve de reachabilité ni d'import inutilisé certain ; aucune correction automatique."}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", choices=("source", "p4"))
    parser.add_argument("--inventory", action="store_true")
    args = parser.parse_args()
    require(bool(args.checkout or args.inventory), "Indiquer --checkout ou --inventory")
    if args.checkout:
        checkout(args.checkout)
    if args.inventory:
        result = {"head": git("rev-parse", "HEAD"), "tree": git("rev-parse", "HEAD^{tree}"),
                  "ignore": ignore_inventory(), "ast": static_inventory()}
        # Sortie de recette seulement, dans l'artefact UX déjà existant.
        target = ROOT / "artifacts" / "ux-smoke" / "architecture-08-01.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("COMMANDHQ ARCHITECTURE INVENTORY", result["ast"]["python_files"],
              len(result["ast"]["route_conditions"]), len(result["ast"]["unused_import_candidates"]),
              len(result["ast"]["functions_ge_100_lines"]))


if __name__ == "__main__":
    main()
