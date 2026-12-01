"""Mock-only schema v4: no production ledger, credentials or effect adapters."""
def migrate_mock_governance(db):
    db.execute("""CREATE TABLE automation_mock_contexts (
        run_id TEXT PRIMARY KEY REFERENCES automation_runs(id), scope BLOB NOT NULL)""")
    db.execute("""CREATE TABLE automation_mock_policy (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), owner TEXT NOT NULL,
        revision INTEGER NOT NULL CHECK(revision>0), policy BLOB NOT NULL)""")
    db.execute("""CREATE TABLE automation_mock_operations (
        id TEXT PRIMARY KEY, run_id TEXT NOT NULL, node_id TEXT NOT NULL,
        workflow_id TEXT NOT NULL REFERENCES automation_workflows(id),
        payload BLOB NOT NULL, digest TEXT NOT NULL, maximum INTEGER NOT NULL CHECK(maximum>=0),
        state TEXT NOT NULL CHECK(state IN ('awaiting','approved','denied','reserved','submitting','uncertain','settled','released')),
        approver TEXT, approved_at INTEGER, actual INTEGER CHECK(actual>=0 AND actual<=maximum),
        expires_at INTEGER NOT NULL, updated_at INTEGER NOT NULL, settled_at INTEGER,
        UNIQUE(run_id,node_id), FOREIGN KEY(run_id,node_id) REFERENCES automation_steps(run_id,node_id),
        CHECK((approver IS NULL)=(approved_at IS NULL)),
        CHECK(state NOT IN ('approved','denied','reserved','submitting','uncertain','settled') OR approver IS NOT NULL),
        CHECK((state IN ('settled','released'))=(actual IS NOT NULL)),
        CHECK((state IN ('settled','released'))=(settled_at IS NOT NULL)))""")
    db.execute("""CREATE TABLE automation_mock_events (
        seq INTEGER PRIMARY KEY, operation_id TEXT NOT NULL REFERENCES automation_mock_operations(id),
        state TEXT NOT NULL, actor TEXT NOT NULL, at INTEGER NOT NULL)""")
    db.execute("""CREATE TRIGGER automation_mock_context_no_replace BEFORE INSERT ON automation_mock_contexts
        WHEN EXISTS(SELECT 1 FROM automation_mock_contexts WHERE run_id=NEW.run_id)
        BEGIN SELECT RAISE(ABORT,'immutable mock context'); END""")
    for table in ("automation_mock_contexts","automation_mock_events"):
        for verb in ("UPDATE","DELETE"):
            db.execute(f"""CREATE TRIGGER {table}_{verb.lower()} BEFORE {verb} ON {table}
                BEGIN SELECT RAISE(ABORT,'immutable mock record'); END""")
    db.execute("""CREATE TRIGGER automation_mock_events_no_replace BEFORE INSERT ON automation_mock_events
        WHEN EXISTS(SELECT 1 FROM automation_mock_events WHERE seq=NEW.seq)
        BEGIN SELECT RAISE(ABORT,'immutable mock event'); END""")
    db.execute("""CREATE TRIGGER automation_mock_policy_no_replace BEFORE INSERT ON automation_mock_policy
        WHEN EXISTS(SELECT 1 FROM automation_mock_policy)
        BEGIN SELECT RAISE(ABORT,'use policy revision'); END""")
    db.execute("""CREATE TRIGGER automation_mock_policy_update BEFORE UPDATE ON automation_mock_policy
        WHEN NEW.singleton IS NOT OLD.singleton OR NEW.owner IS NOT OLD.owner OR NEW.revision!=OLD.revision+1
        BEGIN SELECT RAISE(ABORT,'invalid policy revision'); END""")
    db.execute("""CREATE TRIGGER automation_mock_policy_no_delete BEFORE DELETE ON automation_mock_policy
        BEGIN SELECT RAISE(ABORT,'immutable policy identity'); END""")
    db.execute("""CREATE TRIGGER automation_mock_operation_no_replace BEFORE INSERT ON automation_mock_operations
        WHEN EXISTS(SELECT 1 FROM automation_mock_operations WHERE id=NEW.id OR
            (run_id=NEW.run_id AND node_id=NEW.node_id))
        BEGIN SELECT RAISE(ABORT,'existing mock operation'); END""")
    db.execute("""CREATE TRIGGER automation_mock_operation_no_delete BEFORE DELETE ON automation_mock_operations
        BEGIN SELECT RAISE(ABORT,'immutable mock operation'); END""")
    db.execute("""CREATE TRIGGER automation_mock_operation_transition BEFORE UPDATE ON automation_mock_operations
        WHEN NEW.id IS NOT OLD.id OR NEW.run_id IS NOT OLD.run_id OR NEW.node_id IS NOT OLD.node_id
          OR NEW.workflow_id IS NOT OLD.workflow_id OR NEW.payload IS NOT OLD.payload
          OR NEW.digest IS NOT OLD.digest OR NEW.maximum IS NOT OLD.maximum
          OR NEW.expires_at IS NOT OLD.expires_at
          OR (OLD.approver IS NOT NULL AND (NEW.approver IS NOT OLD.approver OR NEW.approved_at IS NOT OLD.approved_at))
          OR NOT ((OLD.state='awaiting' AND NEW.state IN ('approved','denied','released'))
            OR (OLD.state='approved' AND NEW.state IN ('reserved','released'))
            OR (OLD.state='reserved' AND NEW.state IN ('submitting','released'))
            OR (OLD.state='submitting' AND NEW.state IN ('settled','uncertain'))
            OR (OLD.state='uncertain' AND NEW.state IN ('settled','released')))
        BEGIN SELECT RAISE(ABORT,'invalid mock operation transition'); END""")
