"""Provisional integration contracts; no concrete adapters or dispatch in B."""
from dataclasses import dataclass
from typing import Protocol, Literal

@dataclass(frozen=True)
class Operation:
    workflow_id: str
    version: int
    run_id: str
    step_id: str
    operation_key: str
    payload_digest: str

@dataclass(frozen=True)
class Receipt:
    reference: str
    state: Literal["pending", "running", "succeeded", "failed", "uncertain", "cancelled"]

class TaskPort(Protocol):
    def request(self, operation: Operation, agent_id: str, instruction: str) -> Receipt: ...
    def status(self, reference: str) -> Receipt: ...

class AuthorizationPort(Protocol):
    def permits(self, operation: Operation, capability: str) -> bool: ...

class BudgetPort(Protocol):
    def reserve(self, operation: Operation, maximum_microusd: int) -> str: ...
    def reconcile(self, reference: str, actual_microusd: int | None) -> None: ...

class ApprovalPort(Protocol):
    def request(self, operation: Operation) -> Receipt: ...
    def status(self, reference: str) -> Receipt: ...

class RenderPort(Protocol):
    def request(self, operation: Operation, project_id: str) -> Receipt: ...
    def status(self, reference: str) -> Receipt: ...

class GenerationPort(Protocol):
    def request(self, operation: Operation, model_id: str, prompt: str) -> Receipt: ...
    def status(self, reference: str) -> Receipt: ...

class DenyAllAuthorization:
    def permits(self, operation: Operation, capability: str) -> bool:
        return False
