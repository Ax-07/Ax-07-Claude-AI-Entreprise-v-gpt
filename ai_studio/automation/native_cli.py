"""Trusted local owner fixture CLI: status or one CAS-controlled pure step.

No .env loading, no creation of profiles, no arbitrary command execution,
no scheduling or provider access. The caller must supply an existing profile.
"""
import argparse
import json
from pathlib import Path
import sys
from .native_entry import status, step
from .native_contract import HostMaintenance, _ordinary, _host
from .workflows import Conflict, NotFound
from .validation import InvalidWorkflow

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile",type=Path,required=True)
    parser.add_argument("--mode",choices=("simulation",),required=True)
    sub=parser.add_subparsers(dest="action",required=True)
    sub.add_parser("status").add_argument("run_id")
    advance=sub.add_parser("advance")
    advance.add_argument("run_id")
    advance.add_argument("--expected-event",required=True)
    args=parser.parse_args(argv)
    try:
        if _host() is None:
            raise HostMaintenance("native host required")
        from ..config import Config, prepare_config
        root=args.profile.absolute()
        _ordinary(root,directory=True)
        config=root/"config.json"
        _ordinary(config)
        if config.stat().st_size>1000000:
            raise HostMaintenance("configuration too large")
        cfg=Config(prepare_config(json.loads(config.read_text(encoding="utf-8"))),root)
        result=(status(cfg,args.run_id,mode=args.mode) if args.action=="status" else
                step(cfg,args.run_id,args.expected_event,mode=args.mode))
        print(json.dumps(result,ensure_ascii=False,allow_nan=False))
        return 0
    except Conflict:
        print("Conflit de révision : recharger la simulation.",file=sys.stderr)
        return 3
    except (NotFound,InvalidWorkflow,PermissionError,HostMaintenance,ValueError,OSError):
        print("Accès ou simulation native refusés.",file=sys.stderr)
        return 2

if __name__=="__main__":
    sys.exit(main())
