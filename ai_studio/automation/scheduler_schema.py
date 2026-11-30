"""Additive V6 scheduler for offline simulations, no real dispatch."""
def migrate_scheduler(db):
    db.execute("""CREATE TABLE automation_schedules(
        id TEXT PRIMARY KEY, request_key TEXT NOT NULL UNIQUE,
        workflow_id TEXT NOT NULL, version INTEGER NOT NULL, version_digest TEXT NOT NULL,
        definition BLOB NOT NULL, digest TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('paused','ready','disabled')),
        revision INTEGER NOT NULL CHECK(revision>0), next_due INTEGER,
        created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
        CHECK(state='ready' OR next_due IS NULL),
        FOREIGN KEY(workflow_id,version) REFERENCES automation_versions(workflow_id,version))""")
    db.execute("""CREATE TABLE automation_schedule_occurrences(
        schedule_id TEXT NOT NULL REFERENCES automation_schedules(id),
        occurrence_key TEXT NOT NULL, due_at INTEGER, observed_at INTEGER NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('queued','missed','busy','inactive')),
        run_id TEXT UNIQUE REFERENCES automation_runs(id),
        PRIMARY KEY(schedule_id,occurrence_key),
        CHECK((state='queued')=(run_id IS NOT NULL)))""")
    db.execute("CREATE INDEX automation_schedules_due ON automation_schedules(state,next_due)")
    db.execute("""CREATE TRIGGER automation_schedules_no_replace BEFORE INSERT ON automation_schedules
        WHEN EXISTS(SELECT 1 FROM automation_schedules WHERE id=NEW.id OR request_key=NEW.request_key)
        BEGIN SELECT RAISE(ABORT,'existing schedule'); END""")
    db.execute("""CREATE TRIGGER automation_schedules_guard BEFORE UPDATE ON automation_schedules
        WHEN NEW.id IS NOT OLD.id OR NEW.request_key IS NOT OLD.request_key OR
            NEW.workflow_id IS NOT OLD.workflow_id OR NEW.version IS NOT OLD.version OR
            NEW.version_digest IS NOT OLD.version_digest OR NEW.definition IS NOT OLD.definition OR
            NEW.digest IS NOT OLD.digest OR NEW.created_at IS NOT OLD.created_at OR
            NEW.revision!=OLD.revision+1 OR OLD.state='disabled'
        BEGIN SELECT RAISE(ABORT,'immutable schedule or stale revision'); END""")
    for table in ("automation_schedules","automation_schedule_occurrences"):
        db.execute(f"""CREATE TRIGGER {table}_no_delete BEFORE DELETE ON {table}
            BEGIN SELECT RAISE(ABORT,'immutable scheduler history'); END""")
    db.execute("""CREATE TRIGGER automation_occurrences_no_update BEFORE UPDATE ON automation_schedule_occurrences
        BEGIN SELECT RAISE(ABORT,'immutable occurrence'); END""")
    db.execute("""CREATE TRIGGER automation_occurrences_no_replace BEFORE INSERT ON automation_schedule_occurrences
        WHEN EXISTS(SELECT 1 FROM automation_schedule_occurrences
            WHERE (schedule_id=NEW.schedule_id AND occurrence_key=NEW.occurrence_key)
               OR (NEW.run_id IS NOT NULL AND run_id=NEW.run_id))
        BEGIN SELECT RAISE(ABORT,'existing occurrence'); END""")
