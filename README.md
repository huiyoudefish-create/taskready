# TaskReady · 项目开工体检 / Project preflight

> 按任务检查开发环境，看清缺失、版本冲突和下一步。
> Task-specific environment preflight: identify missing tools, version constraints and next steps.

- **只读 / Read-only**：不运行目标程序、不安装、不修改环境。 / Does not run target apps, install tools or change the environment.
- **有据可查 / Evidence-based**：READY、BLOCKED、UNKNOWN 三态与证据。 / Three outcomes with evidence.
- **中英双语 / Bilingual**：中文、English 可切换。 / Switch between Chinese and English.
- **源码首版 / Source release**：Windows，实测 CPython 3.14.4、Tcl/Tk 8.6.15；其他版本和机器未验证。 / Verified on one Windows machine; other versions and machines are not verified.

## 项目参与 / Contributions

制作人负责项目方向、范围与阶段决策；GPT 协助需求梳理与独立复核，Codex 协助开发、测试和文档。 / The producer directed the project; GPT assisted with requirements and independent review, and Codex assisted with implementation, testing and documentation.

本项目以 [MIT 许可](LICENSE) 发布。 / Released under the [MIT License](LICENSE).

## 中文

本源码版包含只读 GUI 所需源码、固定配置和本说明，不提供独立 EXE、Python 或安装程序。

### 打开与检查

1. 先独立核验来源、文件和本人信任的 Windows CPython。仅在已核验的源码目录，从 PowerShell 用绝对路径启动。将下方示例中的路径替换为已核验的 python.exe。
2. 选择下表中的任务，选择项目根目录或粘贴完整本地路径，点击「开始体检」。请勿使用磁盘根、网络路径、链接或含有解释器的目录。
3. 点击右上角 English / 中文 切换当前视图，目录、版本与结论不变，不重新检查。证据保留原始文件名、数字和条件。系统目录对话框可能仍按 Windows 语言显示。
4. 「取消检查」或 Esc 停止当前检查。「清空」移除任务、目录和结果。切换任务或路径后需重新检查。关闭后不保留选择、结果或语言偏好。

```powershell
& 'C:\TrustedPython\python.exe' -I -B -S -X utf8 .\taskready_gui.py
```

| 任务 | 检查范围 |
| --- | --- |
| Python / Tk 桌面 | desktop.py、Python、Tcl 初始化、pyproject.toml 的 Python 条件 |
| pytest 示例 | app.py、tests、pytest 发行包及其 Python 要求、项目版本声明 |
| Node 前端示例 | Node、package.json、package-lock.json、Vite 声明。未实际解析依赖 |
| API Scout 专用示例 | scout.py、tests 和测试工具要求。运行依赖为空不能证明 pytest 版本合适 |

**READY** 仅表示列出的前置条件满足。**BLOCKED** 请先看阻塞行，核对入口、目录或版本。**UNKNOWN** 表示声明缺失、不支持或本机证据不足，请按「下一步」向维护者核实。体检不执行应用、测试或构建，不安装、修复、联网或保存历史。

检查出错时先确认选的是正确目录，核对程序文件、解释器和权限。超时或响应无效时结果作废。不要为通过检查删除配置或降低系统安全策略。

仅实测本机 Windows、CPython 3.14.4 与 Tcl/Tk 8.6.15。源码直接运行不提供安装包级完整性校验，请先核验来源。版本语法仅覆盖有限子集。GUI 通过固定 CLI 检查，保留中文 CLI 协议。实验模块不随本源码版提供；API Scout 仅为任务布局示例，不含该项目的源码或业务数据。

## English

This source release contains the read-only GUI sources, fixed profiles and this guide. No standalone executable, runtime or installer is supplied.

### Start a check

1. Independently verify the source and your trusted Windows CPython installation. From the verified source directory, run the PowerShell example above with the full path to your own verified python.exe.
2. Select **English** at the top right. Choose a task below. Browse to the project root or paste its full local path, then select **Check now**. Avoid drive roots, network locations, links and folders containing the interpreter.
3. Switch languages at any time. The selection, evidence and outcome stay intact without a new check. The Windows folder dialog may follow the system language.
4. Use **Cancel** or Esc to stop a check. **Clear** resets the task, folder and results. Changing the selection invalidates previous results. Reopening starts in Chinese with no history.

| Task | Checks |
| --- | --- |
| Python / Tk desktop | desktop.py, Python, Tcl initialization and Python constraints in pyproject.toml |
| pytest example | app.py, tests, pytest package metadata and Python and pytest requirements |
| Node example | Node, package.json, package-lock.json and the Vite declaration. Dependency resolution remains unverified |
| API Scout example only | scout.py, tests and test tool requirements. Empty runtime dependencies cannot establish pytest compatibility |

**READY** covers only the prerequisites shown. For **BLOCKED**, review the file, folder or version in the blocking row. **UNKNOWN** means missing, unsupported or insufficient evidence. Follow **Next step** and consult the maintainer. Checks never run the target app, tests or build. No installation, repairs, network calls or history storage.

For errors, verify the folder, application files, interpreter and permissions. Timeouts and invalid responses discard results. Do not remove environment configuration or weaken security policy.

Only the reviewed Windows machine with CPython 3.14.4 and Tcl/Tk 8.6.15 was tested. Direct source launch does not provide installer-level integrity checks; verify the source first. Version rules cover a limited subset. The GUI uses the fixed CLI check with the original Chinese protocol. The experimental module is excluded. API Scout names an example layout only; no code or business data from API Scout is included.
