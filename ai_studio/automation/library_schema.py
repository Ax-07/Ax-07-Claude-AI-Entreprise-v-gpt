"""Additive V10: immutable offline template revisions and fixture connector receipts."""
def migrate_library(db):
    db.execute("""CREATE TABLE automation_template_versions(
        template_id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision>0),
        document BLOB NOT NULL, digest TEXT NOT NULL, created_at TEXT NOT NULL,
        PRIMARY KEY(template_id,revision))""")
    db.execute("""CREATE TABLE automation_template_instances(
        request_key TEXT PRIMARY KEY NOT NULL, template_id TEXT NOT NULL, revision INTEGER NOT NULL,
        request BLOB NOT NULL, digest TEXT NOT NULL, workflow_id TEXT NOT NULL UNIQUE,
        workflow_version INTEGER NOT NULL CHECK(workflow_version=1), created_at TEXT NOT NULL,
        FOREIGN KEY(template_id,revision) REFERENCES automation_template_versions(template_id,revision),
        FOREIGN KEY(workflow_id,workflow_version) REFERENCES automation_versions(workflow_id,version))""")
    db.execute("""CREATE TABLE automation_connector_receipts(
        id TEXT PRIMARY KEY NOT NULL, source_id TEXT NOT NULL REFERENCES automation_business_exchanges(id),
        connector TEXT NOT NULL, request BLOB NOT NULL, result BLOB NOT NULL,
        digest TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(source_id,connector))""")
    db.execute("""CREATE TRIGGER automation_template_contiguous BEFORE INSERT ON automation_template_versions
        WHEN NEW.revision!=(SELECT COALESCE(MAX(revision),0)+1 FROM automation_template_versions WHERE template_id=NEW.template_id)
        BEGIN SELECT RAISE(ABORT,'invalid template revision'); END""")
    for table,key in (
        ("automation_template_versions","template_id=NEW.template_id AND revision=NEW.revision"),
        ("automation_template_instances","request_key=NEW.request_key OR workflow_id=NEW.workflow_id"),
        ("automation_connector_receipts","id=NEW.id OR (source_id=NEW.source_id AND connector=NEW.connector)")):
        for verb in ("UPDATE","DELETE"):
            db.execute(f"""CREATE TRIGGER {table}_{verb.lower()} BEFORE {verb}
                ON {table} BEGIN SELECT RAISE(ABORT,'immutable library history'); END""")
        db.execute(f"""CREATE TRIGGER {table}_no_replace BEFORE INSERT ON {table}
            WHEN EXISTS(SELECT 1 FROM {table} WHERE {key})
            BEGIN SELECT RAISE(ABORT,'immutable library history'); END""")
