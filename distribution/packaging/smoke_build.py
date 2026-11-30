"""Exercise the actual executable in a fresh, Unicode data directory."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(sys.argv[1]).resolve()
exe = root / ("CommandHQ-Development.exe" if os.name == "nt" else "CommandHQ-Development")
with tempfile.TemporaryDirectory(prefix="Command HQ é ") as tmp:
    data = Path(tmp) / "Données entreprise"
    env = dict(os.environ)
    env["OPENAI_API_KEY"] = "fake-test-key-never-used"
    env["ANTHROPIC_API_KEY"] = "fake-test-key-never-used"
    for flag in ("--diagnostic", "--self-test", "--self-test"):
        result = subprocess.run([str(exe), "--data-dir", str(data), flag],
                                env=env, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=90)
        if result.returncode:
            raise SystemExit("Packaged smoke failed: " + flag)
        if "fake-test-key" in result.stdout + result.stderr:
            raise SystemExit("Secret leakage")
        print(result.stdout.strip())
    if not (data / "data/studio.db").is_file():
        raise SystemExit("Database missing")
    if (root / "data").exists():
        raise SystemExit("Program directory modified")
files = []
for p in sorted(root.rglob("*")):
    if p.is_file():
        files.append({"path": p.relative_to(root).as_posix(), "size": p.stat().st_size,
                      "sha256": hashlib.sha256(p.read_bytes()).hexdigest()})
manifest = {"kind": "development-not-for-production", "commit": os.environ.get("GITHUB_SHA", ""),
            "files": files}
(root.parent / "build-manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
