"""TaskReady T1: task-scoped, read-only preflight."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import threading

LIMIT = 32768
CAP = 2048
TIMEOUT = 4
CODES = {"READY": 0, "BLOCKED": 2, "UNKNOWN": 3}
TASKS = {
    "python-desktop": {"tk": True},
    "python-pytest": {"distribution": "pytest", "tests": "tests"},
    "node-frontend": {"manifest": "package.json"},
}
# Closed templates: data files describe these exact constants, never probe arguments.
SPECIAL = {
    "android-appium": ("appium", "Appium-Python-Client", "tests", "tests"),
    "python-flask": ("flask", "Flask", "entry", "app.py"),
    "windows-pyinstaller": ("pyinstaller", "PyInstaller", "entry", "main.py"),
}
ANDROID_NOTES = (
    "固定位置有 Node 文件，未核实服务端、SDK、驱动和设备",
    "固定位置未确认 Node，未核实服务端、SDK、驱动和设备",
)
ANDROID_STEP = "请人工核对 Node、Appium 服务端、Android SDK、驱动和设备"
LOCKS = ("package-lock.json", "yarn.lock", "pnpm-lock.yaml")
RESERVED = re.compile(r"(?i)(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])")


def require(condition):
    if not condition:
        raise ValueError("invalid input")


def unique(pairs):
    result = {}
    for k, v in pairs:
        require(k not in result)
        result[k] = v
    return result


def decode(raw):
    require(len(raw) <= LIMIT)
    result = json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                        parse_constant=lambda _: require(False))
    require(type(result) is dict)
    compat.validate_tree(result)
    return result


def component(name):
    require(type(name) is str and 0 < len(name) <= 255)
    require(name.isprintable())
    require(name[-1] not in " ." and not RESERVED.fullmatch(name.split(".")[0].rstrip()))
    require(not re.search(r'[\x00-\x1f<>:"/\\|?*~]', name))


def local(value):
    raw = os.fspath(value)
    require(raw and not raw.replace("\\", "/").startswith("//"))
    path = Path(raw)
    require(not path.anchor or path.is_absolute())
    if os.name == "nt" and path.anchor:
        require(re.fullmatch("[a-zA-Z]:", path.drive))
    for name in path.parts[bool(path.anchor):]:
        component(name)
    path = path.absolute()
    if os.name == "nt":
        import ctypes
        require(re.fullmatch("[a-zA-Z]:", path.drive))
        require(ctypes.windll.kernel32.GetDriveTypeW(path.anchor) == 3)
    return path


def inspect(path, folder=False):
    for p in [*reversed(path.parents), path]:
        info = p.lstat()
        require(not stat.S_ISLNK(info.st_mode))
        require(not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
        if p != path or folder:
            require(stat.S_ISDIR(info.st_mode))
        else:
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    return info


def load_internal(filename):
    # -I omits the script directory. Never add a search path or fall back to a name.
    require(filename in ("compatibility.py", "sandbox_experiment.py"))
    path = Path(__file__).resolve(strict=True).with_name(filename)
    inspect(path)
    spec = importlib.util.spec_from_file_location("_taskready_" + path.stem, path)
    if spec is None or spec.loader is None:
        raise ImportError("TaskReady module unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


if __name__ != "__main__" or sys.argv[1:2] != ["experiment"]:
    compat = load_internal("compatibility.py")


def read_bytes(path):
    before = inspect(path)
    require(before.st_size <= LIMIT)
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        require(os.path.samestat(before, opened) and opened.st_nlink == 1)
        raw = stream.read(LIMIT + 1)
        require(len(raw) <= LIMIT)
        return raw


def read_json(path):
    return decode(read_bytes(path))


def profile(data):
    task = data.get("task")
    require(type(task) is str)
    if task in SPECIAL:
        _, package, field, value = SPECIAL[task]
        require(data == {"task": task, "python": [3, 11], "distribution": package, field: value})
        require(all(type(v) is int for v in data["python"]))
        return data
    require(task in TASKS)
    fixed = TASKS[task]
    node = task == "node-frontend"
    tool = "node" if node else "python"
    require(data.keys() == {"task", tool, *fixed} |
            ({"lock", "dependencies"} if node else {"entry"}))
    for k, v in fixed.items():
        require(type(data[k]) is type(v) and data[k] == v)
    version = data[tool]
    require(type(version) is list and len(version) == 2 and
            all(type(n) is int and 0 <= n <= 999 for n in version) and version[0])
    if node:
        require(data["lock"] in LOCKS)
        deps = data["dependencies"]
        require(type(deps) is list and 1 <= len(deps) <= 32)
        for dep in deps:
            require(type(dep) is str and len(dep) <= 100 and
                    re.fullmatch(r"(?:@[a-z0-9][a-z0-9._-]*/)?[a-z0-9][a-z0-9._-]*", dep))
        require(len(set(deps)) == len(deps))
    else:
        require(tuple(version) >= (3, 11))
        component(data["entry"])
        require(re.fullmatch(r"[\w-][\w .-]*\.py", data["entry"]))
    return data


# -S avoids site startup hooks. Inspect only the selected environment's metadata.
PY_CODE = """import json, sys
print(json.dumps({"version": list(sys.version_info[:3]), "releaselevel": sys.version_info.releaselevel}), flush=True)
"""
TCL_CODE = """try:
    import tkinter
    t = tkinter.Tcl()
    print(t.call("info", "patchlevel"))
except (ImportError, OSError, RuntimeError):
    print("missing")
except Exception:
    print("unknown")
"""
METADATA_CODE = r"""
def report(raw, directory, package="pytest"):
    import re
    header, sep, _ = raw.replace(b"\r\n", b"\n").partition(b"\n\n")
    fields = {}
    previous = None
    for line in header.split(b"\n"):
        if line.startswith((b" ", b"\t")):
            if previous in (b"name", b"version", b"requires-python"):
                return "unknown"
            continue
        name, colon, value = line.partition(b":")
        if not colon or name.strip() != name:
            return "unknown"
        previous = name.lower()
        fields.setdefault(previous, []).append(value.strip())
    versions = fields.get(b"version", [])
    names = fields.get(b"name", [])
    if not sep or len(names) != 1 or len(versions) != 1:
        return "unknown"
    if package == "pytest":
        if names != [b"pytest"]:
            return "unknown"
    elif names[0].lower() != package.lower().encode("ascii"):
        return "unknown"
    version = versions[0].decode("ascii")
    if not re.fullmatch(r"[0-9]{1,4}(?:\.[0-9]{1,4}){2}", version):
        return "unknown"
    if directory.name.lower() != package.lower().replace("-", "_") + "-" + version + ".dist-info":
        return "unknown"
    conditions = fields.get(b"requires-python", [])
    requirement = ""
    if len(conditions) == 1 and re.fullmatch(rb"[0-9.,<>=! ]{1,128}", conditions[0]):
        requirement = conditions[0].decode("ascii")
    return version + "\n" + (requirement or "unknown")
"""
PYTEST_CODE = """from importlib import metadata
from pathlib import Path
import sysconfig
package = globals().get("selected_package", "pytest")
exe = Path(sys.executable)
base = exe.parent.parent
if (base / "pyvenv.cfg").is_file():
    paths = [base / "Lib/site-packages" if sys.platform == "win32" else
             base / "lib" / ("python%d.%d" % sys.version_info[:2]) / "site-packages"]
else:
    paths = [Path(sysconfig.get_path("purelib"))]
import stat
def safe(p):
    info = p.lstat()
    return not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
def directory_ok(path):
    for p in (*reversed(path.parents), path):
        try:
            if not safe(p):
                return False
        except FileNotFoundError:
            return False
    return True
if not all(directory_ok(path) for path in paths):
    print("unknown")
else:
    found = list(metadata.distributions(name=package, path=list(map(str, paths))))
    if len(found) != 1:
        print("unknown" if found else "missing")
    else:
        directory = Path(found[0]._path)
        if directory.parent not in paths or not safe(directory):
            print("unknown")
        else:
            file = directory / "METADATA"
            info = file.lstat()
            if not safe(file) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                print("unknown")
            else:
                with file.open("rb") as stream:
                    raw = stream.read(8192)
                if compatibility:
                    print(report(raw, directory, package))
                    sys.exit(0)
                header = raw.replace(b"\\r\\n", b"\\n").split(b"\\n\\n", 1)[0].splitlines()
                names = [line for line in header if line.startswith(b"Name: ")]
                versions = [line[9:] for line in header if line.startswith(b"Version: ")]
                print(versions[0].decode("ascii") if names == [b"Name: pytest"] and len(versions) == 1 else "unknown")
"""


def executable(tool, root):
    if tool == "python":
        name = sys.executable
        pattern = r"python(?:3(?:\.\d+)?)?(?:\.exe)?"
    else:
        name = r"C:\Program Files\nodejs\node.exe" if os.name == "nt" else "/usr/bin/node"
        pattern = r"node(?:\.exe)?"
    require(Path(name).is_absolute())
    path = local(name)
    require(re.fullmatch(pattern, path.name, re.I))
    inspect(path)
    require(not root.is_relative_to(path.parent))
    require(not path.is_relative_to(root) and not path.resolve(strict=True).is_relative_to(root.resolve(strict=True)))
    return path


# Only the declaration worker can request these fixed metadata selectors.
# No v1 field is interpolated into Python code. CLI profiles have no such task.
DECLARED_METADATA = {
    "fastapi": "selected_package = 'FastAPI'\n",
    "requests": "selected_package = 'Requests'\n",
    "selenium": "selected_package = 'Selenium'\n",
    "openai": "selected_package = 'OpenAI'\n",
    "sqlalchemy": "selected_package = 'SQLAlchemy'\n",
    "pandas": "selected_package = 'Pandas'\n",
}


def probe(tool, root, task, compatibility=False, *, declared_id=None):
    if task is None or declared_id is not None:
        require(task is None and tool == "python" and compatibility is True
                and type(declared_id) is str and declared_id in DECLARED_METADATA)
    path = executable(tool, root)
    args = [str(path)]
    if tool == "node":
        args.append("--version")
    else:
        mode = "compatibility = True\n" + METADATA_CODE if compatibility else "compatibility = False\n"
        if declared_id is not None:
            mode = DECLARED_METADATA[declared_id] + mode
        elif task in SPECIAL:
            require(compatibility)
            mode = "selected_package = " + repr(SPECIAL[task][1]) + "\n" + mode
        script = TCL_CODE if task == "python-desktop" else mode + PYTEST_CODE
        args.extend(["-I", "-B", "-S", "-c", PY_CODE + script])
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
    with subprocess.Popen(args, shell=False, cwd=path.parent, env=env,
                          stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          stdout=subprocess.PIPE) as child:
        output = []
        reader = threading.Thread(target=lambda: output.append(child.stdout.read(CAP + 1)),
                                  daemon=True)
        reader.start()
        reader.join(TIMEOUT)
        if reader.is_alive() or not output or len(output[0]) > CAP:
            child.kill()
            reader.join(0.5)
            raise ValueError("probe incomplete")
        try:
            require(child.wait(timeout=0.4) == 0)
        except subprocess.TimeoutExpired:
            child.kill()
            raise ValueError("timeout") from None
    return str(path), output[0].decode("ascii").splitlines()


def verdict(items):
    states = [x["status"] for x in items]
    if "BLOCKED" in states:
        return "BLOCKED"
    return "READY" if states and all(s == "PASS" for s in states) else "UNKNOWN"


def check(config, root, compatibility=False, rows=None):
    items = []

    def add(key, requirement, state, observed, suggestion="无需处理"):
        items.append(dict(id=key, requirement=requirement, status=state,
                          evidence=observed, suggestion=suggestion))

    def file(key, name, folder=False):
        try:
            inspect(root / name, folder)
        except FileNotFoundError:
            add(key, name, "BLOCKED", "缺失", "核对所选目录和文件名")
        except (OSError, ValueError):
            add(key, name, "UNKNOWN", "路径不安全、类型不符或不可读", "手工核对链接、类型和权限")
        else:
            add(key, name, "PASS", "目录存在" if folder else "常规文件存在")
            return True
        return False

    task = config["task"]
    special = SPECIAL.get(task)
    if special:
        require(rows is None)
        profile(config)
        compatibility = True
    node = task == "node-frontend"
    tool = "node" if node else "python"
    minimum = config[tool]
    needed = tool + " >= " + ".".join(map(str, minimum))
    actual = None
    extra = ""
    metadata = package = release = None
    try:
        path, lines = probe(tool, root, task, compatibility)
        if node:
            if compatibility:
                require(len(lines) == 1 and lines[0].startswith("v") and compat.stable(lines[0][1:]))
            require(len(lines) == 1 and re.fullmatch(r"v\d{1,4}\.\d{1,4}\.\d{1,4}", lines[0]))
            actual = list(map(int, lines[0][1:].split(".")))
        else:
            require(len(lines) == 2 or (compatibility and "distribution" in config and len(lines) == 3))
            info = decode(lines[0].encode())
            version = info.get("version")
            if compatibility:
                release = info.get("releaselevel")
                require(release in ("alpha", "beta", "candidate", "final"))
                if len(lines) == 3:
                    metadata = lines[2]
            require(type(version) is list and len(version) == 3 and
                    all(type(n) is int and 0 <= n < 10000 for n in version))
            actual, extra = version, lines[1]
    except FileNotFoundError:
        add(tool, needed, "BLOCKED", "指定工具路径不存在", "核对工具位置")
    except (OSError, ValueError, RecursionError):
        add(tool, needed, "UNKNOWN", "工具路径被拒绝、超时或输出无效", "核对工具路径和执行权限")
    if actual is not None:
        ok = actual[:2] >= minimum
        observed = ".".join(map(str, actual))
        if release and release != "final":
            add(tool, needed, "UNKNOWN", observed + " " + release, "请用稳定版核对约束")
            actual = None
        else:
            add(tool, needed, "PASS" if ok else "BLOCKED", observed,
                "无需处理" if ok else "手动选择符合最低版本的工具")
        if release:
            items[-1]["releaselevel"] = release
        items[-1]["executable"] = path

    if not node:
        desktop = task == "python-desktop"
        key, label = ("tcl", "tkinter.Tcl()") if desktop else ("pytest", "pytest 发行包元数据")
        if special:
            key, distribution, field, filename = special
            label = distribution + " 发行包元数据"
        if (compat.stable(extra) if special else re.fullmatch(r"\d{1,5}\.\d{1,5}(?:\.\d{1,5})?", extra)):
            add(key, label, "PASS", extra)
        elif extra == "missing":
            add(key, label, "BLOCKED", "当前解释器未找到所需组件", "核对当前解释器及组件")
        else:
            add(key, label, "UNKNOWN", "未取得有效版本", "手动核对解释器环境")
        if special:
            file(field, filename, field == "tests")
            if key == "appium":
                # Path inspection only. No Node/ADB/Appium process or device access.
                try:
                    require(os.name == "nt")
                    executable("node", root)
                    note = ANDROID_NOTES[0]
                except (OSError, ValueError, RuntimeError):
                    note = ANDROID_NOTES[1]
                add("android.runtime", "Android / Appium", "UNKNOWN", note, ANDROID_STEP)
            elif key == "pyinstaller":
                if sys.platform == "win32":
                    add("host.windows", "Windows", "PASS", "Windows")
                else:
                    add("host.windows", "Windows", "BLOCKED", "非 Windows", "请核对打包平台")
        else:
            file("entry", config["entry"])
            if not desktop:
                file("tests", config["tests"], True)
    else:
        file("lock", config["lock"])
        package = None
        if file("manifest", config["manifest"]):
            try:
                package = read_json(root / config["manifest"])
                for field in ("dependencies", "devDependencies", "engines"):
                    require(type(package.get(field, {})) is dict)
                add("metadata", "清单格式", "PASS", "已解析限定字段")
            except (OSError, ValueError, RecursionError):
                package = None
                add("metadata", "清单格式", "UNKNOWN", "清单不安全、过大或格式无效", "检查 UTF-8 JSON 和字段类型")
        if not compatibility and package is not None and "node" in package.get("engines", {}):
            constraint = package["engines"]["node"]
            match = isinstance(constraint, str) and re.fullmatch(r">=\s*(\d{1,3})\.(\d{1,3})(?:\.(\d{1,3}))?", constraint)
            if match and actual:
                bound = list(map(int, match.groups("0")))
                ok = actual >= bound
                add("engine", "engines.node", "PASS" if ok else "BLOCKED",
                    "要求 >= " + ".".join(map(str, bound)), "无需处理" if ok else "核对 Node 版本")
            else:
                add("engine", "engines.node", "UNKNOWN", "无法验证约束", "手工对照 Node 版本与清单")
        for dep in config["dependencies"]:
            sections = [package.get(k, {}) for k in ("dependencies", "devDependencies")] if package is not None else []
            values = [s[dep] for s in sections if dep in s]
            if sections and not values:
                add("dep." + dep, dep, "BLOCKED", "清单未声明", "核对所需依赖及清单")
            else:
                valid = len(values) == 1 and type(values[0]) is str and values[0].strip()
                add("dep." + dep, dep, "UNKNOWN", "已声明，未验证解析" if valid else "无法确认声明",
                    "手工核对依赖声明与实际解析")
    result = dict(task=task, items=items, scope="仅限预检，未运行项目")
    if compatibility:
        advice = compat.analyze(config, root, read_bytes, package, actual, extra, metadata, rows, add)
        if advice is not None:
            result["advice"] = advice
    result["status"] = verdict(items)
    return result


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("arguments")


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == ["experiment"]:
        try:
            require(sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode)
            inspect(local(__file__))
            module = load_internal("sandbox_experiment.py")
        except (ValueError, OSError, ImportError):
            message = "请以 python -I -B -S 启动，并核对实验模块路径"
            print(json.dumps({"status": "REJECTED", "error": message}) if "--json" in args else message)
            return 1
        return module.main(args[1:], inspect, local, read_bytes)
    parser = Parser(allow_abbrev=False)
    parser.add_argument("action", choices=["check"])
    parser.add_argument("--profile", required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--compat", action="store_true")
    parser.add_argument("--catalog")
    parser.add_argument("--plan", action="store_true", help="只读预览，需同时使用 --compat")
    try:
        flags = [a.partition("=")[0] for a in args]
        opts = parser.parse_args(args)
        require(all(flags.count(flag) <= 1 for flag in ("--json", "--project", "--profile", "--compat", "--catalog", "--plan")))
        require(not opts.plan or opts.compat)
        source = local(opts.profile)
        require(source.suffix == ".json" and not source.name.startswith("."))
        config = profile(read_json(source))
        if config["task"] in SPECIAL:
            require(not opts.plan and opts.catalog is None)
        root = local(opts.project)
        root_issue = None
        try:
            inspect(root, True)
        except (FileNotFoundError, PermissionError) as exc:
            if not opts.plan:
                raise
            root_issue = exc
        rows = None
        if opts.catalog is not None:
            require(opts.compat)
            listing = local(opts.catalog)
            require(listing.suffix == ".json" and not listing.name.startswith("."))
            rows = compat.catalog(read_json(listing), config)
        if root_issue:
            missing = isinstance(root_issue, FileNotFoundError)
            item = dict(id="project.root", requirement="项目根目录", status="UNKNOWN",
                        evidence="目录不存在" if missing else "无法访问目录",
                        suggestion="核对项目目录位置" if missing else "请人工核实目录读取权限")
            result = dict(task=config["task"], items=[item], scope="目录未核实，未运行探针", status="UNKNOWN")
        else:
            result = check(config, root, opts.compat, rows)
        if opts.plan:
            result["plan"] = compat.preview(config, result)
    except (ValueError, OSError, RecursionError):
        message = "参数、配置、候选清单或项目路径无效，请核对 check --profile 文件 --project 目录"
        if "--plan" in args and "--compat" not in args:
            message = "--plan 必须与 --compat 一起使用"
        print(json.dumps({"error": message}) if "--json" in args else message)
        return 1
    if opts.json:
        print(json.dumps(result))
    else:
        print(result["status"], result["scope"])
        for item in result["items"]:
            print(item["status"], item["requirement"], item["evidence"], item["suggestion"])
        for rejected in result.get("advice", {}).get("rejected", []):
            print(rejected["source"], "冲突" if rejected["conflicts"] else "未知",
                  "、".join(rejected["conflicts"] or rejected["unknown"]))
        for row in result.get("advice", {}).get("matches", []):
            print(row["source"], row["tool"], row["version"],
                  " ".join(f"{k} {v['version']} (要求 {v['requires']})" for k, v in row["components"].items()))
        if "plan" in result:
            compat.print_preview(result["plan"])
    return CODES[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
