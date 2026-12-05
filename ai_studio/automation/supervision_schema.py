"""Additive v5: append-only simulation journal, in the same commit as the state."""
TRIGGERS = ("automation_log_run_insert","automation_log_run_update","automation_log_step_update")

def migrate_supervision(db):
    db.execute("""CREATE TABLE automation_run_events (
        seq INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL REFERENCES automation_runs(id),
        kind TEXT NOT NULL CHECK(kind IN ('created','run_state','step_state','legacy_run','legacy_step')),
        node_id TEXT, state TEXT NOT NULL, reason TEXT, at TEXT NOT NULL,
        CHECK((kind IN ('step_state','legacy_step'))=(node_id IS NOT NULL)),
        FOREIGN KEY(run_id,node_id) REFERENCES automation_steps(run_id,node_id))""")
    db.execute("CREATE INDEX automation_run_events_lookup ON automation_run_events(run_id,seq)")
    # Preserve known timestamps; do not fabricate historical pause/resume events.
    db.execute("""INSERT INTO automation_run_events(run_id,kind,state,at)
        SELECT id,'legacy_run',state,updated_at FROM automation_runs ORDER BY created_at,id""")
    db.execute("""INSERT INTO automation_run_events(run_id,kind,node_id,state,reason,at)
        SELECT run_id,'legacy_step',node_id,state,reason,finished_at FROM automation_steps
        WHERE state!='pending' ORDER BY run_id,ordinal""")
    db.execute("""CREATE TRIGGER automation_log_run_insert AFTER INSERT ON automation_runs
        BEGIN INSERT INTO automation_run_events(run_id,kind,state,at)
        VALUES(NEW.id,'created',NEW.state,NEW.created_at); END""")
    db.execute("""CREATE TRIGGER automation_log_run_update AFTER UPDATE ON automation_runs
        WHEN NEW.state IS NOT OLD.state
        BEGIN INSERT INTO automation_run_events(run_id,kind,state,at)
        VALUES(NEW.id,'run_state',NEW.state,NEW.updated_at); END""")
    db.execute("""CREATE TRIGGER automation_log_step_update AFTER UPDATE ON automation_steps
        WHEN NEW.state IS NOT OLD.state
        BEGIN INSERT INTO automation_run_events(run_id,kind,node_id,state,reason,at)
        VALUES(NEW.run_id,'step_state',NEW.node_id,NEW.state,NEW.reason,NEW.finished_at); END""")
    for verb in ("UPDATE","DELETE"):
        db.execute(f"""CREATE TRIGGER automation_run_events_no_{verb.lower()} BEFORE {verb}
            ON automation_run_events BEGIN SELECT RAISE(ABORT,'immutable simulation event'); END""")
    db.execute("""CREATE TRIGGER automation_run_events_no_replace BEFORE INSERT ON automation_run_events
        WHEN EXISTS(SELECT 1 FROM automation_run_events WHERE seq=NEW.seq)
        BEGIN SELECT RAISE(ABORT,'immutable simulation event'); END""")

def event_revision(db,rid):
    seq=db.execute("SELECT MAX(seq) FROM automation_run_events WHERE run_id=?",(rid,)).fetchone()[0]
    if seq is None:
        raise RuntimeError("missing simulation journal")
    return str(seq)
