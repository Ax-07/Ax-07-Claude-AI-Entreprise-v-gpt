"""Static PE/ELF inventory; never load or execute files being inspected."""
import json
import base64
import hashlib
import os
import re
import subprocess
from pathlib import Path

MS_LICENSE = "https://learn.microsoft.com/en-us/visualstudio/releases/2026/redistribution"
UCRT_LICENSE = "https://learn.microsoft.com/en-us/cpp/windows/universal-crt-deployment"


def native_imports(path):
    with path.open("rb") as f:
        magic = f.read(4)
    if magic.startswith(b"MZ"):
        import pefile
        pe = pefile.PE(str(path), fast_load=True)
        try:
            pe.parse_data_directories(directories=[
                pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
                pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"]])
            names = set()
            for attribute in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT"):
                for entry in getattr(pe, attribute, []):
                    names.add(entry.dll.decode("ascii").lower())
            return "PE", sorted(names)
        finally:
            pe.close()
    if magic == b"\x7fELF":
        result = subprocess.run(["/usr/bin/readelf", "-d", str(path)], check=True,
                                capture_output=True, text=True, timeout=10,
                                env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
        return "ELF", sorted(set(re.findall(r"\(NEEDED\).*?\[([^\]]+)\]", result.stdout)))
    return None, []


def windows_signatures(root, names):
    # Batch verification with Windows trust APIs (not a licence grant).
    if not names:
        return {}
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        inp = Path(tmp) / "paths.json"
        out = Path(tmp) / "result.json"
        inp.write_text(json.dumps({n: str(root / n) for n in names}), encoding="utf-8")
        script = Path(__file__).with_name("audit_signatures.ps1").resolve()
        # The Windows runner uses PowerShell 7; Windows PowerShell 5.1 cannot
        # load its Security module in the inherited CI module environment.
        system = Path(os.environ["ProgramFiles"]) / "PowerShell" / "7" / "pwsh.exe"
        if not system.is_file():
            raise RuntimeError("PowerShell 7 required for the Windows audit harness")
        # Run the audited, checked-in command body in a new PowerShell process.
        # Avoid changing execution policy or trusting executable files in PATH.
        command = ("& {\n" + script.read_text(encoding="utf-8") +
                   "\n} $env:COMMANDHQ_AUDIT_INPUT $env:COMMANDHQ_AUDIT_OUTPUT")
        encoded = base64.b64encode(command.encode("utf-16-le")).decode("ascii")
        env = dict(os.environ, COMMANDHQ_AUDIT_INPUT=str(inp), COMMANDHQ_AUDIT_OUTPUT=str(out))
        result = subprocess.run([str(system), "-NoProfile", "-NonInteractive",
                                 "-EncodedCommand", encoded], timeout=120,
                                capture_output=True, env=env)
        if result.returncode:
            # No credentials are passed as arguments; report a bounded diagnostic.
            detail = result.stderr.decode("utf-8", "replace")[-2000:]
            raise RuntimeError("Authenticode audit failed: " + detail)
        records = json.loads(out.read_text(encoding="utf-8-sig"))
        if set(records) != set(names):
            raise ValueError("Missing Microsoft signature observations")
        return records


def vcruntime_redist_match(path):
    """Compare exact bytes to installed VS CRT Redist; matching is not a licence."""
    h = hashlib.sha256(path.read_bytes()).hexdigest()
    bases = {Path(os.environ[k]) / "Microsoft Visual Studio"
             for k in ("ProgramFiles", "ProgramFiles(x86)") if k in os.environ}
    for base in sorted(bases):
        for p in sorted(base.glob("*/*/VC/Redist/MSVC/*/x64/Microsoft.VC*.CRT/" + path.name)):
            if p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest() == h:
                return "exact-local-redist-match:" + p.parents[2].name
    return "no-exact-local-redist-match"


def enrich_native(root, sbom):
    files = [x for x in sbom["components"] if x["bom-ref"].startswith("file:")]
    native = {}
    lookup = {}
    for entry in files:
        kind, imports = native_imports(root / entry["name"])
        if not kind:
            continue
        key = Path(entry["name"]).name
        if kind == "PE":
            key = key.lower()
        lookup.setdefault((kind, key), []).append(entry["bom-ref"])
        native[entry["bom-ref"]] = (entry, kind, imports)
    ms = [e["name"] for e, kind, _ in native.values() if kind == "PE" and
          Path(e["name"]).name.lower().startswith(("api-ms-win-", "ucrtbase", "vcruntime"))]
    sigs = windows_signatures(root, ms) if os.name == "nt" else {}
    external = {}
    for ref, (entry, kind, imports) in sorted(native.items()):
        props = entry.setdefault("properties", [])
        props.append({"name": "commandhq:native-format", "value": kind})
        if entry["name"] in ms:
            name = Path(entry["name"]).name.lower()
            signature = sigs.get(entry["name"], {})
            for key, value in signature.items():
                props.append({"name": "commandhq:authenticode-" + key, "value": str(value)})
            props.append({"name": "commandhq:license-evidence-url",
                          "value": UCRT_LICENSE if name.startswith(("api-ms-win-", "ucrtbase")) else MS_LICENSE})
            if name.startswith("vcruntime"):
                props.append({"name": "commandhq:local-vs-redist-comparison",
                              "value": vcruntime_redist_match(root / entry["name"])})
            props.append({"name": "commandhq:redistribution-status", "value": "not-approved"})
        targets = set()
        for name in imports:
            matches = lookup.get((kind, name), [])
            if len(matches) == 1:
                targets.add(matches[0])
            else:
                key = "external:" + kind + ":" + name
                external[key] = {"type": "library", "bom-ref": key, "name": name,
                                 "properties": [{"name": "commandhq:resolution",
                                                 "value": "ambiguous" if matches else "not-packaged; OS/runtime dependency"}]}
                targets.add(key)
        sbom["dependencies"].append({"ref": ref, "dependsOn": sorted(targets)})
    sbom["components"].extend(external[k] for k in sorted(external))
    for k in sorted(external):
        sbom["dependencies"].append({"ref": k, "dependsOn": []})
    sbom["metadata"]["properties"].append({"name": "commandhq:native-coverage",
        "value": "PE import+delay import and ELF DT_NEEDED; no claim about dynamic loads, resolution on customer OS, or licence approval"})
    return len(native), len(external), len(ms)
