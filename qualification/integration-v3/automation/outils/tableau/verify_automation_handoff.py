"""Independent read-only review of Automation handoff Git sources and patch.

Only three host files are staged and patched in a temporary directory. Never
apply this handoff to a checkout, product profile or installed executable.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

HOST_FILES = ("ai_studio/server.py", "ai_studio/__main__.py", "ai_studio/web/index.html")
SOURCE_PATHS = ("ai_studio/automation/", "ai_studio/web/automation.js", "ai_studio/web/automation.css")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def git(root, *args, data=None):
    return subprocess.check_output(["git", "--no-replace-objects", "-C", str(root), *args], input=data)


def sources(root, sha):
    records = {}
    for item in git(root, "ls-tree", "-r", "-z", sha, "--", *SOURCE_PATHS).split(b"\0"):
        if not item:
            continue
        metadata, raw_path = item.split(b"\t", 1)
        mode, kind, blob = metadata.decode("ascii").split()
        path = raw_path.decode("utf-8")
        require(mode in ("100644", "100755") and kind == "blob", "Nonregular source")
        require(path not in records, "Duplicate source")
        records[path] = digest(git(root, "cat-file", "blob", blob))
    return [{"path": path, "sha256": records[path]} for path in sorted(records)]


def verify(host, automation, host_sha, automation_sha, manifest, patch):
    for sha in (host_sha, automation_sha):
        require(re.fullmatch(r"[0-9a-f]{40}", sha) is not None, "Exact commit SHA required")
    require(manifest.stat().st_size <= 128 * 1024 and patch.stat().st_size <= 128 * 1024,
            "Oversized handoff")
    record = json.loads(manifest.read_bytes())
    require(type(record) is dict and set(record) == {"version", "host_sha", "automation_checkout_sha",
            "purpose", "authorization", "automatic_worker", "commercial_release", "patch_sha256",
            "modified", "source_files"}, "Unknown handoff manifest")
    require(type(record["version"]) is int and record["version"] == 1 and
            record["purpose"] == "review-only-fictitious-composition" and
            record["host_sha"] == host_sha and record["automation_checkout_sha"] == automation_sha and
            all(record[key] is False for key in ("authorization", "automatic_worker", "commercial_release")),
            "Handoff provenance or restriction mismatch")
    require(not sources(host, host_sha), "Automation namespace already present in host")
    expected = sources(automation, automation_sha)
    require(len(expected) >= 3 and record["source_files"] == expected, "Source set or SHA-256 mismatch")
    changes = record["modified"]
    require(type(changes) is list and len(changes) == len(HOST_FILES) and
            all(type(row) is dict and set(row) == {"path", "before_sha256", "after_sha256"} for row in changes),
            "Unknown modified files")
    require(tuple(row["path"] for row in changes) == HOST_FILES, "Unexpected host paths")
    raw = patch.read_bytes()
    require(digest(raw) == record["patch_sha256"], "Patch SHA-256 mismatch")
    # No renames, additions, mode changes, binary patches or extra paths.
    headers = [line for line in raw.splitlines() if line.startswith((b"--- ", b"+++ "))]
    require(headers == [prefix + path.encode() for path in HOST_FILES for prefix in (b"--- a/", b"+++ b/")],
            "Unexpected patch headers")
    with tempfile.TemporaryDirectory(prefix="automation-handoff-verify-") as temp:
        root = Path(temp)
        for row in changes:
            path = row["path"]
            original = git(host, "show", host_sha + ":" + path)
            require(digest(original) == row["before_sha256"], "Host SHA-256 mismatch: " + path)
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(original)
        stats = git(root, "apply", "--numstat", "-z", "-", data=raw)
        paths = [line.split(b"\t", 2)[2].decode() for line in stats.split(b"\0") if line]
        require(tuple(paths) == HOST_FILES, "Unexpected patch path list")
        git(root, "apply", "--check", "-", data=raw)
        git(root, "apply", "-", data=raw)
        require({p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()} == set(HOST_FILES),
                "Unexpected staged file")
        for row in changes:
            require(digest((root / row["path"]).read_bytes()) == row["after_sha256"],
                    "Patched SHA-256 mismatch: " + row["path"])
        git(root, "apply", "--reverse", "-", data=raw)
        for row in changes:
            require(digest((root / row["path"]).read_bytes()) == row["before_sha256"],
                    "Reverse patch mismatch: " + row["path"])
    return len(expected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("host", "automation", "manifest", "patch"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--host-sha", required=True)
    parser.add_argument("--automation-sha", required=True)
    args = parser.parse_args()
    count = verify(args.host, args.automation, args.host_sha, args.automation_sha, args.manifest, args.patch)
    print("Independent Automation handoff verified:", count, "sources, 3 patched and reversed files", flush=True)


if __name__ == "__main__":
    main()
