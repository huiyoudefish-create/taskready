"""Plan evidence requirements only. No observation, result import or authorization."""
from typing import NamedTuple

import task_delta
import task_v2 as schema


class Reference(NamedTuple):
    check_id: str
    target: str
    source: str
    scope: str = "unknown"
    freshness: str = "unknown"
    comparability: str = "unknown"


class Context(NamedTuple):
    source: str
    use: str
    caveats: tuple[str, ...]


class Request(NamedTuple):
    check_id: str
    target: str
    bounds: schema.Bounds | None
    reason: str
    relation: str | None
    required_source: str
    required_fields: tuple[str, ...]
    references: tuple[Context, ...]
    observation: str
    status: str


class Checklist(NamedTuple):
    requests: tuple[Request, ...]
    status: str


_SOURCES = ("history", "manual", "synthetic")
_REASONS = {
    "ADDED": "VERIFY_ADDED",
    "CHANGED": "RECHECK_CHANGED",
    "UNCHANGED": "RECHECK_SCOPE_AND_FRESHNESS",
}
_COMMON = ("task.scope", "observation.freshness")
_REQUIRED = {
    schema.PYTHON: ("selected_python", ("python.identity", "python.releaselevel", "python.version")),
    schema.ENTRY: ("selected_project", ("project.identity", "entry.present", "entry.regular_single_link")),
    schema.PACKAGE: ("selected_python_metadata", ("python.identity", "distribution.present",
                                                  "distribution.version", "distribution.requires_python")),
}
_FLAGS = (
    {"same": None, "different": "OTHER_SCOPE", "unknown": "SCOPE_UNKNOWN"},
    {"recent": None, "expired": "EXPIRED", "unknown": "FRESHNESS_UNKNOWN"},
    {"comparable": None, "incomparable": "INCOMPARABLE", "unknown": "COMPARABILITY_UNKNOWN"},
)


def _require(ok):
    if not ok:
        raise ValueError("invalid checklist reference")


def _references(rows, references):
    _require(type(references) is tuple and len(references) <= schema.MAX_CHECKS * len(_SOURCES))
    old = {(r.check_id, r.target) for r in rows if r.operation != "ADDED"}
    new = {(r.check_id, r.target) for r in rows if r.operation != "REMOVED"}
    indexed = {}
    for ref in references:
        _require(type(ref) is Reference and len(ref) == len(Reference._fields))
        _require(all(type(field) is str and len(field) <= 32 for field in ref))
        _require(ref.source in _SOURCES)
        key = ref.check_id, ref.target
        _require(key in (old if ref.source == "history" else new))
        slot = indexed.setdefault(key, {})
        _require(ref.source not in slot)
        flags = []
        for field, options in zip((ref.scope, ref.freshness, ref.comparability), _FLAGS, strict=True):
            _require(field in options)
            if options[field]:
                flags.append(options[field])
        slot[ref.source] = Context(ref.source, "REFERENCE_ONLY", tuple(flags))
    return indexed


def plan(old: schema.Card, new: schema.Card, references: tuple[Reference, ...] = ()) -> Checklist:
    """One pending request per new condition, regardless of historical claims."""
    rows = task_delta.compare(old, new).rows
    indexed = _references(rows, references)
    requests = []
    for row in rows:
        if row.operation == "REMOVED":
            continue
        available = indexed.get((row.check_id, row.target), {})
        notes = tuple(available[k] for k in _SOURCES if k in available)
        source, fields = _REQUIRED[row.check_id]
        requests.append(Request(row.check_id, row.target, row.new, _REASONS[row.operation],
                                row.relation, source, _COMMON + fields, notes, "UNOBSERVED", "PENDING"))
    return Checklist(tuple(requests), "PENDING")
