"""Compose the pinned host in a disposable checkout, with its own UI intact."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from .ci_automation_integrated import ROOT, NEXT_CORE, CANDIDATE_CORE, check_checkout, compose_host

def compose_ui(root):
    web=root/"ai_studio"/"web"
    source=ROOT/"ai_studio"/"web"
    index=web/"index.html"
    original=index.read_text(encoding="utf-8")
    additions={
        "</head>":'<link rel="stylesheet" href="/automation.css">\n',
        "</body>":'<script src="/automation.js"></script>\n',
        '["analyses","Finances","CHART",()=>openCosts()]':
            '["automation","Automation Center","GRID",()=>openAutomation()],',
    }
    text=original
    for anchor,addition in additions.items():
        if text.count(anchor)!=1 or addition in text:
            raise SystemExit("Host UX contract changed: re-audit")
        text=text.replace(anchor,addition+anchor)
    # No replacement of common views, styles, or existing navigation.
    recovered=text
    for addition in additions.values():
        recovered=recovered.replace(addition,"",1)
    if recovered!=original:
        raise SystemExit("Unexpected common UI change")
    index.write_text(text,encoding="utf-8")
    for name in ("automation.js","automation.css"):
        target=web/name
        if target.exists():
            raise SystemExit("Automation asset collision")
        shutil.copy2(source/name,target)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--socle",type=Path,required=True)
    parser.add_argument("--automation-sha",required=True)
    parser.add_argument("--candidate",action="store_true")
    args=parser.parse_args()
    core=args.socle.resolve()
    pin=CANDIDATE_CORE if args.candidate else NEXT_CORE
    checks=((core,pin),(ROOT,args.automation_sha))
    output=ROOT/"artifacts"/"ux-smoke"
    if args.candidate:
        output=output/"candidate"
    for path,sha in checks:
        check_checkout(path,sha)
    with tempfile.TemporaryDirectory(prefix="automation-composed-ux-") as tmp:
        root=Path(tmp)
        shutil.copytree(core/"ai_studio",root/"ai_studio",ignore=shutil.ignore_patterns("__pycache__","*.pyc"))
        compose_host(root)
        compose_ui(root)
        shutil.copy2(ROOT/"outils"/"tableau"/"smoke_automation_composed.py",root/"smoke_automation_composed.py")
        allowed={"PATH","SYSTEMROOT","WINDIR","COMSPEC","PATHEXT","TEMP","TMP","TMPDIR",
                 "USERPROFILE","HOME","PROGRAMDATA","PROGRAMFILES","PROGRAMFILES(X86)","LOCALAPPDATA",
                 "LANG","LC_ALL","PLAYWRIGHT_BROWSERS_PATH"}
        env={k:v for k,v in os.environ.items() if k.upper() in allowed}
        env.update(PYTHONPATH=str(root),PYTHONUTF8="1",PYTHONIOENCODING="utf-8",PYTHONDONTWRITEBYTECODE="1")
        try:
            subprocess.run([sys.executable,"-B","-m","smoke_automation_composed",
                            str(output)],cwd=root,env=env,timeout=240,check=True)
        finally:
            for path,sha in checks:
                check_checkout(path,sha)

if __name__=="__main__":
    main()
