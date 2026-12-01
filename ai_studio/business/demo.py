"""Ephemeral offline demo; never accepts a real database path or config."""
from contextlib import contextmanager
from tempfile import TemporaryDirectory
from pathlib import Path
from ..db import DB
from .crm import CRM

@contextmanager
def demo():
    with TemporaryDirectory(prefix="command-hq-crm-demo-") as root:
        db = DB(Path(root)/"demo.sqlite")
        try:
            crm = CRM(db)
            org = crm.organization("Example Demo")
            crm.contact("demo@example.invalid","Demo Contact",org,"fictional")
            yield crm
        finally:
            db.conn.close()
