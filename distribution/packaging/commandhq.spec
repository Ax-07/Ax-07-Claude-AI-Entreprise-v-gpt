from pathlib import Path
import hashlib, json, os, sys, subprocess, importlib.metadata as md
root = Path(SPECPATH).resolve().parents[1]
sys.path.insert(0, str(root))
from distribution.packaging.windows_system_policy import filter_system_dlls
a = Analysis([str(root / "distribution/packaging/entry.py")],
    pathex=[str(root)], binaries=[],
    datas=[(str(root / "ai_studio/web"), "ai_studio/web"),
           (str(root / "catalogue"), "catalogue")],
    hiddenimports=[], hookspath=[], runtime_hooks=[],
    excludes=["torch", "torchvision", "diffusers", "transformers", "accelerate",
              "huggingface_hub", "playwright"], noarchive=False)
# Record the actual analysis inputs, including modules inside the PYZ.
# Do not disclose runner absolute paths; input digests need not equal transformed binaries.
def source_record(dest, src, kind):
    p = Path(src)
    if not p.is_file():
        return {"destination": dest, "type": kind, "origin": "unresolved", "source_name": p.name}
    p = p.resolve()
    with p.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    origin = "unresolved"
    version = None
    if p.name == "base_library.zip":
        origin = "PyInstaller-generated-stdlib"
    elif p.is_relative_to(root):
        origin = "CommandHQ-source"
    elif p.is_relative_to(Path(sys.base_prefix).resolve()):
        origin = "CPython-distribution"
        version = sys.version.split()[0]
        if "site-packages" in p.parts:
            origin = "python-package-unresolved"
            top = p.parts[p.parts.index("site-packages") + 1].split(".")[0]
            names = md.packages_distributions().get(top, [])
            if len(names) == 1:
                origin = names[0]
                version = md.version(origin)
    elif sys.platform.startswith("linux") and p.is_absolute():
        try:
            q = subprocess.run(["dpkg-query", "-S", str(p)], capture_output=True,
                               text=True, timeout=5, check=True)
            package = q.stdout.split(": ", 1)[0].splitlines()[0]
            version = subprocess.check_output(["dpkg-query", "-W", "-f=${Version}", package],
                                              text=True, timeout=5).strip()
            origin = package
        except (OSError, subprocess.SubprocessError, IndexError):
            pass
    if os.name == "nt" and p.suffix.lower() in {".dll", ".pyd", ".exe"}:
        try:
            import pefile
            pe = pefile.PE(str(p), fast_load=True)
            try:
                pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
                info = getattr(pe, "VS_FIXEDFILEINFO", [])
                if info:
                    x = info[0]
                    version = ".".join(str(n) for n in (x.FileVersionMS >> 16,
                        x.FileVersionMS & 65535, x.FileVersionLS >> 16, x.FileVersionLS & 65535))
            finally:
                pe.close()
        except (OSError, ValueError, pefile.PEFormatError):
            pass
        if origin == "unresolved" and p.name.lower().startswith(("api-ms-win-", "ucrtbase", "vcruntime")):
            origin = "Microsoft-runtime-candidate"
    record = {"destination": dest, "type": kind, "source_name": p.name,
              "source_sha256": digest, "origin": origin, "version": version}
    if os.name == "nt" and p.suffix.lower() in {".dll", ".pyd", ".exe"}:
        # Keep the precise path local to the build. Only an origin category leaves CI.
        lower = str(p).lower().replace("\\", "/")
        if "/windows kits/" in lower and "/redist/" in lower:
            record["source_location_class"] = "Windows-SDK-Redist"
        elif "/system32/" in lower or "/syswow64/" in lower or "/winsxs/" in lower:
            record["source_location_class"] = "Windows-system"
        elif "/site-packages/" in lower:
            record["source_location_class"] = "Python-site-packages"
        elif p.is_relative_to(Path(sys.base_prefix).resolve()):
            record["source_location_class"] = "Python-runtime-installation"
        else:
            record["source_location_class"] = "other-unresolved"
    if sys.platform.startswith("linux") and origin not in {
            "unresolved", "CommandHQ-source", "CPython-distribution", "PyInstaller-generated-stdlib"}:
        copyright_file = Path("/usr/share/doc") / origin.split(":")[0] / "copyright"
        if copyright_file.is_file():
            record["copyright_sha256"] = hashlib.sha256(copyright_file.read_bytes()).hexdigest()
    return record

removed = []
if os.name == "nt":
    a.binaries, removed = filter_system_dlls(a.binaries)
    print("COMMANDHQ SYSTEM DLL EXCLUSIONS", len(removed))
records = [source_record(dest, src, kind)
           for toc in (a.binaries, a.datas, a.pure, a.scripts)
           for dest, src, kind in toc]
inventory = root / "build" / "distribution-inputs.json"
inventory.parent.mkdir(exist_ok=True)
inventory.write_text(json.dumps(records, indent=2), encoding="utf-8")
(root / "build" / "distribution-system-exclusions.json").write_text(
    json.dumps([source_record(dest, src, kind) for dest, src, kind in removed], indent=2),
    encoding="utf-8")
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="CommandHQ-Development",
          debug=False, strip=False, upx=False, console=True,
          icon=str(root / "distribution/packaging/commandhq.ico") if os.name == "nt" else None)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False,
               name="CommandHQ-Development")
