"""按依赖顺序生成输送机、联合线和整机，每一阶段从磁盘重开校验。"""

import argparse
import asyncio
import os
from pathlib import Path


# 每个目录还包含自己的零件和子装配，下一阶段从这些文件复制并重绑引用。
ASSEMBLIES = {
    "flat": Path("蔬菜平带输送机/蔬菜平带输送机.SLDASM"),
    "incline": Path("蔬菜平斜联合输送线/平斜联合输送线.SLDASM"),
    "transfer": Path("蔬菜平斜联合输送线_防卡料/平斜联合输送线_防卡料.SLDASM"),
    "wash": Path("蔬菜平斜联合输送线_喷淋清洗版/平斜联合输送线_喷淋清洗版.SLDASM"),
    "carrot": Path("胡萝卜去根清洗提升包装一体机/胡萝卜去根清洗提升包装一体机.SLDASM"),
}


def run_stage(stage, target, keep_open):
    import build_carrot_line
    import build_incline_line
    import build_transfer_upgrade
    import build_vegetable_conveyor
    import build_wash_line
    import validate_carrot_integration
    from sw_mcp_server import IID_MODEL_DOC, _wrap, worker

    sw = worker.connect(launch=True)
    if sw.GetOpenDocumentByName(target.name):
        raise RuntimeError(f"已有同名装配打开，请先保存并关闭该装配：{target.name}")
    if stage == "flat":
        build_vegetable_conveyor.build(target.parent)
    else:
        modules = {
            "incline": build_incline_line,
            "transfer": build_transfer_upgrade,
            "wash": build_wash_line,
            "carrot": build_carrot_line,
        }
        modules[stage].run(target.parent, "all")

    # 只关闭本次新建并重开的中间总装，避免多代模型同时驻留。
    raw = sw.GetOpenDocumentByName(str(target))
    if raw is None or not target.is_file():
        raise RuntimeError(f"未找到重开的装配：{target}")
    model = _wrap(raw, IID_MODEL_DOC)
    if Path(model.GetPathName()).resolve() != target:
        raise RuntimeError(f"同名装配引用路径异常：{target}")
    if not keep_open or stage == "carrot":
        sw.CloseDoc(model.GetTitle())
    if stage == "carrot":
        validate_carrot_integration.run()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="各阶段共用的输出根目录")
    parser.add_argument("--start", choices=ASSEMBLIES, default="flat", help="从已完成阶段的下一步开始")
    parser.add_argument("--through", choices=ASSEMBLIES, default="flat", help="终点，默认只生成平带")
    args = parser.parse_args()
    root = args.root.expanduser().resolve()
    stages = list(ASSEMBLIES)
    first, last = stages.index(args.start), stages.index(args.through)
    if first > last:
        parser.error("起始阶段必须早于或等于终点。")
    if first:
        previous = root / ASSEMBLIES[stages[first - 1]]
        if not previous.is_file():
            parser.error(f"请先完成上一阶段：{previous}")
    selected = stages[first:last + 1]
    for stage in selected:
        directory = root / ASSEMBLIES[stage].parent
        if directory.exists():
            parser.error(f"阶段目录已存在，请核对进度后选择新目录或指定 --start：{directory}")

    # 各独立脚本从工作目录寻找上一步输出。在导入之前切换至本次项目。
    root.mkdir(parents=True, exist_ok=True)
    os.chdir(root)
    os.environ.setdefault("SW_MCP_TIMEOUT", "1800")
    from sw_mcp_server import worker

    for stage in selected:
        target = root / ASSEMBLIES[stage]
        print(f"开始生成 {target.stem}", flush=True)
        asyncio.run(worker.call(lambda: run_stage(stage, target, stage == args.through)))
        print(f"已校验 {target}", flush=True)


if __name__ == "__main__":
    main()
