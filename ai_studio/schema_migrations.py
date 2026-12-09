"""Migrations SQLite R09 : versions indépendantes, atomiques et additives."""
from __future__ import annotations

import sqlite3
import time

STUDIO_MIGRATIONS = ("studio-baseline-r09", "studio-task-dependencies-v1", "studio-task-execution-scope-v1",
                     "studio-crm-opposition-v3", "studio-support-tickets-v5",
                     "studio-marketing-campaigns-v6", "studio-selected-text-scope-v7")
ENGINE_MIGRATIONS = ("engine-baseline-r09",)
REGISTRY = "_hq_schema_migrations"


class SchemaError(sqlite3.DatabaseError):
    """Version future, registre incohérent ou migration invalide."""


def _version(conn, names):
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if not 0 <= version <= len(names):
        raise SchemaError("Version SQLite inconnue : %s" % version)
    entry = conn.execute("SELECT type FROM sqlite_master WHERE name=? COLLATE NOCASE",
                         (REGISTRY,)).fetchone()
    if version == 0:
        if entry is not None:
            raise SchemaError("Registre SQLite présent sans version.")
        return version
    if entry is None or entry[0] != "table":
        raise SchemaError("Registre des migrations SQLite absent ou invalide.")
    try:
        rows = [tuple(row) for row in conn.execute(
            "SELECT version, name, applied_at FROM _hq_schema_migrations ORDER BY version")]
    except sqlite3.Error as exc:
        raise SchemaError("Structure du registre des migrations SQLite invalide.") from exc
    if ([row[:2] for row in rows] != list(enumerate(names[:version], 1))
            or any(not isinstance(row[2], str) or not row[2].strip() for row in rows)):
        raise SchemaError("Historique des migrations SQLite incompatible.")
    return version


def check_version(conn, names):
    """Lecture cohérente, y compris sur une archive immuable, sans migration."""
    if conn.in_transaction:
        return _version(conn, names)
    conn.execute("BEGIN")
    try:
        version = _version(conn, names)
        conn.commit()
        return version
    except BaseException:
        conn.rollback()
        raise


def execute_script(conn, script):
    """Exécuter le SQL statique sans le COMMIT implicite d'executescript."""
    if not conn.in_transaction:
        raise SchemaError("Migration SQL hors transaction.")
    pending = ""
    for char in script:
        pending += char
        if char == ";" and sqlite3.complete_statement(pending):
            conn.execute(pending)
            pending = ""
    if pending.strip():
        raise SchemaError("SQL de migration incomplet.")


def migrate(conn, names, steps):
    """Chaque ouverture vérifie le registre ; une seule transaction si retard.

    Les étapes sont du code versionné de confiance : execute/execute_script,
    jamais executescript, commit, rollback, VACUUM ou modification de registre.
    """
    if conn.in_transaction or len(names) != len(steps) or len(set(names)) != len(names):
        raise SchemaError("Plan de migrations SQLite invalide.")
    if check_version(conn, names) == len(names):
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        version = _version(conn, names)
        if version == 0:
            conn.execute("""CREATE TABLE _hq_schema_migrations (
                version INTEGER PRIMARY KEY CHECK(version > 0),
                name TEXT NOT NULL UNIQUE,
                applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )""")
        for index in range(version, len(names)):
            steps[index](conn)
            conn.execute("INSERT INTO _hq_schema_migrations(version,name) VALUES (?,?)",
                         (index + 1, names[index]))
            conn.execute("PRAGMA user_version=%d" % (index + 1))
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def enable_wal(conn, timeout=30):
    """La première conversion WAL peut être en concurrence avec un autre lecteur."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            if conn.execute("PRAGMA journal_mode=WAL").fetchone()[0].lower() != "wal":
                raise SchemaError("Mode WAL SQLite indisponible.")
            return
        except sqlite3.OperationalError as exc:
            if not any(word in str(exc).lower() for word in ("locked", "busy")) or time.monotonic() >= deadline:
                raise
            time.sleep(.05)
