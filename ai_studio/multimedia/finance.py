"""E1: dormant R04/R05 bridge. No transport, HTTP route, or provider activation.

Only the common BudgetGuard records money. KV stores immutable quote and consent
metadata, not a balance, reservation, receipt or alternative ledger.
Trusted local integration seam; the authenticated owner route is future work.
"""
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from decimal import Decimal
import hashlib
import hmac
import inspect
import json
from pathlib import Path
import re

from .contracts import Conflict, InvalidRequest, PaidDisabled, Request
from .runway import estimate_runway
from .finance_schema import install_guards
from .recovery_guard import bind_profile, check_binding

PREFIX = "creative:r05:"
ID = re.compile(r"[0-9a-f]{32}\Z")
AGENT = "creative"


def _canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value):
    return hashlib.sha256(_canonical(value).encode("ascii")).hexdigest()


def _usd(micros, *, positive=False):
    if type(micros) is not int or micros < int(positive) or micros > 10**12:
        raise InvalidRequest("invalid_microusd")
    # R05 accepts Decimal via its Decimal(str(value)) conversion.
    return Decimal(micros) / Decimal(1000000)


def _job_id(job_id):
    if type(job_id) is not str or not ID.fullmatch(job_id):
        raise InvalidRequest("invalid_job_id")
    return job_id


@dataclass(frozen=True)
class FinanceQuote:
    job_id: str
    task_id: int
    task_agent: str
    objective_id: int | None
    order_ref: int | None
    request_hash: str
    provider: str
    model: str
    catalog_version: str
    price_checked: str
    upper_microusd: int
    currency: str = "USD"

    @property
    def fingerprint(self):
        return _digest(asdict(self))

    @property
    def operation_key(self):
        return PREFIX + self.job_id


def _common_guard(cfg, db):
    """Refuse the pre-R05 implementation before any financial write."""
    from ai_studio.llm import BudgetGuard
    try:
        if not {"operation_key", "searches"} <= set(inspect.signature(BudgetGuard.reserve_fixed).parameters):
            raise ValueError()
        if not {"searches"} <= set(inspect.signature(BudgetGuard.settle_fixed).parameters):
            raise ValueError()
        if not {"searches"} <= set(inspect.signature(BudgetGuard.reconcile).parameters):
            raise ValueError()
        if not all(callable(getattr(BudgetGuard, name, None)) for name in
                   ("mark_uncertain", "release", "unresolved", "reconcile")):
            raise ValueError()
        if not callable(getattr(db, "adopt_budget_reservations", None)):
            raise ValueError()
        if Path(db.path).resolve() != Path(cfg.db_path).resolve() or db.path == ":memory:":
            raise ValueError()
        maintenance = getattr(db.conn, "_maintenance_handle", None)
        if maintenance is None or maintenance.closed:
            raise ValueError()
        for table, required in (
            ("budget_operations", {"reservation_id","operation_key","state","reserved_usd","actual_usd","cost_id","agent","task_id","model"}),
            ("budget_reservations", {"id","usd","task_id"}),
            ("budget_search_reservations", {"reservation_id","units"}),
            ("kv", {"k","v"})):
            columns = {r[1] for r in db.conn.execute("PRAGMA table_info("+table+")")}
            if not required <= columns:
                raise ValueError()
    except Exception:
        raise PaidDisabled("r05_required") from None
    return BudgetGuard(cfg, db)


class FinanceAdapter:
    """R05 operations only. Never invoke a provider.

    This class is not registered in Creative or any agent. Tests run on disposable
    copies of the real common database schema. An owner-authenticated integration
    and a separately reviewed activation are required before any live use.
    """
    def __init__(self, cfg, db, repository):
        self.guard = _common_guard(cfg, db)
        self.db = db
        self.repo = repository
        self.cfg = cfg
        bind_profile(cfg,db.conn)
        install_guards(db.conn)

    @contextmanager
    def _transaction(self):
        conn = self.db.conn
        if conn.in_transaction:
            raise Conflict("finance_transaction_open")
        conn.execute("BEGIN IMMEDIATE")
        try:
            check_binding(self.cfg,conn)
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise

    def _owner(self, session):
        from ai_studio import auth
        if type(session) is not str or not auth.valid(self.cfg,session):
            raise Conflict("owner_session_required")

    @staticmethod
    def _proof(session, fingerprint):
        return hmac.new(session.encode("utf-8"),("creative-finance-v2:"+fingerprint).encode("ascii"),
                        hashlib.sha256).hexdigest()

    def _current_proof(self, quote, record):
        from ai_studio import auth
        try:
            proof = record.get("owner_proof")
            return type(proof) is str and hmac.compare_digest(proof,self._proof(auth.get_key(self.cfg),quote.fingerprint))
        except (OSError,ValueError,TypeError):
            return False

    def _snapshot(self, job_id, task_id):
        _job_id(job_id)
        if type(task_id) is not int or task_id <= 0:
            raise InvalidRequest("invalid_task")
        row = self.repo.get(job_id)
        if row["state"] not in ("draft","awaiting_approval","ready") or row["upper_microusd"] != 0:
            raise Conflict("job_not_eligible")
        request = Request(**json.loads(row["request_json"]))
        if _digest(asdict(request)) != row["request_hash"]:
            raise Conflict("request_integrity")
        estimate = estimate_runway(request)
        simulation = self.repo.runway_simulation(job_id)
        if (row["catalog_version"] != estimate.version or simulation["price_version"] != estimate.version
                or simulation["estimated_microusd"] != estimate.microusd):
            raise Conflict("stale_quote")
        task = self.db.task(task_id)
        if task is None:
            raise InvalidRequest("invalid_task")
        if task["order_ref"] is not None:
            if self.db.one("SELECT 1 FROM sales WHERE rowid=?", (task["order_ref"],)) is None:
                raise InvalidRequest("invalid_mission")
        elif task["objective_id"] is not None and self.db.one("SELECT 1 FROM objectives WHERE id=?", (task["objective_id"],)) is None:
            raise InvalidRequest("invalid_mission")
        _usd(estimate.microusd, positive=True)
        return FinanceQuote(job_id,task_id,task["agent"],task["objective_id"],task["order_ref"],
                            row["request_hash"],request.provider,request.model,
                            estimate.version,estimate.checked_at,estimate.microusd)

    def _read(self, conn, job_id):
        check_binding(self.cfg,conn)
        row = conn.execute("SELECT v FROM kv WHERE k=?", (PREFIX+_job_id(job_id),)).fetchone()
        if row is None:
            raise Conflict("quote_required")
        try:
            record = json.loads(row[0])
            quote = FinanceQuote(**record["quote"])
            if quote.job_id != job_id or quote.fingerprint != record["fingerprint"] or record["stage"] not in ("prepared","authorized","consumed","revoked"):
                raise ValueError()
        except (ValueError,TypeError,KeyError):
            raise Conflict("quote_integrity") from None
        return record,quote

    def _check(self, conn, job_id, fingerprint):
        record,quote = self._read(conn,job_id)
        if type(fingerprint) is not str or fingerprint != quote.fingerprint:
            raise Conflict("stale_quote")
        return record,quote

    def _used(self, conn, key):
        return conn.execute("SELECT 1 FROM budget_operations WHERE operation_key=? LIMIT 1", (key,)).fetchone() is not None

    def prepare(self, job_id, task_id):
        # A simulation approval is neither a financial quote nor a financial consent.
        with self.repo.operation_lock(), self._transaction() as conn:
            quote = self._snapshot(job_id,task_id)
            if self._used(conn,quote.operation_key):
                raise Conflict("operation_already_used")
            existing = conn.execute("SELECT 1 FROM kv WHERE k=?", (quote.operation_key,)).fetchone()
            if existing:
                record,old = self._read(conn,job_id)
                if old != quote or record["stage"] in ("consumed","revoked"):
                    raise Conflict("immutable_quote")
                return old
            record = {"quote":asdict(quote),"fingerprint":quote.fingerprint,"stage":"prepared"}
            conn.execute("INSERT INTO kv(k,v) VALUES (?,?)", (quote.operation_key,_canonical(record)))
        return quote

    def authorize(self, job_id, fingerprint, *, confirmed=False, session=None):
        """Explicit distinct consent, checked against the actual owner session."""
        self._owner(session)
        if confirmed is not True:
            raise Conflict("financial_confirmation_required")
        with self.repo.operation_lock(), self._transaction() as conn:
            record,quote = self._check(conn,job_id,fingerprint)
            if record["stage"] != "prepared" or self._used(conn,quote.operation_key):
                raise Conflict("operation_already_used")
            if self._snapshot(job_id,quote.task_id) != quote:
                raise Conflict("stale_quote")
            self._owner(session)  # expiration ou rotation pendant l'attente du verrou
            from ai_studio import auth
            record["stage"] = "authorized"
            # La preuve R05 reste stable et vérifiable après reconnexion/arrêt.
            # L'ancien contrat utilisait déjà cette clé lorsque cookie == clé.
            record["owner_proof"] = self._proof(auth.get_key(self.cfg),quote.fingerprint)
            conn.execute("UPDATE kv SET v=? WHERE k=?", (_canonical(record),quote.operation_key))
        return quote

    def revoke(self, job_id, fingerprint, *, confirmed=False, session=None):
        self._owner(session)
        if confirmed is not True:
            raise Conflict("financial_confirmation_required")
        with self.repo.operation_lock(), self._transaction() as conn:
            record,quote = self._check(conn,job_id,fingerprint)
            if record["stage"] not in ("prepared","authorized") or self._used(conn,quote.operation_key):
                raise Conflict("operation_already_used")
            self._owner(session)
            record["stage"] = "revoked"
            record.pop("owner_proof",None)
            conn.execute("UPDATE kv SET v=? WHERE k=?", (_canonical(record),quote.operation_key))

    def reserve(self, job_id, fingerprint):
        with self.repo.operation_lock():
            return self._reserve_locked(job_id,fingerprint)

    def _reserve_locked(self, job_id, fingerprint):
        """Consume consent before R05 reservation; ambiguous crash never replays.

        Two commits deliberately fail closed: if the process dies between consuming
        consent and reserving, the operation stays consumed, even without a receipt.
        R05 itself atomically reserves money and writes its receipt/usage rows.
        """
        with self._transaction() as conn:
            record,quote = self._check(conn,job_id,fingerprint)
            if record["stage"] != "authorized" or not self._current_proof(quote,record) or self._used(conn,quote.operation_key):
                raise Conflict("financial_authorization_unavailable")
            if self._snapshot(job_id,quote.task_id) != quote:
                raise Conflict("stale_quote")
            record["stage"] = "consumed"
            conn.execute("UPDATE kv SET v=? WHERE k=?", (_canonical(record),quote.operation_key))
        # No retry, even for a refusal or exception before a reservation exists.
        return self.guard.reserve_fixed(AGENT,quote.task_id,quote.provider+"/"+quote.model,
                                        _usd(quote.upper_microusd,positive=True),
                                        operation_key=quote.operation_key,searches=0)

    def _receipt(self, job_id, fingerprint):
        record,quote = self._check(self.db.conn,job_id,fingerprint)
        if record["stage"] != "consumed":
            raise Conflict("reservation_required")
        rows = self.db.q("SELECT * FROM budget_operations WHERE operation_key=?", (quote.operation_key,))
        if len(rows) != 1:
            raise Conflict("reservation_missing_or_ambiguous")
        row = rows[0]
        if (row["agent"],row["task_id"],row["model"],Decimal(str(row["reserved_usd"]))) != (
                AGENT,quote.task_id,quote.provider+"/"+quote.model,_usd(quote.upper_microusd)):
            raise Conflict("receipt_identity")
        return row,quote

    def view(self, job_id, *, session=None):
        self._owner(session)
        record,quote = self._read(self.db.conn,job_id)
        return quote,self.status(job_id,quote.fingerprint)

    def status(self, job_id, fingerprint):
        record,quote = self._check(self.db.conn,job_id,fingerprint)
        rows = self.db.q("SELECT reservation_id FROM budget_operations WHERE operation_key=?", (quote.operation_key,))
        if not rows:
            return {"consent":record["stage"],"financial_state":None}
        row,_ = self._receipt(job_id,fingerprint)
        return {"consent":record["stage"],"financial_state":row["state"],"reservation_id":row["reservation_id"]}

    def mark_uncertain(self, job_id, fingerprint):
        row,_ = self._receipt(job_id,fingerprint)
        if row["state"] == "uncertain":
            return
        if row["state"] != "active":
            raise Conflict("operation_already_finished")
        self.guard.mark_uncertain(row["reservation_id"])
        if self.status(job_id,fingerprint)["financial_state"] != "uncertain":
            raise Conflict("local_reservation_required")

    def settle(self, job_id, fingerprint, actual_microusd):
        amount = _usd(actual_microusd)
        row,quote = self._receipt(job_id,fingerprint)
        return self.guard.settle_fixed(row["reservation_id"],AGENT,quote.task_id,
                                       quote.provider+"/"+quote.model,amount,searches=0)

    def release(self, job_id, fingerprint, *, confirmed_refusal=False):
        if confirmed_refusal is not True:
            raise Conflict("confirmed_refusal_required")
        row,_ = self._receipt(job_id,fingerprint)
        self.guard.release(row["reservation_id"])

    def reconcile(self, job_id, fingerprint, actual_microusd, *, invoice_checked=False, session=None):
        self._owner(session)
        if invoice_checked is not True:
            raise Conflict("invoice_confirmation_required")
        amount = _usd(actual_microusd)
        row,_ = self._receipt(job_id,fingerprint)
        return self.guard.reconcile(row["reservation_id"],amount,searches=0)
