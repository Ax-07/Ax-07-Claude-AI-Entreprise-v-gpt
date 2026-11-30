"""Additive, scoped guards in the common R05 database; no new financial tables."""
from .contracts import Conflict

# Never change the common guard's accounting rules. Protect only the Creative namespace.
DDL = (
    """CREATE UNIQUE INDEX IF NOT EXISTS creative_r05_operation_once
       ON budget_operations(operation_key) WHERE operation_key GLOB 'creative:r05:*'""",
    """CREATE TRIGGER IF NOT EXISTS creative_r05_bound_insert
       BEFORE INSERT ON budget_operations WHEN NEW.operation_key GLOB 'creative:r05:*'
       BEGIN
         SELECT CASE WHEN NOT EXISTS (
           SELECT 1 FROM kv k JOIN tasks t ON t.id=NEW.task_id
           WHERE k.k=NEW.operation_key
             AND json_extract(k.v,'$.stage')='consumed'
             AND length(json_extract(k.v,'$.owner_proof'))=64
             AND json_extract(k.v,'$.quote.task_id') IS NEW.task_id
             AND json_extract(k.v,'$.quote.task_agent') IS t.agent
             AND json_extract(k.v,'$.quote.objective_id') IS t.objective_id
             AND json_extract(k.v,'$.quote.order_ref') IS t.order_ref
             AND NEW.agent='creative'
             AND NEW.model=(json_extract(k.v,'$.quote.provider') || '/' || json_extract(k.v,'$.quote.model'))
             AND NEW.reserved_usd=CAST(json_extract(k.v,'$.quote.upper_microusd') AS REAL)/1000000
             AND NEW.state='active'
             AND (t.order_ref IS NULL OR EXISTS (SELECT 1 FROM sales WHERE rowid=t.order_ref))
             AND (t.order_ref IS NOT NULL OR t.objective_id IS NULL OR EXISTS
                  (SELECT 1 FROM objectives WHERE id=t.objective_id))
         ) THEN RAISE(ABORT,'creative_scope_or_consent') END;
       END""",
    """CREATE TRIGGER IF NOT EXISTS creative_r05_task_scope
       BEFORE UPDATE OF agent,objective_id,order_ref ON tasks
       WHEN (NEW.agent IS NOT OLD.agent OR NEW.objective_id IS NOT OLD.objective_id OR NEW.order_ref IS NOT OLD.order_ref)
         AND EXISTS (SELECT 1 FROM budget_operations WHERE task_id=OLD.id AND operation_key GLOB 'creative:r05:*')
       BEGIN SELECT RAISE(ABORT,'creative_financial_scope_locked'); END""",
    """CREATE TRIGGER IF NOT EXISTS creative_r05_task_delete
       BEFORE DELETE ON tasks WHEN EXISTS (SELECT 1 FROM budget_operations
          WHERE task_id=OLD.id AND operation_key GLOB 'creative:r05:*')
       BEGIN SELECT RAISE(ABORT,'creative_financial_scope_locked'); END""",
    """CREATE TRIGGER IF NOT EXISTS creative_r05_task_identity
       BEFORE UPDATE OF id ON tasks WHEN NEW.id IS NOT OLD.id AND EXISTS
         (SELECT 1 FROM budget_operations WHERE task_id=OLD.id AND operation_key GLOB 'creative:r05:*')
       BEGIN SELECT RAISE(ABORT,'creative_financial_scope_locked'); END""",
    """CREATE TRIGGER IF NOT EXISTS creative_r05_objective_delete
       BEFORE DELETE ON objectives WHEN EXISTS (SELECT 1 FROM tasks t JOIN budget_operations b
          ON b.task_id=t.id WHERE t.objective_id=OLD.id AND b.operation_key GLOB 'creative:r05:*')
       BEGIN SELECT RAISE(ABORT,'creative_mission_preserved'); END""",
    """CREATE TRIGGER IF NOT EXISTS creative_r05_objective_identity
       BEFORE UPDATE OF id ON objectives WHEN NEW.id IS NOT OLD.id AND EXISTS
         (SELECT 1 FROM tasks t JOIN budget_operations b ON b.task_id=t.id
          WHERE t.objective_id=OLD.id AND b.operation_key GLOB 'creative:r05:*')
       BEGIN SELECT RAISE(ABORT,'creative_mission_preserved'); END""",
    """CREATE TRIGGER IF NOT EXISTS creative_r05_order_delete
       BEFORE DELETE ON sales WHEN EXISTS (SELECT 1 FROM tasks t JOIN budget_operations b
          ON b.task_id=t.id WHERE t.order_ref=OLD.rowid AND b.operation_key GLOB 'creative:r05:*')
       BEGIN SELECT RAISE(ABORT,'creative_mission_preserved'); END""",
    """CREATE TRIGGER IF NOT EXISTS creative_r05_order_identity
       BEFORE UPDATE ON sales WHEN (NEW.id IS NOT OLD.id OR NEW.rowid IS NOT OLD.rowid) AND EXISTS
         (SELECT 1 FROM tasks t JOIN budget_operations b ON b.task_id=t.id
          WHERE t.order_ref=OLD.rowid AND b.operation_key GLOB 'creative:r05:*')
       BEGIN SELECT RAISE(ABORT,'creative_mission_preserved'); END""",
    """CREATE TRIGGER IF NOT EXISTS creative_r05_receipt_delete
       BEFORE DELETE ON budget_operations WHEN OLD.operation_key GLOB 'creative:r05:*'
       BEGIN SELECT RAISE(ABORT,'creative_receipt_preserved'); END""",
    """CREATE TRIGGER IF NOT EXISTS creative_r05_receipt_identity
       BEFORE UPDATE ON budget_operations WHEN OLD.operation_key GLOB 'creative:r05:*'
         AND (NEW.operation_key IS NOT OLD.operation_key OR NEW.task_id IS NOT OLD.task_id
          OR NEW.agent IS NOT OLD.agent OR NEW.model IS NOT OLD.model
          OR NEW.reserved_usd IS NOT OLD.reserved_usd OR NEW.reservation_id IS NOT OLD.reservation_id
          OR (OLD.state IN ('settled','released') AND NEW.state IS NOT OLD.state))
       BEGIN SELECT RAISE(ABORT,'creative_receipt_preserved'); END""",
)


def install_guards(conn):
    if conn.in_transaction:
        raise Conflict("finance_transaction_open")
    conn.execute("BEGIN IMMEDIATE")
    try:
        for ddl in DDL:
            conn.execute(ddl)
        conn.commit()
    except Exception:
        conn.rollback()
        # Existing conflicting history is never removed or silently repaired.
        raise Conflict("finance_schema_guard_unavailable") from None
