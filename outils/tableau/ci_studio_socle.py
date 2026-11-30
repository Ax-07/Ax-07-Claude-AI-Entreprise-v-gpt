"""Recette croisée isolée à partir de deux checkouts, pas une fusion."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

PIN="57b09b00c257293f26c44e359bd4cc2a1a7d521a"
CANDIDATE="6e50a0a145834aee84781c5a8c26cd14ec05f6c5"
NATIVE_CANDIDATE="33071c88723bbf74e497294cd0e415df823ea5ba"
ROOT=Path(__file__).resolve().parents[2]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--socle",required=True,type=Path)
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument("--native-probe",action="store_true")
    modes.add_argument("--native-roundtrip",action="store_true")
    modes.add_argument("--browser",type=Path)
    args=parser.parse_args()
    core=args.socle.resolve()
    sha=subprocess.check_output(["git","-C",str(core),"rev-parse","HEAD"],text=True).strip()
    pin=NATIVE_CANDIDATE if args.native_roundtrip else CANDIDATE if args.native_probe else PIN
    if sha!=pin:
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
        print("Recette croisée Studio / socle "+pin,flush=True)
        if args.browser:
            # Contrat de composition : ajout après tous les contrôles du socle.
            # Seule la copie jetable est modifiée, ancrages exacts obligatoires.
            server=root/"ai_studio"/"server.py"
            source=server.read_text(encoding="utf-8")
            anchor='                parts = path.split("/")[2:]          # /api/<a>/<b>\n'
            static='            if method == "GET" and not path.startswith("/api"):\n'
            if source.count(anchor)!=1 or source.count(static)!=1:
                raise SystemExit("Contrat serveur différent : réaudit obligatoire")
            source=source.replace(anchor,anchor+'                if parts[:1] == ["studio-edit"]:\n                    from .studio.api import handle\n                    return handle(self,cfg,db,method,parts[1:],q)\n')
            source=source.replace(static,'            if path.startswith("/studio/") and not session_ok:\n                return self._send(401,{"error":"Session propriétaire requise"})\n'+static)
            server.write_text(source,encoding="utf-8")
            shutil.copytree(ROOT/"ai_studio"/"web"/"studio",root/"ai_studio"/"web"/"studio")
            for name in ("smoke_studio_socle.py","smoke_studio_arrangement.py"):
                shutil.copy2(ROOT/"outils"/"tableau"/name,root/name)
            command=[sys.executable,"-B","smoke_studio_socle.py",str(args.browser.resolve())]
        elif args.native_roundtrip:
            command=[sys.executable,"-B","-m","unittest","-v","recette_studio_socle.NativeCandidateRoundtrip"]
        elif args.native_probe:
            command=[sys.executable,"-B","-m","unittest","-v","recette_studio_socle.NativeCandidateProbe"]
        else:
            command=[sys.executable,"-B","-m","unittest","-v",
                     "recette_studio_socle.CrossContractTest","recette_studio_socle.ReviewHTTPTest",
                     "recette_studio_socle.TransferAndCoordinationTest","recette_studio_socle.MissionAndRightsTest",
                     "test_module_authorization.OwnerHTTPTest","test_module_services.OwnerBoundaryTest",
                     "test_module_coordination"]
        result=subprocess.run(command,cwd=root,env=env,timeout=300 if args.browser else 180)
        subprocess.run(["git","-C",str(core),"diff","--quiet","HEAD","--"],check=True)
        return result.returncode


if __name__=="__main__":
    sys.exit(main())
