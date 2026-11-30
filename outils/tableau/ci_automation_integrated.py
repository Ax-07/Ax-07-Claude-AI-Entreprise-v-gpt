"""Requalify the real P2 coordinator with the current Automation source.

Only the original, pinned recipe's REFS assignment is changed in a temporary
copy. No host code, validator, assertion or restoration service is patched.
"""
import argparse
import ast
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[2]
CORE="33071c88723bbf74e497294cd0e415df823ea5ba"
ORIGINAL={
    "studio":("studio","9bd42806c72e78c18c9f11c2cb4466a7acd15acf"),
    "automation":("automation","682c5090d7095ea1f2826c07a7e79da9a069d630"),
    "multimedia":("cloud","acd63102f09db45e1417c83e261fd7cb97bbce36"),
    "business":("crm","eac4156d1f485660400e1830b2c7d3762cabaa26"),
}

def check_checkout(path,expected):
    head=subprocess.check_output(["git","-C",str(path),"rev-parse","HEAD"],text=True).strip()
    if head!=expected:
        raise SystemExit("Unexpected checkout: "+str(path)+" "+head)
    subprocess.run(["git","-C",str(path),"diff","--quiet","HEAD","--"],check=True)

def rebind_recipe(source,refs):
    tree=ast.parse(source)
    matches=[n for n in tree.body if isinstance(n,ast.Assign) and len(n.targets)==1
             and isinstance(n.targets[0],ast.Name) and n.targets[0].id=="REFS"]
    if len(matches)!=1 or ast.literal_eval(matches[0].value)!=ORIGINAL:
        raise SystemExit("Native recipe pin contract changed: re-audit")
    node=matches[0]
    lines=source.splitlines(keepends=True)
    adapted="".join(lines[:node.lineno-1])+"REFS="+repr(refs)+"\n"+"".join(lines[node.end_lineno:])
    # All executable test logic other than the literal source map must match.
    changed=ast.parse(adapted)
    changed.body[tree.body.index(node)].value=node.value
    if ast.dump(changed,include_attributes=False)!=ast.dump(tree,include_attributes=False):
        raise SystemExit("Unexpected recipe modification")
    return adapted

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("socle","studio","cloud","crm"):
        parser.add_argument("--"+name,required=True,type=Path)
    parser.add_argument("--automation-sha",required=True)
    args=parser.parse_args()
    core=args.socle.resolve()
    checkouts={"studio":args.studio.resolve(),"automation":ROOT,
               "multimedia":args.cloud.resolve(),"business":args.crm.resolve()}
    refs={pkg:(str(path),args.automation_sha if pkg=="automation" else ORIGINAL[pkg][1])
          for pkg,path in checkouts.items()}
    checks=[(core,CORE),*((checkouts[pkg],ref[1]) for pkg,ref in refs.items())]
    for path,sha in checks:
        check_checkout(path,sha)
    source=(core/"outils"/"recette_native_p2.py").read_text(encoding="utf-8")
    print("P2 coordinator "+CORE,flush=True)
    print("Pinned recipe SHA256 "+hashlib.sha256(source.encode()).hexdigest(),flush=True)
    for pkg,ref in refs.items():
        print(pkg+" "+ref[1],flush=True)
    with tempfile.TemporaryDirectory(prefix="automation-native-p2-") as tmp:
        root=Path(tmp)
        ignore=shutil.ignore_patterns("__pycache__","*.pyc")
        shutil.copytree(core/"ai_studio",root/"ai_studio",ignore=ignore)
        shutil.copytree(core/"tests",root/"tests",ignore=ignore)
        (root/"outils").mkdir()
        (root/"outils"/"recette_native_p2.py").write_text(rebind_recipe(source,refs),encoding="utf-8")
        shutil.copy2(ROOT/"outils"/"tableau"/"recette_automation_integrated.py",root/"outils"/"recette_automation_integrated.py")
        allowed={"PATH","SYSTEMROOT","WINDIR","COMSPEC","PATHEXT","TEMP","TMP","TMPDIR",
                 "USERPROFILE","HOME","PROGRAMDATA","PROGRAMFILES","PROGRAMFILES(X86)","LOCALAPPDATA",
                 "CHOCOLATEYINSTALL","LANG","LC_ALL"}
        env={k:v for k,v in os.environ.items() if k.upper() in allowed}
        env.update(PYTHONPATH=str(root),PYTHONUTF8="1",PYTHONIOENCODING="utf-8",PYTHONDONTWRITEBYTECODE="1")
        try:
            # The original recipe itself enforces seven tests and zero skips.
            subprocess.run([sys.executable,"-B","-m","outils.recette_native_p2"],
                           cwd=root,env=env,timeout=420,check=True)
            subprocess.run([sys.executable,"-B","-m","outils.recette_automation_integrated"],
                           cwd=root,env=env,timeout=420,check=True)
        finally:
            for path,sha in checks:
                check_checkout(path,sha)

if __name__=="__main__":
    main()
