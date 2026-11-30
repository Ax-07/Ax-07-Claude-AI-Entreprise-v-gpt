"""Compose the pinned host in a disposable checkout, with its own UI intact."""
import argparse
import difflib
import hashlib
import json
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

def export_handoff(core,root,output,host_sha,automation_sha):
    """Reviewable integration diff and exact source hashes; never apply to a checkout."""
    def digest(data):
        return hashlib.sha256(data).hexdigest()
    changes=[]
    patch=[]
    for rel in ("ai_studio/server.py","ai_studio/__main__.py","ai_studio/web/index.html"):
        before=(core/rel).read_bytes()
        after=(root/rel).read_bytes()
        if before==after:
            raise SystemExit("Missing composed hook: "+rel)
        changes.append({"path":rel,"before_sha256":digest(before),"after_sha256":digest(after)})
        patch.extend(difflib.unified_diff(before.decode("utf-8").splitlines(keepends=True),
                                         after.decode("utf-8").splitlines(keepends=True),
                                         fromfile="a/"+rel,tofile="b/"+rel))
    patch_data="".join(patch).encode("utf-8")
    # Check applicability only, never modify the pinned reference.
    subprocess.run(["git","-C",str(core),"apply","--check","-"],input=patch_data,check=True)
    names=subprocess.check_output(["git","-C",str(ROOT),"ls-files","-z","--",
             "ai_studio/automation/","ai_studio/web/automation.js","ai_studio/web/automation.css"])
    files=[]
    for name in sorted(p.decode("utf-8") for p in names.split(b"\0") if p):
        data=subprocess.check_output(["git","-C",str(ROOT),"show",automation_sha+":"+name])
        if (core/name).exists() or (root/name).read_bytes()!=data:
            raise SystemExit("Unexpected source composition: "+name)
        files.append({"path":name,"sha256":digest(data)})
    if len(files)<3:
        raise SystemExit("Missing Automation sources")
    output.mkdir(parents=True,exist_ok=True)
    (output/"automation-handoff.patch").write_bytes(patch_data)
    record={"version":1,"host_sha":host_sha,"automation_checkout_sha":automation_sha,
            "purpose":"review-only-fictitious-composition","authorization":False,
            "automatic_worker":False,"commercial_release":False,"patch_sha256":digest(patch_data),
            "modified":changes,"source_files":files}
    (output/"automation-handoff.json").write_text(json.dumps(record,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print("Automation handoff: patch check OK,",len(files),"source files",flush=True)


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
            export_handoff(core,root,output,pin,args.automation_sha)
            subprocess.run([sys.executable,"-B",str(ROOT/"outils"/"tableau"/"verify_automation_handoff.py"),
                            "--host",str(core),"--automation",str(ROOT),"--host-sha",pin,
                            "--automation-sha",args.automation_sha,
                            "--manifest",str(output/"automation-handoff.json"),
                            "--patch",str(output/"automation-handoff.patch")],
                           cwd=root,env=env,timeout=60,check=True)
        finally:
            for path,sha in checks:
                check_checkout(path,sha)

if __name__=="__main__":
    main()
