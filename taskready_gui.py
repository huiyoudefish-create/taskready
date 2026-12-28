"""TaskReady desktop. Launch with python -I -B -S -X utf8 taskready_gui.py."""
import ctypes
from ctypes import wintypes
import importlib.util
import json
import os
from pathlib import Path
import queue
import stat
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog

HERE = Path(__file__).absolute().parent


def ui_module(filename):
    if filename not in ("gui_backend.py", "task_export.py", "task_v2.py", "evidence_match.py",
                        "host_policy.py", "current_evidence.py", "evidence_sources.py", "comparison_view.py",
                        "task_delta.py", "task_checklist.py", "checklist_view.py"):
        raise ValueError("unknown UI module")
    path = HERE / filename
    if sys.platform != "win32" or not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode):
        raise SystemExit("请使用 Windows Python 的 -I -B -S 参数启动。 / Use Windows Python with -I -B -S.")
    for p in (*reversed(path.parents), path):
        info = p.lstat()
        if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise SystemExit("程序目录不能使用链接。 / Links in the app path are not allowed.")
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise SystemExit("程序文件异常。 / Invalid application file.")
    spec = importlib.util.spec_from_file_location("_taskready_" + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


engine = ui_module("gui_backend.py")
declarations = engine.schema
exporter = ui_module("task_export.py")
cards = ui_module("task_v2.py")


def comparison_module():
    # Bind the core's fixed imports during single-threaded startup only.
    modules = {"task_v2": cards, "compatibility": engine.rules.compat, "gui_backend": engine}
    names = ("evidence_match", "host_policy", "current_evidence", "evidence_sources", "comparison_view",
             "task_delta", "task_checklist", "checklist_view")
    if any(key in sys.modules for key in (*modules, *names)):
        raise SystemExit("比较模块名称冲突。 / Comparison module conflict.")
    try:
        sys.modules.update(modules)
        for key in names:
            modules[key] = ui_module(key + ".py")
            sys.modules[key] = modules[key]
        return modules["comparison_view"], modules["checklist_view"]
    finally:
        for key, module in modules.items():
            if sys.modules.get(key) is module:
                del sys.modules[key]


comparison, checklist_view = comparison_module()


def comparison_scope(path):
    root = engine.directory(path)
    info = engine.rules.inspect(root, True)
    engine.require(info.st_ino and not HERE.is_relative_to(root))
    return str(root), info.st_dev, info.st_ino, info.st_mtime_ns


def compare_worker(card, scope, cases, en, stop, mailbox):
    text = None
    try:
        if not stop.is_set() and comparison_scope(scope[0]) == scope:
            result = comparison.sources.compare(card, scope[0], cases)
            if not stop.is_set() and comparison_scope(scope[0]) == scope:
                text = comparison.render(card, result, en)
    except Exception:
        pass  # Do not forward OS paths, input strings or exception details.
    mailbox.put_nowait(text)


TASKS = {
    "desktop": ("Python / Tk 桌面开发", "检查 desktop.py、Python 和 Tcl，不打开项目窗口。"),
    "pytest": ("pytest 接口测试 · app.py 示例", "检查 app.py、tests 目录和 pytest 版本，不运行测试。"),
    "node": ("Node 前端准备 · Vite 示例", "检查 Node、package.json、package-lock.json 和 Vite 声明，不执行构建。"),
    "scout": ("API Scout 回归 · 项目专用示例", "仅用于以 scout.py 为根入口的 API Scout 示例，检查 tests 和 pytest 要求。"),
    "appium": ("Android · Appium 自动化", "Python 客户端：tests、版本声明和 Node 文件。服务端、驱动和设备需另验。"),
    "flask": ("Web / API · Flask 开发", "检查 app.py、Flask 元数据及项目版本要求，不启动服务。"),
    "pyinstaller": ("Windows · Python 打包", "检查 main.py、Windows、PyInstaller 元数据和版本要求，不执行打包。"),
}
EN = {
    "发行包元数据": "Package metadata",
    "核对解释器和最低版本": "Check the interpreter and minimum version",
    "核对项目根目录和入口文件": "Check the project root and entry file",
    "核对包元数据及支持的 Python": "Check metadata and Python support",
    "声明体检 · v1": "Declared checks · v1",
    "仅核对已确认的声明项。再次体检需重选目录。": "Confirmed items only. Choose a folder again for another run.",
    "发行包元数据缺失、无效或语法不支持": "Package metadata missing, invalid or unsupported",
    "Android 环境": "Android environment",
    "打包平台": "Build platform",
    "固定位置有 Node 文件，未核实服务端、SDK、驱动和设备": "Node file found. Server, SDK, driver and device unverified",
    "固定位置未确认 Node，未核实服务端、SDK、驱动和设备": "Node file unconfirmed. Server, SDK, driver and device unverified",
    "请人工核对 Node、Appium 服务端、Android SDK、驱动和设备": "Check Node, Appium server, Android SDK, driver and device manually",
    "缺少唯一可判定的版本声明": "No unambiguous supported version rule",
    "请确认项目中唯一且受支持的版本条件": "Confirm a single supported project constraint",
    "请核对发行包的 Python 版本要求": "Check the package’s Python requirement",
    "Android · Appium 自动化": "Android · Appium",
    "Python 客户端：tests、版本声明和 Node 文件。服务端、驱动和设备需另验。": "Python client: tests, version rules and Node file only. Verify server, drivers and device separately.",
    "Appium-Python-Client 发行包": "Appium-Python-Client package",
    "项目所需 Appium-Python-Client": "Required Appium-Python-Client",
    "Appium-Python-Client 所需 Python": "Python for Appium-Python-Client",
    "Web / API · Flask 开发": "Web / API · Flask",
    "检查 app.py、Flask 元数据及项目版本要求，不启动服务。": "Checks app.py, Flask metadata and version rules without starting a server.",
    "Flask 发行包": "Flask package",
    "项目所需 Flask": "Required Flask",
    "Flask 所需 Python": "Python for Flask",
    "Windows · Python 打包": "Windows · PyInstaller",
    "检查 main.py、Windows、PyInstaller 元数据和版本要求，不执行打包。": "Checks main.py, Windows, PyInstaller metadata and version rules. No build is run.",
    "PyInstaller 发行包": "PyInstaller package",
    "项目所需 PyInstaller": "Required PyInstaller",
    "PyInstaller 所需 Python": "Python for PyInstaller",
    "请选择任务": "Choose a task",
    "Python / Tk 桌面开发": "Python / Tk desktop",
    "pytest 接口测试 · app.py 示例": "pytest · app.py example",
    "Node 前端准备 · Vite 示例": "Node · Vite example",
    "API Scout 回归 · 项目专用示例": "API Scout · project example",
    "检查 desktop.py、Python 和 Tcl，不打开项目窗口。": "Checks desktop.py, Python and Tcl without opening the app.",
    "检查 app.py、tests 目录和 pytest 版本，不运行测试。": "Checks app.py, the tests folder and pytest version without running tests.",
    "检查 Node、package.json、package-lock.json 和 Vite 声明，不执行构建。": "Checks Node, package.json, package-lock.json and the Vite declaration without building.",
    "仅用于以 scout.py 为根入口的 API Scout 示例，检查 tests 和 pytest 要求。": "API Scout only. Checks scout.py at the root, tests and pytest requirements.",
    "请选择本机固定磁盘上的普通项目文件夹。不要使用网络地址、链接或磁盘根目录。": "Choose a regular folder on a fixed local drive. Network paths, links and drive roots are not allowed.",
    "请核对程序文件和固定任务配置，并使用项目目录外的可信 Python。": "Check the app files and built-in tasks. Use trusted Python outside the project.",
    "检查超时，未采用任何结果。请确认本机工具能正常响应后再试。": "Timed out. Results were discarded. Check that local tools respond and try again.",
    "没有收到可信的完整结果。请核对程序文件和本机工具后重试。": "No complete, verified result. Check the app files and local tools, then retry.",
    "开工体检": "Project preflight",
    "本机只读   /   不运行项目": "Local only   /   Read-only",
    "1   要完成的任务": "1   Task",
    "2   项目根目录": "2   Project folder",
    "选择目录…": "Browse…",
    "开始体检": "Check now",
    "取消检查": "Cancel",
    "清空": "Clear",
    "仅核对所选任务的前置条件。通过不保证应用能启动或测试能通过。": "Preflight only. READY does not guarantee success.",
    "不保存记录": "No history",
    "检查明细": "Check details",
    "状态": "Status",
    "检查项": "Check",
    "检查证据": "Evidence",
    "下一步": "Next step",
    "检查完成后，这里会列出每一项的依据和建议。": "Evidence and next steps will appear here after a check.",
    "等待体检": "Choose a task to begin",
    "选好任务和目录后，点击“开始体检”。不会修改项目或安装软件。": "Choose a task and folder, then select Check now. Nothing is installed or changed.",
    "选择本机项目根目录": "Choose a local project folder",
    "未能选择目录": "Could not select a folder",
    "请粘贴本机项目的完整目录路径。": "Paste the full local path to the project folder.",
    "请选择要完成的任务。": "Choose the task you want to prepare for.",
    "选择已变更": "Selection changed",
    "正在停止上次检查，完成后请重新体检。": "Stopping the previous check. Run a new check when it stops.",
    "还缺少选择": "More information needed",
    "请先选择任务。": "Choose a task first.",
    "请先选择项目所在的文件夹。": "Choose a project folder first.",
    "正在体检…": "Checking…",
    "正在核对本机工具、项目文件和版本要求，可随时取消。": "Checking tools, project files and versions. You can cancel at any time.",
    "无法启动检查": "Could not start the check",
    "请稍后再试。": "Try again shortly.",
    "正在取消…": "Cancelling…",
    "正在停止检查和相关探针。": "Stopping the check and its probes.",
    "检查提前结束，请重试。": "The check stopped early. Try again.",
    "已取消": "Cancelled",
    "没有保留本次结果，可以重新体检。": "Results discarded. You can start a new check.",
    "本次检查未完成": "Check incomplete",
    "前置检查通过  ·  READY": "Prerequisites met  ·  READY",
    "已核对的条件都满足。没有运行项目，也没有验证业务功能。": "All checked conditions passed. The project was not run and its behavior was not tested.",
    "有阻塞项  ·  BLOCKED": "Action needed  ·  BLOCKED",
    "还不能确认  ·  UNKNOWN": "More evidence needed  ·  UNKNOWN",
    "通过": "Pass",
    "阻塞": "Blocked",
    "未知": "Unknown",
    "Python 版本": "Python version",
    "Node 版本": "Node version",
    "Tcl 组件": "Tcl component",
    "pytest 发行包": "pytest package",
    "测试目录": "Test folder",
    "项目入口": "Entry point",
    "项目所需 Python": "Project Python",
    "测试所需 pytest": "Required pytest",
    "pytest 所需 Python": "Python for pytest",
    "前端所需 Node": "Required Node",
    "依赖锁文件": "Lockfile",
    "项目清单": "Project manifest",
    "清单格式": "Manifest format",
    "Vite 依赖": "Vite dependency",
    "无需处理": "No action needed",
    "核对所选目录和文件名": "Check the folder and filename",
    "手工核对链接、类型和权限": "Check links, type and permissions",
    "核对工具位置": "Check the tool location",
    "核对工具路径和执行权限": "Check the tool path and execute permission",
    "请用稳定版核对约束": "Check constraints using a stable release",
    "手动选择符合最低版本的工具": "Select a version meeting the minimum",
    "核对当前解释器及组件": "Check the interpreter and its components",
    "手动核对解释器环境": "Review the interpreter environment",
    "检查 UTF-8 JSON 和字段类型": "Check UTF-8 JSON and field types",
    "核对所需依赖及清单": "Check dependencies and the manifest",
    "手工核对依赖声明与实际解析": "Check declared dependencies and local resolution",
    "手工核对声明和实际版本": "Compare declared and installed versions",
    "手动选择满足约束的版本": "Select a version meeting all constraints",
    "缺少 pyproject.toml": "Missing pyproject.toml",
    "未声明、类型错误或表达式不支持": "Missing, wrong type or unsupported expression",
    "pyproject.toml 不安全、超限或格式无效": "Unsafe, oversized or invalid pyproject.toml",
    "指定位置没有找到工具": "Tool missing at the expected location",
    "确认本机使用的工具位置": "Confirm the local tool location",
    "工具路径被拒绝、超时或输出无效": "Tool path rejected, timeout or invalid output",
    "未取得有效版本": "No valid version found",
    "当前解释器未找到所需组件": "Component missing from this interpreter",
    "确认是否选中了项目根目录": "Confirm the project root folder",
    "已解析限定字段": "Selected fields parsed",
    "清单不安全、过大或格式无效": "Unsafe, oversized or invalid manifest",
    "清单未声明": "Not declared in the manifest",
    "无法确认声明": "Declaration not verified",
    "清单中有 Vite，尚未确认可用": "Vite declared, resolution unverified",
    "请开发者核对本地依赖能否被项目找到": "Check whether the project can resolve local dependencies",
    "运行依赖为空，未确定测试所需版本": "No runtime dependencies. Test version unknown",
    "查测试说明或向维护者确认，无需改运行依赖": "Check test docs or ask the maintainer. Leave runtime dependencies unchanged",
    "请查测试说明或向维护者确认版本，无需为此改动运行依赖": "Ask the maintainer or check test docs. Leave runtime dependencies unchanged",
    "核对 pyproject.toml 中的 Python 版本要求": "Check the Python requirement in pyproject.toml",
    "没有找到明确的 pytest 版本要求": "No explicit pytest version requirement found",
    "请查测试说明或向维护者确认版本": "Check test docs or ask the maintainer",
    "无法确认已装 pytest 支持哪些 Python 版本": "Python support for installed pytest is unknown",
    "核对 pytest 发行包中的 Python 版本要求": "Check the Python requirement of installed pytest",
    "无法确认项目要求哪个 Node 版本": "Required Node version unknown",
    "核对 package.json 中的 engines.node": "Check engines.node in package.json",
    "与项目维护者核对可用版本": "Confirm supported versions with the maintainer"
}


def english(text):
    """Translate validated UI vocabulary only. Keep literal filenames and constraints."""
    if text.startswith("实际 "):
        actual, sep, rule = text[3:].partition("，要求 ")
        if sep:
            return f"Installed {EN.get(actual, actual)} · Required {rule}"
    for tail, translated in (("  已找到", "  found"), ("  缺失", "  missing"),
                             ("  路径不安全、类型不符或不可读", "  unsafe, wrong type or unreadable"),
                             ("，已读取版本", " · version read"), ("，已初始化", " · initialized")):
        if text.endswith(tail):
            return text[:-len(tail)] + translated
    if "，最低 " in text:
        return text.replace("，最低 ", " · minimum ")
    return EN.get(text, text)


INK, MUTED, BG, LINE, TEAL = "#192D46", "#486078", "#F5F7FB", "#D8E1ED", "#12644F"
COLORS = {
    "READY": ("#E0F4EB", "#075B42"), "BLOCKED": ("#FDE9E6", "#992E25"),
    "UNKNOWN": ("#FFF1D5", "#875008"), "IDLE": ("#E8EFF5", "#24445C"),
    "BUSY": ("#DFF1F3", "#115F68"), "ERROR": ("#FDE9E6", "#992E25"),
}
STATES = {"PASS": "通过", "BLOCKED": "阻塞", "UNKNOWN": "未知"}
FONT = "Microsoft YaHei UI"


def awareness(user):
    try:
        context = user.GetThreadDpiAwarenessContext
        context.restype = wintypes.HANDLE
        mode = user.GetAwarenessFromDpiAwarenessContext
        mode.argtypes = [wintypes.HANDLE]
        return mode(context())  # 0 unaware, 1 system, 2 per-monitor
    except (AttributeError, OSError):
        try:
            return 1 if user.IsProcessDPIAware() else 0
        except (AttributeError, OSError):
            return -1


def request_dpi(user):
    """Called before Tk creates any HWND. Preserve an existing host policy."""
    before = awareness(user)
    attempts = []
    if before not in (1, 2):
        for name in ("SetProcessDpiAwarenessContext", "SetProcessDPIAware"):
            try:
                setter = getattr(user, name)
                args = ()
                if name == "SetProcessDpiAwarenessContext":
                    setter.argtypes = [wintypes.HANDLE]
                    args = (-2,)  # SYSTEM_AWARE, fixed for the process lifetime
                ctypes.set_last_error(0)
                ok = bool(setter(*args))
                error = 0 if ok else ctypes.get_last_error()
                attempts.append((name, ok, error))
                if ok or error == 5 or awareness(user) in (1, 2):
                    break
            except (AttributeError, OSError):
                attempts.append((name, False, None))
    return before, attempts, awareness(user)


def display_metrics(root, user, mode):
    # Work area and DPI must be in the calling thread's coordinate space.
    area = (0, 0, root.winfo_screenwidth(), root.winfo_screenheight())
    rect = wintypes.RECT()
    try:
        if (user.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)
                and rect.right > rect.left and rect.bottom > rect.top):
            area = rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top
    except (AttributeError, OSError):
        pass
    dpi = 96
    if mode in (1, 2):
        try:
            query = user.GetDpiForWindow
            query.argtypes = [wintypes.HWND]
            dpi = query(root.winfo_id())
        except (AttributeError, OSError):
            dpi = 0
        if not dpi:
            dpi = round(root.winfo_fpixels("1i"))
    return Layout(dpi, area)


class Layout:
    """Logical pixel sizes, converted once. Leave Tk's own scaling untouched."""
    def __init__(self, dpi, area):
        self.dpi = dpi if 96 <= dpi <= 768 else 96
        self.area = area
        native = self.dpi / 96
        # Leave space for non-client borders and title bar, including at high DPI.
        self.available = (max(1, area[2] - round(32 * native)),
                          max(1, area[3] - round(64 * native)))
        width, height = self.available
        self.scale = min(native, width / 820, height / 504)
        self.compact = height < 590 * self.scale

    def px(self, value):
        return max(1, round(value * self.scale))

    def gap(self, value):
        return self.px(value * (0.60 if self.compact else 1))

    def place(self, window, preview=False):
        left, top, width, height = self.area
        preferred = (620, 480) if preview else (1100, 808)
        minimum = (480, 360) if preview else (820, 504 if self.compact else 590)
        w, h = (min(limit, self.px(size)) for limit, size in zip(self.available, preferred))
        window.minsize(min(w, self.px(minimum[0])), min(h, self.px(minimum[1])))
        x = max(0, left + (width - w) // 2 - self.px(8))
        y = max(0, top + (height - h) // 2 - self.px(24))
        window.geometry(f"{w}x{h}+{x}+{y}")


def label(parent, text="", *, size=15, bold=False, color=INK, bg=None, **kwargs):
    return tk.Label(parent, text=text, bg=bg or parent.cget("bg"), fg=color,
                    font=(FONT, -parent._root().layout.px(size), "bold" if bold else "normal"),
                    anchor="w", justify="left", bd=0, **kwargs)


class Window(tk.Tk):
    def __init__(self):
        user = ctypes.WinDLL("user32.dll", winmode=0x800, use_last_error=True)
        self.dpi_result = request_dpi(user)
        super().__init__()
        self.layout = display_metrics(self, user, self.dpi_result[2])

    def readprofile(self, *args):
        # Never source per-user Tk or Python startup files.
        pass


def worker(key, path, cancel, mailbox):
    # No Tk objects or callbacks cross this boundary.
    try:
        result = engine.run(key, path, cancel)
    except engine.Cancelled:
        result = ("CANCEL", None)
    except engine.BadDirectory:
        result = ("ERROR", "请选择本机固定磁盘上的普通项目文件夹。不要使用网络地址、链接或磁盘根目录。")
    except engine.InvalidSetup:
        result = ("ERROR", "请核对程序文件和固定任务配置，并使用项目目录外的可信 Python。")
    except TimeoutError:
        result = ("ERROR", "检查超时，未采用任何结果。请确认本机工具能正常响应后再试。")
    except Exception:
        result = ("ERROR", "没有收到可信的完整结果。请核对程序文件和本机工具后重试。")
    mailbox.put(result)


# Share only fixed vocabulary. No paths, evidence, raw advice or versions.
SHARE_TASKS = {
    "desktop": ("Python / Tk 桌面开发", "Python / Tk desktop"),
    "pytest": ("pytest 接口测试示例", "pytest API test example"),
    "node": ("Node 前端准备", "Node frontend"),
    "scout": ("pytest 专用回归示例", "pytest regression example"),
    "appium": ("Android · Appium 自动化", "Android · Appium"),
    "flask": ("Web / API · Flask 开发", "Web / API · Flask"),
    "pyinstaller": ("Windows · Python 打包", "Windows · PyInstaller"),
}
SHARE_STEPS = {
    "android.runtime": ("人工核对服务端、SDK、驱动和设备", "Check the server, SDK, driver and device manually"),
    "host.windows": ("核对 Windows 打包平台", "Check the Windows build host"),
    "appium": ("核对 Appium-Python-Client 的元数据", "Check Appium-Python-Client metadata"),
    "project.appium": ("核对项目的版本声明", "Check the project version constraint"),
    "appium.python": ("核对发行包所需 Python", "Check Python support for this package"),
    "flask": ("核对 Flask 的元数据", "Check Flask metadata"),
    "project.flask": ("核对项目的版本声明", "Check the project version constraint"),
    "flask.python": ("核对发行包所需 Python", "Check Python support for this package"),
    "pyinstaller": ("核对 PyInstaller 的元数据", "Check PyInstaller metadata"),
    "project.pyinstaller": ("核对项目的版本声明", "Check the project version constraint"),
    "pyinstaller.python": ("核对发行包所需 Python", "Check Python support for this package"),
    "python": ("核对解释器和最低版本", "Check the interpreter and minimum version"),
    "node": ("核对 Node 位置和最低版本", "Check the Node location and minimum version"),
    "tcl": ("检查当前 Python 的 Tcl 支持", "Check Tcl support in the selected Python"),
    "pytest": ("核对当前解释器的 pytest 元数据", "Check pytest metadata for this interpreter"),
    "entry": ("核对项目根目录和入口文件", "Check the project root and entry file"),
    "tests": ("核对测试目录及读取权限", "Check the test folder and read access"),
    "project.python": ("核对项目声明的 Python 版本要求", "Review the project’s Python requirement"),
    "project.pytest": ("查阅测试说明，确认 pytest 要求", "Confirm the pytest requirement in the test docs"),
    "pytest.python": ("核对 pytest 支持的 Python 版本", "Check which Python versions pytest supports"),
    "engine": ("核对前端清单的 Node 要求", "Review the Node requirement in the manifest"),
    "lock": ("核对锁文件位置和读取权限", "Check the lockfile location and read access"),
    "manifest": ("核对项目清单位置和读取权限", "Check the manifest location and read access"),
    "metadata": ("检查清单格式和字段类型", "Review manifest syntax and field types"),
    "dep.vite": ("核对 Vite 声明和本地依赖解析", "Check the Vite declaration and local resolution"),
}
SHARE_ORDER = ("BLOCKED", "UNKNOWN", "PASS")


def share_summary(key, status, rows, en):
    """Reduce a completed result to fixed labels, counts and next steps."""
    if key not in SHARE_TASKS or not 4 <= len(rows) <= 7:
        return ""
    labels = {engine.LABELS[k]: k for k in SHARE_STEPS}
    groups = {code: [] for code in SHARE_ORDER}
    for code, name, _, _ in rows:
        if type(code) is not str or code not in groups:
            return ""
        item = labels.get(name) if type(name) is str else None
        groups[code].append(item)
    verdict = "BLOCKED" if groups["BLOCKED"] else "UNKNOWN" if groups["UNKNOWN"] else "READY"
    if status != verdict:
        return ""
    lines = ["TaskReady  ·  " + SHARE_TASKS[key][en], verdict,
             "   /   ".join(f"{english(STATES[c]) if en else STATES[c]} {len(groups[c])}"
                            for c in SHARE_ORDER)]
    for code in SHARE_ORDER:
        if not groups[code]:
            continue
        lines.append("")
        lines.append(code if en else STATES[code] + "  ·  " + code)
        for item in groups[code]:
            name = engine.LABELS[item] if item else "其他前置条件"
            if en:
                name = english(name) if item else "Other prerequisite"
            step = SHARE_STEPS.get(item, ("请人工核对任务要求", "Review the task requirements"))
            lines.append("• " + name + (" — " + step[en] if code != "PASS" else ""))
    lines.extend(("", "Preflight only. The project was not run. READY does not guarantee success."
                  if en else "仅检查前置条件，未运行项目。READY 不保证实际运行成功。"))
    return "\n".join(lines)


def declared_summary(selection, status, rows, en):
    keys = [k for k, _ in selection.declaration.checks]
    if (not 1 <= len(rows) == len(keys) <= 3
            or status != engine.rules.verdict([{"status": r[0]} for r in rows])):
        return ""
    labels = engine.declared.LABELS
    steps = {declarations.VERSION: "核对解释器和最低版本", declarations.ENTRY: "核对项目根目录和入口文件",
             declarations.PACKAGE: "核对包元数据及支持的 Python"}
    tr = english if en else lambda x: x
    lines = ["TaskReady · " + ("Declared checks" if en else "声明体检"), status]
    for code in SHARE_ORDER:
        lines.append(code + " " + str(sum(r[0] == code for r in rows)))
        for key, row in zip(keys, rows):
            if row[0] not in SHARE_ORDER or row[1] != labels[key]:
                return ""
            if row[0] == code:
                lines.append(tr(labels[key]) + ("" if code == "PASS" else " · " + tr(steps[key])))
    lines.append("Preflight only. READY does not guarantee success." if en else "仅核对声明项。READY 不保证实际运行成功。")
    return "\n".join(lines)


# Display titles are not declaration names. The v1 vocabulary remains closed.
PRESETS = (
    (("FastAPI · Web 接口", "FastAPI · Web API"), ("接口开发", "Web API"), "app", "fastapi"),
    (("Requests · HTTP 接口测试", "Requests · HTTP tests"), ("接口测试", "API Test"), None, "requests"),
    (("Selenium · 网页自动化", "Selenium · Web automation"), ("网页自动化", "Web Test"), None, "selenium"),
    (("OpenAI · SDK 应用", "OpenAI · SDK app"), ("模型应用", "Python App"), "main", "openai"),
    (("SQLAlchemy · 数据库应用", "SQLAlchemy · Database app"), ("数据库应用", "App Dev"), "main", "sqlalchemy"),
    (("Pandas · 数据分析", "Pandas · Data analysis"), ("数据分析", "Python Demo"), "main", "pandas"),
)


class App:
    def __init__(self, root):
        self.root = root
        self.task = tk.StringVar(root, "")
        self.path = tk.StringVar(root, "")
        self.thread = None
        self.comparing = False
        self.delta_timer = None
        self.compare_timer = None
        self.closing = False
        self.completed = self.preview = None
        self.revision = 0
        self.rows = []
        self.en = self.switching = False
        self.captions = []
        root.title("TaskReady   ·   开工体检")
        root.configure(bg=BG)
        self.px, self.gap = root.layout.px, root.layout.gap
        root.layout.place(root)
        root.protocol("WM_DELETE_WINDOW", self.close)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("TCombobox", padding=self.px(8), arrowsize=self.px(14), bordercolor="#AEC0CA", arrowcolor=INK)
        style.map("TCombobox", fieldbackground=[("readonly", "white")],
                  foreground=[("readonly", INK)], selectforeground=[("readonly", INK)],
                  selectbackground=[("readonly", "white")])
        root.option_add("*TCombobox*Listbox.font", (FONT, -self.px(16)))
        style.configure("Vertical.TScrollbar", arrowsize=self.px(13), background="#DCE7EC", troughcolor="white")
        header = tk.Frame(root, bg=INK, padx=self.px(24), pady=self.gap(13))
        header.pack(fill="x")
        logo = tk.Canvas(header, width=self.px(34), height=self.px(34), bg=INK, highlightthickness=0)
        logo.pack(side="left", padx=(0, self.px(12)))
        logo.create_oval(*map(self.px, (1, 1, 33, 33)), fill="#57DAC0", outline="")
        logo.create_line(*map(self.px, (9, 17, 15, 23, 26, 11)), width=self.px(3), fill=INK, capstyle=tk.ROUND)
        label(header, "TaskReady", size=23, color="white", bold=True).pack(side="left")
        self.caption(header, "开工体检", size=17, color="#D4E5EC").pack(side="left", padx=self.px(16))
        self.language = self.button(header, "English", self.toggle)
        self.language.configure(bg="#314961", fg="white", activebackground="#45627E",
                                activeforeground="white", font=(FONT, -self.px(14)), pady=self.gap(5))
        self.language.pack(side="right", padx=(self.px(20), 0))
        self.caption(header, "本机只读   /   不运行项目", color="#AAF1DE", size=14).pack(side="right")

        panel = tk.Frame(root, bg="white", padx=self.px(18), pady=self.gap(14), highlightbackground=LINE, highlightthickness=1)
        panel.pack(fill="x", padx=self.px(24), pady=(self.gap(18), self.gap(12)))
        panel.grid_columnconfigure(1, weight=1)
        self.caption(panel, "1   要完成的任务", bold=True).grid(row=0, column=0, sticky="w", pady=(0, self.gap(7)))
        self.caption(panel, "2   项目根目录", bold=True).grid(row=0, column=1, sticky="w", pady=(0, self.gap(7)))
        self.combo = ttk.Combobox(panel, state="readonly", values=self.options(), width=26,
                                  textvariable=self.task, font=(FONT, -self.px(15)))
        self.combo.set("请选择任务")
        self.combo.grid(row=1, column=0, sticky="nsew", padx=(0, self.px(18)))
        self.combo.bind("<MouseWheel>", lambda e: "break")
        field = tk.Frame(panel, bg="white", highlightthickness=1,
                         highlightbackground="#AEC0CA", highlightcolor=TEAL)
        field.grid(row=1, column=1, sticky="nsew")
        self.entry = tk.Entry(field, textvariable=self.path, width=10, font=(FONT, -self.px(15)), relief="flat",
                              exportselection=False, fg=INK, insertbackground=TEAL)
        self.entry.pack(fill="both", expand=True, padx=self.px(9), pady=self.gap(5))
        self.browse = self.button(panel, "选择目录…", self.choose)
        self.browse.grid(row=1, column=2, padx=(self.px(9), 0), sticky="nsew")
        self.start_btn = self.button(panel, "开始体检", self.start, primary=True)
        self.start_btn.grid(row=1, column=3, padx=(self.px(14), 0), sticky="nsew")
        self.cancel_btn = self.button(panel, "取消检查", self.cancel)
        self.hint = label(panel, "", color=MUTED, size=14)
        self.hint.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(self.gap(9), 0))
        panel.bind("<Configure>", lambda e: self.hint.configure(wraplength=max(self.px(240), e.width - self.px(42))))
        self.banner = tk.Frame(root, padx=self.px(17), pady=self.gap(12))
        self.banner.pack(fill="x", padx=self.px(24))
        self.title = label(self.banner, size=19, bold=True)
        self.title.pack(fill="x")
        self.message = label(self.banner, size=15)
        self.message.pack(fill="x", pady=(self.gap(4), 0))
        self.banner.bind("<Configure>", lambda e: self.message.configure(wraplength=max(self.px(300), e.width - self.px(40))))

        footer = tk.Frame(root, bg=BG)
        footer.pack(side="bottom", fill="x", padx=self.px(24), pady=(self.gap(8), self.gap(13)))
        self.caption(footer, "仅核对所选任务的前置条件。通过不保证应用能启动或测试能通过。", color=MUTED, size=13).pack(side="left")
        self.card = None
        self.card_btn = self.button(footer, "", self.open_card)
        self.card_btn.configure(pady=self.gap(2), padx=self.px(7), font=(FONT, -self.px(13)), fg=TEAL)
        self.card_btn.pack(side="right")
        self.custom = self.approval = None
        self.retained = self.pending = self.import_win = None
        self.selecting = False
        self.import_btn = self.button(footer, "", self.manage_import)
        self.import_btn.configure(pady=self.gap(2), font=(FONT, -self.px(13)), fg=TEAL)
        self.import_btn.pack(side="right")
        self.new_btn = self.button(footer, "", self.new_task)
        self.new_btn.configure(pady=self.gap(2), font=(FONT, -self.px(13)), fg=TEAL)
        self.new_btn.pack(side="right", padx=self.px(6))
        self.import_caption()
        section = tk.Frame(root, bg=BG)
        section.pack(fill="x", padx=self.px(24), pady=(self.gap(14), self.gap(8)))
        self.caption(section, "检查明细", size=17, bold=True).pack(side="left")
        self.clear_btn = self.button(section, "清空", self.clear)
        self.clear_btn.configure(pady=self.gap(3), font=(FONT, -self.px(14)), bg=BG, fg=TEAL)
        self.clear_btn.pack(side="right", padx=(self.px(12), 0))
        self.share_btn = self.button(section, "查看可分享摘要", self.open_preview)
        self.share_btn.configure(pady=self.gap(4), font=(FONT, -self.px(14)), fg=TEAL, disabledforeground="#597180")
        self.share_btn.pack(side="right", padx=(self.px(14), 0))
        self.counts = label(section, size=14, color=MUTED)
        self.counts.pack(side="right")
        table = tk.Frame(root, bg="white", highlightbackground=LINE, highlightthickness=1)
        table.pack(fill="both", expand=True, padx=self.px(24))
        head = tk.Frame(table, bg="#E5EDF1")
        head.pack(fill="x")
        head_inner = tk.Frame(head, bg="#E5EDF1")
        scroll = ttk.Scrollbar(table, orient="vertical")
        head_inner.pack(fill="x", padx=(0, scroll.winfo_reqwidth()))
        self.columns(head_inner)
        for i, name in enumerate(("状态", "检查项", "检查证据", "下一步")):
            self.caption(head_inner, name, bold=True, size=14, color=MUTED).grid(row=0, column=i, sticky="ew", padx=self.px(12), pady=self.gap(9))
        scroll.pack(side="right", fill="y")
        self.canvas = tk.Canvas(table, bg="white", highlightthickness=0, yscrollcommand=scroll.set, height=self.px(100))
        self.canvas.pack(fill="both", expand=True)
        scroll.config(command=self.canvas.yview)
        self.body = tk.Frame(self.canvas, bg="white")
        self.window = self.canvas.create_window(0, 0, anchor="nw", window=self.body)
        self.canvas.bind("<Configure>", self.resize)
        self.body.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        root.bind("<MouseWheel>", self.scroll)
        root.bind("<Escape>", lambda e: self.cancel())
        self.entry.bind("<Return>", lambda e: self.start())
        self.task.trace_add("write", self.changed)
        self.path.trace_add("write", self.changed)
        self.refresh_hint()
        self.reset()

    def tr(self, text):
        return english(text) if self.en else text

    def caption(self, parent, text, **style):
        widget = label(parent, text, **style)
        self.captions.append((widget, text))
        return widget

    def options(self):
        return [self.tr(title) for title, _ in TASKS.values()]

    def key(self):
        return next((key for key, (name, _) in TASKS.items()
                     if self.task.get() == self.tr(name)), None)

    def refresh_hint(self):
        if self.custom:
            self.hint.configure(text=self.tr("仅核对已确认的声明项。再次体检需重选目录。"))
            return
        key = self.key()
        self.hint.configure(text=self.tr(TASKS[key][1] if key else "请选择要完成的任务。"))

    def import_caption(self):
        caption = "Card v2" if self.en else "需求卡 v2"
        self.card_btn.configure(text=caption + (" ✓" if self.card else ""))
        text = ("Manage JSON" if self.en else "管理已保留声明") if self.retained else (
            "Import JSON" if self.en else "导入任务 JSON")
        self.import_btn.configure(text=text)
        self.new_btn.configure(text="New custom task" if self.en else "新建自定义任务")

    def dismiss_import(self):
        if self.delta_timer is not None:
            self.root.after_cancel(self.delta_timer)
            self.delta_timer = None
        if self.compare_timer is not None:
            self.root.after_cancel(self.compare_timer)
            self.compare_timer = None
        if self.comparing:
            self.cancel_event.set()
        self.approval = None
        win, self.import_win = self.import_win, None
        self.pending = None
        if win is not None:
            win.destroy()

    def open_card(self):
        if self.thread or self.closing or self.selecting or self.import_win:
            return
        self.dismiss_preview()
        win = self.import_win = tk.Toplevel(self.root)
        win.withdraw()
        win.transient(self.root)
        win.configure(bg=BG, padx=self.px(14), pady=self.gap(10))
        self.root.layout.place(win, preview=True)

        def tr(zh, en):
            return en if self.en else zh

        def active():
            return (self.import_win is win and not self.closing and not self.selecting
                    and not self.thread)

        def cancel():
            if win is self.import_win:
                self.dismiss_import()

        win.title(tr("需求卡 v2", "Task card v2"))
        win.protocol("WM_DELETE_WINDOW", cancel)
        win.bind("<Escape>", lambda _: cancel())
        note = tr("保留后可比较环境或导出声明。不执行项目，不分享结果。",
                  "Keep to compare or export. No project runs or result sharing.")
        label(win, note, size=14, bold=True, color=TEAL, wraplength=self.px(432)).pack(fill="x")
        actions = tk.Frame(win, bg=BG)
        actions.pack(side="bottom", fill="x", pady=(self.gap(4), 0))

        def button(parent, zh, en, command, primary=False):
            b = self.button(parent, tr(zh, en), command, primary)
            b.configure(font=(FONT, -self.px(14)), padx=self.px(8), pady=self.gap(4))
            return b

        self.card_cancel = button(actions, "取消", "Cancel", cancel)
        self.card_cancel.pack(side="right")
        form = tk.Frame(win, bg=BG)
        form.pack(fill="both", expand=True)
        bar = tk.Frame(form, bg=BG)
        bar.pack(fill="x", pady=self.gap(3))
        self.card_hint = label(form, size=13, color=MUTED, wraplength=self.px(428))
        self.card_hint.pack(side="bottom", fill="x")
        self.card_hint.configure(text=tr("名称示例「接口开发」。版本如 3.11.0。每包至少填一个界限。",
                                         "Name e.g. Web API. Use 3.11.0 format. Set ≥1 bound per package."))
        area = tk.Frame(form, bg=BG)
        area.pack(fill="both", expand=True)
        scroll = ttk.Scrollbar(area, orient="vertical")
        scroll.pack(side="right", fill="y")
        canvas = tk.Canvas(area, highlightthickness=0, bg=BG, yscrollcommand=scroll.set)
        canvas.pack(fill="both", expand=True)
        scroll.configure(command=canvas.yview)
        grid = tk.Frame(canvas, bg=BG)
        slot = canvas.create_window(0, 0, anchor="nw", window=grid)
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(slot, width=e.width))
        grid.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        for i, weight in enumerate((3, 2, 2)):
            grid.columnconfigure(i, weight=weight)

        def reveal(e):
            y = e.widget.winfo_y()
            if y < canvas.canvasy(0) or y + e.widget.winfo_height() > canvas.canvasy(canvas.winfo_height()):
                canvas.yview_moveto(y / max(grid.winfo_height(), 1))

        def field(row, col, options=None, span=1):
            style = dict(font=(FONT, -self.px(14)), width=8, exportselection=False)
            if options is None:
                box = ttk.Entry(grid, **style)
            else:
                box = ttk.Combobox(grid, state="readonly", values=options, **style)
                box.current(0)
            box.grid(row=row, column=col, columnspan=span, sticky="ew", padx=2, pady=2)
            box.bind("<FocusIn>", reveal)
            return box

        label(grid, tr("名称", "Name"), size=14).grid(row=0, column=0, sticky="w")
        self.card_name = field(0, 1, span=2)
        label(grid, tr("项目入口", "Entry"), size=14).grid(row=1, column=0, sticky="w")
        skip = tr("跳过", "Skip")
        self.card_entry = field(1, 1, (skip, *(k + ".py" for k in cards.FILES)), 2)
        for i, title in enumerate((tr("组件", "Component"), tr("最低 ≥", "Minimum ≥"),
                                   tr("上限 <", "Before <"))):
            label(grid, title, size=13, color=MUTED).grid(row=2, column=i, sticky="w")
        label(grid, "Python", size=14).grid(row=3, column=0, sticky="w")
        self.card_python = (field(3, 1), field(3, 2))
        self.card_python[0].insert(0, "3.11.0")
        packages = tuple(cards.ENTRIES)
        names = (skip, *(engine.declared.PACKAGES[k][1] for k in packages))
        self.card_rows = [(field(i, 0, names), field(i, 1), field(i, 2))
                          for i in range(4, 4 + cards.MAX_PACKAGES)]

        def editing():
            return active() and form.winfo_manager() == "pack"

        def preview(card, saved=False):
            if not editing():
                return
            form.pack_forget()
            self.card_review.pack_forget()
            panel = tk.Frame(win, bg=BG)
            panel.pack(fill="both", expand=True)
            title = tr("已保留", "Retained") if saved else tr("请核对", "Review")
            label(panel, title + " · v2", bold=True).pack(fill="x", pady=self.gap(5))
            if saved:
                def compare_card():
                    if current() and self.card is card:
                        self.choose_comparison(win, card)

                self.compare_btn = button(panel, "选择目录并预览环境比较…",
                                          "Choose folder and review comparison…", compare_card, True)
                self.compare_btn.pack(fill="x", pady=(0, self.gap(5)))

                def compare_requirements():
                    if current() and self.card is card:
                        self.choose_delta(win, card)

                self.delta_btn = button(panel, "选择另一张 v2 卡，查看条件差异…",
                                        "Choose another v2 card to compare rules…", compare_requirements)
                self.delta_btn.pack(fill="x", pady=(0, self.gap(5)))
            lines = [tr("名称 · ", "Name · ") + card.name]
            for check in card.checks:
                if check.id == cards.ENTRY:
                    lines.append(tr("入口 · ", "Entry · ") + check.target + ".py")
                    continue
                title = "Python" if check.id == cards.PYTHON else engine.declared.PACKAGES[check.target][1]
                terms = [op + ".".join(map(str, v)) for op, v in
                         zip(("≥ ", "< "), check.bounds, strict=True) if v is not None]
                lines.append(title + "   " + "   ".join(terms))
            view = self.card_text = tk.Text(panel, wrap="char", width=1, height=1, bd=0,
                                            font=(FONT, -self.px(15)), exportselection=False,
                                            padx=self.px(8), pady=self.gap(6), fg=INK)
            side = ttk.Scrollbar(panel, command=view.yview)
            side.pack(side="right", fill="y")
            view.pack(fill="both", expand=True)
            view.insert("1.0", "\n\n".join(lines))
            view.configure(state="disabled", yscrollcommand=side.set)

            def current():
                return active() and panel.winfo_exists() and self.card_text is view

            def back():
                if current():
                    panel.destroy()
                    accept.destroy()
                    self.card_back.destroy()
                    if saved:
                        export.destroy()
                    form.pack(fill="both", expand=True)
                    self.card_review.pack(side="left")

            def commit():
                if current():
                    self.card = None if saved else card
                    self.import_caption()
                    cancel()

            if saved:
                def export_card():
                    if current() and self.card is card:
                        self.choose_export(win, card=card)

                export = self.card_export = button(actions, "导出 v2 JSON…", "Export v2 JSON…",
                                                   export_card, True)
                export.pack(side="left", padx=(0, self.px(5)))
                accept = button(actions, "清除 v2", "Clear v2", commit)
            elif self.card:
                accept = button(actions, "确认替换 v2", "Replace v2", commit, True)
            else:
                accept = button(actions, "确认保留 v2", "Keep v2", commit, True)
            self.card_accept = accept
            accept.pack(side="left")
            self.card_back = button(actions, "返回", "Back", back)
            self.card_back.pack(side="left", padx=self.px(6))
            view.focus_set()

        def bounds(low, high):
            return {k: box.get() for k, box in (("minimum", low), ("before", high)) if box.get()}

        def review():
            if not editing():
                return
            try:
                checks = [{"id": cards.PYTHON, "params": bounds(*self.card_python)}]
                index = self.card_entry.current()
                if index < 0:
                    raise ValueError
                if index:
                    checks.append({"id": cards.ENTRY, "params": {"entryId": cards.FILES[index-1]}})
                for choice, low, high in self.card_rows:
                    index = choice.current()
                    params = bounds(low, high)
                    if index < 0 or (not index and params):
                        raise ValueError
                    if index:
                        params["packageId"] = packages[index-1]
                        checks.append({"id": cards.PACKAGE, "params": params})
                data = {"schemaVersion": 2, "name": self.card_name.get(), "checks": checks}
                card = cards.parse(json.dumps(data, ensure_ascii=False).encode("utf8"))
            except (ValueError, tk.TclError):
                self.card_hint.configure(fg="#A43020", text=tr(
                    "请核对名称、入口、重复包和三段版本。Python 最低 3.11.0，低于 3.15.0。",
                    "Check name, entry, duplicate packages and bounds. Python ≥ 3.11.0 and < 3.15.0."))
                return
            preview(card)

        def choose():
            if not editing():
                return
            self.selecting = True
            try:
                path = filedialog.askopenfilename(parent=win, initialdir=str(HERE),
                                                  filetypes=(("JSON", "*.json"),),
                                                  title=tr("选择本机 v2 声明", "Choose local v2 JSON"))
                if not path or self.import_win is not win or self.closing:
                    return
                card = cards.parse(declarations.read_bytes(path, engine.rules))
            except (OSError, ValueError, tk.TclError, OverflowError):
                if self.import_win is win:
                    self.card_hint.configure(fg="#A43020", text=tr(
                        "无法导入。请选择本机普通 v2 JSON 文件，最多 8192 字节。",
                        "Use a regular local v2 JSON file up to 8192 bytes."))
                return
            finally:
                self.selecting = False
            preview(card)

        self.card_load = button(bar, "导入 v2 JSON", "Import v2 JSON", choose)
        self.card_load.pack(side="left")
        if self.card:
            self.card_show = button(bar, "查看已保留 v2", "View retained v2", lambda: preview(self.card, True))
            self.card_show.pack(side="right")
        self.card_review = button(actions, "预览 v2", "Preview v2", review, True)
        self.card_review.pack(side="left")
        win.deiconify()
        win.grab_set()
        self.card_name.focus_set()

    def choose_delta(self, owner, old):
        revision, retained, en = self.revision, self.retained, self.en

        def valid(window):
            return (window is self.import_win and not self.closing and not self.thread
                    and self.revision == revision and self.en == en and self.card is old
                    and self.retained is retained and not self.pending and not self.approval)

        if owner is None or self.selecting or not valid(owner) or type(old) is not cards.Card:
            return
        self.selecting = True
        try:
            path = filedialog.askopenfilename(
                parent=owner, initialdir=str(HERE), filetypes=(("JSON", "*.json"),),
                title="Choose the new v2 card for comparison" if en else "选择要对照的新 v2 需求卡")
            if not path or not valid(owner):
                return
            new = cards.parse(declarations.read_bytes(path, engine.rules))
            summary = checklist_view.preview(old, new, en)
        except (ValueError, OSError, OverflowError, tk.TclError):
            if valid(owner):
                self.delta_btn.configure(text=("Choose a valid local v2 JSON (≤ 8 KiB) · Retry" if en else
                                               "请重选有效本机 v2 JSON（最多 8 KiB）"))
            return
        finally:
            self.selecting = False
        if not valid(owner):
            return
        self.dismiss_import()
        win = self.import_win = tk.Toplevel(self.root)
        win.withdraw()
        win.transient(self.root)
        win.configure(bg=BG, padx=self.px(14), pady=self.gap(10))
        self.root.layout.place(win, preview=True)
        win.title("TaskReady · " + ("Card differences" if en else "需求卡差异"))
        title = label(win, "Old → New · Review changes" if en else "旧 → 新 · 核对条件差异",
                      size=17, bold=True)
        title.pack(fill="x")
        label(win, "Local only. No checks run. Closes after 2 minutes." if en else
              "仅本地计算，不启动体检。当前页面 2 分钟后关闭。",
              size=13, color=MUTED, wraplength=self.px(428)).pack(fill="x")
        actions = tk.Frame(win, bg=BG)
        actions.pack(side="bottom", fill="x", pady=(self.gap(6), 0))
        scroll = ttk.Scrollbar(win)
        scroll.pack(side="right", fill="y", pady=self.gap(6))
        box = self.delta_text = tk.Text(win, width=1, height=1, wrap="char", bd=0, undo=False,
                                        exportselection=False, font=(FONT, -self.px(14)),
                                        padx=self.px(8), pady=self.gap(6), fg=INK,
                                        yscrollcommand=scroll.set)
        scroll.configure(command=box.yview)
        box.pack(fill="both", expand=True, pady=self.gap(6))
        for event in ("<<Copy>>", "<<Cut>>", "<Control-Insert>", "<Control-c>", "<Control-C>"):
            box.bind(event, lambda _: "break")

        def show(text):
            box.configure(state="normal")
            box.delete("1.0", "end")
            box.insert("1.0", text)
            box.configure(state="disabled")
            box.yview_moveto(0)

        def cancel():
            if self.import_win is win:
                self.dismiss_import()

        def expire_after_two_minutes():
            if self.delta_timer is not None:
                self.root.after_cancel(self.delta_timer)
            self.delta_timer = self.root.after(120000, cancel)

        used = False
        deadline = time.monotonic() + 120

        def confirm():
            nonlocal used
            if used or self.import_win is not win:
                return
            used = True
            if (not valid(win) or self.selecting or not win.winfo_viewable()
                    or time.monotonic() >= deadline or box.cget("state") != "disabled"
                    or box.get("1.0", "end-1c") != summary):
                cancel()
                return
            self.delta_confirm.destroy()
            try:
                result = checklist_view.checklist(old, new, en)
            except (ValueError, TypeError, KeyError):
                cancel()
                return
            title.configure(text="Evidence needed for the new card" if en else "新卡待核证据清单")
            show(result)
            self.delta_cancel.configure(text="Close" if en else "关闭")
            expire_after_two_minutes()

        win.protocol("WM_DELETE_WINDOW", cancel)
        win.bind("<Escape>", lambda _: cancel())
        self.delta_cancel = self.button(actions, "Cancel" if en else "取消", cancel)
        self.delta_cancel.pack(side="right")
        self.delta_confirm = self.button(actions, "Show checklist" if en else "确认查看待核清单",
                                         confirm, True)
        self.delta_confirm.pack(side="left")
        show(summary)
        expire_after_two_minutes()
        win.deiconify()
        win.grab_set()

    def choose_comparison(self, owner, card):
        revision, retained, en = self.revision, self.retained, self.en

        def valid(win):
            return (self.import_win is win and not self.closing and self.card is card
                    and self.retained is retained and self.en == en and self.revision == revision
                    and not self.pending and not self.approval)

        if self.thread or self.selecting or not valid(owner) or type(card) is not cards.Card:
            return
        self.selecting = True
        try:
            path = filedialog.askdirectory(parent=owner, mustexist=True, title=(
                "Select a local sample project" if en else "选择本机合成项目目录"))
            if not path or not valid(owner):
                return
            scope = comparison_scope(path)
            cases = comparison.scenarios(card)
            summary = comparison.scope(card, scope[0], en) + ("\nReview expires in 2 min. Results clear after 30 s." if en else
                                                               "\n预览 2 分钟后过期，结果显示 30 秒后清除。")
        except (OSError, ValueError, engine.BadDirectory, tk.TclError, OverflowError):
            if valid(owner):
                self.compare_btn.configure(text="Invalid folder · retry" if en else "目录不可用，重新选择")
            return
        finally:
            self.selecting = False
        if self.thread or not valid(owner):
            return
        self.dismiss_import()
        win = self.import_win = tk.Toplevel(self.root)
        win.withdraw()
        win.transient(self.root)
        win.configure(bg=BG, padx=self.px(14), pady=self.gap(12))
        self.root.layout.place(win, preview=True)
        win.title("TaskReady · " + ("Compare environments" if en else "环境比较"))
        heading = label(win, "Review scope and sources" if en else "核对比较范围和来源", size=17, bold=True)
        heading.pack(fill="x")
        actions = tk.Frame(win, bg=BG)
        actions.pack(side="bottom", fill="x", pady=(self.gap(8), 0))
        side = ttk.Scrollbar(win)
        side.pack(side="right", fill="y", pady=self.gap(6))
        box = self.compare_text = tk.Text(win, width=1, height=1, wrap="char", bd=0,
                                          exportselection=False, font=(FONT, -self.px(14)),
                                          padx=self.px(8), pady=self.gap(6), fg=INK,
                                          yscrollcommand=side.set)
        side.configure(command=box.yview)
        box.pack(fill="both", expand=True, pady=self.gap(6))
        box.bind("<<Copy>>", lambda _: "break")
        stop = threading.Event()
        used = False
        error = ("Comparison unavailable. Review the folder and try again." if en else
                 "无法完成本次比较。请核对目录后重新选择。")

        def display(text):
            box.configure(state="normal")
            box.delete("1.0", "end")
            box.insert("1.0", text)
            box.configure(state="disabled")
            box.yview_moveto(0)

        def expire():
            nonlocal used
            if self.import_win is win:
                used = True
                self.compare_timer = None
                if self.compare_confirm.winfo_exists():
                    self.compare_confirm.destroy()
                heading.configure(text="Expired" if en else "已过期")
                display("Close and review the scope again." if en else "请关闭窗口，重新选择并核对范围。")
                self.compare_cancel.configure(text="Close" if en else "关闭")

        def finish(text):
            heading.configure(text="Comparison" if en else "比较结果")
            display(text or error)
            self.compare_timer = self.root.after(30000, expire)
            self.compare_cancel.configure(text="Close" if en else "关闭")

        def cancel():
            if self.import_win is not win:
                return
            if self.comparing:
                stop.set()
                heading.configure(text="Cancelling" if en else "正在取消")
                display("Result discarded. Waiting for the fixed probes to finish." if en else
                        "结果已作废。固定探针无法立即中断，正在等待本次采集收尾。")
                self.compare_cancel.configure(state="disabled")
            else:
                self.dismiss_import()

        def poll(worker, mailbox):
            if self.thread is not worker:
                return
            if worker.is_alive():
                self.root.after(75, poll, worker, mailbox)
                return
            worker.join()
            self.thread = None
            self.comparing = False
            if self.closing:
                self.root.destroy()
                return
            if stop.is_set() or not valid(win):
                if self.import_win is win:
                    self.dismiss_import()
                return
            try:
                text = mailbox.get_nowait()
                if comparison_scope(scope[0]) != scope:
                    text = None
            except (queue.Empty, OSError, ValueError, engine.BadDirectory):
                text = None
            finish(text)

        def confirm():
            nonlocal used
            if (used or self.thread or self.selecting or not valid(win)
                    or not win.winfo_viewable() or stop.is_set()):
                return
            used = True
            if self.compare_timer is not None:
                self.root.after_cancel(self.compare_timer)
                self.compare_timer = None
            if time.monotonic() >= deadline:
                expire()
                return
            self.compare_confirm.destroy()
            if box.cget("state") != "disabled" or box.get("1.0", "end-1c") != summary:
                finish(None)
                return
            heading.configure(text="Comparing…" if en else "正在比较…")
            display("Only the current Python is checked. Cancellation waits for the fixed probes." if en else
                    "只核对当前 Python。取消会丢弃结果，固定探针需要时间收尾。")
            mailbox = queue.Queue(maxsize=1)
            worker = threading.Thread(target=compare_worker, args=(card, scope, cases, en, stop, mailbox),
                                      daemon=False)
            self.thread, self.cancel_event, self.comparing = worker, stop, True
            try:
                worker.start()
            except RuntimeError:
                self.thread, self.comparing = None, False
                finish(None)
                return
            self.root.after(75, poll, worker, mailbox)

        self.compare_confirm = self.button(actions, "Confirm comparison" if en else "确认比较", confirm, True)
        self.compare_confirm.pack(side="left")
        self.compare_cancel = self.button(actions, "Cancel" if en else "取消", cancel)
        self.compare_cancel.pack(side="right")
        win.protocol("WM_DELETE_WINDOW", cancel)
        win.bind("<Escape>", lambda _: cancel())
        display(summary)
        deadline = time.monotonic() + 120
        self.compare_timer = self.root.after(120000, expire)
        win.deiconify()
        win.grab_set()

    def new_task(self):
        if self.thread or self.closing or self.selecting or self.import_win:
            return
        self.dismiss_preview()
        en = self.en
        win = self.import_win = tk.Toplevel(self.root)
        win.withdraw()
        win.transient(self.root)
        win.configure(bg=BG, padx=self.px(16), pady=self.gap(12))
        self.root.layout.place(win, preview=True)
        win.title("TaskReady · " + self.new_btn.cget("text"))
        win.protocol("WM_DELETE_WINDOW", self.dismiss_import)
        win.bind("<Escape>", lambda _: self.dismiss_import())
        actions = tk.Frame(win, bg=BG)
        actions.pack(side="bottom", fill="x", pady=(self.gap(8), 0))
        self.editor_cancel = self.button(actions, "Cancel" if en else "取消", self.dismiss_import)
        self.editor_cancel.pack(side="right")
        form = tk.Frame(win, bg=BG)
        form.pack(fill="both", expand=True)
        form.columnconfigure(1, weight=1)
        skip = "Skip" if en else "跳过"
        presets = tk.Frame(form, bg=BG)
        presets.grid(row=0, columnspan=2, sticky="ew", pady=self.gap(3))
        placeholder = "Optional preset" if en else "选择常用任务预设（可选）"
        self.preset_box = ttk.Combobox(presets, state="readonly", width=12, exportselection=False,
                                       font=(FONT, -self.px(15)),
                                       values=(placeholder, *(p[0][en] for p in PRESETS)))
        self.preset_box.current(0)
        self.preset_box.pack(side="left", fill="x", expand=True)
        label(form, "Task name" if en else "任务名称").grid(row=1, column=0, sticky="w")
        self.name_box = ttk.Entry(form, width=12, font=(FONT, -self.px(15)), exportselection=False)
        self.name_box.grid(row=1, column=1, sticky="ew", pady=self.gap(3))
        choices = (
            ("Minimum Python" if en else "最低 Python 版本", declarations.VERSION,
             ("3.11", "3.12", "3.13", "3.14"), ((3, 11), (3, 12), (3, 13), (3, 14))),
            ("Entry file" if en else "项目入口", declarations.ENTRY,
             ("app.py", "main.py", "desktop.py"), ("app", "main", "desktop")),
            ("Package metadata" if en else "发行包元数据", declarations.PACKAGE,
             tuple(display for _, display in engine.declared.PACKAGES.values()),
             tuple(engine.declared.PACKAGES)),
        )
        self.pickers = []
        for i, (caption, _, names, _) in enumerate(choices, 2):
            label(form, caption).grid(row=i, column=0, sticky="w", padx=(0, self.px(12)))
            box = ttk.Combobox(form, state="readonly", values=(skip, *names), width=12,
                               font=(FONT, -self.px(15)), exportselection=False)
            box.current(0)
            box.grid(row=i, column=1, sticky="ew", pady=self.gap(3))
            self.pickers.append(box)
        hint = ("Name example: Web API. Session only. No checks run here." if en else
                "名称示例「Web 开发」。仅本次会话保留，此处不会启动体检。")
        self.editor_hint = label(form, hint, size=14, color=MUTED, wraplength=self.px(414))
        self.editor_hint.grid(row=5, columnspan=2, sticky="w", pady=self.gap(3))

        def fields():
            return self.name_box.get(), tuple(box.current() for box in self.pickers)

        def apply_preset():
            if win is not self.import_win or self.pending or not form.winfo_manager():
                return
            selected = self.preset_box.current()
            if not 1 <= selected <= len(PRESETS):
                self.editor_hint.configure(text="Select a preset first." if en else "请先选择一个预设。")
                return
            titles, names, entry, package = PRESETS[selected-1]
            name = names[en]
            values = ((3, 11), entry, package)
            indices = tuple(0 if value is None else options.index(value)+1
                            for value, (_, _, _, options) in zip(values, choices, strict=True))
            original = fields()

            def fill():
                self.name_box.delete(0, "end")
                self.name_box.insert(0, name)
                for box, index in zip(self.pickers, indices, strict=True):
                    box.current(index)
                message = ("3.11 is an example. Check metadata and entry only. No app, browser or service tests." if en else
                           "3.11 为示例。仅查版本、包元数据和可选入口，不验证浏览器、模型或服务。")
                self.editor_hint.configure(text=message, fg=MUTED)

            if original == ("", (0, 0, 0)):
                fill()
                return
            form.pack_forget()
            self.review_btn.pack_forget()
            panel = tk.Frame(win, bg=BG)
            panel.pack(fill="both", expand=True)
            label(panel, "Replace draft fields?" if en else "要替换当前草稿吗？",
                  size=18, bold=True).pack(fill="x", pady=self.gap(8))
            warning = ("This replaces the name and all three choices below. Your retained task and result stay unchanged."
                       if en else "以下内容将替换草稿名称及全部三项选择。已保留的声明和体检结果不会改变。")
            label(panel, warning, size=14, wraplength=self.px(412)).pack(fill="x")
            label(panel, titles[en] + " · " + name, bold=True, color=TEAL).pack(fill="x", pady=self.gap(8))
            for index, (caption, _, labels, _) in zip(indices, choices, strict=True):
                label(panel, caption + " · " + (labels[index-1] if index else skip)).pack(fill="x")

            def finish(replace):
                if win is not self.import_win or not panel.winfo_exists():
                    return
                panel.destroy()
                self.replace_draft.destroy()
                self.return_draft.destroy()
                form.pack(fill="both", expand=True)
                self.review_btn.pack(side="left")
                if replace and selected == self.preset_box.current() and fields() == original:
                    fill()

            self.replace_draft = self.button(actions, "Replace draft" if en else "替换草稿",
                                             lambda: finish(True), True)
            self.replace_draft.pack(side="left")
            self.return_draft = self.button(actions, "Keep draft" if en else "保留草稿", lambda: finish(False))
            self.return_draft.pack(side="left", padx=self.px(5))

        self.apply_btn = self.button(presets, "Apply" if en else "应用", apply_preset)
        self.apply_btn.configure(pady=self.gap(3))
        self.apply_btn.pack(side="right", padx=(self.px(8), 0))

        def preview():
            if win is not self.import_win or self.pending or not form.winfo_manager():
                return
            def reject(message):
                self.editor_hint.configure(text=message, fg=COLORS["BLOCKED"][1])
            values = {}
            for box, (_, key, _, options) in zip(self.pickers, choices, strict=True):
                index = box.current()
                if not 0 <= index <= len(options) or key in values:
                    return reject("Choose a listed option." if en else "请从列表选择有效选项。")
                if index:
                    values[key] = options[index-1]
            if not values:
                return reject("Choose at least one check." if en else "不能全部跳过，请至少选一项。")
            package = values.get(declarations.PACKAGE)
            if package and declarations.VERSION not in values:
                return reject("A package needs a minimum Python version." if en else "检查发行包时请同时选择最低 Python 版本。")
            if package and declarations.ENTRY in values:
                allowed = declarations.ENTRIES[package]
                if values[declarations.ENTRY] not in allowed:
                    options = ", ".join(x + ".py" for x in allowed)
                    return reject(("Skip the entry file" if en else "请跳过入口") +
                                  ((" or choose " if en else "，或改选 ") + options if options else ""))
            checks = [{"id": key, "params": {declarations.FIELDS[key]: value}}
                      for key, value in values.items()]
            try:
                obj = {"schemaVersion": 1, "name": self.name_box.get(), "checks": checks}
                raw = engine.declared.encode(obj)
                draft = declarations.parse(raw)
            except ValueError:
                return reject("Use 1–32 characters, e.g. Web API or Python Test. Use listed words and single spaces."
                              if en else "名称限 1–32 字，可用汉字、数字或指定英文词。请勿加符号、首尾或连续空格。例：Web 开发")
            self.pending = draft
            form.pack_forget()
            self.review_btn.pack_forget()
            review = tk.Frame(win, bg=BG)
            review.pack(fill="both", expand=True)
            title = "Review · session only" if en else "核对以下声明 · 仅保留在内存"
            label(review, title, size=17, bold=True).pack(fill="x")
            for box, (caption, _, _, _) in zip(self.pickers, choices):
                if box.current():
                    label(review, caption + " · " + box.get(), size=14).pack(fill="x")
            label(review, draft.name, color=TEAL, wraplength=self.px(415)).pack(fill="x")
            area = tk.Frame(review, bg=BG)
            area.pack(fill="both", expand=True, pady=self.gap(5))
            scroll = ttk.Scrollbar(area)
            scroll.pack(side="right", fill="y")
            self.json_view = tk.Text(area, wrap="char", width=1, height=1, exportselection=False,
                                     yscrollcommand=scroll.set, font=(FONT, -self.px(13)))
            scroll.configure(command=self.json_view.yview)
            self.json_view.pack(fill="both", expand=True)
            self.json_view.insert("1.0", raw.decode("utf8"))
            self.json_view.configure(state="disabled")

            def back():
                if self.pending is draft:
                    self.pending = None
                    review.destroy()
                    self.keep_btn.destroy()
                    self.back_btn.destroy()
                    form.pack(fill="both", expand=True)
                    self.editor_hint.configure(text=hint, fg=MUTED)
                    self.review_btn.pack(side="left")

            def keep():
                if win is self.import_win and self.pending is draft and not self.closing:
                    self.accept_import(win)
                    if self.custom:
                        self.changed()

            text = ("Replace" if en else "确认替换") if self.retained else ("Keep in memory" if en else "确认保留")
            self.keep_btn = self.button(actions, text, keep, True)
            self.keep_btn.pack(side="left")
            self.back_btn = self.button(actions, "Back" if en else "返回编辑", back)
            self.back_btn.pack(side="left", padx=self.px(6))

        self.review_btn = self.button(actions, "Preview" if en else "预览声明", preview, True)
        self.review_btn.pack(side="left")
        win.deiconify()
        win.grab_set()

    def manage_import(self):
        if self.thread or self.closing or self.selecting or self.import_win:
            return
        self.dismiss_preview()
        if self.retained:
            self.display_import()
        else:
            self.choose_import()

    def choose_import(self):
        if self.thread or self.closing or self.selecting:
            return
        self.dismiss_import()
        if self.custom:
            self.changed()
        self.selecting = True
        try:
            path = filedialog.askopenfilename(
                parent=self.root, initialdir=str(HERE), filetypes=(("JSON", "*.json"),),
                title="Select a local declaration" if self.en else "选择本机任务声明")
            if not path or self.closing:
                return
            self.pending = declarations.read(path, engine.rules)
        except (OSError, ValueError, tk.TclError, OverflowError):
            self.pending = None
        finally:
            self.selecting = False
        if not self.closing:
            self.display_import(error=self.pending is None)

    def accept_import(self, win):
        if win is self.import_win and self.pending and not self.closing:
            self.retained = self.pending
            self.dismiss_import()
            self.import_caption()

    def forget_import(self):
        self.dismiss_import()
        self.retained = None
        if self.custom and not self.closing:
            self.changed()
        self.import_caption()

    def choose_export(self, owner, *, card=None):
        v2 = card is not None
        declaration = self.card if v2 else self.retained
        if (owner is not self.import_win or self.closing or self.selecting or self.thread
                or not declaration or self.pending or self.approval
                or (v2 and (card is not declaration or type(card) is not cards.Card))):
            return
        revision, en = self.revision, self.en
        retained = self.retained

        def valid():
            return (not self.closing and not self.selecting and not self.thread
                    and self.revision == revision and self.en == en and self.retained is retained
                    and not self.pending and not self.approval and (not v2 or self.card is declaration))

        self.selecting = True
        failed = False
        try:
            folder = filedialog.askdirectory(parent=owner, mustexist=True,
                                             title="Choose a local folder for a new JSON file" if en else
                                             "选择存放新 JSON 文件的本机文件夹")
        except (OSError, tk.TclError):
            failed, folder = True, ""
        finally:
            self.selecting = False
        if owner is not self.import_win or not valid():
            return
        if failed:
            button = self.card_export if v2 else self.export_btn
            button.configure(text="Try again" if en else "选择失败，请重试")
            return
        if not folder:
            return
        self.dismiss_import()
        win = self.import_win = tk.Toplevel(self.root)
        win.withdraw()
        win.transient(self.root)
        win.configure(bg=BG, padx=self.px(16), pady=self.gap(12))
        self.root.layout.place(win, preview=True)
        win.title("TaskReady · " + ("Export declaration" if en else "导出声明") + (" v2" if v2 else ""))
        win.protocol("WM_DELETE_WINDOW", self.dismiss_import)
        win.bind("<Escape>", lambda _: self.dismiss_import())
        actions = tk.Frame(win, bg=BG)
        actions.pack(side="bottom", fill="x", pady=(self.gap(8), 0))
        self.export_cancel = self.button(actions, "Cancel" if en else "取消", self.dismiss_import)
        self.export_cancel.pack(side="right")
        self.export_status = label(win, color=TEAL, wraplength=self.px(410), size=14)
        self.export_status.pack(side="bottom", fill="x", pady=self.gap(6))
        heading = label(win, "New file · declaration only" if en else "新建文件 · 仅导出声明", bold=True, size=17)
        heading.pack(fill="x")
        content = tk.Frame(win, bg=BG)
        content.pack(fill="both", expand=True)

        def current():
            return self.import_win is win and valid()

        def readonly(text, expand):
            area = tk.Frame(content, bg=BG)
            area.pack(fill="both" if expand else "x", expand=expand, pady=self.gap(5))
            scroll = ttk.Scrollbar(area)
            scroll.pack(side="right", fill="y")
            box = tk.Text(area, width=1, height=3, wrap="char", exportselection=False,
                          font=(FONT, -self.px(14)), yscrollcommand=scroll.set)
            scroll.configure(command=box.yview)
            box.pack(fill="both", expand=True)
            box.insert("1.0", text)
            box.configure(state="disabled")
            return box

        readonly(folder, False)
        label(content, "New filename including .json" if en else "新文件名（含 .json 后缀）").pack(fill="x")
        self.export_name = ttk.Entry(content, font=(FONT, -self.px(15)), exportselection=False)
        self.export_name.pack(fill="x", pady=self.gap(6))
        self.export_status.configure(text="Existing files are never replaced. Local NTFS only." if en else
                                     "仅限本机 NTFS 普通目录。不会覆盖已有文件。")

        def review():
            if not current():
                return
            try:
                snapshot = exporter.prepare(folder, self.export_name.get(), declaration, engine,
                                            v2=cards if v2 else None)
            except (OSError, ValueError, OverflowError):
                self.export_status.configure(fg=COLORS["ERROR"][1], text=(
                    "Choose an unused .json name in a regular local NTFS folder. Links are blocked." if en else
                    "请选择本机 NTFS 普通目录，输入未使用的 .json 文件名。不能使用链接或路径。"))
                return
            for child in content.winfo_children():
                child.destroy()
            self.export_review.destroy()
            heading.configure(text="Review destination and JSON" if en else "核对完整目标路径与 JSON")
            if v2:
                heading.configure(text="Review v2 destination and JSON" if en else "核对 v2 完整目标路径与 JSON")
            self.export_path = readonly(str(snapshot.path), False)
            self.export_json = readonly(snapshot.data.decode("utf8"), True)
            self.export_status.configure(fg=TEAL, text=(
                "Check the name for private information. Only this declaration will be saved." if en else
                "请确认任务名称不含隐私信息。只保存上方声明，不含体检结果或项目路径。"))
            used = False

            def confirm():
                nonlocal used
                if used or not current() or not win.winfo_viewable():
                    return
                used = True
                self.export_confirm.configure(state="disabled")
                self.export_cancel.configure(text="Close" if en else "关闭")
                try:
                    if (self.export_path.get("1.0", "end-1c") != str(snapshot.path)
                            or self.export_json.get("1.0", "end-1c").encode() != snapshot.data):
                        raise ValueError
                    exporter.save(snapshot, declaration, engine, v2=cards if v2 else None)
                except exporter.Incomplete:
                    self.export_status.configure(fg=COLORS["ERROR"][1], text=(
                        "An incomplete new file may remain. Check the destination before trying a new name." if en else
                        "写入未确认，可能留下不完整的新文件。请先核对目标，再换新文件名重试。"))
                except (OSError, ValueError, OverflowError):
                    self.export_status.configure(fg=COLORS["ERROR"][1], text=(
                        "Cannot create this file. Recheck the folder, permissions and filename." if en else
                        "无法新建文件。请核对目录、权限和文件名。"))
                else:
                    self.export_status.configure(text="Declaration saved." if en else "声明已保存。")

            self.export_confirm = self.button(actions, "Create new file" if en else "确认新建文件", confirm, True)
            self.export_confirm.pack(side="left")

        self.export_review = self.button(actions, "Review JSON" if en else "预览导出内容", review, True)
        self.export_review.pack(side="left")
        win.deiconify()
        win.grab_set()

    def choose_scope(self, win):
        if (win is not self.import_win or self.closing or self.thread or self.selecting
                or self.pending or not self.retained):
            return
        self.dismiss_import()
        self.combo.set(self.tr("请选择任务"))
        self.path.set("")
        revision, declaration = self.revision, self.retained
        self.selecting = True
        try:
            raw = filedialog.askdirectory(parent=self.root, title=self.tr("选择本机项目根目录"),
                                           initialdir=str(HERE), mustexist=True)
            if not raw or self.closing or revision != self.revision or self.retained is not declaration:
                return
            selection = engine.declared.select(declaration, raw, engine.Context)
            self.path.set(selection.project)
            self.display_import(selection=selection)
        except (ValueError, OSError, tk.TclError):
            if not self.closing:
                self.dismiss_import()
                self.show("ERROR", "未能选择目录", "请粘贴本机项目的完整目录路径。")
        finally:
            self.selecting = False

    def confirm_scope(self, win):
        if win is not self.import_win or not self.approval:
            return
        revision, selection = self.approval
        self.dismiss_import()
        if (self.thread or self.selecting or self.closing or revision != self.revision
                or selection.declaration is not self.retained or selection.project != self.path.get()):
            return
        self.custom = selection
        self.switching = True
        try:
            self.combo.set(self.tr("声明体检 · v1"))
        finally:
            self.switching = False
        self.refresh_hint()
        self.launch(selection, selection.project)

    def display_import(self, error=False, selection=None):
        win = self.import_win = tk.Toplevel(self.root)
        win.withdraw()
        win.transient(self.root)
        win.configure(bg=BG, padx=self.px(16), pady=self.gap(14))
        self.root.layout.place(win, preview=True)
        win.protocol("WM_DELETE_WINDOW", self.dismiss_import)
        win.bind("<Escape>", lambda _: self.dismiss_import())
        en = self.en
        win.title("TaskReady  ·  " + ("Local JSON" if en else "本机 JSON"))
        actions = tk.Frame(win, bg=BG)
        actions.pack(side="bottom", fill="x")
        self.import_cancel = self.button(actions, "Close" if en else "关闭", self.dismiss_import)
        self.import_cancel.pack(side="right")
        self.reselect = self.button(actions, "Choose another" if en else "换文件", self.choose_import)
        if selection is None:
            self.reselect.pack(side="left")
        if error:
            title = "File rejected" if en else "无法导入"
            body = ("Choose a regular local .json file, UTF-8 without BOM, up to 8 KiB. "
                    "Check the v1 fields, name and combinations. Links are blocked." if en else
                    "请选择本机普通 .json 文件，UTF-8 无 BOM，最多 8 KiB。请核对 v1 字段、名称和组合，不能使用链接。")
            if self.retained:
                body += " Previous selection kept." if en else " 先前确认的声明仍保留。"
        else:
            data = self.pending or self.retained
            if selection:
                title = "Confirm this check · v1" if en else "确认本次只读体检 · v1"
                self.approval = self.revision, selection
                self.import_cancel.configure(text="Cancel" if en else "取消")
                self.confirm_btn = self.button(actions, "Confirm and check" if en else "确认并体检",
                                               lambda: self.confirm_scope(win), True)
                self.confirm_btn.pack(side="left")
            elif self.pending:
                title = "Review declaration · v1" if en else "核对任务声明 · v1"
                self.import_cancel.configure(text="Cancel" if en else "取消")
                self.accept_btn = self.button(actions, "Replace" if en else "确认替换",
                                              lambda: self.accept_import(win), True)
                if not self.retained:
                    self.accept_btn.configure(text="Keep in memory" if en else "确认保留")
                self.accept_btn.pack(side="right", padx=self.px(6))
            else:
                title = "In memory · v1" if en else "已保留在内存 · v1"
                options = tk.Frame(win, bg=BG)
                options.pack(side="bottom", fill="x", pady=self.gap(4))
                self.export_btn = self.button(options, "Export JSON…" if en else "导出 JSON…",
                                              lambda: self.choose_export(win))
                self.export_btn.pack(side="right", padx=(self.px(5), 0))
                self.scope_btn = self.button(options, "Choose project for checks…" if en else "选择项目进行体检…",
                                             lambda: self.choose_scope(win), True)
                self.scope_btn.pack(side="left", fill="x", expand=True)
                self.forget_btn = self.button(actions, "Clear" if en else "清除声明", self.forget_import)
                self.forget_btn.pack(side="right", padx=self.px(6))
            lines = [("Name · " if en else "名称 · ") + data.name, ""]
            for key, value in data.checks:
                if key == declarations.VERSION:
                    lines.append("Python ≥ %d.%d" % value)
                elif key == declarations.ENTRY:
                    lines.append(("Entry · " if en else "入口 · ") + value + ".py")
                else:
                    display = engine.declared.PACKAGES[value][1]
                    lines.append(("Package metadata · " if en else "发行包元数据 · ") + display)
            body = "\n".join(lines)
        label(win, title, size=19, bold=True).pack(fill="x")
        note = ("Session only. Choose a project and confirm separately to check." if en else
                "仅本次会话保留。选择项目并再次确认后才会检查。")
        if not error and not selection and not self.pending:
            note = ("Export saves the declaration only. Checks need a separate confirmation." if en else
                    "导出只保存声明。体检需另选项目并确认。")
        if selection:
            note = ("Listed checks only. No project execution or installation." if en else
                    "仅核对列出的条件。不会运行项目或安装软件。")
            body = body.replace("\n\n", "\n")
            box = tk.Frame(win, bg=BG)
            box.pack(side="bottom", fill="x")
            scroll = ttk.Scrollbar(box)
            scroll.pack(side="right", fill="y")
            path_text = tk.Text(box, height=3, width=1, wrap="char", font=(FONT, -self.px(14)),
                                yscrollcommand=scroll.set, exportselection=False)
            scroll.configure(command=path_text.yview)
            path_text.pack(fill="x")
            path_text.insert("1.0", selection.project)
            path_text.configure(state="disabled")
        label(win, note, color=TEAL, wraplength=self.px(408), size=14).pack(
            side="bottom", fill="x", pady=self.gap(10))
        self.import_body = label(win, body, wraplength=self.px(414), size=14)
        self.import_body.pack(fill="x", pady=self.gap(10))
        win.deiconify()
        win.grab_set()

    def clear(self):
        if not self.closing:
            self.card = None
            self.forget_import()
            self.path.set("")
            self.combo.set(self.tr("请选择任务"))

    def toggle(self):
        if self.closing:
            return
        key = self.key()
        self.en = not self.en
        self.import_caption()
        if self.import_win:
            self.dismiss_import()
        self.switching = True
        try:
            self.combo.configure(values=self.options())
            self.combo.set(self.tr("声明体检 · v1" if self.custom else TASKS[key][0] if key else "请选择任务"))
        finally:
            self.switching = False
        self.language.configure(text="中文" if self.en else "English")
        self.root.title("TaskReady   ·   " + self.tr("开工体检"))
        for widget, text in self.captions:
            widget.configure(text=self.tr(text))
        for button, text in ((self.browse, "选择目录…"), (self.start_btn, "开始体检"),
                             (self.cancel_btn, "取消检查"), (self.clear_btn, "清空")):
            button.configure(text=self.tr(text))
        self.refresh_hint()
        self.share_btn.configure(text="Preview summary" if self.en else "查看可分享摘要")
        completed = self.completed is not None
        reopen = self.preview is not None
        self.show(*self.view)
        if completed:
            self.enable_summary()
            if reopen:
                self.open_preview()

    def button(self, parent, text, action, primary=False):
        return tk.Button(parent, text=text, command=action, bd=0, cursor="hand2", padx=self.px(13), pady=self.gap(8),
                         font=(FONT, -self.px(15), "bold"), relief="flat", highlightthickness=1,
                         fg="white" if primary else INK, bg=TEAL if primary else "#E7EFF3",
                         activebackground="#134F47" if primary else "#D3E4EC",
                         activeforeground="white" if primary else INK)

    @staticmethod
    def columns(row):
        for i, weight in enumerate((14, 20, 33, 33)):
            row.grid_columnconfigure(i, weight=weight, uniform="columns")

    def resize(self, event):
        self.canvas.itemconfigure(self.window, width=event.width)
        self.wrap(event.width)

    def wrap(self, width):
        for cells in self.rows:
            for cell, portion in zip(cells, (14, 20, 33, 33)):
                cell.configure(wraplength=max(self.px(40), width * portion // 100 - 2 * self.px(12) - 5))

    def scroll(self, event):
        if self.body.winfo_height() > self.canvas.winfo_height() and event.widget != self.combo:
            self.canvas.yview_scroll(-int(event.delta / 120), "units")

    def show(self, state, title, message, rows=()):
        self.invalidate_summary()
        self.view = state, title, message, rows
        self.status = state
        title, message = self.tr(title), self.tr(message)
        if self.en and state in ("BLOCKED", "UNKNOWN"):
            _, item, fact, advice = next(r for r in rows if r[0] == state)
            message = f"{english(item)}  ·  {english(fact)}. {english(advice)}."
        bg, fg = COLORS[state]
        self.banner.configure(bg=bg)
        self.title.configure(bg=bg, fg=fg, text=title)
        self.message.configure(bg=bg, fg=fg, text=message)
        for child in self.body.winfo_children():
            child.destroy()
        self.rows = []
        self.counts.configure(text="")
        if not rows:
            label(self.body, self.tr("检查完成后，这里会列出每一项的依据和建议。"), color=MUTED).pack(pady=self.gap(35))
        else:
            self.counts.configure(text="    ".join(f"{self.tr(name)} {sum(r[0] == code for r in rows)}"
                                                  for code, name in STATES.items()))
            for i, (code, name, evidence, advice) in enumerate(rows):
                line = tk.Frame(self.body, bg="#F7F9FA" if i % 2 else "white")
                line.pack(fill="x")
                self.columns(line)
                color = COLORS["READY" if code == "PASS" else code][1]
                cells = []
                for j, value in enumerate((STATES[code], name, evidence, advice)):
                    cell = label(line, self.tr(value), size=14 if j == 0 else 15, bold=j == 0,
                                 bg=COLORS["READY" if code == "PASS" else code][0] if j == 0 else None,
                                 color=color if j == 0 else MUTED if j == 3 else INK)
                    cell.grid(row=0, column=j, sticky="ew", padx=self.px(12), pady=self.gap(11))
                    if j == 0:
                        cell.configure(anchor="center", pady=self.gap(4))
                    cells.append(cell)
                self.rows.append(cells)
            self.wrap(self.canvas.winfo_width())
        self.canvas.yview_moveto(0)

    def dismiss_preview(self):
        previous, self.preview = self.preview, None
        if previous is not None:
            previous.destroy()

    def invalidate_summary(self):
        self.completed = None
        self.dismiss_preview()
        self.share_btn.configure(state="disabled")

    def current_summary(self):
        if self.closing or self.thread or self.completed is None:
            return ""
        revision, key, view = self.completed
        if revision != self.revision or view is not self.view:
            return ""
        if self.custom:
            if key is not self.custom or key.declaration is not self.retained or key.project != self.path.get():
                return ""
            return declared_summary(key, self.status, view[3], self.en)
        if key != self.key():
            return ""
        return share_summary(key, self.status, view[3], self.en)

    def open_preview(self):
        text = self.current_summary()
        if not text:
            return
        if self.preview is not None:
            self.preview.lift()
            return
        win = self.preview = tk.Toplevel(self.root)
        win.withdraw()
        win.transient(self.root)
        win.title("TaskReady  ·  " + ("Share preview" if self.en else "摘要预览"))
        win.configure(bg=BG, padx=self.px(18), pady=self.gap(16))
        self.root.layout.place(win, preview=True)
        win.protocol("WM_DELETE_WINDOW", self.dismiss_preview)
        win.bind("<Escape>", lambda _: self.dismiss_preview())
        label(win, "Review before copying" if self.en else "复制前请核对", size=19, bold=True).pack(fill="x")
        warning = ("Check for sensitive details. Privacy filtering is limited. Copy replaces the "
                   "clipboard. Nothing is sent to AI." if self.en else
                   "请自行核对敏感信息，无法保证完全脱敏。复制会替换剪贴板内容，不会发送给 AI。")
        notice = label(win, warning, size=14, color=MUTED, wraplength=self.px(420))
        notice.pack(fill="x", pady=(self.gap(5), self.gap(12)))
        win.bind("<Configure>", lambda e: notice.configure(wraplength=max(self.px(320), e.width - 2 * self.px(18) - 6))
                 if e.widget == win else None)
        actions = tk.Frame(win, bg=BG)
        actions.pack(side="bottom", fill="x", pady=(self.gap(12), 0))
        feedback = label(actions, color=TEAL, size=13)
        feedback.pack(side="left")
        self.copy_btn = self.button(actions, "Copy summary" if self.en else "复制摘要",
                                    lambda: self.copy_summary(win, text, feedback), primary=True)
        self.copy_btn.pack(side="right")
        self.done_btn = self.button(actions, "Close" if self.en else "关闭", self.dismiss_preview)
        self.done_btn.pack(side="right", padx=self.px(10))

        # A label, not an editable or selectable text field with implicit clipboard bindings.
        scroll = ttk.Scrollbar(win, orient="vertical")
        scroll.pack(side="right", fill="y")
        area = tk.Canvas(win, highlightthickness=0, background="white", yscrollcommand=scroll.set)
        area.pack(fill="both", expand=True)
        scroll.configure(command=area.yview)
        self.preview_text = label(area, text, bg="white", wraplength=self.px(380),
                                  padx=self.px(12), pady=self.gap(10))
        area.create_window(0, 0, anchor="nw", window=self.preview_text)
        area.bind("<Configure>", lambda e: self.preview_text.configure(wraplength=max(self.px(250), e.width - 2 * self.px(12) - 6)))
        self.preview_text.bind("<Configure>", lambda _: area.configure(scrollregion=area.bbox("all")))
        win.bind("<MouseWheel>", lambda e: area.yview_scroll(-int(e.delta / 120), "units"))
        win.bind("<Next>", lambda _: area.yview_scroll(1, "pages"))
        win.bind("<Prior>", lambda _: area.yview_scroll(-1, "pages"))
        win.deiconify()

    def copy_summary(self, win, text, feedback):
        if (self.preview is not win or not win.winfo_viewable() or not text
                or text != self.current_summary() or self.preview_text.cget("text") != text):
            return
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
        except tk.TclError:
            feedback.configure(text="Copy failed" if self.en else "复制失败", fg=COLORS["ERROR"][1])
            return
        feedback.configure(text="Copied" if self.en else "已复制", fg=TEAL)


    def reset(self):
        self.show("IDLE", "等待体检", "选好任务和目录后，点击“开始体检”。不会修改项目或安装软件。")

    def choose(self):
        if self.closing:
            return
        try:
            selected = filedialog.askdirectory(parent=self.root, title=self.tr("选择本机项目根目录"),
                                               initialdir=str(HERE), mustexist=True)
            if selected:
                self.path.set(selected)
        except (tk.TclError, OSError):
            self.changed()
            self.show("ERROR", "未能选择目录", "请粘贴本机项目的完整目录路径。")

    def changed(self, *args):
        if self.switching:
            return
        self.revision += 1
        if self.import_win:
            self.dismiss_import()
        if self.custom:
            self.custom = None
            if self.task.get() == self.tr("声明体检 · v1"):
                self.switching = True
                try:
                    self.combo.set(self.tr("请选择任务"))
                finally:
                    self.switching = False
        self.refresh_hint()
        if self.thread and not self.comparing:
            self.cancel_event.set()
            self.show("BUSY", "选择已变更", "正在停止上次检查，完成后请重新体检。")
        else:
            self.reset()

    def start(self):
        if self.thread or self.closing or self.selecting or self.import_win:
            return
        if self.custom:
            self.manage_import()
            return
        key = self.key()
        path = self.path.get()
        if not key or not path.strip():
            self.show("ERROR", "还缺少选择", "请先选择任务。" if not key else "请先选择项目所在的文件夹。")
            return
        self.launch(key, path)

    def launch(self, key, path):
        if self.thread or self.closing or self.import_win or self.selecting:
            return
        self.show("BUSY", "正在体检…", "正在核对本机工具、项目文件和版本要求，可随时取消。")
        self.card_btn.configure(state="disabled")
        self.new_btn.configure(state="disabled")
        self.import_btn.configure(state="disabled")
        self.start_btn.grid_remove()
        self.cancel_btn.grid(row=1, column=3, padx=(self.px(14), 0), sticky="nsew")
        self.cancel_event = threading.Event()
        self.mailbox = queue.SimpleQueue()
        self.started_at = self.revision
        self.thread = threading.Thread(target=worker, args=(key, path, self.cancel_event, self.mailbox),
                                       name="TaskReady-check", daemon=False)
        try:
            self.thread.start()
        except RuntimeError:
            self.thread = None
            self.cancel_btn.grid_remove()
            self.start_btn.grid()
            self.card_btn.configure(state="normal")
            self.new_btn.configure(state="normal")
            self.import_btn.configure(state="normal")
            self.show("ERROR", "无法启动检查", "请稍后再试。")
            return
        self.root.after(65, self.collect, self.thread)

    def cancel(self):
        if self.comparing:
            self.cancel_event.set()
            return
        if self.thread and not self.closing:
            self.cancel_event.set()
            self.show("BUSY", "正在取消…", "正在停止检查和相关探针。")

    def collect(self, owner):
        if self.comparing or owner is not self.thread or owner is None:
            return
        if owner.is_alive():
            self.root.after(65, self.collect, owner)
            return
        self.thread.join()
        mailbox, self.mailbox = self.mailbox, None
        self.thread = None
        self.cancel_btn.grid_remove()
        self.start_btn.grid()
        self.card_btn.configure(state="normal")
        self.new_btn.configure(state="normal")
        self.import_btn.configure(state="normal")
        if self.closing:
            self.root.destroy()
            return
        if (self.started_at != self.revision or self.custom and (
                self.custom.declaration is not self.retained or self.custom.project != self.path.get())):
            self.reset()
            return
        try:
            status, data = mailbox.get_nowait()
        except queue.Empty:
            status, data = "ERROR", "检查提前结束，请重试。"
        if self.cancel_event.is_set() or status == "CANCEL":
            self.show("IDLE", "已取消", "没有保留本次结果，可以重新体检。")
        elif status == "ERROR":
            self.show(status, "本次检查未完成", data)
        elif status == "READY":
            self.show(status, "前置检查通过  ·  READY",
                      "已核对的条件都满足。没有运行项目，也没有验证业务功能。", data)
        else:
            issue = next(row for row in data if row[0] == status)
            title = "有阻塞项  ·  BLOCKED" if status == "BLOCKED" else "还不能确认  ·  UNKNOWN"
            self.show(status, title, f"{issue[1]}  ·  {issue[2]}。{issue[3]}。", data)

        if status in ("READY", "BLOCKED", "UNKNOWN") and self.status == status:
            self.enable_summary()

    def enable_summary(self):
        self.completed = self.revision, self.custom or self.key(), self.view
        if self.current_summary():
            self.share_btn.configure(state="normal")
        else:
            self.completed = None

    def close(self):
        self.card = None
        self.closing = True
        self.forget_import()
        self.invalidate_summary()
        if self.thread:
            self.cancel_event.set()
            self.root.withdraw()
        else:
            self.root.destroy()


def main():
    if len(sys.argv) != 1:
        raise SystemExit("请直接启动窗口，不接受命令行参数。 / Start the window without arguments.")
    for key in ("TCL_LIBRARY", "TK_LIBRARY", "TCLLIBPATH"):
        os.environ.pop(key, None)
    root = Window()
    app = App(root)
    try:
        root.mainloop()
    finally:
        if app.thread:
            app.cancel_event.set()
            app.thread.join()


if __name__ == "__main__":
    main()
