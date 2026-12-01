"""Compose exact native distribution in a disposable CI checkout, never a profile."""
import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PIN = "6af61d2a29a8a6649d5dba1e06d808fa3b84d5a0"
NATIVE = ROOT / ".p4-distribution"
CRYPTO_SOURCE = "b6f1ce19a0cf5430aeca8cfd004669819b310cca"
CRYPTO_FILES = {
    "distribution/packaging/notices.py": ("qualification/integration-v3/distribution-crypto/notices.py", "4c10e11430cdd0c5a6592459e10d340f08f559fb"),
    "distribution/packaging/third_party/OpenSSL-4.0.3-LICENSE.txt": ("qualification/integration-v3/distribution-crypto/OpenSSL-4.0.3-LICENSE.txt", "49cc83d2ee29d13453188217f0e4edd70c7f842f"),
}
CRYPTO_LOCK = "qualification/integration-v3/requirements-crypto.txt"


def _blob(data):
    return hashlib.sha1(("blob %d\0" % len(data)).encode("ascii") + data).hexdigest()


def _exact_replace(data, before, after):
    if data.count(before) != 1:
        raise RuntimeError("Unexpected native crypto patch preimage")
    return data.replace(before, after)


def _crypto_overlay(pending, records):
    """Compose explicit additions/derivations in memory, no source checkout edits."""
    base = {r["path"]:r for r in records}
    files = {path.relative_to(ROOT).as_posix():(path,data) for path,data in pending}
    overlays=[]
    def add(rel,data,origin):
        if rel in files:
            dest,old=files[rel]
            if rel not in base or hashlib.sha256(old).hexdigest()!=base[rel]["sha256"]:
                raise RuntimeError("Unexpected native overlay source")
        else:
            dest=ROOT/rel
            if dest.exists() or dest.is_symlink() or any(q.is_symlink() for q in dest.parents):
                raise RuntimeError("Crypto overlay would overwrite host content")
        files[rel]=(dest,data)
        overlays.append({"path":rel,"base_git_blob":base.get(rel,{}).get("git_blob"),
                         "effective_git_blob":_blob(data),"sha256":hashlib.sha256(data).hexdigest(),**origin})
    for rel,(path,blob) in CRYPTO_FILES.items():
        data=git(ROOT,"cat-file","blob","HEAD:"+path)
        if _blob(data)!=blob:
            raise RuntimeError("Crypto notice source differs")
        add(rel,data,{"kind":"exact-adoption","source_commit":CRYPTO_SOURCE,"source_path":rel,"host_adoption_path":path,"source_git_blob":blob})
    rel="distribution/packaging/entry.py"
    data=files[rel][1]
    data=_exact_replace(data,b"    raise SystemExit(main())",b"""    code = main()
    if code == 0:
        import sys
        if "--self-test" in sys.argv[1:]:
            import json
            from ai_studio.studio.creative_evidence import packaged_crypto_self_test
            print("COMMANDHQ PACKAGED CREATIVE CRYPTO " + json.dumps(packaged_crypto_self_test(), sort_keys=True))
    raise SystemExit(code)""")
    add(rel,data,{"kind":"host-derivation","patch":"outils/tableau/compose_distribution_p4.py"})
    rel="distribution/packaging/smoke_build.py"
    data=files[rel][1]
    # Même recette et mêmes deux auto-tests ; seulement un diagnostic borné.
    # Ne jamais imprimer stderr brut, chemins, variables, payloads ou jetons.
    data=_exact_replace(data,b'for flag in ("--diagnostic", "--self-test", "--self-test"):',
        b'for attempt, flag in enumerate(("--diagnostic", "--self-test", "--self-test"), 1):')
    data=_exact_replace(data,b'            raise SystemExit("Packaged smoke failed: " + flag)',
        b'''            markers = {"fixture_refused": "data directory, fixture or instance unavailable" in result.stderr,
                       "instance_busy": "instance already active" in result.stderr,
                       "native_smoke_ok": "COMMANDHQ DEVELOPMENT SMOKE OK" in result.stdout,
                       "creative_crypto_present": "COMMANDHQ PACKAGED CREATIVE CRYPTO " in result.stdout,
                       "traceback_present": "Traceback (most recent call last)" in result.stderr}
            raise SystemExit("Packaged smoke failed: " + flag + " attempt=" + str(attempt)
                             + " exit=" + str(result.returncode) + " " + json.dumps(markers, sort_keys=True))''')
    data=_exact_replace(data,b"        print(result.stdout.strip())",b"""        if flag == "--self-test":
            prefix = "COMMANDHQ PACKAGED CREATIVE CRYPTO "
            lines = [line[len(prefix):] for line in result.stdout.splitlines() if line.startswith(prefix)]
            from cryptography.hazmat.backends.openssl.backend import backend
            expected_crypto = {"creative_crypto": md.version("cryptography"),
                               "creative_openssl": backend.openssl_version_text()}
            if len(lines) != 1 or json.loads(lines[0]) != expected_crypto:
                raise SystemExit("Packaged Creative crypto evidence missing or divergent")
            runtime_versions.update(expected_crypto)
        print(result.stdout.strip())""")
    data=_exact_replace(data,b'for name in ("openssl", "zlib", "expat"):',b'for name in ("openssl", "zlib", "expat", "creative_crypto", "creative_openssl"):')
    add(rel,data,{"kind":"host-derivation","patch":"outils/tableau/compose_distribution_p4.py"})
    # Le port P4 conserve sa propre session native et son allowlist read-only.
    # Pour le cockpit partagé, ne pas écraser le hash CSP déjà vérifié.
    rel="ai_studio/distribution_runtime.py"
    data=files[rel][1]
    data=_exact_replace(data,b'            if keyword.lower() == "content-security-policy":',
        b'''            if keyword.lower() == "content-security-policy" and "'sha256-" in value:
                value = value.replace("form-action 'self'", "form-action 'none'")
            elif keyword.lower() == "content-security-policy":''')
    data=_exact_replace(data,b'                raise RuntimeError("Missing or nonlocal dashboard")',
        b'''                raise RuntimeError("Missing or nonlocal dashboard")
            policy = response.headers["Content-Security-Policy"]
            scripts = next((x for x in policy.split(";") if x.strip().startswith("script-src ")), "")
            if ("'sha256-" not in scripts or "'unsafe-inline'" in scripts
                    or "'unsafe-eval'" in scripts or "form-action 'none'" not in policy):
                raise RuntimeError("Dashboard CSP divergence")''')
    add(rel,data,{"kind":"host-derivation","patch":"outils/tableau/compose_distribution_p4.py"})
    lock=git(ROOT,"cat-file","blob","HEAD:"+CRYPTO_LOCK)
    if _blob(lock)!="3711507089427091d310feccf4ad180b0e21a7e0":
        raise RuntimeError("Crypto lock differs")
    return list(files.values()),overlays,{"path":CRYPTO_LOCK,"git_blob":_blob(lock),"sha256":hashlib.sha256(lock).hexdigest(),"source_commit":CRYPTO_SOURCE,"source_path":"distribution/packaging/requirements-license.txt"}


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
    pending,crypto_overrides,crypto_lock = _crypto_overlay(pending,records)
    report = ROOT / "p4-composition.json"
    if report.exists() or report.is_symlink():
        raise RuntimeError("Existing composition")
    for dest, data in pending:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as f:
            f.write(data)
    with report.open("x", encoding="utf-8") as f:
        json.dump({"version": 2, "host": host, "distribution": PIN,
                   "commercial_release": False, "files": records,
                   "crypto_overrides":crypto_overrides,"crypto_lock":crypto_lock}, f, indent=2)
    print("P4 exact native composition:", len(records), "files", host, PIN)


if __name__ == "__main__":
    main()
