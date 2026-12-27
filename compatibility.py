"""Limited stable-version comparisons. No discovery or execution here."""
import math
import re
import tomllib

NUM = r"(?:0|[1-9][0-9]{0,3})"
FULL = rf"{NUM}\.{NUM}\.{NUM}"
SHORT = rf"{NUM}(?:\.{NUM}){{0,2}}"
UNKNOWN = "UNKNOWN"


def stable(value):
    return isinstance(value, str) and bool(re.fullmatch(FULL, value))


def parts(value):
    nums = tuple(map(int, value.split(".")))
    return nums + (0,) * (3 - len(nums))


def rules(value, node=False):
    """Return a conjunction or None. Never salvage a partial expression."""
    if not isinstance(value, str) or len(value) > 128 or not value.isascii():
        return None
    value = value.strip(" \t")
    if node and re.fullmatch(rf"[\^~]{FULL}", value):
        start = parts(value[1:])
        i = 1 if value[0] == "~" else next((i for i, v in enumerate(start) if v), 2)
        end = start[:i] + (start[i] + 1,) + (0,) * (2 - i)
        return [(">=", start), ("<", end)]
    if node and stable(value):
        return [("==", parts(value))]
    terms = re.split(r"[ \t]+", value) if node else value.split(",")
    if not 1 <= len(terms) <= 8:
        return None
    result = []
    for term in terms:
        match = re.fullmatch(rf"(>=|<=|>|<|==|!=)[ \t]*({SHORT})", term.strip(" \t"))
        if not match:
            return None
        op, version = match.groups()
        # npm > and <= with partial versions have special rounding semantics.
        if node and op in ("==", "!="):
            return None
        bound = parts(version)
        if node and op in (">", "<=") and not stable(version):
            i = version.count(".")
            bound = bound[:i] + (bound[i] + 1,) + (0,) * (2 - i)
            op = ">=" if op == ">" else "<"
        result.append((op, bound))
    return result


def fits(version, conditions):
    if not conditions or not stable(version):
        return None
    v = parts(version)
    return all({"==": v == n, "!=": v != n, ">=": v >= n, "<=": v <= n,
                ">": v > n, "<": v < n}[op] for op, n in conditions)


def validate_tree(data):
    stack = [data]
    while stack:
        item = stack.pop()
        if isinstance(item, float) and not math.isfinite(item):
            raise ValueError
        if isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)


def python_project(data):
    document = tomllib.loads(data.decode("utf-8"))
    validate_tree(document)
    project = document.get("project", {})
    if not isinstance(project, dict) or not isinstance(project.get("dynamic", []), list):
        raise ValueError
    if not all(isinstance(k, str) for k in project.get("dynamic", [])):
        raise ValueError
    return project


def pytest_spec(project):
    dependencies = project.get("dependencies", [])
    if not isinstance(dependencies, list) or not all(isinstance(d, str) for d in dependencies):
        return None
    found = []
    for item in dependencies:
        match = re.fullmatch(r"[ \t]*pytest(?![a-z0-9._-])(.*)", item, re.I | re.ASCII | re.S)
        if match:
            found.append(match[1].strip(" \t"))
    return found[0] if len(found) == 1 and "dependencies" not in project.get("dynamic", []) else None


# Only an unambiguous direct requirement, optionally in one named extras group.
DIST_TASKS = {
    "android-appium": ("appium", "Appium-Python-Client", "android"),
    "python-flask": ("flask", "Flask", None),
    "windows-pyinstaller": ("pyinstaller", "PyInstaller", "build"),
}


def direct_rule(project, package, group):
    dynamic = project.get("dynamic", [])
    if "dependencies" in dynamic or group and "optional-dependencies" in dynamic:
        return None
    lists = [project.get("dependencies", [])]
    if group:
        extras = project.get("optional-dependencies", {})
        if not isinstance(extras, dict):
            return None
        matches = [value for k, value in extras.items() if k.lower() == group]
        if len(matches) > 1:
            return None
        lists.extend(matches)
    found = []
    for entries in lists:
        if not isinstance(entries, list):
            return None
        for item in entries:
            if not isinstance(item, str):
                return None
            match = re.fullmatch(r"[ \t]*([A-Za-z0-9][A-Za-z0-9._-]*)(.*)", item, re.S)
            if not match:
                return None
            if re.sub("[-_.]+", "-", match[1].lower()) == package.lower():
                found.append(match[2].strip(" \t"))
    return found[0] if len(found) == 1 else None


def component_names(config):
    if config["task"] == "node-frontend":
        return set(config["dependencies"])
    return {"pytest" if "distribution" in config else "tcl"}


def catalog(data, config):
    """Validate structure before any subprocess. No arbitrary source text."""
    def demand(ok):
        if not ok:
            raise ValueError

    demand(data.keys() == {"task", "candidates"} and data["task"] == config["task"])
    rows = data["candidates"]
    demand(type(rows) is list and len(rows) <= 32)
    names = component_names(config)
    node = "node" in config
    seen = set()
    for row in rows:
        demand(type(row) is dict and row.keys() == {"source", "tool", "version", "components"})
        label = row["source"]
        demand(isinstance(label, str) and re.fullmatch(r"(?:sample|local|vendor)-[0-9]{1,3}", label))
        demand(label not in seen)
        seen.add(label)
        demand(row["tool"] == ("node" if node else "python") and stable(row["version"]))
        components = row["components"]
        demand(type(components) is dict and components.keys() <= names)
        for component in components.values():
            demand(type(component) is dict and component.keys() == {"version", "requires"})
            demand(stable(component["version"]))
            expr = component["requires"]
            demand(isinstance(expr, str) and re.fullmatch(r"[0-9.,<>=!~^*| \-]{0,128}", expr))
    return rows


def suggest(config, rows, tool_version, installed, project_rule, constraints, installed_rule):
    node = "node" in config
    tool = "node" if node else "python"
    names = component_names(config)
    minimum = tuple(config[tool]) + (0,)
    options = []
    rejected = []
    counts = {"incomplete": 0, "excluded": 0}
    for row in rows:
        v = row["version"]
        components = row["components"]
        checks = [
            ("实际工具版本", True if stable(tool_version) else None),
            ("任务最低版本", parts(v) >= minimum),
            ("项目工具约束", fits(v, project_rule)),
            ("组件不完整", True if components.keys() == names else None),
        ]
        if not node and installed != "missing" and not stable(installed):
            checks.append(("实际组件版本未知", None))
        if "distribution" in config and installed != "missing" and not installed_rule:
            checks.append(("已装 pytest 的 Python 条件未知", None))
        keep = 0
        for name, component in components.items():
            cv = component["version"]
            checks.append((name + " 对工具的要求", fits(v, rules(component["requires"], node))))
            if node or name == "pytest":
                checks.append((name + " 项目版本要求", fits(cv, constraints.get(name))))
            if not node and cv == installed:
                keep += 1
                if name == "pytest":
                    checks.append(("已装 pytest 的 Python 条件", fits(v, installed_rule)))
        conflicts = [label for label, ok in checks if ok is False]
        unknown = [label for label, ok in checks if ok is None]
        if conflicts or unknown:
            counts["excluded" if conflicts else "incomplete"] += 1
            rejected.append(dict(source=row["source"], conflicts=conflicts, unknown=unknown))
        else:
            options.append(dict(source=row["source"], tool=tool, version=v,
                                components=components, keep_tool=v == tool_version,
                                kept_components=keep))
    options.sort(key=lambda x: (not x["keep_tool"], -x["kept_components"]))
    return dict(status="PASS" if options else UNKNOWN, matches=options, rejected=rejected, **counts,
                evidence="清单声明兼容，仅供人工核对，未验证安装" if options else "候选不足，无法确认兼容")


def analyze(config, root, read_bytes, package, actual, extra, metadata, rows, add):
    node = "node" in config
    current = ".".join(map(str, actual)) if actual else None
    constraints = {}
    installed_rule = None

    def compare(key, source, version, expression, reason):
        parsed = rules(expression, node)
        ok = fits(version, parsed)
        observed = version if stable(version) else "未知"
        condition = expression.strip() if parsed else reason
        status = UNKNOWN if ok is None else "PASS" if ok else "BLOCKED"
        add(key, source, status, f"实际 {observed}，要求 {condition}",
            "无需处理" if ok else "手工核对声明和实际版本" if ok is None else "手动选择满足约束的版本")
        return parsed

    if node:
        engine = (package or {}).get("engines", {}).get("node")
        project_rule = compare("engine", "package.json engines.node", current, engine,
                               "清单或 node 声明缺失、无效或不支持")
        for dep in config["dependencies"]:
            values = [package[k][dep] for k in ("dependencies", "devDependencies")
                      if package and dep in package.get(k, {})]
            constraints[dep] = rules(values[0], True) if len(values) == 1 else None
    else:
        project = {}
        reason = "未声明、类型错误或表达式不支持"
        try:
            project = python_project(read_bytes(root / "pyproject.toml"))
        except FileNotFoundError:
            reason = "缺少 pyproject.toml"
        except (ValueError, OSError, RecursionError, OverflowError):
            reason = "pyproject.toml 不安全、超限或格式无效"
        project_rule = compare("project.python", "pyproject.toml project.requires-python",
                               current, None if "requires-python" in project.get("dynamic", []) else
                               project.get("requires-python"), reason)
        if config["task"] in DIST_TASKS:
            key, package_name, group = DIST_TASKS[config["task"]]
            compare("project." + key, "pyproject.toml " + package_name, extra,
                    direct_rule(project, package_name, group), "缺少唯一可判定的版本声明")
            compare(key + ".python", package_name + " Requires-Python", current,
                    metadata, "发行包元数据缺失、无效或语法不支持")
        elif "distribution" in config:
            if project.get("dependencies") == [] and "dependencies" not in project.get("dynamic", []):
                # An empty runtime list says nothing about the test runner's version.
                constraints["pytest"] = None
                add("project.pytest", "pytest 测试工具版本", UNKNOWN,
                    "project.dependencies 为空，无法从这里确定测试需要哪个 pytest 版本",
                    "请查测试说明或向维护者确认版本，无需为此改动运行依赖")
            else:
                constraints["pytest"] = compare("project.pytest", "project.dependencies pytest", extra,
                                                pytest_spec(project), "缺少唯一可判定的 pytest 直接声明")
            installed_rule = compare("pytest.python", "已装 pytest Requires-Python", current,
                                     metadata, "发行包元数据缺失、无效或语法不支持")
    if rows is not None:
        advice = suggest(config, rows, current, extra, project_rule, constraints, installed_rule)
        add("catalog", "离线候选", advice["status"], advice["evidence"],
            "请手工核对清单来源和条件" if advice["matches"] else "补充可验证的项目约束和候选组合")
        return advice


# T3-A is a projection of one check. No input files, subprocesses or actions.
VERSION_CHECKS = frozenset({"python", "node", "project.python", "project.pytest",
                            "pytest.python", "engine"})


def preview(config, result):
    import hashlib
    import json

    items = result["items"]
    by_id = {item["id"]: item for item in items}
    tool = "node" if "node" in config else "python"
    observed = by_id.get(tool, {})
    version = observed.get("evidence")
    current = dict(tool=tool, version=version if stable(version) else None,
                   releaselevel=observed.get("releaselevel"), components={})
    for name in sorted(component_names(config)):
        value = by_id.get(name, {}).get("evidence") if tool == "python" else None
        current["components"][name] = value if stable(value) else None

    evidence = [{key: item[key] for key in ("id", "requirement", "status", "evidence")}
                for item in items]
    issues = [item for item in evidence if item["status"] != "PASS"]
    conflicts = []
    needs = []
    for issue in issues:
        key = issue["id"]
        if (issue["status"] == "BLOCKED" and key in VERSION_CHECKS
                and current["version"] is not None):
            conflicts.append(key)
        else:
            needs.append(dict(id=key, detail=by_id[key]["suggestion"]))

    matches = result.get("advice", {}).get("matches", [])
    if conflicts and not matches and "catalog" not in by_id:
        needs.append(dict(id="catalog", detail="缺少离线清单，需提供来源可核对的完整版本组合"))
    if tool == "node" and any(key.startswith("dep.") for key in by_id):
        needs.append(dict(id="node.resolution", detail="尚未核验前端依赖解析，需独立核验，不能自动放行"))
    if not all(current["components"].values()) and not needs:
        needs.append(dict(id="components", detail="需确认当前组件的完整稳定版本"))

    status = "NEEDS_INFO"
    target = None
    differences = []
    if result["status"] == "READY" and not issues and not needs:
        status = "NO_CHANGE"
    elif result["status"] == "BLOCKED" and conflicts and not needs and matches:
        # T2 has already intersected all relevant constraints and ordered matches.
        best = matches[0]
        pairs = [(tool, current["version"], best["version"])]
        pairs.extend((name, old, best["components"][name]["version"])
                     for name, old in current["components"].items())
        differences = [dict(name=name, current=old, target=new) for name, old, new in pairs if old != new]
        if differences:
            status = "PLAN_ONLY"
            target = dict(source=best["source"], tool=tool, version=best["version"],
                          components=best["components"])
        else:
            needs.append(dict(id="catalog", detail="清单未提供可解释冲突的版本差异，请复核声明"))

    proposed = status == "PLAN_ONLY"
    plan = dict(
        schema=1, task=config["task"], status=status, check_status=result["status"],
        current=current, issues=issues, version_conflicts=conflicts, needs=needs,
        target=target, differences=differences, executed=False, approved=False,
        limitation="仅依据本次预检。若有清单，候选来源未经核实，未验证安装、解析或实际运行。",
        impact="仅拟影响该项目未来的独立环境和项目级选择，保留原环境，不改全局设置。" if proposed
               else "保持当前环境，不提出变更。",
        approval="须由制作人另行批准实施范围和来源，核验通过后再单独确认项目切换。" if proposed
                 else "无待执行操作，预览不构成批准。",
        steps=["先人工核对清单来源、目标版本和原环境的恢复方式。",
               "获另行批准后，考虑为本项目单独准备隔离环境，仅在其中配置或安装所需版本。",
               "独立核验通过后，再由用户确认是否仅为该项目切换。"] if proposed else [],
        verification="在隔离环境复核实际解释器及组件版本，重做任务预检，另行验证项目可用性。" if proposed
                     else "补齐所列证据后重新检查。" if needs else "当前限定检查已通过，无需更换版本。",
        rollback="若核验失败则不切换。若未来已切换，可重新选择保留的原项目环境。" if proposed
                 else "没有实施变更，无需恢复。",
        cancel="放弃预览即可，没有排队或待执行的操作。",
        basis="标识来自本次预览和检查证据，仅用于比对，不是签名或审批凭证。")
    canonical = json.dumps([plan, evidence], sort_keys=True, separators=(",", ":"))
    plan["id"] = "preview-1-" + hashlib.sha256(canonical.encode("ascii")).hexdigest()[:20]
    return plan


def print_preview(plan):
    labels = {"NO_CHANGE": "无需变更", "NEEDS_INFO": "需补充信息", "PLAN_ONLY": "仅供审阅"}
    print("只读预览", plan["status"], labels[plan["status"]], plan["id"], "未批准，未执行")
    current = plan["current"]
    print("当前", current["tool"], current["version"] or "稳定版本未知", current["releaselevel"] or "")
    for name, version in current["components"].items():
        print("当前组件", name, version or "版本未核实")
    for need in plan["needs"]:
        print("待补信息", need["id"], need["detail"])
    if plan["target"]:
        target = plan["target"]
        print("清单声明兼容", target["source"], target["tool"], target["version"])
        for name, entry in target["components"].items():
            print("候选组件", name, entry["version"], "要求", entry["requires"])
        for change in plan["differences"]:
            print("拟议差异", change["name"], change["current"], "→", change["target"])
    print(plan["limitation"])
    print("影响范围", plan["impact"])
    print("审批", plan["approval"])
    for index, step in enumerate(plan["steps"], 1):
        print(index, step)
    print("验证", plan["verification"])
    print("恢复", plan["rollback"])
    print(plan["cancel"], plan["basis"])
