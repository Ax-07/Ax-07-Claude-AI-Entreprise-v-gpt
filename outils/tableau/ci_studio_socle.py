"""Recette croisée isolée à partir de deux checkouts, pas une fusion."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

PIN="57b09b00c257293f26c44e359bd4cc2a1a7d521a"
ROOT=Path(__file__).resolve().parents[2]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--socle",required=True,type=Path)
    args=parser.parse_args()
    core=args.socle.resolve()
    sha=subprocess.check_output(["git","-C",str(core),"rev-parse","HEAD"],text=True).strip()
    if sha!=PIN:
        raise SystemExit("SHA du socle différent : réauditer les contrats avant de changer le pin")
    subprocess.run(["git","-C",str(core),"diff","--quiet","HEAD","--"],check=True)
    with tempfile.TemporaryDirectory(prefix="studio-socle-fixture-") as tmp:
        root=Path(tmp)
        # Aucun fichier du socle ou de la branche Studio n'est réécrit.
        ignore=shutil.ignore_patterns("__pycache__","*.pyc")
        shutil.copytree(core/"ai_studio",root/"ai_studio",ignore=ignore)
        if (root/"ai_studio"/"studio").exists():
            raise SystemExit("Collision de namespace : revue requise")
        shutil.copytree(ROOT/"ai_studio"/"studio",root/"ai_studio"/"studio",ignore=ignore)
        shutil.copytree(core/"tests",root/"tests",ignore=ignore)
        shutil.copy2(ROOT/"outils"/"tableau"/"recette_studio_socle.py",root/"recette_studio_socle.py")
        # Environnement minimal ; aucun secret, .env ou config du checkout.
        allowed={"PATH","SYSTEMROOT","WINDIR","COMSPEC","PATHEXT","TEMP","TMP","TMPDIR",
                 "USERPROFILE","HOME","PROGRAMDATA","PROGRAMFILES","PROGRAMFILES(X86)","LOCALAPPDATA",
                 "CHOCOLATEYINSTALL","LANG","LC_ALL"}
        env={k:v for k,v in os.environ.items() if k.upper() in allowed}
        env.update(PYTHONPATH=str(root/"tests"),PYTHONUTF8="1",PYTHONIOENCODING="utf-8",PYTHONDONTWRITEBYTECODE="1")
        print("Recette croisée Studio / socle "+PIN,flush=True)
        result=subprocess.run([sys.executable,"-B","-m","unittest","-v","recette_studio_socle",
                               "test_module_authorization.OwnerHTTPTest",
                               "test_module_services.OwnerBoundaryTest",
                               "test_module_coordination"],
                              cwd=root,env=env,timeout=180)
        subprocess.run(["git","-C",str(core),"diff","--quiet","HEAD","--"],check=True)
        return result.returncode


if __name__=="__main__":
    sys.exit(main())
