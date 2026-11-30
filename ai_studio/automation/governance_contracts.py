"""Future socle-facing contracts only. No live implementation in phase D."""
from dataclasses import dataclass
from typing import Protocol, Literal

@dataclass(frozen=True)
class GuardedRequest:
    workflow_id: str
    version: int
    version_digest: str
    run_id: str
    node_id: str
    operation_key: str
    payload_digest: str
    principal_id: str
    policy_revision: str
    approval_reference: str
    maximum_microusd: int

@dataclass(frozen=True)
class ReservationReceipt:
    reference: str
    state: Literal["reserved","submitting","uncertain","settled","released"]

class SharedGovernancePort(Protocol):
    """Socle owns authenticated identity, approval and the sole real budget ledger.

    reserve_authorized must atomically validate current scope, exact single-use approval
    and all shared/workflow ceilings, or refuse without effect. claim must recheck
    authorization and persist the dispatch boundary before any external transport.
    Uncertain outcomes retain their reservation; settlement and reconciliation use
    the same durable key. No default permissive adapter.
    """
    def reserve_authorized(self, request: GuardedRequest) -> ReservationReceipt: ...
    def claim(self, request: GuardedRequest, reservation: str) -> ReservationReceipt: ...
    def settle(self, request: GuardedRequest, reservation: str, actual_microusd: int) -> ReservationReceipt: ...
    def mark_uncertain(self, request: GuardedRequest, reservation: str) -> ReservationReceipt: ...
    def reconcile(self, request: GuardedRequest, reservation: str,
                  actual_microusd: int | None) -> ReservationReceipt: ...

class DisabledSharedGovernance:
    def reserve_authorized(self, request):
        raise PermissionError("real governance integration disabled")
    def claim(self, request, reservation):
        raise PermissionError("real governance integration disabled")
    def settle(self, request, reservation, actual_microusd):
        raise PermissionError("real governance integration disabled")
    def mark_uncertain(self, request, reservation):
        raise PermissionError("real governance integration disabled")
    def reconcile(self, request, reservation, actual_microusd):
        raise PermissionError("real governance integration disabled")
