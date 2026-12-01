"""Additive V8, receipts of offline business contract rehearsals only."""
def migrate_exchange(db):
    db.execute("""CREATE TABLE automation_business_exchanges(
        id TEXT PRIMARY KEY NOT NULL, run_id TEXT NOT NULL, node_id TEXT NOT NULL,
        action TEXT NOT NULL, request BLOB NOT NULL, receipt BLOB NOT NULL,
        digest TEXT NOT NULL, created_at TEXT NOT NULL,
        UNIQUE(run_id,node_id,action),
        FOREIGN KEY(run_id,node_id) REFERENCES automation_steps(run_id,node_id))""")
    db.execute("CREATE INDEX automation_exchange_run ON automation_business_exchanges(run_id,id)")
    for verb in ("UPDATE","DELETE"):
        db.execute(f"""CREATE TRIGGER automation_exchange_{verb.lower()} BEFORE {verb}
            ON automation_business_exchanges BEGIN SELECT RAISE(ABORT,'immutable exchange'); END""")
    db.execute("""CREATE TRIGGER automation_exchange_no_replace BEFORE INSERT ON automation_business_exchanges
        WHEN EXISTS(SELECT 1 FROM automation_business_exchanges WHERE id=NEW.id OR
            (run_id=NEW.run_id AND node_id=NEW.node_id AND action=NEW.action))
        BEGIN SELECT RAISE(ABORT,'immutable exchange'); END""")
