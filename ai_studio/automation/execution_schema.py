"""Additive schema v3. Called inside the repository migration transaction."""
def migrate_execution(db):
    db.execute("""CREATE TABLE automation_runs (
        id TEXT PRIMARY KEY, workflow_id TEXT NOT NULL, version INTEGER NOT NULL,
        version_digest TEXT NOT NULL, request_key TEXT NOT NULL, mode TEXT NOT NULL CHECK(mode='simulation'),
        fixture_approval INTEGER NOT NULL CHECK(fixture_approval IN (0,1)),
        state TEXT NOT NULL CHECK(state IN ('queued','running','paused','succeeded','failed','cancelled')),
        elapsed_ms INTEGER NOT NULL DEFAULT 0 CHECK(elapsed_ms>=0),
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        FOREIGN KEY(workflow_id,version) REFERENCES automation_versions(workflow_id,version),
        UNIQUE(workflow_id,request_key))""")
    db.execute("""CREATE UNIQUE INDEX automation_one_active_run ON automation_runs(workflow_id)
        WHERE state IN ('queued','running','paused')""")
    db.execute("""CREATE TABLE automation_steps (
        run_id TEXT NOT NULL REFERENCES automation_runs(id), node_id TEXT NOT NULL,
        ordinal INTEGER NOT NULL CHECK(ordinal>=0),
        state TEXT NOT NULL CHECK(state IN ('pending','succeeded','skipped','failed','cancelled')),
        output BLOB, reason TEXT, finished_at TEXT,
        PRIMARY KEY(run_id,node_id), UNIQUE(run_id,ordinal),
        CHECK((state='pending' AND output IS NULL AND reason IS NULL AND finished_at IS NULL)
            OR (state='succeeded' AND output IS NOT NULL AND reason IS NULL AND finished_at IS NOT NULL)
            OR (state IN ('skipped','failed','cancelled') AND output IS NULL AND reason IS NOT NULL AND finished_at IS NOT NULL)))""")
    db.execute("""CREATE TRIGGER automation_run_binding_immutable BEFORE UPDATE ON automation_runs
        WHEN NEW.id IS NOT OLD.id OR NEW.workflow_id IS NOT OLD.workflow_id OR NEW.version IS NOT OLD.version
          OR NEW.version_digest IS NOT OLD.version_digest OR NEW.request_key IS NOT OLD.request_key
          OR NEW.mode IS NOT OLD.mode OR NEW.fixture_approval IS NOT OLD.fixture_approval
          OR NEW.created_at IS NOT OLD.created_at OR NEW.elapsed_ms < OLD.elapsed_ms
          OR OLD.state IN ('succeeded','failed','cancelled')
        BEGIN SELECT RAISE(ABORT,'immutable run binding or terminal run'); END""")
    db.execute("""CREATE TRIGGER automation_run_no_replace BEFORE INSERT ON automation_runs
        WHEN EXISTS(SELECT 1 FROM automation_runs WHERE id=NEW.id OR
            (workflow_id=NEW.workflow_id AND request_key=NEW.request_key) OR
            (workflow_id=NEW.workflow_id AND state IN ('queued','running','paused')
                AND NEW.state IN ('queued','running','paused')))
        BEGIN SELECT RAISE(ABORT,'existing run'); END""")
    db.execute("""CREATE TRIGGER automation_run_no_delete BEFORE DELETE ON automation_runs
        BEGIN SELECT RAISE(ABORT,'immutable run identity'); END""")
    db.execute("""CREATE TRIGGER automation_step_immutable BEFORE UPDATE ON automation_steps
        WHEN OLD.state!='pending' OR NEW.run_id IS NOT OLD.run_id OR
            NEW.node_id IS NOT OLD.node_id OR NEW.ordinal IS NOT OLD.ordinal
        BEGIN SELECT RAISE(ABORT,'immutable step identity or terminal step'); END""")
    db.execute("""CREATE TRIGGER automation_step_no_replace BEFORE INSERT ON automation_steps
        WHEN EXISTS(SELECT 1 FROM automation_steps WHERE run_id=NEW.run_id
            AND (node_id=NEW.node_id OR ordinal=NEW.ordinal))
        BEGIN SELECT RAISE(ABORT,'existing step'); END""")
    db.execute("""CREATE TRIGGER automation_step_no_delete BEFORE DELETE ON automation_steps
        BEGIN SELECT RAISE(ABORT,'immutable step'); END""")
