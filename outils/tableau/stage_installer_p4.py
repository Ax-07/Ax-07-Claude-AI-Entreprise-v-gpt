"""Give the unchanged native installer an independently identified fresh P4 payload."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import zipfile

from distribution.packaging.verify_inventory import verify_tree, verify_zip
from outils.tableau.compose_distribution_p4 import ROOT, NATIVE, PIN


def main():
    host = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
    native = subprocess.check_output(["git", "-C", str(NATIVE), "rev-parse", "HEAD"], text=True).strip()
    if native != PIN:
        raise RuntimeError("Installer source mismatch")
    provenance = json.loads((ROOT / "p4-composition.json").read_text(encoding="utf-8"))
    if provenance["host"] != host or provenance["distribution"] != native:
        raise RuntimeError("Composition mismatch")
    dist = ROOT / "dist"
    target = NATIVE / "dist"
    archive = ROOT / "p4-payload.zip"
    proof = ROOT / "p4-installer-input.json"
    if any(p.exists() or p.is_symlink() for p in (target, archive, proof)):
        raise RuntimeError("Unexpected existing staging destination")
    count = verify_tree(dist, host)
    # Native archive verifier checks every name, byte, manifest and SBOM entry.
    shutil.make_archive(str(archive.with_suffix("")), "zip", root_dir=dist)
    with archive.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    if verify_zip(archive, host, digest) != count:
        raise RuntimeError("Archive verification mismatch")
    target.mkdir()
    with zipfile.ZipFile(archive) as z:
        z.extractall(target)
    if verify_tree(target, host) != count:
        raise RuntimeError("Extracted payload mismatch")
    with proof.open("x", encoding="utf-8") as f:
        json.dump({"host": host, "distribution": native, "sha256": digest, "files": count}, f, indent=2)
    print("P4 verified fresh installer payload:", count, digest)


if __name__ == "__main__":
    main()
