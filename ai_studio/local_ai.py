"""Stockage hérité du moteur « IA locales » (retiré le 05/12/2026, décision du propriétaire).

La génération vidéo passe par Runway (module Creative). Le moteur local (profils GPU, installation,
file d'exécution, worker et routes /api/local-ai) a été retiré. Seuls restent, pour ne perdre aucune
donnée existante, la file persistante `data/local_ai/engine.sqlite`, ses sorties `outputs/` et la
barrière `queue_gate` : la sauvegarde et la restauration les incluent quand ils existent.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

from . import schema_migrations as schema


def root(cfg):
    p = cfg.data_dir / "local_ai"
    p.mkdir(parents=True, exist_ok=True)
    return p.resolve()


def queue_gate(cfg, *, exclusive=False):
    """Barrière dédiée à la capture cohérente de la file et des sorties."""
    from .process_lock import acquire
    return acquire(root(cfg) / "engine.sqlite", exclusive=exclusive)


@contextmanager
def worker_access(cfg):
    from .process_lock import acquire
    with acquire(Path(cfg.data_dir) / "studio.db"), queue_gate(cfg):
        yield


@contextmanager
def store(cfg):
    with worker_access(cfg), _store(cfg) as conn:
        yield conn


@contextmanager
def _store(cfg):
    conn = sqlite3.connect(root(cfg) / "engine.sqlite", timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=15000")
        schema.migrate(conn, schema.ENGINE_MIGRATIONS, (_baseline_r09,))
        yield conn
        conn.commit()
    finally:
        conn.close()


def _baseline_r09(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK(id=1), value TEXT NOT NULL)")
    conn.execute("""CREATE TABLE IF NOT EXISTS jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, state TEXT NOT NULL,
        payload TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL,
        progress INTEGER NOT NULL DEFAULT 0, message TEXT NOT NULL DEFAULT '',
        gpu TEXT, worker_pid INTEGER)""")
    columns = {row[1] for row in conn.execute("PRAGMA table_info(jobs)")}
    for name, spec in (("claim_token", "TEXT"), ("child_started", "INTEGER NOT NULL DEFAULT 0"),
                       ("acknowledged_at", "REAL"), ("request_key", "TEXT")):
        if name not in columns:
            conn.execute(f"ALTER TABLE jobs ADD COLUMN {name} {spec}")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_jobs_request_key ON jobs(request_key)")
