"""Source-aware, request-local comparisons. No snapshot import or environment selection."""
from time import monotonic_ns
from typing import NamedTuple

import current_evidence as current
import evidence_match as matching
import host_policy as policy

_schema = matching.schema
_collect = current.collect
_WINDOW_NS = 30_000_000_000


class Alternative(NamedTuple):
    source: str
    candidate: matching.Candidate


class Detail(NamedTuple):
    source: str
    check_id: str
    target: str
    comparison: str
    evidence: str
    advice: str


class Assessment(NamedTuple):
    number: int
    source: str
    status: str
    comparison: str
    details: tuple[Detail, ...]
    advice: str


class Group(NamedTuple):
    comparison: str
    members: tuple[tuple[int, str], ...]


class Comparison(NamedTuple):
    assessments: tuple[Assessment, ...]
    groups: tuple[Group, ...]
    capture: str
    scope: str


def _require(ok):
    if not ok:
        raise ValueError("invalid comparison input")


def _validate(card, project, alternatives):
    matching._validate_card(card)
    _require(type(project) is str and 3 < len(project) <= 512)
    _require(type(alternatives) is tuple and 1 <= len(alternatives) <= 5)
    wanted = {c.target for c in card.checks if c.id == _schema.PACKAGE}
    seen = set()
    for item in alternatives:
        _require(type(item) is Alternative and type(item.source) is str
                 and item.source in ("manual", "synthetic"))
        c = item.candidate
        _require(type(c) is matching.Candidate and type(c.number) is int
                 and 2 <= c.number <= 6 and c.number not in seen)
        seen.add(c.number)
        _require(type(c.python) is str and (c.python in ("unknown", "unsupported", "missing")
                                          or matching._stable(c.python)))
        matching._packages(c, wanted)


def _validate_capture(snapshot, card):
    # The call boundary supplies provenance. Neither a sequence nor a slot proves it.
    _require(type(snapshot) is current.Collection)
    _require(type(snapshot.sequence) is int and snapshot.sequence > 0)
    c = snapshot.candidate
    _require(type(c) is matching.Candidate and type(c.number) is int and c.number == 1)
    # Shape check only. The original collector already verified the reviewed pair.
    _require(policy.capture_version_allowed(c.python))
    keys = tuple(x.target for x in card.checks if x.id == _schema.PACKAGE)
    matching._packages(c, set(keys))
    _require(tuple(p.package_id for p in c.packages) == keys)
    entry_id = next((x.target for x in card.checks if x.id == _schema.ENTRY), None)
    entry = snapshot.entry
    if entry_id is None:
        _require(entry is None)
    else:
        _require(type(entry) is matching.Entry and type(entry.entry_id) is str
                 and entry.entry_id == entry_id and type(entry.state) is str
                 and entry.state in ("present", "missing", "unknown"))


def _evaluate(card, project, alternatives):
    others = tuple(item.candidate for item in alternatives)
    try:
        _require(current.collect is _collect)
        start = monotonic_ns()
        snapshot = _collect(card, project)
        _validate_capture(snapshot, card)
        report = matching.match(card, (snapshot.candidate, *others), snapshot.entry)
        elapsed = monotonic_ns() - start
        _require(current.collect is _collect and 0 <= elapsed <= _WINDOW_NS)
        return report, "in_call"
    except Exception:
        # Discard the entire observation including the shared project entry.
        unavailable = matching.Candidate(1, "unknown")
        return matching.match(card, (unavailable, *others)), "unverified"


def _label(state, hypothetical):
    if hypothetical:
        return {"READY": "WOULD_FIT", "BLOCKED": "WOULD_CONFLICT",
                "UNKNOWN": "INSUFFICIENT"}[state]
    return "REVIEWABLE" if state == "READY" else state


def _describe(result, source, captured):
    hypothetical = source != "current"
    comparison = _label(result.status, hypothetical)
    status = "UNKNOWN" if hypothetical else comparison
    if hypothetical:
        origin = "手工填报" if source == "manual" else "合成案例"
        advice = origin + "未验证，仅比较假设条件，不证明实际安装或可用。"
    elif not captured:
        advice = "本次采集无法核实、超时或当前解释器未经验证，需重新核对卡片、项目和解释器。"
    else:
        advice = {"REVIEWABLE": "本次限定证据满足，可人工复核，未验证实际运行。",
                  "BLOCKED": "核对本次已知缺项或版本冲突。",
                  "UNKNOWN": "本次证据不足，请核对未知项。"}[status]
    details = []
    for row in result.findings:
        shared = row.check_id == _schema.ENTRY
        origin = ("project" if captured else "unverified") if shared else source
        if origin == "current" and not captured:
            origin = "unverified"
        if hypothetical and not shared:
            step = "仅为假设，须独立核实。" if row.status == "READY" else "核对假设中的条件与缺口。"
        else:
            step = row.advice
        details.append(Detail(origin, row.check_id, row.target, _label(row.status, hypothetical),
                              row.evidence, step))
    return Assessment(result.number, source, status, comparison, tuple(details), advice)


def compare(card, project, alternatives):
    """One synchronous observation plus unverified scenarios. No reusable approval."""
    _validate(card, project, alternatives)
    report, capture = _evaluate(card, project, alternatives)
    sources = ("current", *(a.source for a in alternatives))
    results = tuple(_describe(r, source, capture == "in_call")
                    for r, source in zip(report.results, sources, strict=True))
    # Group only like-for-like conclusions. Preserve source labels and input order.
    tied = {}
    for result in results:
        tied.setdefault(result.comparison, []).append((result.number, result.source))
    groups = tuple(Group(key, tuple(members)) for key, members in tied.items())
    return Comparison(results, groups, capture,
                      "仅编号 1 对应当前采集时段。项目入口为共享事实。其他均为未验证假设。"
                      "不验证运行或传递依赖，不选择环境，结果不能作为后续操作授权。")
