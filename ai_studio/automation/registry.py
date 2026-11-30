"""Closed, versioned registry; no dynamic imports or executable handlers."""
from dataclasses import dataclass
from types import MappingProxyType
import re

@dataclass(frozen=True)
class Field:
    kind: str
    maximum: int = 0
    choices: tuple = ()

    def accepts(self, value):
        if self.kind == "text":
            return type(value) is str and 0 < len(value) <= self.maximum and not any(ord(c) < 32 and c not in "\n\t" for c in value)
        if self.kind == "id":
            return type(value) is str and re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", value) is not None
        if self.kind == "choice":
            return type(value) is str and value in self.choices
        if self.kind == "integer":
            return type(value) is int and 0 <= value <= self.maximum
        return False

@dataclass(frozen=True)
class Block:
    inputs: tuple
    outputs: tuple
    fields: tuple = ()
    permissions: tuple = ()

# Port tuples are (name, type); every input must have exactly one source.
AGENTS = ("pdg", "chef_projet", "finance", "juridique", "rh", "marketing",
          "ventes", "support", "atelier", "developpement", "video", "recherche", "data", "securite")
BLOCKS = MappingProxyType({
    ("trigger.manual", 1): Block((), (("event", "event"),)),
    ("agent.task", 1): Block((("trigger", "event"),), (("result", "document"),),
        (("agent_id", Field("choice", choices=AGENTS)), ("instruction", Field("text", 4000))),
        ("agent.request",)),
    ("logic.condition", 1): Block((("document", "document"),), (("yes", "event"), ("no", "event")),
        (("operator", Field("choice", choices=("contains", "equals"))), ("value", Field("text", 1000)))),
    ("control.approval", 1): Block((("document", "document"),), (("approved", "event"),),
        (("action", Field("choice", choices=("accept_draft",))),), ("approval.request",)),
    ("control.budget", 1): Block((("trigger", "event"),), (("allowed", "event"),),
        (("max_microusd", Field("integer", 1000000000)),), ("budget.check",)),
    ("internal.deliverable", 1): Block((("document", "document"),), (("result", "document"),),
        (("title", Field("text", 200)),), ("deliverable.prepare",)),
    ("internal.notification", 1): Block((("trigger", "event"),), (),
        (("message", Field("text", 1000)),), ("notification.prepare",)),
    ("studio.render", 1): Block((("trigger", "event"),), (("media", "media_ref"),),
        (("project_id", Field("id")),), ("studio.render.request",)),
    ("cloud.generate", 1): Block((("trigger", "event"),), (("media", "media_ref"),),
        (("prompt", Field("text", 4000)), ("model_id", Field("id"))), ("cloud.generate.request",)),
})
