# TaskReady | 任务级开工体检

Before starting a task, check the prerequisites and make missing evidence visible.
在开始某项任务之前，核对它的前置条件，明确缺失或无法确认的证据。

TaskReady is a lightweight local preflight tool, not an installer, dependency resolver,
project runner, full-machine scanner or guarantee that an application works.
TaskReady 不安装、替换或升级环境，不运行用户项目，不保证业务功能成功。
它只针对选定任务做有限的前置条件检查，提供人工复核建议。

## 支持范围 / Support boundaries

| Area | Boundary |
| --- | --- |
| Windows GUI / 界面 | Windows only, ordinary local non-linked paths, trusted base CPython with Tk. Limited start/close acceptance was observed on 3.14.4 (Tcl/Tk 8.6.15) and 3.14.11 (Tcl/Tk 9.0.5); this does not establish full compatibility for 3.14.11. |
| v2 current-host evidence / 当前环境实测 | Only the single source-reviewed Windows CPython 3.14.4 version + exact executable SHA-256 pair can be eligible, and must still pass current-process, isolation, base-interpreter and scope/identity guards. 3.14.11 is not allowlisted and remains unverified UNKNOWN. No automatic fallback. |
| Linux | The unchanged pure in-memory delta, evidence-match and checklist components were previously regression-tested on Linux; current Windows host collection and GUI have not been verified there. |
| macOS | Untested; no support claim. |

只有源码固定的 3.14.4 版本与完整可执行文件 SHA-256 配对可进入资格检查；版本号相同
并不等于可信，资格也不等于 READY。3.14.11 仅有受限启动/关闭与安全拒绝的验收记录，
真实环境采集仍为 UNKNOWN。不要修改固定策略、绕过身份、重写路径、安装依赖或修改系统
设置来得到通过结果。未验证的解释器、手工填报和合成值不属于实测证据。

The policy contains only the fixed reviewed version-and-executable-digest pair; version alone
does not prove identity, and eligibility is not READY. Limited startup/close and safe-rejection
acceptance does not make 3.14.11 an allowed capture interpreter. Do not bypass the pin, rewrite
paths, install dependencies or change system settings to obtain a passing result. Manual and
synthetic values cannot substitute for real host evidence.

## Start / 启动（Windows 源码试用）

先确认源码完整可信，并使用你已经核对过的本机基础 CPython 安装（不要使用虚拟环境、
项目目录里的 Python 或来源不明的 PATH 命令）。真实采集资格仍限定已核验的 CPython 3.14.4 配对；GUI 启动/关闭在 3.14.4、
Tcl/Tk 8.6.15 及 3.14.11、Tcl/Tk 9.0.5 上有受限验收记录，不代表后者支持真实采集。
可从你信任的安装记录或文件属性核对位置，再在源码根目录打开 PowerShell，
把下方示例路径换成这个已核对的 python.exe 的绝对路径。示例路径并不代表你的真实安装位置。

Verify the source and use an existing trusted base CPython installation with Tk, not a virtual
environment, project-local Python or an ambiguous PATH alias. Only the reviewed CPython 3.14.4 identity remains eligible for current-host collection.
Limited GUI start/close was recorded on 3.14.4 with Tcl/Tk 8.6.15 and 3.14.11 with Tcl/Tk
9.0.5, not full GUI or capture compatibility on both. Confirm the installation path using
your trusted install records or file properties. In PowerShell at the source root, replace the example absolute path
with the verified python.exe; the example is not a real installation path.

~~~powershell
$Python = 'C:\TrustedPython\python.exe'
& $Python -I -B -S -X utf8 .\taskready_gui.py
~~~

如果不能确认解释器、路径或 Tk，或者结果是 UNKNOWN，请停止在这一状态，按提示检查真实
项目需求和受限证据，不要把 UNKNOWN 当成 READY，不要去掉隔离参数、不替换解释器哈希，
不要为了得到通过结果而安装或改动环境。新电脑上即使版本号相同，v2 采集也可能因二进制
身份无法核验而保持 UNKNOWN。若量化条件不适用或项目目录不匹配，请换正确任务或重新核对。
换屏后显示异常可按需重启窗口。

If you cannot verify the path, interpreter or Tk, or a result is UNKNOWN, stop and inspect the
actual requirements and missing evidence. Do not treat UNKNOWN as READY, disable isolation,
change the pinned binary fingerprint or install/change the environment just to pass. Even the
same version on another computer can remain UNKNOWN for v2 if binary identity is unverified.
Select the correct task and project scope. Restart the window if scaling looks wrong after
changing monitors.

本源码不包含 Python、Tcl/Tk、Node、浏览器、SDK、安装包、运行环境或完整性验证启动器。
项目目录须由用户明确选择，且不应与工具目录重叠；仅选择自己有权限的最小范围项目目录。
不要选盘符根目录、网络目录、目录链接或敏感目录。 Source only: no bundled interpreter,
runtime, installer or integrity-checking launcher. Select a small, authorized, ordinary local
project directory separately from the tool. Do not choose drive roots, network folders,
directory links or sensitive locations.

Built-in tasks include Python/Tk desktop, pytest API, Node/Vite, API Scout example,
Appium Python client, Flask and PyInstaller. The Android check does not confirm
Appium server, SDK, drivers or a connected device; the build check does not build a package.

- 内置任务 / Built-in check: 选择任务与项目目录，核对范围后开始，可取消。 Choose a task and a project folder, review the scope and start or cancel the check.
- 自定义 v1 / Custom v1: 新建声明或导入本机普通单链接 UTF-8 无 BOM JSON（最多 8192 字节），先预览再确认保留。 Create or import an ordinary local single-link v1 JSON, UTF-8 without BOM, up to 8192 bytes. Preview before retaining it in memory; select the project separately. No commands, paths or arbitrary packages in a declaration.
- v2 需求卡 / v2 requirement card: 编辑或导入、预览、确认保留；按需导出新本地 JSON。需求卡不是就绪结果。 Edit/import, preview and retain explicitly; export a new local JSON if needed. A v2 card alone is not a readiness result.
- 条件差异与待复查清单 / Compare requirements and view a pending recheck checklist. 新增、变化和未变化的条件都需要适用的新鲜证据；历史、手工、合成参考都不能清除清单。 Added, changed and unchanged
  conditions need appropriate fresh evidence; historical/manual/synthetic references cannot
  clear the checklist.
- 环境比较只能对一个已核验的当前环境取证。 The environment comparison can collect only one verified current-host observation.
  Alternatives are manual/synthetic possibilities; they are not installed environments
  and cannot be selected or activated by the tool.

### Export and summary privacy / 导出与摘要隐私

导出只保存保留的声明（包含任务名称），先检查名称隐私。在源码目录之外的本机固定 NTFS
卷中选择普通目录与全新 .json 文件名，核对路径和完整内容再确认。确认前可取消；不覆盖
已有文件，失败可能留下部分新文件，需人工核对。分享摘要须先预览再主动复制到剪贴板；
对外分享前再次检查。清空不会删除已导出文件或撤销已复制内容。

Export includes the retained declaration name. Review it for privacy, select a new .json filename
in an ordinary local directory on a fixed NTFS volume outside the source tree, then review the
destination and complete contents before confirming. You may cancel before confirmation; existing
files are not overwritten. A failed write may leave a partial new file for manual inspection.
Review the summary before explicitly copying and sharing it. Clearing the tool does not delete
exports or undo previously copied clipboard content.

## Offline example / 离线演示

1. Open Card v2 / 需求卡 v2. Import `examples/task-v2-before.json` and keep it after review.
2. Reopen Card v2 and choose “Choose another v2 card to compare rules…” /
   “选择另一张 v2 卡，查看条件差异…”. Choose `examples/task-v2-after.json`.
3. Expected changes: Python minimum becomes 3.12.0 (stricter); Flask is added;
   app.py and requests conditions are unchanged. This is a declaration-only comparison,
   and the recheck checklist is PENDING, not evidence of a running environment.
4. No directory selection, environment probing or real project data is needed for this
   card-difference example. The JSON values are fictional requirements, not observations
   or recommendations to install packages.

这两份演示为纯声明差异，不含截图或真实环境记录，不使用旧版本截图来表示新功能。
The example is a synthetic card comparison and includes no screenshots or real host results.

## How to interpret results / 结果含义

- READY: listed preconditions passed; actual project execution is not verified.
- BLOCKED: a verified missing prerequisite or conflict was found; resolve manually.
- UNKNOWN: insufficient, unsupported or unverified evidence; do not call it a pass.
- REVIEWABLE: current-host comparison evidence is sufficient for human review, not runtime validation.
- WOULD_FIT / WOULD_CONFLICT / INSUFFICIENT: conditional outcomes for hypothetical
  alternatives only; actual status remains UNKNOWN.
- PENDING: fresh evidence is still required for checklist items.

No arbitrary commands, project execution, automatic installation, remote scanning or
automatic environment selection are exposed by the supported workflow. Fixed local
version/metadata probes may start the permitted tool, not the user's project.
Do not distribute local results without reviewing them for privacy. Use synthetic
examples when reporting an issue.

## Host identity policy / 解释器身份策略

当前环境采集先核对 Windows、CPython、正式版本、隔离启动参数和基础解释器，然后执行固定
版本与可执行文件哈希的配对校验，并对实际进程路径、文件身份及选定范围前后复核。策略的
PRECHECK_OK 或 ELIGIBLE 只表示资格检查阶段符合规则，不是环境就绪，也不是选择其他
解释器的授权。无法核实、超时或相关身份变化，均不保留当前实测证据。界面保持 UNKNOWN，
不自动选用其他环境。无需账户、联网或导入真实项目数据来试用合成需求卡。

Current-host collection checks Windows, CPython, final release, isolation flags and a base
interpreter, then the fixed version/digest pair and actual process path, file identity and stable
scope. PRECHECK_OK or ELIGIBLE is a policy-stage outcome, not readiness evidence or authorization
to select another interpreter. Failed verification or expiry discards the current observation
and keeps UNKNOWN without fallback. No account or network access is needed for the synthetic
card-difference example.

## Synthetic regression / 合成回归

前四套测试仅检查纯计算或策略；最后一套为 Windows 下的模拟集成，以虚构事实和 I/O
替身核对策略接入，不做真实采集。仍在源码根目录打开 PowerShell，使用上面已核对的
绝对 Python 路径（新窗口中请重新设置变量），逐个运行，不要启动真实项目。

The first four suites exercise pure computation or policy; the last is a Windows-only mock
integration test using fabricated facts and I/O spies, not actual collection. In PowerShell
at the source root, use the verified absolute path as above (set the variable again in a new
PowerShell session) and run each separately.

~~~powershell
$Python = 'C:\TrustedPython\python.exe'
& $Python -I -B -S -X utf8 .\test_evidence_match.py
& $Python -I -B -S -X utf8 .\test_task_delta.py
& $Python -I -B -S -X utf8 .\test_task_checklist.py
& $Python -I -B -S -X utf8 .\test_host_policy.py
# Windows-only mock integration:
& $Python -I -B -S -X utf8 .\test_host_policy_integration.py
~~~

这五套合成/模拟测试并不证明完整界面、真实主机采集、安装包或业务运行成功。
These synthetic and mock tests do not establish full GUI, real host collection, installer
or application runtime behavior. This is a source-only distribution; no executable or bundled
runtime is supplied.
## 贡献与许可 / Credits and license

制作人确定范围并审批，GPT 协助需求与独立复核，Codex 参与实现、测试与文档。The producer directed scope and approvals. GPT assisted with requirements and independent review. Codex contributed implementation, tests and documentation.

[MIT](LICENSE) · Copyright (c) 2026 huiyoudefish-create

现有 MIT 源码声明保持不变；本源码不包含运行库或其他依赖。The existing MIT source notice is preserved; bundled runtimes and dependencies are not included.
