"""Collect real licence notices from the exact build environment; no network."""
import hashlib
import importlib.metadata as md
import json
import os
import re
import shutil
import sys
from pathlib import Path


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def collect_notices(root, records, exclusions):
    target = root / "notices"
    target.mkdir(exist_ok=False)
    evidence = []
    def add(source, name, origin):
        if not source.is_file():
            raise ValueError("Missing notice: " + origin)
        dest = target / name
        shutil.copyfile(source, dest)
        evidence.append((dest.relative_to(root).as_posix(), origin, digest(dest)))

    prefix = Path(sys.base_prefix)
    candidates = (prefix / "LICENSE.txt", prefix / "LICENSE",
                  prefix / "lib" / ("python%d.%d" % sys.version_info[:2]) / "LICENSE.txt")
    license_file = next((p for p in candidates if p.is_file()), None)
    if license_file is None:
        raise ValueError("CPython distribution licence missing")
    add(license_file, "CPython-LICENSE.txt", "installed CPython distribution")

    dist = md.distribution("PyInstaller")
    files = [x for x in dist.files or [] if x.name.upper().startswith(("LICENSE", "COPYING"))
             and ".dist-info" in str(x)]
    if not files:
        # Older wheel metadata layout may put COPYING in package resources.
        files = [x for x in dist.files or [] if x.name.upper() in ("COPYING.txt".upper(), "COPYING", "LICENSE")]
    if not files:
        raise ValueError("PyInstaller licence notice missing")
    for i, f in enumerate(sorted(files, key=str)):
        add(Path(dist.locate_file(f)), "PyInstaller-%d-%s" % (i, f.name), "installed PyInstaller wheel")

    for name in ("cryptography", "cffi", "pycparser"):
        package = md.distribution(name)
        license_files = [f for f in package.files or []
                         if ".dist-info" in str(f) and f.name.upper().startswith(("LICENSE", "COPYING"))]
        if not license_files:
            raise ValueError("Missing cryptographic dependency notice: " + name)
        for i, f in enumerate(sorted(license_files, key=str)):
            add(Path(package.locate_file(f)), "%s-%d-%s" % (name, i, f.name),
                "installed " + name + " wheel")
    # The static OpenSSL backend is distinct from CPython's shared libssl.
    # Require the locked wheel's upstream SBOM and its actual loaded version.
    crypto = md.distribution("cryptography")
    sboms = [f for f in crypto.files or [] if str(f).replace("\\", "/").endswith(".dist-info/sboms/sbom.json")
             or (".dist-info/" in str(f).replace("\\", "/") and str(f).replace("\\", "/").endswith("/sboms/sbom.json"))]
    if len(sboms) != 1:
        raise ValueError("Cryptography upstream SBOM missing")
    upstream = json.loads(Path(crypto.locate_file(sboms[0])).read_text(encoding="utf-8"))
    versions = {c.get("version") for c in upstream.get("components", []) if c.get("name") == "openssl"}
    from cryptography.hazmat.backends.openssl.backend import backend
    if versions != {"4.0.3"} or not backend.openssl_version_text().startswith("OpenSSL 4.0.3 "):
        raise ValueError("OpenSSL backend version requires new notice review")
    upstream_license = Path(__file__).with_name("third_party") / "OpenSSL-4.0.3-LICENSE.txt"
    # Git blob check covers the exact upstream tagged text (not PyCA's own licence).
    raw = upstream_license.read_bytes()
    blob = hashlib.sha1(("blob %d\0" % len(raw)).encode("ascii") + raw).hexdigest()
    if blob != "49cc83d2ee29d13453188217f0e4edd70c7f842f":
        # Windows checkout may use CRLF; validate the canonical source bytes.
        raw = raw.replace(b"\r\n", b"\n")
        blob = hashlib.sha1(("blob %d\0" % len(raw)).encode("ascii") + raw).hexdigest()
    if blob != "49cc83d2ee29d13453188217f0e4edd70c7f842f":
        raise ValueError("OpenSSL source notice differs")
    dest = target / "OpenSSL-4.0.3-LICENSE.txt"
    dest.write_bytes(raw)
    evidence.append((dest.relative_to(root).as_posix(), "OpenSSL openssl-4.0.3 LICENSE.txt (upstream tagged source)", digest(dest)))
    for origin in sorted({r["origin"] for r in records if r.get("copyright_sha256")}):
        package = origin.split(":")[0]
        if not re.fullmatch(r"[a-z0-9][a-z0-9+.-]*", package):
            raise ValueError("Invalid package name")
        src = Path("/usr/share/doc") / package / "copyright"
        expected = {r["copyright_sha256"] for r in records
                    if r["origin"] == origin and r.get("copyright_sha256")}
        if expected != {digest(src)}:
            raise ValueError("Native notice changed during build")
        add(src, "Ubuntu-" + package + "-copyright.txt", origin)
    (target / "REDISTRIBUTION-STATUS.txt").write_text(
        "DEVELOPMENT ONLY. NOT A COMMERCIAL RELEASE.\n"
        "CPython, PyInstaller and cryptographic dependency notices copied from installed distributions.\n"
        "The static OpenSSL 4.0.3 backend licence is included from its tagged source; remaining rights and transitive notices require review.\n"
        "SQLite: https://www.sqlite.org/copyright.html (public domain).\n"
        "Windows system UCRT/APISet exclusions: %d from analysis.\n"
        "https://learn.microsoft.com/en-us/cpp/windows/universal-crt-deployment\n"
        "VCRUNTIME redistribution requires applicable Microsoft licence terms;\n"
        "https://learn.microsoft.com/en-us/visualstudio/releases/2026/redistribution\n"
        "No Microsoft licence grant is inferred from Authenticode or file matches.\n"
        "Code/assets, remaining native notices, and commercial rights not approved.\n"
        % len(exclusions), encoding="utf-8")
    return evidence
