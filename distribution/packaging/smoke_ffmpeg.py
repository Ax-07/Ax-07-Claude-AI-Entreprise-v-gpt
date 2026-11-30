"""Recipe against the actual Windows package, never distribute the test binary."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(sys.argv[1]).resolve()
binary = Path(os.environ["COMMANDHQ_CI_FFMPEG"]).resolve()
with tempfile.TemporaryDirectory(prefix="Command HQ é FFmpeg ") as tmp:
    data = Path(tmp) / "Données fictives"
    env = dict(os.environ, OPENAI_API_KEY="fixture-not-used", ANTHROPIC_API_KEY="fixture-not-used")
    exe = root / "CommandHQ-Development.exe"
    result = subprocess.run([str(exe), "--data-dir", str(data), "--diagnostic",
                             "--probe-ffmpeg", str(binary)], env=env, capture_output=True,
                            text=True, encoding="utf-8", timeout=45, check=True)
    if "fixture-not-used" in result.stdout + result.stderr:
        raise SystemExit("Unexpected secret")
    report = json.loads(result.stdout)
    enc = report["encoders"]
    if (enc["status"] != "reported-by-explicit-binary" or "aac" not in enc["encoders"]
            or enc["hardware_execution_verified"] is not False):
        raise SystemExit("Packaged FFmpeg diagnostic failed")
    version = subprocess.check_output([str(binary), "-version"], text=True,
                                      encoding="utf-8", errors="replace", timeout=15).splitlines()[0]
    with binary.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    manifest = root.parent / "build-manifest.json"
    doc = json.loads(manifest.read_text(encoding="utf-8"))
    doc["packaged_ffmpeg_probe"] = {"version": version, "sha256": digest,
                                     "encoders": enc["encoders"],
                                     "hardware_execution_verified": False,
                                     "test_only_not_bundled": True}
    manifest.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    print("COMMANDHQ PACKAGED REAL FFMPEG OK", ",".join(enc["encoders"]))
