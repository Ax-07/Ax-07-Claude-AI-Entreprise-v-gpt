"""Actual executable smoke and development inventory (not a signed release)."""
import hashlib
import importlib.metadata as md
import json
import os
import platform
import re
import sqlite3
import subprocess
import sys
import tempfile
from native_inventory import enrich_native
from notices import collect_notices
from windows_system_policy import system_dll
from pathlib import Path

root = Path(sys.argv[1]).resolve()
exe = root / ("CommandHQ-Development.exe" if os.name == "nt" else "CommandHQ-Development")
with tempfile.TemporaryDirectory(prefix="Command HQ é ") as tmp:
    data = Path(tmp) / "Données entreprise"
    env = dict(os.environ)
    env.update(OPENAI_API_KEY="fake-test-key-never-used", ANTHROPIC_API_KEY="fake-test-key-never-used",
               AI_STUDIO_HOME=str(Path(tmp) / "unexpected-legacy-home"),
               RANDOM_PROVIDER_TOKEN="fake-test-key-never-used")
    runtime_versions = None
    for flag in ("--diagnostic", "--self-test", "--self-test"):
        result = subprocess.run([str(exe), "--data-dir", str(data), flag],
                                env=env, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=90)
        if result.returncode:
            raise SystemExit("Packaged smoke failed: " + flag)
        if "fake-test-key" in result.stdout + result.stderr:
            raise SystemExit("Secret leakage")
        if flag == "--diagnostic":
            report = json.loads(result.stdout)
            runtime_versions = report["runtime_versions"]
            if os.name == "nt" and report.get("windows_ucrt_from_system") is not True:
                raise SystemExit("UCRT not loaded from system directory")
            if runtime_versions["python"] != platform.python_version():
                raise SystemExit("Packaged runtime mismatch")
            if (runtime_versions.get("license_crypto") != md.version("cryptography")
                    or not runtime_versions.get("license_openssl")):
                raise SystemExit("Packaged licence crypto backend unavailable or mismatched")
        print(result.stdout.strip())
    if not (data / "data/studio.db").is_file() or (Path(tmp) / "unexpected-legacy-home").exists():
        raise SystemExit("Database missing or legacy home touched")
    if (data / "data/cle-tableau-de-bord.txt").exists() or (root / "data").exists():
        raise SystemExit("Persistent token or program data")

files = []
source_records = json.loads(Path("build/distribution-inputs.json").read_text(encoding="utf-8"))
exclusions = json.loads(Path("build/distribution-system-exclusions.json").read_text(encoding="utf-8"))
notices = collect_notices(root, source_records, exclusions)
notice_origins = {name: origin for name, origin, sha in notices}
by_dest = {r["destination"].replace("\\", "/"): r for r in source_records
           if r["type"] not in {"PYMODULE", "PYSOURCE"}}
components = [
    {"type": "framework", "bom-ref": "runtime-python", "name": "CPython",
     "version": runtime_versions["python"], "licenses": [{"license": {"id": "PSF-2.0"}}]},
    {"type": "library", "bom-ref": "runtime-sqlite", "name": "SQLite",
     "version": runtime_versions["sqlite"]},
]
for p in sorted(root.rglob("*")):
    if p.is_symlink():
        raise SystemExit("Unexpected linked build file")
    if p.is_file():
        if p.is_symlink() or p.name.lower() in {".env", "config.json", "studio.db", "cle-tableau-de-bord.txt", "license-development.json", "license_fixture.py"}:
            raise SystemExit("Unexpected private or linked build file")
        with p.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        rel = p.relative_to(root).as_posix()
        if os.name == "nt" and (system_dll(p.name) or p.name.lower().startswith(("api-ms-win-", "ext-ms-win-"))):
            raise SystemExit("Unexpected packaged Windows OS DLL")
        files.append({"path": rel, "size": p.stat().st_size, "sha256": digest})
        source = by_dest.get(rel.removeprefix("_internal/"), {})
        origin = notice_origins.get(rel, source.get("origin", "generated-or-unresolved"))
        properties = [{"name": "commandhq:source-origin", "value": origin}]
        for key in ("source_name", "source_sha256", "version", "source_location_class", "copyright_sha256"):
            if source.get(key):
                properties.append({"name": "commandhq:source-" + key, "value": source[key]})
        components.append({"type": "file", "bom-ref": "file:" + rel, "name": rel,
                           "hashes": [{"alg": "SHA-256", "content": digest}],
                           "properties": properties})
# No test fixture or issuer source may be present even inside the PYZ.
if any("license_fixture" in str(record.get("destination", "")) or
       "license_fixture" in str(record.get("source_name", "")) for record in source_records):
    raise SystemExit("Unexpected test licence fixture in packaged analysis")
# Inventory of analysis inputs, including Python modules compressed into PYZ.
# Distinguish source fingerprints from installed binary fingerprints.
for index, record in enumerate(source_records):
    properties = [{"name": "commandhq:analysis-" + k, "value": str(v)}
                  for k, v in record.items() if v is not None]
    components.append({"type": "file", "bom-ref": "input:" + str(index),
                       "name": record["destination"], "properties": properties})
for name in ("openssl", "zlib", "expat", "license_crypto", "license_openssl"):
    components.append({"type": "library", "bom-ref": "runtime-" + name,
                       "name": name, "version": runtime_versions[name]})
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
            "architecture": platform.machine(), "runtime_versions": runtime_versions,
            "build_tools": packages, "files": files,
            "windows_system_exclusions": exclusions,
            "license_notices": [{"path": name, "origin": origin, "sha256": sha} for name, origin, sha in notices]}
(root.parent / "build-manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
sbom = {"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
        "metadata": {"component": {"type": "application", "name": "CommandHQ-Development",
                     "version": commit, "bom-ref": "application"},
                     "properties": [{"name": "commandhq:scope", "value": "development inventory: packaged files, PyInstaller analysis inputs and runtime versions; unresolved native origin/licences remain"}]},
        "components": components,
        "dependencies": [{"ref": "application", "dependsOn": [x["bom-ref"] for x in components if x["bom-ref"].startswith(("file:", "runtime-"))]}]}
native_count, external_count, microsoft_count = enrich_native(root, sbom)
print("COMMANDHQ NATIVE INVENTORY", native_count, external_count, microsoft_count)
(root.parent / "build-sbom.cdx.json").write_text(json.dumps(sbom, indent=2), encoding="utf-8")
print("COMMANDHQ MANIFEST AND EXPANDED SBOM OK")
