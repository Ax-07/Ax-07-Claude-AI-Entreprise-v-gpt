"""Apply ONLY the Creative maintenance seam to a disposable real-socle checkout.

The common DB, BudgetGuard, locks, backup implementation and original CLI logic
remain those of the pinned checkout. Fail if exact source anchors change.
This is an integration recipe, not a merge or a runtime monkeypatch.
"""
from pathlib import Path
import sys


def replace_once(source,old,new):
    if source.count(old)!=1:
        raise RuntimeError("maintenance integration anchor changed")
    return source.replace(old,new,1)


def assemble(root):
    root=Path(root)
    cli=root/"ai_studio"/"__main__.py"
    backup=root/"ai_studio"/"backup.py"
    c=cli.read_text(encoding="utf-8")
    b=backup.read_text(encoding="utf-8")
    c=replace_once(c,"    a = p.parse_args(argv)","    from .multimedia.maintenance_cli import configure,dispatch\n    configure(sub)\n    a = p.parse_args(argv)")
    c=replace_once(c,'    cfg = load_config()\n    if a.cmd == "sauvegarder" and a.hors_ligne:',
                   '    cfg = load_config()\n    try:\n        if dispatch(cfg,a,_out):\n            return\n    except Exception as e:\n        _out(f"Erreur : {e}")\n        sys.exit(1)\n    if a.cmd == "sauvegarder" and a.hors_ligne:')
    b=replace_once(b,'    manifest = {"version": 3, "capture": "offline" if offline else "optimistic",',
                   '    manifest = {"version": 3, "creative_included": False, "capture": "offline" if offline else "optimistic",')
    b=replace_once(b,'    label = _safe_name(label or datetime.now().strftime("%Y-%m-%d_%H%M%S"))',
                   '    from .multimedia.recovery_guard import evidence\n    if evidence(cfg):\n        from .multimedia.backup_bridge import capture\n        return capture(cfg,label or datetime.now().strftime("%Y%m%d-%H%M%S-%f"))\n    label = _safe_name(label or datetime.now().strftime("%Y-%m-%d_%H%M%S"))')
    guard='            from .multimedia.recovery_guard import assert_legacy_restore_allowed\n            from .multimedia.contracts import Conflict\n            try:\n                assert_legacy_restore_allowed(cfg)\n            except Conflict as exc:\n                raise BackupError("Restauration Creative : procédure coordonnée requise.") from exc\n'
    b=replace_once(b,'            return _restore(cfg, name, force)',guard+'            return _restore(cfg, name, force)')
    source_guard='    from .multimedia.recovery_guard import assert_legacy_restore_allowed\n    from .multimedia.contracts import Conflict\n    try:\n        assert_legacy_restore_allowed(cfg,src/"studio.db")\n    except Conflict as exc:\n        raise BackupError("Restauration Creative : archive financière interdite.") from exc\n'
    b=replace_once(b,'    problems = verify_dir(src)\n    if problems:',source_guard+'    problems = verify_dir(src)\n    if problems:')
    # Public interrupted-restore recovery cannot roll back a Creative profile either.
    b=replace_once(b,'            return _rollback(cfg)',guard+'            return _rollback(cfg)')
    cli.write_text(c,encoding="utf-8")
    backup.write_text(b,encoding="utf-8")


if __name__=="__main__":
    assemble(sys.argv[1])
