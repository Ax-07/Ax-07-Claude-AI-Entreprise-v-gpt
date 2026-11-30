from pathlib import Path
root = Path(SPECPATH).resolve().parents[1]
a = Analysis([str(root / "distribution/packaging/entry.py")],
    pathex=[str(root)], binaries=[],
    datas=[(str(root / "ai_studio/web"), "ai_studio/web"),
           (str(root / "catalogue"), "catalogue")],
    hiddenimports=[], hookspath=[], runtime_hooks=[],
    excludes=["torch", "torchvision", "diffusers", "transformers", "accelerate",
              "huggingface_hub", "playwright"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="CommandHQ-Development",
          debug=False, strip=False, upx=False, console=True)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False,
               name="CommandHQ-Development")
