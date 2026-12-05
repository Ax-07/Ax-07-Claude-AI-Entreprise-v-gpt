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
MULTIBASE_CANDIDATE="7e714b45ac0c1a68dae3f1456f0faa60b060e40e"
MULTIBASE_REFS={"automation":"f51433c99926d530b975ccfdb6efc04546571dfc","multimedia":"05ecf7c28542e627fd7b277e1daaacb265526d1a","business":"74ab7b468187671fae3a0ef519bedcd58be59634"}
CLOUD_CANDIDATE="36d85b30e921373d7700d4c861684e5d52eda4de"
ROOT=Path(__file__).resolve().parents[2]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--socle",required=True,type=Path)
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument("--native-probe",action="store_true")
    modes.add_argument("--native-roundtrip",action="store_true")
    modes.add_argument("--native-multibase",action="store_true")
    modes.add_argument("--creative-proof",action="store_true")
    parser.add_argument("--creative",type=Path)
    for package in MULTIBASE_REFS:
        parser.add_argument("--"+package,type=Path)
    modes.add_argument("--browser",type=Path)
    args=parser.parse_args()
    core=args.socle.resolve()
    sha=subprocess.check_output(["git","-C",str(core),"rev-parse","HEAD"],text=True).strip()
    pin=MULTIBASE_CANDIDATE if args.native_multibase or args.creative_proof else NATIVE_CANDIDATE if args.native_roundtrip else CANDIDATE if args.native_probe else PIN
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
        elif args.native_multibase or args.creative_proof:
            # Ne modifier que le montage des imports dans une copie jetable.
            # Les neuf tests et leurs assertions restent ceux du vrai socle.
            for package,expected in MULTIBASE_REFS.items():
                checkout=getattr(args,package)
                if args.creative_proof and package=="multimedia":
                    checkout=args.creative
                    expected=CLOUD_CANDIDATE
                if checkout is None or subprocess.check_output(["git","-C",str(checkout),"rev-parse","HEAD"],text=True).strip()!=expected:
                    raise SystemExit("SHA métier inattendu : "+package)
                subprocess.run(["git","-C",str(checkout),"diff","--quiet","HEAD","--"],check=True)
                target=root/"ai_studio"/package
                if target.exists():
                    raise SystemExit("Collision de namespace : "+package)
                shutil.copytree(checkout/"ai_studio"/package,target,ignore=ignore)
            if args.creative_proof:
                shutil.copy2(ROOT/"outils"/"tableau"/"recette_studio_creative.py",root/"recette_studio_creative.py")
                command=[sys.executable,"-B","-m","unittest","-v","recette_studio_creative.CreativeProofTest"]
            else:
                script=core/"outils"/"recette_native_p2.py"
                source=script.read_text(encoding="utf-8")
                if source.count("\nmount()\n")!=1:
                    raise SystemExit("Contrat de montage natif différent")
                (root/"outils").mkdir()
                (root/"outils"/script.name).write_text(source.replace("\nmount()\n","\n# Namespaces épinglés copiés dans la recette isolée.\n"),encoding="utf-8")
                command=[sys.executable,"-B",str(root/"outils"/script.name)]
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
        result=subprocess.run(command,cwd=root,env=env,timeout=300 if args.browser or args.native_multibase or args.creative_proof else 180)
        if args.native_multibase or args.creative_proof:
            for package in MULTIBASE_REFS:
                checkout=args.creative if args.creative_proof and package=="multimedia" else getattr(args,package)
                subprocess.run(["git","-C",str(checkout),"diff","--quiet","HEAD","--"],check=True)
        subprocess.run(["git","-C",str(core),"diff","--quiet","HEAD","--"],check=True)
        return result.returncode


if __name__=="__main__":
    sys.exit(main())
