"""Commandes locales explicites ; ne lance jamais le moteur ni les agents."""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace

from .archive import export, import_project, restore_backup, import_template
from .guard import import_gate
from .models import StudioError
from .repository import Store


def main():
    parser = argparse.ArgumentParser(description="Archives locales Command HQ Studio")
    parser.add_argument("--data-dir", required=True, type=Path, help="Répertoire data existant de Command HQ")
    parser.add_argument("--ffprobe", type=Path, help="Exécutable FFprobe local facultatif")
    parser.add_argument("--ffmpeg", type=Path, help="Exécutable FFmpeg local facultatif")
    parser.add_argument("--font", type=Path, help="Police TTF locale facultative pour les textes")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    sub.add_parser("native-inspect-exports",help="Précontrôle E1 hors ligne, socle installé")
    p = sub.add_parser("export"); p.add_argument("project"); p.add_argument("archive", type=Path)
    p = sub.add_parser("import"); p.add_argument("archive", type=Path)
    p = sub.add_parser("template-export"); p.add_argument("template"); p.add_argument("archive",type=Path)
    p = sub.add_parser("template-import"); p.add_argument("archive",type=Path)
    p = sub.add_parser("backup"); p.add_argument("archive", type=Path)
    p = sub.add_parser("restore"); p.add_argument("archive", type=Path); p.add_argument("destination", type=Path)
    sub.add_parser("recover")
    p = sub.add_parser("render-enqueue"); p.add_argument("project"); p.add_argument("revision",type=int); p.add_argument("profile",choices=["draft","standard","high","uhd"])
    sub.add_parser("render-list")
    p = sub.add_parser("render-status"); p.add_argument("job")
    p = sub.add_parser("render-cancel"); p.add_argument("job")
    sub.add_parser("render-next")
    p = sub.add_parser("render-recover"); p.add_argument("--confirmed-stopped",action="store_true")
    args = parser.parse_args()
    # Aucun chargement de .env ni création du socle métier.
    binaries = {("video","ffprobe"):args.ffprobe, ("video","ffmpeg"):args.ffmpeg, ("video","font"):args.font}
    cfg = SimpleNamespace(data_dir=args.data_dir, get=lambda *keys, default=None: str(binaries[keys]) if binaries.get(keys) else default)
    from .cooperation import access
    try:
        if args.command=="native-inspect-exports":
            from importlib.util import find_spec
            if find_spec("ai_studio.module_coordination") is None:
                raise StudioError("Socle consolidé requis pour le précontrôle natif")
            from .native_policy import inspect_exports
            cfg.db_path=cfg.data_dir/"studio.db"
            print(json.dumps(inspect_exports(cfg),ensure_ascii=False))
            return
        with access(cfg):
            return execute(cfg,args,parser)
    except (StudioError, OSError, RuntimeError) as e:
        parser.exit(1, "Studio : " + str(e) + "\n")


def execute(cfg,args,parser):
    try:
        if args.command == "restore":
            result = restore_backup(cfg, args.archive, args.destination)
        else:
            if not args.data_dir.is_dir():
                raise StudioError("Répertoire data introuvable")
            store = Store(cfg)
            if args.command == "list":
                result = [{"id": p["id"], "name": p["document"]["name"], "revision": p["revision"]} for p in store.list()]
            elif args.command == "export":
                result = export(store, args.archive, args.project)
            elif args.command == "template-export":
                result = export(store,args.archive,template_id=args.template)
            elif args.command == "template-import":
                result = import_template(cfg,store,args.archive)
            elif args.command == "backup":
                result = export(store, args.archive)
            elif args.command == "import":
                result = import_project(cfg, store, args.archive)
            elif args.command.startswith("render-"):
                from .render.jobs import Queue
                queue = Queue(store)
                if args.command == "render-enqueue":
                    result = queue.enqueue(args.project,args.revision,args.profile)
                elif args.command == "render-list":
                    result = queue.list()
                elif args.command == "render-status":
                    result = queue.get(args.job)
                elif args.command == "render-cancel":
                    result = queue.cancel(args.job)
                elif args.command == "render-recover":
                    result = {"interrupted":queue.recover(args.confirmed_stopped)}
                else:
                    from .render.worker import run_one
                    result = run_one(cfg,queue)
            else:
                with import_gate(store):
                    result = "Temporaires récupérés en quarantaine"
        print(json.dumps(result, ensure_ascii=False))
        if args.command == "render-next" and result and result["status"] != "succeeded":
            raise SystemExit(1)
    except (StudioError, OSError) as e:
        parser.exit(1, "Studio : " + str(e) + "\n")


if __name__ == "__main__":
    main()
