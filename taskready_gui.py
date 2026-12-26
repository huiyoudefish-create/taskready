"""TaskReady desktop. Launch with python -I -B -S -X utf8 taskready_gui.py."""
import importlib.util
import os
from pathlib import Path
import queue
import stat
import sys
import threading
import tkinter as tk
from tkinter import ttk, filedialog

HERE = Path(__file__).absolute().parent


def backend():
    path = HERE / "gui_backend.py"
    if sys.platform != "win32" or not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode):
        raise SystemExit("请使用 Windows Python 的 -I -B -S 参数启动。 / Use Windows Python with -I -B -S.")
    for p in (*reversed(path.parents), path):
        info = p.lstat()
        if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise SystemExit("程序目录不能使用链接。 / Links in the app path are not allowed.")
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise SystemExit("程序文件异常。 / Invalid application file.")
    spec = importlib.util.spec_from_file_location("_taskready_gui_backend", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


engine = backend()
TASKS = {
    "desktop": ("Python / Tk 桌面开发", "检查 desktop.py、Python 和 Tcl，不打开项目窗口。"),
    "pytest": ("pytest 接口测试 · app.py 示例", "检查 app.py、tests 目录和 pytest 版本，不运行测试。"),
    "node": ("Node 前端准备 · Vite 示例", "检查 Node、package.json、package-lock.json 和 Vite 声明，不执行构建。"),
    "scout": ("API Scout 回归 · 项目专用示例", "仅用于以 scout.py 为根入口的 API Scout 示例，检查 tests 和 pytest 要求。"),
}
EN = {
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
    "仅核对所选任务的前置条件。通过不保证应用能启动或测试能通过。": "Only prerequisites are checked. READY does not guarantee that the app or tests will run.",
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


def label(parent, text="", *, size=15, bold=False, color=INK, bg=None, **kwargs):
    return tk.Label(parent, text=text, bg=bg or parent.cget("bg"), fg=color,
                    font=(FONT, -size, "bold" if bold else "normal"),
                    anchor="w", justify="left", bd=0, **kwargs)


class Window(tk.Tk):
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


class App:
    def __init__(self, root):
        self.root = root
        self.task = tk.StringVar(root, "")
        self.path = tk.StringVar(root, "")
        self.thread = None
        self.closing = False
        self.revision = 0
        self.rows = []
        self.en = self.switching = False
        self.captions = []
        root.title("TaskReady   ·   开工体检")
        root.configure(bg=BG)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        width, height = min(1100, sw - 42), min(808, sh - 88)
        root.geometry(f"{width}x{height}+{max(0,(sw-width)//2)}+{max(0,(sh-height)//2-24)}")
        root.minsize(min(820, width), min(590, height))
        root.protocol("WM_DELETE_WINDOW", self.close)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("TCombobox", padding=8, arrowsize=14, bordercolor="#AEC0CA", arrowcolor=INK)
        style.map("TCombobox", fieldbackground=[("readonly", "white")],
                  foreground=[("readonly", INK)], selectforeground=[("readonly", INK)],
                  selectbackground=[("readonly", "white")])
        root.option_add("*TCombobox*Listbox.font", (FONT, -16))
        style.configure("Vertical.TScrollbar", arrowsize=13, background="#DCE7EC", troughcolor="white")
        header = tk.Frame(root, bg=INK, padx=24, pady=13)
        header.pack(fill="x")
        logo = tk.Canvas(header, width=34, height=34, bg=INK, highlightthickness=0)
        logo.pack(side="left", padx=(0, 12))
        logo.create_oval(1, 1, 33, 33, fill="#57DAC0", outline="")
        logo.create_line(9, 17, 15, 23, 26, 11, width=3, fill=INK, capstyle=tk.ROUND)
        label(header, "TaskReady", size=23, color="white", bold=True).pack(side="left")
        self.caption(header, "开工体检", size=17, color="#D4E5EC").pack(side="left", padx=16)
        self.language = self.button(header, "English", self.toggle)
        self.language.configure(bg="#314961", fg="white", activebackground="#45627E",
                                activeforeground="white", font=(FONT, -14), pady=5)
        self.language.pack(side="right", padx=(20, 0))
        self.caption(header, "本机只读   /   不运行项目", color="#AAF1DE", size=14).pack(side="right")

        panel = tk.Frame(root, bg="white", padx=18, pady=14, highlightbackground=LINE, highlightthickness=1)
        panel.pack(fill="x", padx=24, pady=(18, 12))
        panel.grid_columnconfigure(1, weight=1)
        self.caption(panel, "1   要完成的任务", bold=True).grid(row=0, column=0, sticky="w", pady=(0, 7))
        self.caption(panel, "2   项目根目录", bold=True).grid(row=0, column=1, sticky="w", pady=(0, 7))
        self.combo = ttk.Combobox(panel, state="readonly", values=self.options(), width=26,
                                  textvariable=self.task, font=(FONT, -15))
        self.combo.set("请选择任务")
        self.combo.grid(row=1, column=0, sticky="nsew", padx=(0, 18))
        self.combo.bind("<MouseWheel>", lambda e: "break")
        field = tk.Frame(panel, bg="white", highlightthickness=1,
                         highlightbackground="#AEC0CA", highlightcolor=TEAL)
        field.grid(row=1, column=1, sticky="nsew")
        self.entry = tk.Entry(field, textvariable=self.path, width=10, font=(FONT, -15), relief="flat",
                              exportselection=False, fg=INK, insertbackground=TEAL)
        self.entry.pack(fill="both", expand=True, padx=9, pady=5)
        self.browse = self.button(panel, "选择目录…", self.choose)
        self.browse.grid(row=1, column=2, padx=(9, 0), sticky="nsew")
        self.start_btn = self.button(panel, "开始体检", self.start, primary=True)
        self.start_btn.grid(row=1, column=3, padx=(14, 0), sticky="nsew")
        self.cancel_btn = self.button(panel, "取消检查", self.cancel)
        self.hint = label(panel, "", color=MUTED, size=14)
        self.hint.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(9, 0))
        panel.bind("<Configure>", lambda e: self.hint.configure(wraplength=max(240, e.width - 42)))
        self.banner = tk.Frame(root, padx=17, pady=12)
        self.banner.pack(fill="x", padx=24)
        self.title = label(self.banner, size=19, bold=True)
        self.title.pack(fill="x")
        self.message = label(self.banner, size=15)
        self.message.pack(fill="x", pady=(4, 0))
        self.banner.bind("<Configure>", lambda e: self.message.configure(wraplength=max(300, e.width - 40)))

        footer = tk.Frame(root, bg=BG)
        footer.pack(side="bottom", fill="x", padx=24, pady=(8, 13))
        self.caption(footer, "仅核对所选任务的前置条件。通过不保证应用能启动或测试能通过。", color=MUTED, size=13).pack(side="left")
        self.caption(footer, "不保存记录", color=MUTED, size=13).pack(side="right")
        section = tk.Frame(root, bg=BG)
        section.pack(fill="x", padx=24, pady=(14, 8))
        self.caption(section, "检查明细", size=17, bold=True).pack(side="left")
        self.clear_btn = self.button(section, "清空", self.clear)
        self.clear_btn.configure(pady=3, font=(FONT, -14), bg=BG, fg=TEAL)
        self.clear_btn.pack(side="right", padx=(12, 0))
        self.counts = label(section, size=14, color=MUTED)
        self.counts.pack(side="right")
        table = tk.Frame(root, bg="white", highlightbackground=LINE, highlightthickness=1)
        table.pack(fill="both", expand=True, padx=24)
        head = tk.Frame(table, bg="#E5EDF1")
        head.pack(fill="x")
        head_inner = tk.Frame(head, bg="#E5EDF1")
        head_inner.pack(fill="x", padx=(0, 15))
        self.columns(head_inner)
        for i, name in enumerate(("状态", "检查项", "检查证据", "下一步")):
            self.caption(head_inner, name, bold=True, size=14, color=MUTED).grid(row=0, column=i, sticky="ew", padx=12, pady=9)
        scroll = ttk.Scrollbar(table, orient="vertical")
        scroll.pack(side="right", fill="y")
        self.canvas = tk.Canvas(table, bg="white", highlightthickness=0, yscrollcommand=scroll.set, height=100)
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
        key = self.key()
        self.hint.configure(text=self.tr(TASKS[key][1] if key else "请选择要完成的任务。"))

    def clear(self):
        if not self.closing:
            self.path.set("")
            self.combo.set(self.tr("请选择任务"))

    def toggle(self):
        if self.closing:
            return
        key = self.key()
        self.en = not self.en
        self.switching = True
        try:
            self.combo.configure(values=self.options())
            self.combo.set(self.tr(TASKS[key][0] if key else "请选择任务"))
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
        self.show(*self.view)

    @staticmethod
    def button(parent, text, action, primary=False):
        return tk.Button(parent, text=text, command=action, bd=0, cursor="hand2", padx=13, pady=8,
                         font=(FONT, -15, "bold"), relief="flat", highlightthickness=1,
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
                cell.configure(wraplength=max(48, width * portion // 100 - 26))

    def scroll(self, event):
        if self.body.winfo_height() > self.canvas.winfo_height() and event.widget != self.combo:
            self.canvas.yview_scroll(-int(event.delta / 120), "units")

    def show(self, state, title, message, rows=()):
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
            label(self.body, self.tr("检查完成后，这里会列出每一项的依据和建议。"), color=MUTED).pack(pady=35)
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
                    cell.grid(row=0, column=j, sticky="ew", padx=12, pady=11)
                    if j == 0:
                        cell.configure(anchor="center", pady=4)
                    cells.append(cell)
                self.rows.append(cells)
            self.wrap(self.canvas.winfo_width())
        self.canvas.yview_moveto(0)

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
        self.refresh_hint()
        if self.thread:
            self.cancel_event.set()
            self.show("BUSY", "选择已变更", "正在停止上次检查，完成后请重新体检。")
        else:
            self.reset()

    def start(self):
        if self.thread or self.closing:
            return
        key = self.key()
        path = self.path.get()
        if not key or not path.strip():
            self.show("ERROR", "还缺少选择", "请先选择任务。" if not key else "请先选择项目所在的文件夹。")
            return
        self.show("BUSY", "正在体检…", "正在核对本机工具、项目文件和版本要求，可随时取消。")
        self.start_btn.grid_remove()
        self.cancel_btn.grid(row=1, column=3, padx=(14, 0), sticky="nsew")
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
            self.show("ERROR", "无法启动检查", "请稍后再试。")
            return
        self.root.after(65, self.collect)

    def cancel(self):
        if self.thread and not self.closing:
            self.cancel_event.set()
            self.show("BUSY", "正在取消…", "正在停止检查和相关探针。")

    def collect(self):
        if self.thread.is_alive():
            self.root.after(65, self.collect)
            return
        self.thread.join()
        mailbox, self.mailbox = self.mailbox, None
        self.thread = None
        self.cancel_btn.grid_remove()
        self.start_btn.grid()
        if self.closing:
            self.root.destroy()
            return
        if self.started_at != self.revision:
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

    def close(self):
        self.closing = True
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
