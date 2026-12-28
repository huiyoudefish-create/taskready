"""Bilingual, local-only views of validated v2 requirements. No file or probe access."""
import task_checklist
import task_delta

_LABEL = {
    "ADDED": ("新增", "Added"),
    "REMOVED": ("移除", "Removed"),
    "UNCHANGED": ("不变", "Unchanged"),
    "CHANGED": ("变更", "Changed"),
    "EQUAL": ("范围同等", "Equivalent"),
    "STRICTER": ("更严", "Stricter"),
    "WIDER": ("更宽", "Wider"),
    "OVERLAP": ("相交但互不包含", "Overlap without containment"),
    "DISJOINT": ("互斥", "Disjoint"),
    "VERIFY_ADDED": ("新增条件，需核实", "Verify the new condition"),
    "RECHECK_CHANGED": ("条件改变，须重核", "Recheck the changed condition"),
    "RECHECK_SCOPE_AND_FRESHNESS": ("条件不变，仍须核对新范围及时效",
                                    "Unchanged. Recheck scope and freshness"),
    "selected_python": ("待核解释器", "Interpreter to verify"),
    "selected_project": ("待核项目", "Project to verify"),
    "selected_python_metadata": ("待核解释器的包元数据", "Package metadata for that interpreter"),
    "task.scope": ("任务范围", "task scope"),
    "observation.freshness": ("观察时效", "freshness"),
    "python.identity": ("解释器身份", "interpreter identity"),
    "python.releaselevel": ("稳定发布标记", "stable release marker"),
    "python.version": ("Python 版本", "Python version"),
    "project.identity": ("项目身份", "project identity"),
    "entry.present": ("入口存在", "entry present"),
    "entry.regular_single_link": ("普通单链接文件", "regular single-link file"),
    "distribution.present": ("发行包存在", "distribution present"),
    "distribution.version": ("发行包版本", "distribution version"),
    "distribution.requires_python": ("Requires-Python", "Requires-Python"),
}


def _condition(bounds, en):
    if bounds is None:
        return "Present" if en else "需存在"
    return "   ".join(op + ".".join(map(str, value))
                      for op, value in zip(("≥ ", "< "), bounds, strict=True) if value is not None)


def _reason(key, relation, en):
    return _LABEL[key][en] + (" · " + _LABEL[relation][en] if relation else "")


def preview(old, new, en):
    delta = task_delta.compare(old, new)
    lines = ["Old (retained) → New (preview only)" if en else "旧卡（已保留）→ 新卡（仅预览）",
             "Names and order are ignored. No card will be replaced." if en else
             "不比较名称和顺序。不会替换已保留的卡片。"]
    if not delta.changes:
        lines.append("No condition changes. Evidence still needs review." if en else
                     "条件没有变化，仍需复核证据。")
    for row in delta.rows:
        before = "—" if row.operation == "ADDED" else _condition(row.old, en)
        after = "—" if row.operation == "REMOVED" else _condition(row.new, en)
        lines += ["", f"{row.check_id} / {row.target} · " + _reason(row.operation, row.relation, en),
                  (f"Old  {before}    →    New  {after}" if en else f"旧  {before}    →    新  {after}")]
    return "\n".join(lines)


def checklist(old, new, en):
    plan = task_checklist.plan(old, new)
    lines = ["New card only. No evidence collected." if en else "仅列新卡所需证据，尚未采集。",
             "PENDING · UNOBSERVED"]
    for item in plan.requests:
        if item.status != "PENDING" or item.observation != "UNOBSERVED" or item.references:
            raise ValueError("unexpected checklist state")
        fields = (" · " if en else "、").join(_LABEL[k][en] for k in item.required_fields)
        lines += ["", f"{item.check_id} / {item.target} · " + _condition(item.bounds, en),
                  _reason(item.reason, item.relation, en),
                  _LABEL[item.required_source][en] + " · " + fields]
    return "\n".join(lines)
