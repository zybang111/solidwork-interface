# 原项目的 SOLIDWORKS 建模流程

流程来自 [用官方 API 接入](thread://01a23fb0-1c65-7d22-886f-5d8335d791d0?hostId=local)。先搜索当前任务目录中的同名模块。复用这套项目时，优先使用 `E:\CAD\SW接口` 中的脚本，按实际任务检查版本和输入目录。

## 环境与调用

Windows 用户会话中安装并运行 SOLIDWORKS，配置默认零件和装配体模板，使用项目的 `.venv\Scripts\python.exe`。其依赖由 `requirements.txt` 定义，原项目通过 `sldworks.tlb` 生成 pywin32 包装，再用明确的接口 IID 包装 COM 对象。项目默认安装路径为 `D:\2024SW\SOLIDWORKS\SLDWORKS.exe`，安装位置变更时可设置 `SW_EXE`。当前项目通过 `SldWorks.Application.32` 连接，需要调整版本时先核对注册表和对应版本的 API 文档。

在 [E 盘项目目录](E:/CAD/SW接口)执行连接自检。该命令不会启动 SOLIDWORKS，建模入口按需尝试 COM 启动。运行前核对连接输出和模板，脚本退出码为零仍有可能显示 `not_running`。

```powershell
& '.\.venv\Scripts\python.exe' -X utf8 '.\sw_mcp_server.py' --self-test
```

Python 入口通过 `asyncio.run(worker.call(...))` 将整段建模交给 STA 线程。长任务可在当前命令进程内调大 `SW_MCP_TIMEOUT`，用 `-u` 实时查看阶段输出。超时后 SOLIDWORKS 可能仍在处理。先查看软件、日志和输出文件，确认任务所处阶段再继续。遇到内存不足提示，先保存需要保留的工作，并正常关闭已不用的装配来释放资源。

若已启用 MCP，基础零件可按 `sw_get_status` → `sw_create_part` → `sw_create_sketch` → `sw_extrude` → `sw_get_feature_tree` → `sw_save_document` 执行。可按需调用 `sw_export_document` 导出 STEP。MCP 工具的尺寸参数直接用毫米，复杂装配走下面的 Python 入口。

## 按任务复用现有代码

| 任务 | 原项目入口与已用方法 |
| --- | --- |
| 单件或多实体零件 | [build_bearing_6204.py](E:/CAD/SW接口/build_bearing_6204.py) 中的 `create_geometry` 与 `verify` 演示截面旋转、圆周阵列、实体数及关键尺寸测量。入口接受新的 `.SLDPRT` 路径。 |
| 独立可编辑零件和单机装配 | [build_vegetable_conveyor.py](E:/CAD/SW接口/build_vegetable_conveyor.py) 中的 `PartLibrary` 负责零件，`Conveyor` 负责装配，`create_mates` 和 `validate_motion` 处理配合及运动检查。可用 `--parts-only` 分阶段建模，确认零件版本相符后再用 `--reuse`。 |
| 复用子装配和模块 | [build_incline_line.py](E:/CAD/SW接口/build_incline_line.py) 处理平段、斜段和交接。[build_transfer_upgrade.py](E:/CAD/SW接口/build_transfer_upgrade.py) 演示复制后重绑引用。[build_wash_line.py](E:/CAD/SW接口/build_wash_line.py) 的 `build_module` 将造件、放置、检查和保存串起来。 |
| 大型多工位装配 | [build_carrot_line.py](E:/CAD/SW接口/build_carrot_line.py) 分 `root`、`pack`、`total` 阶段。`carrot_root_parts.py` 和 `carrot_pack_parts.py` 各自定义 `make`、`place` 和 `verify`。`total` 要求两端子装配已存在，并引用喷淋版的既有模块。指定独立的 `--out` 可生成改版。 |
| 跨子装配端点和维护位检查 | [validate_carrot_integration.py](E:/CAD/SW接口/validate_carrot_integration.py) 从项目既定 `OUTPUT` 打开整线，检验提升机张紧端点和维护动作，再从磁盘重开工作配置。它会在会话内临时修改并关闭文档。用于现有模型时，先确认没有待保留的同一文档编辑。 |

零件脚本通过 `NewDocument` 读取模板，使用草图和原生特征管理器建模。基准面可按 `GetTypeName2() == "RefPlane"` 找到，选择时核对方向和模板顺序。先检查轮廓和实体数量，再通过 `IModelDocExtension.SaveAs` 保存，检查返回值、错误与警告码及文件是否落盘。不同零件可有不同的预期实体数。

## 装配、配合与跨目录引用

- 使用 `OpenDoc6` 预载零件或子装配。可按 `Conveyor.load` 加载零件，按 `build_carrot_line.py` 的 `total` 加载子装配，然后激活目标总装。`Conveyor.put` 使用 `AddComponent5`，解除可能自动固定的首个组件，用 `Transform2` 给出准确位姿，再核对读回值。变换数组依次为 9 个旋转系数、3 个以米为单位的平移量、1 个比例和 3 个保留值。旋转矩阵三行对应零件 X、Y、Z 轴在装配坐标中的方向。 [官方变换数组说明](https://help.solidworks.com/2024/english/api/sldworksapi/solidworks.interop.sldworks~solidworks.interop.sldworks.imathutility~createtransform.html)
- 对同一工位中大量组件，`ComponentBatch` 使用 `AddComponents3` 和成组的 `SAFEARRAY`，逐个核对返回路径和位姿。批量 API 不可用或返回数量不符时，原项目先关闭这次未保存的装配，再用逐件插入的流程新建，避免重复插入。
- `Conveyor.mate` 用 `CreateMateData` 和 `CreateMate` 建立重合、同心、距离等配合。以基准面或按几何条件找到的圆柱面、平面作为引用。将零件几何转成组件上下文中的实体，再设置 `EntitiesToMate`。检查 `GetErrorCode2()`，切换配置后可按 `GetID()` 重新获取对应实例。 [官方装配接口](https://help.solidworks.com/2024/english/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IAssemblyDoc.html?id=2.2.1.8)
- 复制现有子装配时，`copy_subassembly` 先用 `GetDocumentDependencies2` 核对磁盘依赖，将复制件放进新目录，再对暂存总装调用 `ReplaceReferencedDocument`，绑定完成后改为交付文件名。关闭后从新路径重开，检查 `GetComponents`、`GetPathName`、`GetModelDoc2`，确认需要启用的零件已解析且引用没有回指旧项目盘。涉及多级总装时逐层核对。

## 验证原生交付件

- 工作配置下用 `ForceRebuild3` 和特征错误码检查重建及配合。重开若返回 `swFileLoadWarning_NeedsRegen`，先执行重建并记录结果。 [官方打开警告码](https://help.solidworks.com/2024/english/api/swconst/SolidWorks.Interop.swconst~SolidWorks.Interop.swconst.swFileLoadWarning_e.html?format=P&value=)
- 用 `InterferenceDetectionManager.GetInterferences()` 检查约定的工作配置和动作位置，核对参与检测的隐藏件、抑制件及贴合面处理，结束时调用 `Done()`。用各配置下的尺寸和位姿读回判断机构有没有按预期随动。具体间隙与容许干涉量按任务设定。
- 用检查配置或临时配合驱动运动到指定位置，验证工作位、两端行程和维护空间。检查结束后恢复工作状态或丢弃临时动作，再重开磁盘上的交付件核对工作配置。实际输送、节拍和联锁能力按用户指定的实物验证结果交代。
