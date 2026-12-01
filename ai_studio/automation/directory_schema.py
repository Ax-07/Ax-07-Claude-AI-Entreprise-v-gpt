"""Additive V7: immutable directory snapshots and fictional review receipts."""
def migrate_directory(db):
    db.execute("""CREATE TABLE automation_directory_versions (
        revision INTEGER PRIMARY KEY CHECK(revision>0), document BLOB NOT NULL,
        digest TEXT NOT NULL, created_at TEXT NOT NULL)""")
    db.execute("""CREATE TABLE automation_directory_reviews (
        request_key TEXT PRIMARY KEY NOT NULL, request BLOB NOT NULL,
        result BLOB NOT NULL, digest TEXT NOT NULL, created_at TEXT NOT NULL,
        directory_revision INTEGER REFERENCES automation_directory_versions(revision),
        workflow_id TEXT NOT NULL, version INTEGER NOT NULL,
        FOREIGN KEY(workflow_id,version) REFERENCES automation_versions(workflow_id,version))""")
    db.execute("""CREATE TRIGGER automation_directory_contiguous BEFORE INSERT ON automation_directory_versions
        WHEN NEW.revision != (SELECT COALESCE(MAX(revision),0)+1 FROM automation_directory_versions)
        BEGIN SELECT RAISE(ABORT,'invalid directory revision'); END""")
    for table,key in (("automation_directory_versions","revision"),("automation_directory_reviews","request_key")):
        for verb in ("UPDATE","DELETE"):
            db.execute(f"""CREATE TRIGGER {table}_{verb.lower()} BEFORE {verb} ON {table}
                BEGIN SELECT RAISE(ABORT,'immutable directory history'); END""")
        db.execute(f"""CREATE TRIGGER {table}_no_replace BEFORE INSERT ON {table}
            WHEN EXISTS(SELECT 1 FROM {table} WHERE {key}=NEW.{key})
            BEGIN SELECT RAISE(ABORT,'immutable directory history'); END""")
