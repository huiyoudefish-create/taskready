"""Fixed comparison scenarios and display-only text. No probes or environment selection."""
import re

import evidence_sources as sources

match = sources.matching
schema = match.schema
CASES = ((2, "3.11.0", "1.0.0"), (3, "3.14.0", "2.0.0"))


def scenarios(card):
    match._validate_card(card)
    ids = tuple(c.target for c in card.checks if c.id == schema.PACKAGE)
    return tuple(sources.Alternative("synthetic", match.Candidate(
        n, python, tuple(match.Package(n, key, "present", version, ">=3.11") for key in ids)))
        for n, python, version in CASES)


def scope(card, folder, en):
    intro = (["Local folder", folder, "", "Retained card · " + card.name] if en else
             ["本机目录", folder, "", "已保留需求卡 · " + card.name])
    for c in card.checks:
        if c.id == schema.ENTRY:
            intro.append(("Shared entry · " if en else "共同入口 · ") + c.target + ".py")
        else:
            terms = [op + ".".join(map(str, v)) for op, v in zip(("≥ ", "< "), c.bounds) if v]
            intro.append((c.target or "Python") + "   " + "   ".join(terms))
    versions = ", ".join(sources.policy.reviewed_version_labels())
    intro += ["", (f"#1 · Current verified Windows CPython ({versions}) only. Unverified identity stays UNKNOWN."
                   if en else f"编号 1 · 仅已核验的当前 Windows CPython（{versions}）。未经验证的解释器保持 UNKNOWN。"),
              ("Check listed metadata and entry only, if requested." if en else "只核对卡中列出的包元数据和入口（若有）。"),
              ("The project entry is shared. No project execution, installation or network access."
               if en else "入口证据由各项共用。不运行项目、不安装、不联网。"), ""]
    for n, py, version in CASES:
        intro.append(f"#{n} · " + ("Synthetic" if en else "合成案例") + f" · UNKNOWN · Python {py}")
        if any(c.id == schema.PACKAGE for c in card.checks):
            intro.append(("Each listed package" if en else "每个列出的包") +
                         f" {version} · Requires-Python >=3.11")
    intro += ["", ("These invented versions illustrate differences only. No second host or recommendation."
                   if en else "虚构版本只用于比较条件差异，不代表第二个实测环境或版本建议。")]
    return "\n".join(intro)


_LABELS = {
    "REVIEWABLE": ("有限证据可复核", "Limited evidence for review"),
    "BLOCKED": ("已知阻塞", "Blocked"),
    "UNKNOWN": ("证据不足", "Unknown"),
    "WOULD_FIT": ("假设符合", "Would fit"),
    "WOULD_CONFLICT": ("假设冲突", "Would conflict"),
    "INSUFFICIENT": ("假设证据不足", "Insufficient evidence"),
}
_FIXED = {
    "入口存在": "Entry present", "入口缺失": "Entry missing", "入口缺证": "Entry unverified",
    "已确认缺包": "Package missing", "没有该包的存在证据": "Package presence unknown",
}
_FULL = r"[0-9]{1,4}(?:\.[0-9]{1,4}){2}"
_RANGE = rf"(?:>={_FULL}(?:, <{_FULL})?|<{_FULL})"
_CHECK = rf"(?:{_FULL} (?:不满足|满足) |(?:缺失|版本不受支持|版本缺证)，要求 ){_RANGE}"
_SUPPORT = rf"(?:Python {_FULL} (?:不满足|满足) Requires-Python [0-9.,<>=! ]{{1,128}}|Requires-Python (?:缺证|条件不受支持))"


def _fact(text, en):
    if text in _FIXED:
        return _FIXED[text] if en else text
    match._require(type(text) is str and len(text) <= 300
                   and re.fullmatch(_CHECK + rf"(?:。 {_SUPPORT})?", text))
    if en:
        for zh, english in (("不满足", "does not meet"), ("满足", "meets"), ("，要求 ", ", needs "),
                            ("版本不受支持", "Unsupported version"), ("版本缺证", "Version unknown"),
                            ("条件不受支持", "unsupported"), ("缺证", "unknown"), ("缺失", "Missing"),
                            ("。 ", ". ")):
            text = text.replace(zh, english)
    return text


def render(card, result, en):
    """Only display fixed labels, validated facts and numbers. Never echo arbitrary messages."""
    require = match._require
    require(type(result) is sources.Comparison and result.capture in ("in_call", "unverified"))
    require(len(result.assessments) == 3)
    captured = result.capture == "in_call"
    lines = [("Only #1 can be observed. No runtime guarantee or automatic selection." if en else
              "仅编号 1 可实测。不保证实际运行，不自动选择。")]
    if not captured:
        lines.append("Capture unavailable, expired or current interpreter not verified. Check the scope and trusted interpreter." if en else
                     "采集无法核实、已过期或当前解释器未经验证。请核对范围和可信解释器，UNKNOWN 不代表通过。")
    groups = {}
    shared = None
    for n, r in enumerate(result.assessments, 1):
        first = n == 1
        require(type(r) is sources.Assessment and type(r.number) is int and r.number == n)
        require(r.source == ("current" if first else "synthetic"))
        require(r.comparison in (("REVIEWABLE", "BLOCKED", "UNKNOWN") if first else
                                 ("WOULD_FIT", "WOULD_CONFLICT", "INSUFFICIENT")))
        require(r.status == (r.comparison if first else "UNKNOWN"))
        require(captured or not first or r.status == "UNKNOWN")
        groups.setdefault(r.comparison, []).append(n)
        title = (("Current" if en else "当前") if first else
                 ("Synthetic · unverified" if en else "合成案例 · 未验证"))
        lines += ["", f"#{n} · {title} · {r.status} · " + _LABELS[r.comparison][en]]
        states = []
        for check, row in zip(card.checks, r.details, strict=True):
            require(type(row) is sources.Detail and row.check_id == check.id
                    and row.target == (check.target or "Python"))
            require(row.comparison in (("REVIEWABLE", "BLOCKED", "UNKNOWN") if first else
                                       ("WOULD_FIT", "WOULD_CONFLICT", "INSUFFICIENT")))
            states.append(row.comparison)
            if check.id == schema.ENTRY:
                require(row.source == ("project" if captured else "unverified"))
                if first:
                    shared = row.evidence
                    require(shared in ("入口存在", "入口缺失", "入口缺证"))
                    lines.insert(1, ("Shared entry · " if en else "共同入口 · ") +
                                 check.target + ".py · " + _fact(shared, en))
                require(shared == row.evidence)
            else:
                require(row.source == (("current" if captured else "unverified") if first else "synthetic"))
                lines.append(f"{row.target} · {_LABELS[row.comparison][en]} · " + _fact(row.evidence, en))
        order = ("BLOCKED", "UNKNOWN", "REVIEWABLE") if first else (
            "WOULD_CONFLICT", "INSUFFICIENT", "WOULD_FIT")
        require(r.comparison == next(k for k in order if k in states))
    require(len(groups) == len(result.groups))
    lines.append("")
    for (kind, ids), group in zip(groups.items(), result.groups, strict=True):
        require(group == sources.Group(kind, tuple((i, "current" if i == 1 else "synthetic") for i in ids)))
        if len(ids) > 1:
            lines.append(("Tied · " if en else "并列 · ") + _LABELS[kind][en] + " · " +
                         " / ".join(f"#{i}" for i in ids))
    lines.append("Check real requirements separately. Synthetic examples stay UNKNOWN." if en else
                 "请独立核对实际要求。合成案例的真实状态均为 UNKNOWN。")
    return "\n".join(lines)
