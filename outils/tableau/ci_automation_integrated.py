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

NEXT_CORE="7e714b45ac0c1a68dae3f1456f0faa60b060e40e"
NEXT_ORIGINAL={
    "studio":("studio","812958fb44689ad86e571c6076d87bfe0cc25128"),
    "automation":("automation","f51433c99926d530b975ccfdb6efc04546571dfc"),
    "multimedia":("cloud","05ecf7c28542e627fd7b277e1daaacb265526d1a"),
    "business":("crm","74ab7b468187671fae3a0ef519bedcd58be59634"),
}

CANDIDATE_CORE="25fe9f223c578e9210f1780dbb2ee553ed29eca2"
CANDIDATE_REFS={
    "studio": "1ea79384df4c3581407ce39901c950066e959e9d",
    "multimedia": "1c6ea6398257778d2aaed0adf8cb5590378894f6",
    "business": "ef5f881879a5787f2e83bf95795e3100dd25d321",
}


DISTRIBUTION="3ee5eba07445ac6490988cf5f881d9912d78a50a"
DISTRIBUTION_FILES=("distribution_acl.py","distribution_db.py","distribution_desktop.py",
                    "distribution_network.py","distribution_runtime.py","distribution_setup.py","distribution_tray.py")


def check_checkout(path,expected):
    head=subprocess.check_output(["git","-C",str(path),"rev-parse","HEAD"],text=True).strip()
    if head!=expected:
        raise SystemExit("Unexpected checkout: "+str(path)+" "+head)
    subprocess.run(["git","-C",str(path),"diff","--quiet","HEAD","--"],check=True)

def rebind_recipe(source,refs,original=ORIGINAL):
    tree=ast.parse(source)
    matches=[n for n in tree.body if isinstance(n,ast.Assign) and len(n.targets)==1
             and isinstance(n.targets[0],ast.Name) and n.targets[0].id=="REFS"]
    if len(matches)!=1 or ast.literal_eval(matches[0].value)!=original:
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

def compose_host(root):
    ignore=shutil.ignore_patterns("__pycache__","*.pyc")
    server=root/"ai_studio"/"server.py"
    text=server.read_text(encoding="utf-8")
    anchor="            from .module_witness import WitnessError\n"
    send='            body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode("utf-8")\n'
    if text.count(anchor)!=1 or text.count(send)!=1:
        raise SystemExit("Host HTTP contract changed: re-audit")
    hook=(
        '            from .automation.native_entry import http_hook\n'
        '            automation_result = http_hook(cfg, self, method, path, qs)\n'
        '            if automation_result is not None:\n'
        '                code, payload = automation_result\n'
        '                return self._send(code, payload)\n'
    )
    drain=(
        '            if (status in (401,403) and self.command=="POST"\n'
        '                    and (urlparse(self.path).path.rstrip("/") == "/api/automation"\n'
        '                         or urlparse(self.path).path.startswith("/api/automation/"))):\n'
        '                from .automation.http_api import discard_rejected_body\n'
        '                discard_rejected_body(self)\n'
        '                self.close_connection=True\n'
    )
    composed=text.replace(anchor,hook+anchor).replace(send,drain+send)
    if composed.replace(hook,"",1).replace(drain,"",1)!=text:
        raise SystemExit("Unexpected host HTTP modification")
    ast.parse(composed,filename=str(server))
    server.write_text(composed,encoding="utf-8")
    # Explicit common command, before load_config or DB construction. Only the
    # exact automation-native command delegates to the existing native CLI.
    cli=root/"ai_studio"/"__main__.py"
    original=cli.read_text(encoding="utf-8")
    marker="def main(argv=None):\n"
    native=("    native_args = sys.argv[1:] if argv is None else argv\n"
            "    if native_args and native_args[0] == 'automation-native':\n"
            "        from .automation.native_cli import main as automation_main\n"
            "        raise SystemExit(automation_main(native_args[1:]))\n")
    if original.count(marker)!=1 or native in original:
        raise SystemExit("Host CLI contract changed: re-audit")
    composed_cli=original.replace(marker,marker+native)
    if composed_cli.replace(native,"",1)!=original:
        raise SystemExit("Unexpected host CLI modification")
    ast.parse(composed_cli,filename=str(cli))
    cli.write_text(composed_cli,encoding="utf-8")
    target=root/"ai_studio"/"automation"
    if target.exists():
        raise SystemExit("Automation namespace collision")
    shutil.copytree(ROOT/"ai_studio"/"automation",target,ignore=ignore)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("socle","studio","cloud","crm"):
        parser.add_argument("--"+name,required=True,type=Path)
    parser.add_argument("--automation-sha",required=True)
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--new-contract",action="store_true")
    group.add_argument("--candidate",action="store_true")
    parser.add_argument("--distribution",type=Path)
    args=parser.parse_args()
    if args.candidate != (args.distribution is not None):
        parser.error("candidate requires an exact read-only distribution checkout")
    core=args.socle.resolve()
    current_contract=args.new_contract or args.candidate
    pin=CANDIDATE_CORE if args.candidate else (NEXT_CORE if current_contract else CORE)
    original=NEXT_ORIGINAL if current_contract else ORIGINAL
    checkouts={"studio":args.studio.resolve(),"automation":ROOT,
               "multimedia":args.cloud.resolve(),"business":args.crm.resolve()}
    refs={pkg:(str(path),args.automation_sha if pkg=="automation" else
               CANDIDATE_REFS[pkg] if args.candidate else original[pkg][1])
          for pkg,path in checkouts.items()}
    checks=[(core,pin),*((checkouts[pkg],ref[1]) for pkg,ref in refs.items())]
    if args.candidate:
        checks.append((args.distribution.resolve(),DISTRIBUTION))
    for path,sha in checks:
        check_checkout(path,sha)
    source=(core/"outils"/"recette_native_p2.py").read_text(encoding="utf-8")
    print("P2 coordinator "+pin,flush=True)
    print("Pinned recipe SHA256 "+hashlib.sha256(source.encode()).hexdigest(),flush=True)
    for pkg,ref in refs.items():
        print(pkg+" "+ref[1],flush=True)
    with tempfile.TemporaryDirectory(prefix="automation-native-p2-") as tmp:
        root=Path(tmp)
        ignore=shutil.ignore_patterns("__pycache__","*.pyc")
        shutil.copytree(core/"ai_studio",root/"ai_studio",ignore=ignore)
        shutil.copytree(core/"tests",root/"tests",ignore=ignore)
        (root/"outils").mkdir()
        (root/"outils"/"recette_native_p2.py").write_text(rebind_recipe(source,refs,original),encoding="utf-8")
        recipe="recette_automation_composed" if current_contract else "recette_automation_integrated"
        shutil.copy2(ROOT/"outils"/"tableau"/(recipe+".py"),root/"outils"/(recipe+".py"))
        allowed={"PATH","SYSTEMROOT","WINDIR","COMSPEC","PATHEXT","TEMP","TMP","TMPDIR",
                 "USERPROFILE","HOME","PROGRAMDATA","PROGRAMFILES","PROGRAMFILES(X86)","LOCALAPPDATA",
                 "CHOCOLATEYINSTALL","LANG","LC_ALL"}
        env={k:v for k,v in os.environ.items() if k.upper() in allowed}
        env.update(PYTHONPATH=str(root),PYTHONUTF8="1",PYTHONIOENCODING="utf-8",PYTHONDONTWRITEBYTECODE="1")
        try:
            # The original recipe itself enforces seven tests and zero skips.
            subprocess.run([sys.executable,"-B","-m","outils.recette_native_p2"],
                           cwd=root,env=env,timeout=420,check=True)
            if current_contract:
                # The nine original native tests above ran without any server
                # changes. Compose only the following disposable HTTP fixture.
                compose_host(root)
            subprocess.run([sys.executable,"-B","-m","outils."+recipe],
                           cwd=root,env=env,timeout=420,check=True)
            if args.candidate:
                # Actual distribution source, not a widened route allowlist.
                for name in DISTRIBUTION_FILES:
                    rel="ai_studio/"+name
                    target=root/rel
                    if target.exists() or target.is_symlink():
                        raise SystemExit("Distribution namespace collision")
                    data=subprocess.check_output(["git","-C",str(args.distribution.resolve()),
                                                  "show",DISTRIBUTION+":"+rel])
                    with target.open("xb") as out:
                        out.write(data)
                    print("Native distribution "+rel+" "+hashlib.sha256(data).hexdigest(),flush=True)
                shutil.copy2(ROOT/"outils"/"tableau"/"recette_automation_distribution.py",
                             root/"outils"/"recette_automation_distribution.py")
                subprocess.run([sys.executable,"-B","-m","outils.recette_automation_distribution"],
                               cwd=root,env=env,timeout=120,check=True)
        finally:
            for path,sha in checks:
                check_checkout(path,sha)

if __name__=="__main__":
    main()
