"""Compose exact native distribution in a disposable CI checkout, never a profile."""
import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PIN = "6af61d2a29a8a6649d5dba1e06d808fa3b84d5a0"
NATIVE = ROOT / ".p4-distribution"


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args])


def main():
    if git(NATIVE, "rev-parse", "HEAD").decode().strip() != PIN:
        raise RuntimeError("Unexpected native source")
    if git(NATIVE, "status", "--porcelain", "--untracked-files=all"):
        raise RuntimeError("Native checkout not clean")
    host = git(ROOT, "rev-parse", "HEAD").decode().strip()
    if git(ROOT, "diff", "--name-only", "HEAD"):
        raise RuntimeError("Host tracked files changed")
    records = []
    pending = []
    for raw in git(NATIVE, "ls-tree", "-r", "-z", PIN).split(b"\0"):
        if not raw:
            continue
        meta, name = raw.split(b"\t", 1)
        rel = name.decode("utf-8")
        if not (rel.startswith("ai_studio/distribution_") and rel.endswith(".py")
                or rel.startswith("distribution/packaging/")
                or rel.startswith("tests/test_distribution_") and rel.endswith(".py")):
            continue
        mode, kind, blob = meta.decode().split()
        if mode not in ("100644", "100755") or kind != "blob":
            raise RuntimeError("Unsupported native entry")
        dest = ROOT / rel
        if dest.is_symlink() or any(q.is_symlink() for q in dest.parents):
            raise RuntimeError("Composition would overwrite host content")
        data = git(NATIVE, "cat-file", "blob", blob)
        if dest.exists():
            # Une seule adoption hôte, strictement identique au blob D épinglé.
            # Ne jamais écraser ou accepter une variante locale de l'ACL.
            if (rel != "ai_studio/distribution_acl.py" or not dest.is_file()
                    or git(ROOT, "cat-file", "blob", "HEAD:"+rel) != data
                    or dest.read_bytes() != data):
                raise RuntimeError("Composition would overwrite host content")
        else:
            pending.append((dest, data))
        records.append({"path": rel, "git_blob": blob, "sha256": hashlib.sha256(data).hexdigest()})
    required = {"ai_studio/distribution_runtime.py", "ai_studio/distribution_db.py",
                "distribution/packaging/entry.py", "distribution/packaging/commandhq.spec",
                "distribution/packaging/notices.py", "distribution/packaging/verify_inventory.py"}
    if not required <= {r["path"] for r in records}:
        raise RuntimeError("Incomplete native distribution")
    report = ROOT / "p4-composition.json"
    if report.exists() or report.is_symlink():
        raise RuntimeError("Existing composition")
    for dest, data in pending:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as f:
            f.write(data)
    with report.open("x", encoding="utf-8") as f:
        json.dump({"version": 1, "host": host, "distribution": PIN,
                   "commercial_release": False, "files": records}, f, indent=2)
    print("P4 exact native composition:", len(records), "files", host, PIN)


if __name__ == "__main__":
    main()
