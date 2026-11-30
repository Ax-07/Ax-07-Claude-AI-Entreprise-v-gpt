"""Actual executable smoke and development inventory (not a signed release)."""
import hashlib
import importlib.metadata as md
import json
import os
import platform
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(sys.argv[1]).resolve()
exe = root / ("CommandHQ-Development.exe" if os.name == "nt" else "CommandHQ-Development")
with tempfile.TemporaryDirectory(prefix="Command HQ é ") as tmp:
    data = Path(tmp) / "Données entreprise"
    env = dict(os.environ)
    env.update(OPENAI_API_KEY="fake-test-key-never-used", ANTHROPIC_API_KEY="fake-test-key-never-used",
               AI_STUDIO_HOME=str(Path(tmp) / "unexpected-legacy-home"),
               RANDOM_PROVIDER_TOKEN="fake-test-key-never-used")
    for flag in ("--diagnostic", "--self-test", "--self-test"):
        result = subprocess.run([str(exe), "--data-dir", str(data), flag],
                                env=env, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=90)
        if result.returncode:
            raise SystemExit("Packaged smoke failed: " + flag)
        if "fake-test-key" in result.stdout + result.stderr:
            raise SystemExit("Secret leakage")
        print(result.stdout.strip())
    if not (data / "data/studio.db").is_file() or (Path(tmp) / "unexpected-legacy-home").exists():
        raise SystemExit("Database missing or legacy home touched")
    if (data / "data/cle-tableau-de-bord.txt").exists() or (root / "data").exists():
        raise SystemExit("Persistent token or program data")

files = []
components = [
    {"type": "framework", "bom-ref": "runtime-python", "name": "CPython",
     "version": platform.python_version(), "licenses": [{"license": {"id": "PSF-2.0"}}]},
    {"type": "library", "bom-ref": "runtime-sqlite", "name": "SQLite",
     "version": sqlite3.sqlite_version},
]
for p in sorted(root.rglob("*")):
    if p.is_file():
        if p.is_symlink() or p.name.lower() in {".env", "config.json", "studio.db", "cle-tableau-de-bord.txt"}:
            raise SystemExit("Unexpected private or linked build file")
        with p.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        rel = p.relative_to(root).as_posix()
        files.append({"path": rel, "size": p.stat().st_size, "sha256": digest})
        components.append({"type": "file", "bom-ref": "file:" + rel, "name": rel,
                           "hashes": [{"alg": "SHA-256", "content": digest}]})
packages = []
for name in ("PyInstaller", "pyinstaller-hooks-contrib", "altgraph", "packaging",
             "setuptools", "pefile", "pywin32-ctypes"):
    try:
        v = md.version(name)
    except md.PackageNotFoundError:
        continue
    packages.append({"name": name, "version": v})
    components.append({"type": "library", "bom-ref": "build:" + name, "name": name,
                       "version": v, "scope": "excluded",
                       "properties": [{"name": "commandhq:role", "value": "build-tool-not-runtime-claim"}]})
commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
if os.environ.get("COMMANDHQ_HEAD_SHA") and commit != os.environ["COMMANDHQ_HEAD_SHA"]:
    raise SystemExit("Checkout does not match expected PR head")
manifest = {"kind": "development-not-for-production", "commit": commit,
            "python": platform.python_version(), "platform": platform.platform(),
            "architecture": platform.machine(), "build_tools": packages, "files": files}
(root.parent / "build-manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
sbom = {"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
        "metadata": {"component": {"type": "application", "name": "CommandHQ-Development",
                     "version": commit, "bom-ref": "application"},
                     "properties": [{"name": "commandhq:scope", "value": "development partial binary inventory; unresolved native dependency provenance and licences"}]},
        "components": components}
(root.parent / "build-sbom.cdx.json").write_text(json.dumps(sbom, indent=2), encoding="utf-8")
print("COMMANDHQ MANIFEST AND PARTIAL SBOM OK")
