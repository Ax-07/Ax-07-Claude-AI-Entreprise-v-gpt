"""Run a separate pinned socle checkout with the Automation namespace only."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

PIN="57b09b00c257293f26c44e359bd4cc2a1a7d521a"
NATIVE_PIN="6e50a0a145834aee84781c5a8c26cd14ec05f6c5"
ROOT=Path(__file__).resolve().parents[2]

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--socle",required=True,type=Path)
    parser.add_argument("--native",action="store_true")
    args=parser.parse_args()
    core=args.socle.resolve()
    pin=NATIVE_PIN if args.native else PIN
    sha=subprocess.check_output(["git","-C",str(core),"rev-parse","HEAD"],text=True).strip()
    if sha!=pin:
        raise SystemExit("Socle non épinglé : réaudit obligatoire")
    subprocess.run(["git","-C",str(core),"diff","--quiet","HEAD","--"],check=True)
    with tempfile.TemporaryDirectory(prefix="automation-socle-recipe-") as tmp:
        root=Path(tmp)
        ignore=shutil.ignore_patterns("__pycache__","*.pyc")
        shutil.copytree(core/"ai_studio",root/"ai_studio",ignore=ignore)
        target=root/"ai_studio"/"automation"
        if target.exists():
            raise SystemExit("Collision de namespace : revue obligatoire")
        shutil.copytree(ROOT/"ai_studio"/"automation",target,ignore=ignore)
        shutil.copytree(core/"tests",root/"tests",ignore=ignore)
        recipe="recette_automation_native" if args.native else "recette_automation_socle"
        shutil.copy2(ROOT/"outils"/"tableau"/(recipe+".py"),root/(recipe+".py"))
        allowed={"PATH","SYSTEMROOT","WINDIR","COMSPEC","PATHEXT","TEMP","TMP","TMPDIR",
                 "USERPROFILE","HOME","PROGRAMDATA","PROGRAMFILES","PROGRAMFILES(X86)","LOCALAPPDATA",
                 "CHOCOLATEYINSTALL","LANG","LC_ALL"}
        env={k:v for k,v in os.environ.items() if k.upper() in allowed}
        env.update(PYTHONPATH=str(root/"tests"),PYTHONUTF8="1",PYTHONIOENCODING="utf-8",PYTHONDONTWRITEBYTECODE="1")
        print("Recette Automation / socle "+pin,flush=True)
        suites=[recipe] if args.native else [recipe,"test_module_authorization.OwnerHTTPTest",
            "test_module_services.OwnerBoundaryTest","test_module_coordination.WitnessRecoveryTest",
            "test_budget_reconciliation","test_task_concurrency","test_maintenance",
            "test_approval_authorization","test_schema_migrations","test_backup_full"]
        result=subprocess.run([sys.executable,"-B","-m","unittest","-v",*suites],
                              cwd=root,env=env,timeout=420)
        subprocess.run(["git","-C",str(core),"diff","--quiet","HEAD","--"],check=True)
        return result.returncode

if __name__=="__main__":
    sys.exit(main())
