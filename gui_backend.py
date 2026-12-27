"""Windows-only, fixed TaskReady check protocol for the Tk front end."""
import ctypes
import importlib.util
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time

HOME = Path(__file__).absolute().parent
PYTHON = Path(sys.executable)
NODE = Path(r"C:\Program Files\nodejs\node.exe")
LIMIT = 16384
TIMEOUT = 8.0
SCOPE = "仅限预检，未运行项目"
DESK, TEST, WEB, SCOUT = "desktop", "pytest", "node", "scout"
PROFILES = {
    "appium": ("profiles/android-appium.json",
               dict(task="android-appium", python=[3, 11], distribution="Appium-Python-Client", tests="tests")),
    "flask": ("profiles/python-flask.json",
              dict(task="python-flask", python=[3, 11], distribution="Flask", entry="app.py")),
    "pyinstaller": ("profiles/windows-pyinstaller.json",
                    dict(task="windows-pyinstaller", python=[3, 11], distribution="PyInstaller", entry="main.py")),
    DESK: ("profiles/python-desktop.json",
           dict(task="python-desktop", python=[3, 11], tk=True, entry="desktop.py")),
    TEST: ("profiles/python-pytest.json",
           dict(task="python-pytest", python=[3, 11], distribution="pytest", entry="app.py", tests="tests")),
    WEB: ("profiles/node-frontend.json",
          dict(task="node-frontend", node=[20, 0], manifest="package.json",
               lock="package-lock.json", dependencies=["vite"])),
    SCOUT: ("validation/t4b/python-pytest-scout.json",
            dict(task="python-pytest", python=[3, 11], distribution="pytest", entry="scout.py", tests="tests")),
}


def load_rules(name="taskready.py"):
    if name not in ("taskready.py", "task_import.py", "declared_check.py"):
        raise ValueError
    path = HOME / name
    for part in (*reversed(path.parents), path):
        info = part.lstat()
        if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError
    spec = importlib.util.spec_from_file_location("_taskready_" + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rules = load_rules()
schema = load_rules("task_import.py")
declared = load_rules("declared_check.py")
require = rules.require


class Cancelled(Exception):
    pass


class BadDirectory(Exception):
    pass


class InvalidSetup(Exception):
    pass


def directory(raw):
    try:
        require(type(raw) is str and 3 < len(raw) <= 512 and raw == raw.strip())
        require(re.match(r"^[A-Za-z]:[\\/]", raw) and ".." not in Path(raw).parts)
        path = rules.local(raw)
        require(path.is_absolute() and path != Path(path.anchor))
        rules.inspect(path, True)
        return path
    except (OSError, ValueError):
        raise BadDirectory from None


class Context:
    directory = staticmethod(directory)
    rules = rules
    schema = schema
    PYTHON = PYTHON


def command(key, raw):
    project = directory(raw)
    try:
        require(key in PROFILES and sys.platform == "win32" and sys.flags.isolated
                and sys.flags.no_site and sys.flags.dont_write_bytecode)
        require(rules.local(HOME) == HOME)
        for name in ("taskready.py", "compatibility.py", "gui_backend.py", "taskready_gui.py"):
            rules.inspect(HOME / name)
        require(rules.executable("python", project) == PYTHON)
        relative, expected = PROFILES[key]
        path = HOME / relative
        require(rules.profile(rules.read_json(path)) == expected)
        return [str(PYTHON), "-I", "-B", "-S", "-X", "utf8", str(HOME / "taskready.py"),
                "check", "--profile", str(path), "--project", str(project), "--compat", "--json"]
    except (OSError, ValueError, RecursionError, TypeError):
        raise InvalidSetup from None


LABELS = {
    "python": "Python 版本", "node": "Node 版本", "tcl": "Tcl 组件",
    "pytest": "pytest 发行包", "tests": "测试目录", "entry": "项目入口",
    "project.python": "项目所需 Python", "project.pytest": "测试所需 pytest",
    "pytest.python": "pytest 所需 Python", "engine": "前端所需 Node",
    "lock": "依赖锁文件", "manifest": "项目清单", "metadata": "清单格式", "dep.vite": "Vite 依赖",
}
REQUIREMENTS = {
    "python": "python >= 3.11", "node": "node >= 20.0", "tcl": "tkinter.Tcl()",
    "pytest": "pytest 发行包元数据", "tests": "tests", "project.python": "pyproject.toml project.requires-python",
    "project.pytest": "project.dependencies pytest", "pytest.python": "已装 pytest Requires-Python",
    "engine": "package.json engines.node", "lock": "package-lock.json", "manifest": "package.json",
    "metadata": "清单格式", "dep.vite": "vite",
}
SUGGESTIONS = frozenset((
    "无需处理", "核对所选目录和文件名", "手工核对链接、类型和权限", "核对工具位置",
    "核对工具路径和执行权限", "请用稳定版核对约束", "手动选择符合最低版本的工具",
    "核对当前解释器及组件", "手动核对解释器环境", "检查 UTF-8 JSON 和字段类型",
    "核对所需依赖及清单", "手工核对依赖声明与实际解析", "手工核对声明和实际版本",
    "手动选择满足约束的版本", "请查测试说明或向维护者确认版本，无需为此改动运行依赖",
))
REASONS = {
    "project.python": {"缺少 pyproject.toml", "未声明、类型错误或表达式不支持",
                       "pyproject.toml 不安全、超限或格式无效"},
    "project.pytest": {"缺少唯一可判定的 pytest 直接声明"},
    "pytest.python": {"发行包元数据缺失、无效或语法不支持"},
    "engine": {"清单或 node 声明缺失、无效或不支持"},
}
LABELS.update({"android.runtime": "Android 环境", "host.windows": "打包平台"})
REQUIREMENTS.update({"android.runtime": "Android / Appium", "host.windows": "Windows"})
DISTRIBUTIONS = {"appium": "Appium-Python-Client", "flask": "Flask", "pyinstaller": "PyInstaller"}
for key, package in DISTRIBUTIONS.items():
    LABELS[key] = package + " 发行包"
    LABELS["project." + key] = "项目所需 " + package
    LABELS[key + ".python"] = package + " 所需 Python"
    REQUIREMENTS[key] = package + " 发行包元数据"
    REQUIREMENTS["project." + key] = "pyproject.toml " + package
    REQUIREMENTS[key + ".python"] = package + " Requires-Python"
    REASONS["project." + key] = {"缺少唯一可判定的版本声明"}
    REASONS[key + ".python"] = REASONS["pytest.python"]


EMPTY_DEPS = "project.dependencies 为空，无法从这里确定测试需要哪个 pytest 版本"


def present(item, profile, versions):
    """Accept only known CLI vocabulary and bounded numbers. Never present a raw path."""
    name, state, text = item["id"], item["status"], item["evidence"]
    suggestion = item["suggestion"]
    label = LABELS[name]
    expected = REQUIREMENTS.get(name, profile.get("entry"))
    if name == "project.pytest" and text == EMPTY_DEPS:
        expected = "pytest 测试工具版本"
    if name == "android.runtime":
        require(state == "UNKNOWN" and text in rules.ANDROID_NOTES and suggestion == rules.ANDROID_STEP)
        require(item["requirement"] == expected and len(item) == 5)
        return state, label, text, suggestion
    require(item["requirement"] == expected and suggestion in SUGGESTIONS)
    require((state == "PASS") == (suggestion == "无需处理"))
    fields = {"id", "status", "requirement", "evidence", "suggestion"}
    if name in ("python", "node"):
        minimum = profile[name]
        if text == "指定工具路径不存在":
            require(state == "BLOCKED")
            text, suggestion = "指定位置没有找到工具", "确认本机使用的工具位置"
        elif text == "工具路径被拒绝、超时或输出无效":
            require(state == "UNKNOWN")
        else:
            fields.add("executable")
            require(item.get("executable") == str(PYTHON if name == "python" else NODE))
            level = "final"
            if name == "python":
                fields.add("releaselevel")
                level = item.get("releaselevel")
                require(level == sys.version_info.releaselevel)
                version = ".".join(map(str, sys.version_info[:3]))
                require(text == (version if level == "final" else version + " " + level))
            if level == "final":
                require(rules.compat.stable(text))
                ok = list(map(int, text.split(".")[:2])) >= minimum
                require(state == ("PASS" if ok else "BLOCKED"))
                versions[name] = text
            else:
                require(state == "UNKNOWN")
            text = text + "，最低 " + ".".join(map(str, minimum))
    elif name == "host.windows":
        require(sys.platform == "win32" and state == "PASS" and text == "Windows")
    elif name in ("tcl", "pytest") or name in DISTRIBUTIONS:
        if state == "PASS":
            require(re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,5}){1,2}", text))
            if name in DISTRIBUTIONS:
                require(rules.compat.stable(text))
            versions[name] = text
            text += "，已初始化" if name == "tcl" else "，已读取版本"
        else:
            require(text == {"UNKNOWN": "未取得有效版本", "BLOCKED": "当前解释器未找到所需组件"}[state])
    elif name in ("entry", "tests", "manifest", "lock"):
        normal = "目录存在" if name == "tests" else "常规文件存在"
        require(text == {"PASS": normal, "BLOCKED": "缺失", "UNKNOWN": "路径不安全、类型不符或不可读"}[state])
        text = expected + ("  已找到" if state == "PASS" else "  " + text)
        if state == "BLOCKED":
            suggestion = "确认是否选中了项目根目录"
    elif name == "metadata":
        require(text == {"PASS": "已解析限定字段", "UNKNOWN": "清单不安全、过大或格式无效"}[state])
    elif name == "dep.vite":
        require((state, text) in {("BLOCKED", "清单未声明"), ("UNKNOWN", "已声明，未验证解析"),
                                  ("UNKNOWN", "无法确认声明")})
        if text == "已声明，未验证解析":
            text, suggestion = "清单中有 Vite，尚未确认可用", "请开发者核对本地依赖能否被项目找到"
    elif name == "project.pytest" and text == EMPTY_DEPS:
        require(state == "UNKNOWN")
        text = "运行依赖为空，未确定测试所需版本"
        suggestion = "查测试说明或向维护者确认，无需改运行依赖"
    else:
        component = {"project.pytest": "pytest", "engine": "node"}.get(name, "python")
        if name.startswith("project.") and name[8:] in DISTRIBUTIONS:
            component = name[8:]
        actual = versions.get(component)
        observed = actual if rules.compat.stable(actual) else "未知"
        prefix = "实际 " + observed + "，要求 "
        require(text.startswith(prefix))
        condition = text[len(prefix):]
        parsed = rules.compat.rules(condition, name == "engine")
        require(parsed or condition in REASONS[name])
        if name.endswith(".python") and name[:-7] in DISTRIBUTIONS and name[:-7] not in versions:
            require(not parsed)
        match = rules.compat.fits(actual, parsed)
        require(state == ("UNKNOWN" if match is None else "PASS" if match else "BLOCKED"))
        if not parsed:
            text = condition
            if name == "project.python":
                suggestion = "核对 pyproject.toml 中的 Python 版本要求"
            elif name.startswith("project.") and component in DISTRIBUTIONS:
                suggestion = "请确认项目中唯一且受支持的版本条件"
            elif name.endswith(".python") and name[:-7] in DISTRIBUTIONS:
                suggestion = "请核对发行包的 Python 版本要求"
            elif name == "project.pytest":
                text = "没有找到明确的 pytest 版本要求"
                suggestion = "请查测试说明或向维护者确认版本"
            elif name == "pytest.python":
                text = "无法确认已装 pytest 支持哪些 Python 版本"
                suggestion = "核对 pytest 发行包中的 Python 版本要求"
            elif name == "engine":
                text = "无法确认项目要求哪个 Node 版本"
                suggestion = "核对 package.json 中的 engines.node"
        elif state == "BLOCKED":
            suggestion = "与项目维护者核对可用版本"
    require(item.keys() == fields)
    return state, label, text.replace("\t", " "), suggestion


def decode(raw, code, key):
    require(type(raw) is bytes and 0 < len(raw) <= LIMIT and type(code) is int)
    data = rules.decode(raw)
    profile = PROFILES[key][1]
    require(data.keys() == {"task", "status", "scope", "items"} and data["task"] == profile["task"]
            and data["scope"] == SCOPE and type(data["items"]) is list and 4 <= len(data["items"]) <= 7)
    items = data["items"]
    for row in items:
        require(type(row) is dict and row.get("status") in ("PASS", "UNKNOWN", "BLOCKED"))
        require(all(type(v) is str and 0 < len(v) <= (1024 if k == "executable" else 200)
                    for k, v in row.items()))
    if key == WEB:
        names = ["node", "lock", "manifest"]
        if items[2]["status"] == "PASS":
            names.append("metadata")
        names += ["dep.vite", "engine"]
    elif key in DISTRIBUTIONS:
        names = ["python", key, "tests" if key == "appium" else "entry"]
        if key == "appium":
            names.append("android.runtime")
        if key == "pyinstaller":
            names.append("host.windows")
        names.extend(("project.python", "project." + key, key + ".python"))
    elif key == DESK:
        names = ["python", "tcl", "entry", "project.python"]
    else:
        names = ["python", "pytest", "entry", "tests", "project.python", "project.pytest", "pytest.python"]
    require([row.get("id") for row in items] == names)
    status = rules.verdict(items)
    require(data["status"] == status and rules.CODES[status] == code)
    versions = {}
    return status, [present(item, profile, versions) for item in items]

def job_api():
    from ctypes import wintypes as w

    class Basic(ctypes.Structure):
        _fields_ = [("times", ctypes.c_longlong * 2), ("flags", w.DWORD),
                    ("working", ctypes.c_size_t * 2), ("active", w.DWORD),
                    ("affinity", ctypes.c_size_t), ("priority", w.DWORD), ("scheduling", w.DWORD)]

    class Limits(ctypes.Structure):
        _fields_ = [("basic", Basic), ("io", ctypes.c_ulonglong * 6),
                    ("memory", ctypes.c_size_t * 4)]

    class Accounting(ctypes.Structure):
        _fields_ = [("times", ctypes.c_longlong * 4), ("faults", w.DWORD),
                    ("total", w.DWORD), ("active", w.DWORD), ("terminated", w.DWORD)]

    api = ctypes.WinDLL("kernel32", use_last_error=True)
    for name, returns, args in [
        ("CreateJobObjectW", w.HANDLE, [w.LPVOID, w.LPCWSTR]),
        ("SetInformationJobObject", w.BOOL, [w.HANDLE, w.INT, w.LPVOID, w.DWORD]),
        ("QueryInformationJobObject", w.BOOL, [w.HANDLE, w.INT, w.LPVOID, w.DWORD, w.LPVOID]),
        ("AssignProcessToJobObject", w.BOOL, [w.HANDLE, w.HANDLE]),
        ("ResumeThread", w.DWORD, [w.HANDLE]),
        ("TerminateJobObject", w.BOOL, [w.HANDLE, w.UINT]),
    ]:
        fn = getattr(api, name)
        fn.argtypes, fn.restype = args, returns
    limits = Limits()
    limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    return api, limits, Accounting()


def limit_output(pipe, data, win):
    available = win.PeekNamedPipe(pipe, 0)[0]
    require(available + len(data) <= LIMIT)
    if available:
        chunk, code = win.ReadFile(pipe, available)
        require(code == 0 and len(chunk) == available)
        data.extend(chunk)


def run(key, path, stop):
    """Two fixed check workers share one bounded Windows job policy."""
    import _winapi as win
    import msvcrt

    if stop.is_set():
        raise Cancelled
    end = time.monotonic() + TIMEOUT
    raw = None
    if type(key) is declared.Selection:
        require(path == key.project and sys.flags.isolated and sys.flags.no_site
                and sys.flags.dont_write_bytecode and rules.local(HOME) == HOME)
        for name in ("taskready.py", "compatibility.py", "gui_backend.py", "taskready_gui.py",
                     "task_import.py", "declared_check.py"):
            rules.inspect(HOME / name)
        raw = declared.request(key, Context)
        args = [str(PYTHON), "-I", "-B", "-S", "-X", "utf8", str(HOME / "gui_backend.py")]
    else:
        args = command(key, path)
    api, limits, info = job_api()
    job = api.CreateJobObjectW(None, None)
    require(job)
    proc = thread = read = write = incoming = None
    assigned = False
    data = bytearray()
    try:
        require(api.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)))
        windows = ctypes.create_unicode_buffer(32768)
        require(0 < api.GetWindowsDirectoryW(windows, len(windows)) < len(windows))
        env = {"SystemRoot": windows.value, "WINDIR": windows.value}
        read, write = win.CreatePipe(None, 65536)
        if raw is not None:
            incoming, sender = win.CreatePipe(None, 65536)
            try:
                require(win.WriteFile(sender, raw) == (len(raw), 0))
            finally:
                win.CloseHandle(sender)
            os.set_handle_inheritable(incoming, True)
        with open(os.devnull, "r+b", buffering=0) as sink:
            nul = msvcrt.get_osfhandle(sink.fileno())
            os.set_handle_inheritable(nul, True)
            os.set_handle_inheritable(write, True)
            startup = subprocess.STARTUPINFO()
            startup.dwFlags = subprocess.STARTF_USESTDHANDLES
            startup.hStdError = nul
            startup.hStdInput = incoming if incoming is not None else nul
            startup.hStdOutput = write
            startup.lpAttributeList = {"handle_list": [nul, write] + ([incoming] if incoming is not None else [])}
            if stop.is_set():
                raise Cancelled
            # Direct absolute application, fixed argv and CREATE_SUSPENDED. No shell.
            proc, thread, _, _ = win.CreateProcess(
                args[0], subprocess.list2cmdline(args), None, None, True,
                win.CREATE_NO_WINDOW | 0x4, env, str(HOME), startup)
            os.set_handle_inheritable(write, False)
        assigned = bool(api.AssignProcessToJobObject(job, proc))
        require(assigned)
        if stop.is_set():
            raise Cancelled
        require(api.ResumeThread(thread) == 1)
        while True:
            if stop.is_set():
                raise Cancelled
            if time.monotonic() >= end:
                raise TimeoutError
            done = win.WaitForSingleObject(proc, 35) == win.WAIT_OBJECT_0
            limit_output(read, data, win)
            if done:
                break
        if stop.is_set():
            raise Cancelled
        code = win.GetExitCodeProcess(proc)
        if raw is not None:
            return declared.decode(bytes(data), code, raw, key, Context)
        return decode(bytes(data), code, key)
    finally:
        try:
            if proc is not None:
                if assigned:
                    api.TerminateJobObject(job, 125)
                elif win.WaitForSingleObject(proc, 0) != win.WAIT_OBJECT_0:
                    win.TerminateProcess(proc, 125)
                require(win.WaitForSingleObject(proc, 2000) == win.WAIT_OBJECT_0)
                if assigned:
                    for _ in range(100):
                        require(api.QueryInformationJobObject(job, 1, ctypes.byref(info),
                                                              ctypes.sizeof(info), None))
                        if not info.active:
                            break
                        time.sleep(0.01)
                    else:
                        raise RuntimeError
        finally:
            for handle in (thread, proc, read, write, incoming, job):
                if handle is not None:
                    win.CloseHandle(handle)


if __name__ == "__main__":
    import _winapi
    import msvcrt
    if (len(sys.argv) != 1 or not sys.flags.isolated or not sys.flags.no_site
            or not sys.flags.dont_write_bytecode
            or _winapi.GetFileType(msvcrt.get_osfhandle(0)) != 3):
        raise SystemExit(125)
    try:
        raise SystemExit(declared.serve(Context))
    except Exception:
        raise SystemExit(125)
