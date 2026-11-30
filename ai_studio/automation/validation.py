"""Strict JSON boundary and deterministic DAG validation."""
import json
import re
from collections import deque
from .registry import BLOCKS

MAX_BYTES = 100000
MAX_EXCHANGE_BYTES = MAX_BYTES + 64  # envelope only; document remains independently bounded
MAX_NODES = 50
MAX_EDGES = 100
MAX_MONEY = 1000000000
class InvalidWorkflow(ValueError):
    pass

def require(ok, message):
    if not ok:
        raise InvalidWorkflow(message)

def fields(obj, names):
    require(type(obj) is dict and set(obj) == set(names.split()), "unexpected or missing fields")

def integer(value, low, high):
    return type(value) is int and low <= value <= high

def identifier(value):
    return type(value) is str and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value) is not None

def string(value, maximum, minimum=0):
    return type(value) is str and minimum <= len(value) <= maximum and not any(
        ord(c) < 32 and c not in "\n\t" or 0xD800 <= ord(c) <= 0xDFFF for c in value)

def _pairs(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result

def _constant(value):
    raise InvalidWorkflow("non-finite number")

def _float(value):
    raise InvalidWorkflow("non-integer number")

def parse(raw, *, max_bytes=MAX_BYTES):
    require(type(raw) is bytes and len(raw) <= max_bytes, "invalid JSON size/type")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_constant, parse_float=_float)
    except (ValueError, RecursionError, UnicodeError) as exc:
        raise InvalidWorkflow("invalid JSON") from exc

def canonical(doc, *, max_bytes=MAX_BYTES):
    try:
        raw = json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, UnicodeError, RecursionError) as exc:
        raise InvalidWorkflow("not canonical JSON") from exc
    require(len(raw) <= max_bytes, "document too large")
    return raw

def validate(doc):
    fields(doc, "schema_version name description autonomy enabled nodes edges budget limits")
    require(integer(doc["schema_version"], 1, 1), "unknown schema")
    require(string(doc["name"], 200, 1) and doc["name"].strip(), "invalid name")
    require(string(doc["description"], 2000), "invalid description")
    require(integer(doc["autonomy"], 1, 4) and doc["enabled"] is False, "activation forbidden")
    budget = doc["budget"]
    fields(budget, "currency max_run_microusd max_day_microusd max_month_microusd max_step_microusd")
    require(budget["currency"] == "USD", "currency")
    require(all(integer(budget[k], 0, MAX_MONEY) for k in budget if k != "currency"), "budget bounds")
    require(budget["max_step_microusd"] <= budget["max_run_microusd"] <= budget["max_day_microusd"] <= budget["max_month_microusd"], "budget hierarchy")
    limits = doc["limits"]
    fields(limits, "max_steps max_iterations max_parallel_steps max_duration_seconds max_retries")
    for k, lo, hi in (("max_steps", 1, 100), ("max_iterations", 0, 0), ("max_parallel_steps", 1, 1),
                       ("max_duration_seconds", 1, 900), ("max_retries", 0, 0)):
        require(integer(limits[k], lo, hi), "execution limit")
    nodes, edges = doc["nodes"], doc["edges"]
    require(type(nodes) is list and 1 <= len(nodes) <= MAX_NODES and len(nodes) <= limits["max_steps"], "node count")
    require(type(edges) is list and len(edges) <= MAX_EDGES, "edge count")
    specs, indegree, children, connected, permissions = {}, {}, {}, set(), set()
    triggers = []
    for node in nodes:
        fields(node, "id type type_version config position")
        nid, kind, version = node["id"], node["type"], node["type_version"]
        require(identifier(nid) and nid not in specs, "duplicate or invalid node id")
        require(type(kind) is str and integer(version, 1, 1), "unknown block version")
        spec = BLOCKS.get((kind, version))
        require(spec is not None, "unknown block")
        config = node["config"]
        require(type(config) is dict and set(config) == {k for k, _ in spec.fields}, "invalid config fields")
        for key, field in spec.fields:
            require(field.accepts(config[key]), "invalid config value")
        position = node["position"]
        fields(position, "x y")
        require(all(integer(position[k], -100000, 100000) for k in position), "invalid position")
        specs[nid], indegree[nid], children[nid] = spec, 0, []
        permissions.update(spec.permissions)
        if kind == "trigger.manual":
            triggers.append(nid)
    require(len(triggers) == 1, "one manual trigger required")
    for edge in edges:
        fields(edge, "from output to input")
        a, b, out, inp = edge["from"], edge["to"], edge["output"], edge["input"]
        require(all(identifier(v) for v in (a, b, out, inp)), "invalid edge identifiers")
        require(a in specs and b in specs and a != b, "invalid edge endpoints")
        outputs, inputs = dict(specs[a].outputs), dict(specs[b].inputs)
        require(out in outputs and inp in inputs and outputs[out] == inputs[inp], "incompatible ports")
        require((b, inp) not in connected, "multiple input sources")
        connected.add((b, inp))
        indegree[b] += 1
        children[a].append(b)
    require(all((nid, port) in connected for nid, spec in specs.items() for port, _ in spec.inputs), "missing required input")
    queue = deque(n for n, d in indegree.items() if d == 0)
    require(list(queue) == triggers, "disconnected roots")
    order = []
    while queue:
        nid = queue.popleft()
        order.append(nid)
        for child in children[nid]:
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)
    require(len(order) == len(nodes), "cycle or unreachable block")
    canonical(doc)
    return tuple(order), tuple(sorted(permissions))
