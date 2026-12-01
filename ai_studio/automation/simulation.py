"""Pure deterministic fixtures. No transport, filesystem, agents, billing or callbacks."""
import hashlib
from .validation import canonical, require
from .registry import BLOCKS

def _media(node):
    return "simulated:" + hashlib.sha256(canonical(node)).hexdigest()

def validate_output(node, output):
    spec = BLOCKS[(node["type"], node["type_version"])]
    ports = dict(spec.outputs)
    require(type(output) is dict and set(output) <= set(ports), "unexpected simulated output")
    kind = node["type"]
    if kind == "logic.condition":
        require(set(output) in ({"yes"}, {"no"}), "invalid branch output")
    elif kind == "control.approval":
        require(set(output) in (set(), {"approved"}), "invalid approval fixture")
    else:
        require(set(output) == set(ports), "missing simulated output")
    for port, value in output.items():
        typ = ports[port]
        require((typ == "event" and value is True)
                or (typ == "document" and type(value) is str and len(value) <= 20000)
                or (typ == "media_ref" and value == _media(node)), "invalid simulated port value")
    return output

def simulate(node, inputs, fixture_approval):
    kind, cfg = node["type"], node["config"]
    if kind == "trigger.manual":
        result = {"event": True}
    elif kind == "agent.task":
        result = {"result": "SIMULATION: " + cfg["instruction"]}
    elif kind == "logic.condition":
        text = inputs["document"]
        matched = cfg["value"] in text if cfg["operator"] == "contains" else text == cfg["value"]
        result = {"yes" if matched else "no": True}
    elif kind == "control.approval":
        # Explicit test fixture only, never a genuine approval or grant.
        result = {"approved": True} if fixture_approval is True else {}
    elif kind == "control.budget":
        # All simulated operations cost zero; no ledger or reservation.
        result = {"allowed": True}
    elif kind == "internal.deliverable":
        result = {"result": cfg["title"] + "\n" + inputs["document"]}
    elif kind == "internal.notification":
        result = {}
    elif kind in ("studio.render", "cloud.generate"):
        result = {"media": _media(node)}
    else:
        raise PermissionError("unknown simulation block")
    return validate_output(node, result)
