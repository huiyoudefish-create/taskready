# TaskReady

**这个项目现在能开始做吗？** 选择任务和本机项目目录，查看哪些前提已满足、哪些缺失、哪些还不能判断。可在界面切换中英文。[English](#english)

## 从源码启动

只在一台 Windows 电脑上验证过 CPython 3.14.4 和 Tcl/Tk 8.6.15。仅提供源码，不带解释器、运行库、安装程序或完整性验证启动器。请先确认源码、目录和已安装的 Python 可信，且 Python 包含 Tk。打开源码根目录下的 PowerShell，将下方示例路径换成你确认过的绝对路径。

~~~powershell
& 'C:\TrustedPython\python.exe' -I -B -S -X utf8 .\taskready_gui.py
~~~

若打不开，先核对路径、Tk 组件及源码是否完整。不要通过关闭隔离选项来启动。按启动时的屏幕缩放布局，换屏后显示异常可重启。

## 读懂体检

选择内置任务和本机普通项目目录，开始体检。可取消。先看阻塞项，再看未知项，逐行核对证据。只检查限定文件和工具，不运行项目、安装依赖、连接设备或调用外部服务。不要选网络目录或目录链接。

- **BLOCKED** 有明确缺失或冲突。先核对模板、项目目录和解释器是否选对。
- **UNKNOWN** 证据不足或版本表达式超出支持范围。请查项目说明和真实依赖要求。
- **READY** 本次限定检查全部通过。项目运行、测试、打包及服务可用性仍需另验。

七个模板的主要检查范围如下。Python 模板最低 3.11，结合 pyproject.toml 的有限版本规则。模板目录结构不适用时请换任务。

|任务 / Task|主要线索 / Key evidence|
|---|---|
|Python 桌面 / Desktop|desktop.py · Tcl/Tk|
|pytest 接口测试 / API tests|app.py · tests · pytest|
|Node 前端 / Frontend|Node ≥20 · package.json · package-lock.json · Vite 声明 / declaration|
|API Scout 示例 / Layout example|scout.py · tests · pytest|
|Android 自动化 / Automation|tests · Appium-Python-Client · Node|
|Flask 接口 / Web API|app.py · Flask|
|Windows 打包 / Packaging|main.py · PyInstaller|

API Scout 仅示例布局，不含其源码和数据。Node 依赖安装情况、Android 驱动及设备均未验证。

## 自定义任务

1. 点“新建自定义任务”，手动填写或选择预设再点“应用”。六个预设分别使用 FastAPI、Requests、Selenium、OpenAI、SQLAlchemy、Pandas。3.11 是可修改的示例值。预设不验证浏览器、模型、数据库或服务。
2. 也可导入[合成示例](examples/task-v1.json)。只接受本地普通单链接 v1 JSON，UTF-8 无 BOM，最多 8192 字节。按界面规则填写名称。最多三项，各一种，不能加入命令、路径或任意包名。
3. 可选最低 Python 3.11–3.14、入口 app.py / main.py / desktop.py、单个发行包。选包必须指定最低 Python。六个预设用包均可搭配任一入口。另外四个包中 Flask 和 pytest 仅可搭配 app.py，PyInstaller 可搭配 main.py 或 desktop.py，Appium-Python-Client 不配入口。包检查只读版本及支持范围等元数据。
4. 预览并确认保留到内存。通过“管理已保留声明”另选项目目录，再核对声明与范围，确认后才开始本次检查。

![在新建任务里应用 FastAPI 示例](docs/preset.png)

![英文结果局部，找到 app.py，但缺 FastAPI 元数据](docs/result.png)

以上为合成项目实测，结果图裁去了目录选择区。

**导出和分享有何区别？** 导出只保存已保留的声明，含任务名。先检查名称隐私，在源码目录外的本机固定 NTFS 卷选择普通目录和全新 .json 文件名。核对路径及完整内容再确认。确认前可取消，不覆盖已有文件。写入失败可能留下部分新文件，不自动删除，请人工核对。分享摘要只提供通用检查信息，先预览，点复制才写入剪贴板。对外分享前自行检查。清空会移除当前结果和保留声明，无法撤回已复制的内容或删除导出文件。

## English

TaskReady checks prerequisites for a specific task. Switch languages in the window. This source-only release was tested on one Windows computer with CPython 3.14.4 and Tcl/Tk 8.6.15. No interpreter, installer or integrity-checking launcher is included. Verify the source and your existing Python with Tk first. In PowerShell at the source root, replace the example with a trusted absolute path.

~~~powershell
& 'C:\TrustedPython\python.exe' -I -B -S -X utf8 .\taskready_gui.py
~~~

Check the path, Tk and source layout if startup fails. Keep the isolation flags. Restart after changing screens if scaling looks wrong.

Choose one of the seven tasks in the table above and an ordinary local project folder without links. Start the check or cancel it. **BLOCKED** means a known prerequisite failed. Check the layout and selected tools first. **UNKNOWN** means missing evidence or unsupported rules. Check the project's requirements. **READY** covers only the listed checks and cannot guarantee a successful run. Python templates start at 3.11 and support limited pyproject.toml constraints. API Scout is a layout example only. No project execution, installation, network calls or device access. Installed Node dependencies and Android drivers remain unverified.

### Custom tasks

1. Select **New custom task**. Fill in the form or select a preset and apply it. FastAPI, Requests, Selenium, OpenAI, SQLAlchemy and Pandas use an editable example minimum of 3.11. These checks cannot validate browsers, services, models or databases.
2. Alternatively import the [synthetic example](examples/task-v1.json). Use a regular single-link local v1 JSON file, UTF-8 without BOM, up to 8192 bytes. Follow the name rules. No commands, paths or arbitrary packages.
3. Choose up to three distinct checks. Select a Python minimum from 3.11 through 3.14, an optional entry file and at most one distribution. A distribution requires a Python minimum. The six preset packages allow app.py, main.py or desktop.py. Flask and pytest allow only app.py, PyInstaller allows main.py or desktop.py, and Appium-Python-Client takes no entry. Package checks inspect metadata only.
4. Preview and confirm retention in memory. Open **Manage JSON**, select a project separately and confirm the scope for this check. The example screenshots above show a synthetic project with app.py present and FastAPI missing. The folder area is cropped out.

**Export** saves the retained declaration including its name. Review it for private details. Choose a new .json name on a local fixed NTFS volume outside the source tree. Review the destination and full contents before confirming or cancel. Existing files are never overwritten. A failed write may leave a partial new file for manual inspection. **Preview summary** lets you review general findings before explicitly copying them. Review before sharing. **Clear** discards the current result and declaration without deleting exports or clearing the clipboard.

## 贡献与许可 / Credits and license

制作人确定范围并审批，GPT 协助需求与独立复核，Codex 参与实现、测试与文档。The producer directed scope and approvals. GPT assisted with requirements and independent review. Codex contributed implementation, tests and documentation.

[MIT](LICENSE) · Copyright (c) 2026 huiyoudefish-create
