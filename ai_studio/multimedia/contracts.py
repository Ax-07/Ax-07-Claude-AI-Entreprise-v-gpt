"""Provider boundary; no credentials, transport or billing implementation here."""
from dataclasses import dataclass
from enum import Enum
from typing import Protocol


class CloudError(RuntimeError):
    """Stable error code, never a raw provider response."""


class InvalidRequest(CloudError):
    pass


class Conflict(CloudError):
    pass


class PaidDisabled(CloudError):
    pass


class UncertainSubmission(CloudError):
    pass


class DefinitiveRefusal(CloudError):
    pass


class State(str, Enum):
    DRAFT = "draft"
    AWAITING_APPROVAL = "awaiting_approval"
    READY = "ready"
    SUBMITTING = "submitting"
    ACCEPTED = "accepted"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    UNCERTAIN = "uncertain"


@dataclass(frozen=True)
class Request:
    provider: str
    model: str
    mode: str
    prompt: str
    duration: int
    ratio: str
    reference_id: str | None = None
    scenario: str = "success"


@dataclass(frozen=True)
class Quote:
    catalog_version: str
    upper_microusd: int | None
    currency: str = "USD"


@dataclass(frozen=True)
class RemoteStatus:
    state: State
    error_code: str | None = None


class Provider(Protocol):
    def check_connection(self) -> bool: ...
    def list_models(self) -> tuple[str, ...]: ...
    def submit(self, job_id: str, request: Request) -> str: ...
    def status(self, remote_id: str, request: Request, polls: int) -> RemoteStatus: ...


class BudgetPort(Protocol):
    """Future shared R04/R05 adapter; no implementation or fake money ledger."""
    def reserve(self, operation_id: str, upper_microusd: int, approval_id: str) -> str: ...
    def mark_uncertain(self, reservation_id: str) -> None: ...
    def settle(self, reservation_id: str, actual_microusd: int) -> None: ...
    def release(self, reservation_id: str, evidence: str) -> None: ...


class MediaPort(Protocol):
    """Future studio importer; must be idempotent and preserve original bytes."""
    def import_verified(self, generation_id: str, sha256: str, staging_id: str) -> str: ...
