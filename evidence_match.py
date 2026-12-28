"""Pure comparison of synthetic, candidate-local evidence. Never selects an environment."""
import json
import re
from typing import NamedTuple

import compatibility as compat
import task_v2 as schema


class Package(NamedTuple):
    owner: int
    package_id: str
    state: str
    version: str | None = None
    requires_python: str | None = None


class Candidate(NamedTuple):
    number: int
    python: str
    packages: tuple[Package, ...] = ()


class Entry(NamedTuple):
    entry_id: str
    state: str


class Finding(NamedTuple):
    check_id: str
    target: str
    status: str
    evidence: str
    advice: str


class Result(NamedTuple):
    number: int
    status: str
    findings: tuple[Finding, ...]


class Group(NamedTuple):
    status: str
    numbers: tuple[int, ...]
    advice: str


class Report(NamedTuple):
    results: tuple[Result, ...]
    groups: tuple[Group, ...]
    scope: str


_STATES = ("present", "missing", "unknown")
_ADVICE = (
    ("READY", "所列证据满足。实际运行能力仍需另验。"),
    ("UNKNOWN", "先补齐未确认的证据，再比较候选。"),
    ("BLOCKED", "核对缺项和冲突。不要用其他候选的包补足。"),
)
# Also admit well-bounded unsupported numeric forms, never free-form metadata.
_TERM = re.compile(rf"(?:>=|<=|==|!=|>|<|~=) *{compat.SHORT}(?:\.\*)?")


def _require(ok):
    if not ok:
        raise ValueError("invalid match input")


def _validate_card(card):
    # NamedTuple constructors alone do not establish parser provenance.
    _require(type(card) is schema.Card and type(card.name) is str and len(card.name) <= 32)
    _require(type(card.checks) is tuple and 1 <= len(card.checks) <= schema.MAX_CHECKS)
    checks = []
    for c in card.checks:
        _require(type(c) is schema.Check and type(c.id) is str)
        params = {}
        if c.id == schema.ENTRY:
            _require(c.bounds is None and type(c.target) is str and c.target in schema.FILES)
            params["entryId"] = c.target
        else:
            if c.id == schema.PACKAGE:
                _require(type(c.target) is str and len(c.target) <= 16 and c.target in schema.ENTRIES)
                params["packageId"] = c.target
            else:
                _require(c.id == schema.PYTHON and c.target is None)
            _require(type(c.bounds) is schema.Bounds)
            for key, v in zip(("minimum", "before"), c.bounds, strict=True):
                if v is not None:
                    _require(type(v) is tuple and len(v) == 3)
                    _require(all(type(x) is int and 0 <= x <= 9999 for x in v))
                    params[key] = ".".join(map(str, v))
        checks.append({"id": c.id, "params": params})
    doc = {"schemaVersion": 2, "name": card.name, "checks": checks}
    _require(schema.parse(json.dumps(doc, ensure_ascii=True).encode()) == card)


def _stable(v):
    return type(v) is str and len(v) <= 14 and compat.stable(v)


def _packages(candidate, wanted):
    items = candidate.packages
    _require(type(items) is tuple and len(items) <= len(wanted))
    facts = {}
    for p in items:
        _require(type(p) is Package and type(p.owner) is int and p.owner == candidate.number)
        key = p.package_id
        _require(type(key) is str and len(key) <= 16 and key in wanted and key not in facts)
        _require(type(p.state) is str and p.state in _STATES)
        if p.state != "present":
            _require(p.version is None and p.requires_python is None)
        if p.version is not None:
            _require(type(p.version) is str and (p.version == "unsupported" or _stable(p.version)))
        rule = p.requires_python
        if rule is not None:
            _require(type(rule) is str and 0 < len(rule) <= 128)
            if rule != "unsupported":
                terms = rule.split(",")
                _require(len(terms) <= 8 and all(_TERM.fullmatch(t.strip(" ")) for t in terms))
        facts[key] = p
    return facts


def _version(v):
    return ".".join(map(str, v))


def _range(bounds, actual):
    terms = tuple((op, end) for op, end in zip((">=", "<"), bounds, strict=True) if end is not None)
    expected = ", ".join(op + _version(end) for op, end in terms)
    if actual == "missing":
        return "BLOCKED", "缺失，要求 " + expected
    if not _stable(actual):
        return "UNKNOWN", ("版本不受支持" if actual == "unsupported" else "版本缺证") + "，要求 " + expected
    ok = compat.fits(actual, terms)
    return ("READY" if ok else "BLOCKED"), actual + (" 满足 " if ok else " 不满足 ") + expected


def _status(statuses):
    if "BLOCKED" in statuses:
        return "BLOCKED"
    return "UNKNOWN" if "UNKNOWN" in statuses else "READY"


def _package(check, p, python):
    if p is None or p.state == "unknown":
        return "UNKNOWN", "没有该包的存在证据", "核对本候选中的发行包元数据。"
    if p.state == "missing":
        return "BLOCKED", "已确认缺包", "核对本候选是否包含所需发行包。"
    status, detail = _range(check.bounds, p.version)
    rule = p.requires_python
    conditions = compat.rules(rule)
    if not conditions:
        reason = "缺证" if rule is None else "条件不受支持"
        support, note = "UNKNOWN", "Requires-Python " + reason
    elif not _stable(python):
        support, note = "UNKNOWN", "Requires-Python " + rule + "，无可比 Python 版本"
    else:
        fits = compat.fits(python, conditions)
        support = "READY" if fits else "BLOCKED"
        note = "Python " + python + (" 满足 " if fits else " 不满足 ") + "Requires-Python " + rule
    return (_status((status, support)), detail + "。 " + note,
            "核对本候选的包版本和 Requires-Python。")


def _assess(card, candidate, entry, wanted):
    facts = _packages(candidate, wanted)
    rows = []
    for check in card.checks:
        if check.id == schema.PYTHON:
            status, evidence = _range(check.bounds, candidate.python)
            step = "核对本候选的稳定 Python 版本。"
        elif check.id == schema.ENTRY:
            state = entry.state if entry else "unknown"
            status, evidence = {"present": ("READY", "入口存在"), "missing": ("BLOCKED", "入口缺失"),
                                "unknown": ("UNKNOWN", "入口缺证")}[state]
            step = "核对项目入口文件。"
        else:
            status, evidence, step = _package(check, facts.get(check.target), candidate.python)
        rows.append(Finding(check.id, check.target or "Python", status, evidence,
                            "—" if status == "READY" else step))
    return Result(candidate.number, _status(tuple(row.status for row in rows)), tuple(rows))


def match(card, candidates, entry=None):
    """Return ordered results and tied groups. Invalid batches fail as a whole."""
    _validate_card(card)
    _require(type(candidates) is tuple and 2 <= len(candidates) <= 6)
    wanted = {c.target for c in card.checks if c.id == schema.PACKAGE}
    if entry is not None:
        _require(type(entry) is Entry and type(entry.entry_id) is str)
        _require(any(c.id == schema.ENTRY and entry.entry_id == c.target for c in card.checks))
        _require(type(entry.state) is str and entry.state in _STATES)
    seen = set()
    results = []
    for c in candidates:
        _require(type(c) is Candidate and type(c.number) is int and 1 <= c.number <= 6)
        _require(c.number not in seen)
        seen.add(c.number)
        _require(type(c.python) is str and (c.python in ("missing", "unknown", "unsupported")
                                          or _stable(c.python)))
        results.append(_assess(card, c, entry, wanted))
    groups = tuple(Group(state, tuple(r.number for r in results if r.status == state), advice)
                   for state, advice in _ADVICE if any(r.status == state for r in results))
    return Report(tuple(results), groups, "仅比较合成证据，不验证运行能力、传递依赖或真实环境。")
