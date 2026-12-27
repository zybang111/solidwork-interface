---
name: solidwork-interface
description: 通过 Windows 上的 SOLIDWORKS 官方 COM API 接入和操控 SolidWorks，创建或修改可编辑的原生零件、装配体和子装配，检查配合、行程、干涉与文件引用。用户提到 solidwork接口、SOLIDWORKS 自动建模、装配建模或现有 SW 项目修改时使用。
---

# solidwork接口

使用随包提供的 Python 脚本调用本机 SOLIDWORKS，交付可继续编辑的 `.SLDPRT` 和 `.SLDASM`。按任务参阅[建模与检查方法](references/project-workflow.md)。

## 接入方式

- 以此文件的父目录为技能根目录，记作 PowerShell 变量 `$skillDir`。工作目录和模型输出目录按当前用户任务确定。所有脚本与解释器通过技能根目录的绝对路径调用。仅有源码时先执行 `powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $skillDir 'install.ps1')`，它会创建本机虚拟环境。环境要求和 MCP 配置见[安装说明](README.md)。
- 用 `$python = Join-Path $skillDir '.venv\Scripts\python.exe'` 定位解释器，运行 `& $python -X utf8 (Join-Path $skillDir 'scripts\sw_mcp_server.py') --self-test`。确认类型库与连接状态，检查本机模板。若为 `not_running`，需要建模时可以通过建模入口启动软件。若软件有启动提示、未保存的文档或正在进行的建模操作，先核对状态，避免在同一会话并发写入。
- 优先复用用户指定的项目和 CAD 文件。给已有模型改版前先确认总装路径、工作配置和引用。生成模型时选新的可写目录，始终使用目标电脑的程序、模板和 COM 注册信息。
- 旋转、阵列、批量造件、装配、配合及验证使用项目的 Python 脚本直调官方 COM。复用 `sw_mcp_server.py` 中的 `worker.call(...)`、`worker.connect(...)` 和 `_wrap(...)`，在同一个 STA 线程中串行访问 COM。向主线程返回路径、计数或测量值等普通数据。
- 单个矩形或圆形草图、凸台拉伸或切除，可用已经接入的 `solidworks_local` MCP。先调用 `sw_get_status`，操作前核对活动文档和基准面名称。多零件装配使用现有 Python 入口。

## 建模与交付

用户要求生成示例时，按下面的入口运行。对自定义机构，先按用户的尺寸和结构设计专用脚本，在该脚本中把技能的 `scripts` 目录加入 `sys.path`，从中导入需要的建模方法。保留用户项目脚本和模型的对应关系。

- [6204 轴承](scripts/build_bearing_6204.py)接受一个父目录已存在的新 `.SLDPRT` 文件路径。脚本返回重开后的关键尺寸、特征和实体数。
- [输送机与整线](scripts/run_line.py)接受输出根目录，另用 `--through flat`、`incline`、`transfer`、`wash` 或 `carrot` 选择截止阶段。默认生成平带，完整一体机需要前面四个阶段。运行时使用 `-X utf8 -u` 查看实时输出。只有用户要求相应设备时才生成这些模型。

1. 根据输入确定关键尺寸、坐标基准和装配接口。沿用项目的参数约定，机械尺寸和位姿平移量按毫米定义，在 COM 调用边界换算成米，角度传弧度。读取实际模板基准面及方向。
2. 先建立和保存独立零件，再插入子装配或总装。复用 `PartLibrary`、`Conveyor` 和项目各工位的 `make`、`place`、`verify` 模式。静态件设好位姿后固定，需要旋转或移动的件使用配合保留所需自由度。
3. 分别检查工作位、相关行程端点和维护位置。用重建结果、配合状态、实测位姿与干涉结果验证模型。对有传递、对接或安装要求的机构，专门检查搭接、间隙及支撑面，干涉检查无法判断是否缺少承托或连接。
4. 关闭任务生成的文档，再从磁盘重开最终 `.SLDASM`。按工作配置重建，核对顶层实例数、零件是否解析，以及引用是否指向预期交付目录。改版默认输出到独立目录，交付总装时带齐依赖的子装配和零件。最终说明通过了哪些检查，以及哪些功能或实物指标仍待验证。
