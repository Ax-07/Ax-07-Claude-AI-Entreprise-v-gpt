"""Commandes locales explicites ; ne lance jamais le moteur ni les agents."""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace

from .archive import export, import_project, restore_backup
from .guard import import_gate
from .models import StudioError
from .repository import Store


def main():
    parser = argparse.ArgumentParser(description="Archives locales Command HQ Studio")
    parser.add_argument("--data-dir", required=True, type=Path, help="Répertoire data existant de Command HQ")
    parser.add_argument("--ffprobe", type=Path, help="Exécutable FFprobe local facultatif")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    p = sub.add_parser("export"); p.add_argument("project"); p.add_argument("archive", type=Path)
    p = sub.add_parser("import"); p.add_argument("archive", type=Path)
    p = sub.add_parser("backup"); p.add_argument("archive", type=Path)
    p = sub.add_parser("restore"); p.add_argument("archive", type=Path); p.add_argument("destination", type=Path)
    sub.add_parser("recover")
    args = parser.parse_args()
    # Aucun chargement de .env ni création du socle métier.
    cfg = SimpleNamespace(data_dir=args.data_dir, get=lambda *keys, default=None: str(args.ffprobe) if args.ffprobe and keys == ("video", "ffprobe") else default)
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
            elif args.command == "backup":
                result = export(store, args.archive)
            elif args.command == "import":
                result = import_project(cfg, store, args.archive)
            else:
                with import_gate(store):
                    result = "Temporaires récupérés en quarantaine"
        print(json.dumps(result, ensure_ascii=False))
    except (StudioError, OSError) as e:
        parser.exit(1, "Studio : " + str(e) + "\n")


if __name__ == "__main__":
    main()
