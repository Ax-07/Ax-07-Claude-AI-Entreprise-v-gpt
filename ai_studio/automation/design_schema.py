"""Additive V9: immutable design proposals and terminal human design decisions."""
def migrate_design(db):
    db.execute("""CREATE TABLE automation_design_proposals(
        series_id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision>0),
        request BLOB NOT NULL, proposal BLOB NOT NULL, digest TEXT NOT NULL,
        created_at TEXT NOT NULL, PRIMARY KEY(series_id,revision))""")
    db.execute("""CREATE TABLE automation_design_decisions(
        series_id TEXT PRIMARY KEY NOT NULL, revision INTEGER NOT NULL,
        proposal_digest TEXT NOT NULL, decision TEXT NOT NULL CHECK(decision IN ('accept','reject')),
        workflow_id TEXT, workflow_version INTEGER, created_at TEXT NOT NULL,
        CHECK((decision='accept' AND workflow_id IS NOT NULL AND workflow_version IS NOT NULL)
           OR (decision='reject' AND workflow_id IS NULL AND workflow_version IS NULL)),
        FOREIGN KEY(series_id,revision) REFERENCES automation_design_proposals(series_id,revision),
        FOREIGN KEY(workflow_id,workflow_version) REFERENCES automation_versions(workflow_id,version))""")
    db.execute("""CREATE TRIGGER automation_design_contiguous BEFORE INSERT ON automation_design_proposals
        WHEN NEW.revision != (SELECT COALESCE(MAX(revision),0)+1 FROM automation_design_proposals
                              WHERE series_id=NEW.series_id)
          OR EXISTS(SELECT 1 FROM automation_design_decisions WHERE series_id=NEW.series_id)
        BEGIN SELECT RAISE(ABORT,'invalid design revision'); END""")
    for table,key in (("automation_design_proposals","series_id=NEW.series_id AND revision=NEW.revision"),
                      ("automation_design_decisions","series_id=NEW.series_id")):
        for verb in ("UPDATE","DELETE"):
            db.execute(f"""CREATE TRIGGER {table}_{verb.lower()} BEFORE {verb}
                ON {table} BEGIN SELECT RAISE(ABORT,'immutable design history'); END""")
        db.execute(f"""CREATE TRIGGER {table}_no_replace BEFORE INSERT ON {table}
            WHEN EXISTS(SELECT 1 FROM {table} WHERE {key})
            BEGIN SELECT RAISE(ABORT,'immutable design history'); END""")
