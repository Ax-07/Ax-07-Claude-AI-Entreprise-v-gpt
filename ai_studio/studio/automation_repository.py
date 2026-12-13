"""Private v3 persistence qualification; never instantiate from public APIs.

Use an isolated temporary data directory. No production schema migration or
shared database access: the existing SQLite revision format already stores JSON.
"""
from pathlib import Path
from .repository import Store
from .models import require, validate
from .automation_curves import validate_preview_document


class CandidateStore(Store):
    """Same revision/CAS implementation, separate database namespace."""
    def _initialize(self,cfg):
        # The base implementation establishes checked paths. Use a separate
        # root, never the production projects.sqlite3, even with the same cfg.
        from .security import checked,directory
        base=checked(Path(cfg.data_dir),"dir")
        base.mkdir(mode=0o700,exist_ok=True)
        self.root=directory(base/"studio-automation-candidate")
        self.blobs=directory(self.root/"assets")
        self.staging=directory(self.root/"staging")
        self.path=self.root/"projects.sqlite3"

    def _validate_document(self,document,assets):
        if isinstance(document,dict) and document.get("schema_version")==3:
            return validate_preview_document(document,assets)
        return validate(document,assets)

    def _change(self,conn,pid,expected,action,document=None,*,_creative_guard=None):
        # Refuse implicit schema downgrade of an animated head: undo and
        # explicit restore remain valid ways to revisit an older revision.
        if action=="save":
            current=self.current(conn,pid)["document"]
            if current.get("schema_version")==3:
                require(isinstance(document,dict) and document.get("schema_version")==3,
                        "Rétrogradation implicite du projet animé interdite")
        return super()._change(conn,pid,expected,action,document,_creative_guard=_creative_guard)
