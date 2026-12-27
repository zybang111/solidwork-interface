# solidwork接口

在 Windows 上用 Codex 调用本机 SOLIDWORKS 官方 COM API。技能包包含 Python 接口、可编辑零件和装配体的建模脚本，以及配合、行程、干涉与重开验证流程。可以直接运行脚本，也可以把基础操作注册为 MCP 工具。

## 安装到 Codex

准备可正常启动的桌面版 SOLIDWORKS、默认零件和装配体模板，以及 64 位 Python 3.10 至 3.13。首次安装需要联网下载 Python 依赖。实机验证环境为 SOLIDWORKS 2024 和 Python 3.10，其他版本请先完成自检和轴承试建。

从 GitHub 下载 ZIP 并解压。在含有 `SKILL.md` 的文件夹打开 PowerShell，运行以下命令。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\install.ps1 -InstallSkill
```

安装程序把技能放入 `$CODEX_HOME\skills\solidwork-interface`，未设置 `CODEX_HOME` 时使用 `%USERPROFILE%\.codex\skills\solidwork-interface`。它在技能目录创建独立的 `.venv`，安装依赖、读取 SOLIDWORKS 的 COM 注册信息并加载类型库。已有同名技能时会提示处理，重新检查环境可在已安装目录直接运行 `install.ps1`。如果你已经把仓库克隆到了技能目录，也可以省略 `-InstallSkill`。

在 Codex 中重新打开会话，输入以下请求即可试建。

> 用 $solidwork-interface 创建一个简化的 6204 深沟球轴承，保存到当前项目的新文件中，重开后告诉我内外径、宽度和钢球数。

## 从 PowerShell 使用

以下命令在已安装的技能目录运行。也可以在解压目录运行一次 `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\install.ps1`，直接在该目录使用。输出示例放在个人目录的独立子目录下。

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -X utf8 .\scripts\sw_mcp_server.py --self-test
$work = Join-Path $env:USERPROFILE ('SW模型-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $work -ErrorAction Stop | Out-Null
& $python -X utf8 .\scripts\build_bearing_6204.py (Join-Path $work '轴承_6204.SLDPRT')
```

自检输出 `connected` 表示已连接，`not_running` 表示已加载类型库、软件尚未启动。建模命令可以启动本机软件。轴承脚本会保存并重开模型，校验内径 20 mm、外径 47 mm、宽度 14 mm 和 8 颗钢球。该简化件省略保持架。

### 装配与整线

下列命令共用上面的 `$work`。第一条创建平带输送机并重开验证。需要后续工位时，先关闭前一阶段已校验的总装，再按第二条从斜段继续。若直接从零生成完整整线，在新工作目录执行 `& $python -X utf8 -u .\scripts\run_line.py $work --through carrot`。

```powershell
& $python -X utf8 -u .\scripts\run_line.py $work --through flat
& $python -X utf8 -u .\scripts\run_line.py $work --start incline --through carrot
```

| 阶段 | 生成内容 |
| --- | --- |
| `flat` | 38 个零件组成的平带输送机，校验 108 个实例、滚筒转动和张紧行程 |
| `incline` | 斜带、过渡机构及平斜联合输送线 |
| `transfer` | 主动接驳带与防卡料改版 |
| `wash` | 带喷淋罩、排水和移动集水桶的输送线 |
| `carrot` | 去根、清洗、提升、包装一体机，复核维护位与张紧端点 |

`--through` 选择终点，默认只做平带。首次运行从 `flat` 开始，之后可用 `--start` 指定紧接已完成结果的下一阶段。程序会拒绝覆盖已有阶段目录。批量建模前建议使用空白会话，先保存并关闭其他模型。示例脚本发现待保存的文档会停止。各阶段会生成原生零件及子装配，移动总装时请带上其整个文件夹。模型中的简化件、运动检查范围和脚本入口见[建模流程](references/project-workflow.md)。

## 连接与排错

- 解释器选择可通过安装参数 `-PythonExe '完整的 python.exe 路径'` 指定。已有虚拟环境会优先复用。
- 默认读取 `SldWorks.Application` 注册的程序与相邻的 `sldworks.tlb`。有多版本时，在运行前设置对应的 `$env:SW_PROGID`。例如本机注册项为 2024 的 `SldWorks.Application.32` 时可用 `$env:SW_PROGID='SldWorks.Application.32'`。确保软件和脚本在同一 Windows 用户及权限级别下运行。
- 找不到模板时，在 SOLIDWORKS 系统选项中设置默认零件和装配体模板。自检读取运行中软件的模板路径，模板缺失时返回退出码 5。若安装时软件尚未启动，可先打开软件再运行自检。
- 阶段中断时，总装文件可能已保存但尚未通过运动验证。以终端中的“已校验”记录为准。确认软件已停止操作、保留并移开未完成阶段的目录后，从该阶段重新生成。例如平带已通过、斜段中断，下一次使用 `--start incline --through incline`。
- 大装配分阶段执行。整线入口默认给每个阶段 1800 秒，其他脚本默认 120 秒，可在启动前设置 `$env:SW_MCP_TIMEOUT='1800'`。超时后先核对软件状态、已生成文件与技能目录下的 `sw_mcp.log`，确认上一操作已结束再继续。
- 如需 MCP，在已安装目录运行 `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\install.ps1 -ShowMcpConfig`。将输出的 `[mcp_servers.solidworks_local]` 段加入 Codex 的 `config.toml`。已有同名段时更新该段，重新启动后使用 `sw_get_status` 核对连接。Python 直接建模可独立使用。
