"""Verify unsigned development artifacts without executing any contents."""
import hashlib
import json
import re
import stat
import sys
import zipfile
from pathlib import Path, PurePosixPath

PREFIX = "CommandHQ-Development/"
MANIFEST = "build-manifest.json"
SBOM = "build-sbom.cdx.json"


def clean_name(name):
    p = PurePosixPath(name)
    if (not name or p.is_absolute() or p.as_posix() != name or ".." in p.parts
            or "\\" in name or ":" in name or any(x.endswith((" ", ".")) for x in p.parts)):
        raise ValueError("Unsafe artifact path")
    return name


def unique_names(names):
    seen = set()
    for name in names:
        clean_name(name)
        key = name.casefold()
        if key in seen:
            raise ValueError("Duplicate artifact path")
        seen.add(key)


def verify_entries(entries, read, expected_commit):
    unique_names(entries)
    if not re.fullmatch("[0-9a-f]{40}", expected_commit):
        raise ValueError("Expected full commit SHA")
    manifest = json.loads(read(MANIFEST))
    sbom = json.loads(read(SBOM))
    if (manifest["commit"] != expected_commit or manifest["kind"] != "development-not-for-production"
            or sbom["metadata"]["component"]["version"] != expected_commit
            or sbom["bomFormat"] != "CycloneDX"):
        raise ValueError("Wrong provenance or format")
    names = [x["path"] for x in manifest["files"]]
    unique_names(names)
    if not names or set(entries) != {MANIFEST, SBOM} | {PREFIX + n for n in names}:
        raise ValueError("Unexpected/missing artifact entry")
    refs = [x["bom-ref"] for x in sbom["components"]]
    if len(refs) != len(set(refs)):
        raise ValueError("Duplicate SBOM reference")
    components = {x["bom-ref"]: x for x in sbom["components"] if x["bom-ref"].startswith("file:")}
    if set(components) != {"file:" + n for n in names}:
        raise ValueError("SBOM file coverage mismatch")
    for record in manifest["files"]:
        name = record["path"]
        data = read(PREFIX + name)
        digest = hashlib.sha256(data).hexdigest()
        if len(data) != record["size"] or digest != record["sha256"]:
            raise ValueError("Artifact bytes mismatch")
        if components["file:" + name]["hashes"] != [{"alg": "SHA-256", "content": digest}]:
            raise ValueError("SBOM digest mismatch")
    return len(names)


def verify_tree(root, expected_commit):
    root = Path(root)
    entries = []
    for p in root.rglob("*"):
        s = p.lstat()
        if stat.S_ISLNK(s.st_mode) or getattr(s, "st_file_attributes", 0) & 0x400:
            raise ValueError("Linked artifact path")
        if p.is_file():
            entries.append(p.relative_to(root).as_posix())
        elif not p.is_dir():
            raise ValueError("Special artifact path")
    return verify_entries(entries, lambda name: (root / name).read_bytes(), expected_commit)


def verify_zip(path, expected_commit, expected_digest=None):
    if expected_digest:
        with open(path, "rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != expected_digest:
                raise ValueError("ZIP digest mismatch")
    with zipfile.ZipFile(path) as z:
        if sum(x.file_size for x in z.infolist()) > 512 * 1024 * 1024:
            raise ValueError("Artifact uncompressed limit exceeded")
        if any(stat.S_ISLNK(x.external_attr >> 16) for x in z.infolist()):
            raise ValueError("ZIP links forbidden")
        entries = [x.filename for x in z.infolist() if not x.is_dir()]
        return verify_entries(entries, z.read, expected_commit)


if __name__ == "__main__":
    path = Path(sys.argv[1])
    count = (verify_tree(path, sys.argv[2]) if path.is_dir() else
             verify_zip(path, sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None))
    print("COMMANDHQ INVENTORY VERIFIED", count)
