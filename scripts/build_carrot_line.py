"""用 SOLIDWORKS API 建立胡萝卜去根、清洗、提升和自动包装一体机。"""

import argparse
import asyncio
from math import cos, sin
from pathlib import Path

import pythoncom
import pywintypes
from win32com.client import VARIANT

from build_incline_line import ANGLE, RUN, TRAVEL, assert_no_interference, open_model, world
from build_transfer_upgrade import SHIFT, copy_subassembly
from build_vegetable_conveyor import COMPONENT, IDENTITY, WORKING, Conveyor, PartLibrary, check_position, check_rebuild, require, save
from build_wash_line import build_module, check_refs, close_assembly, new_assembly, standard_view
from sw_mcp_server import _wrap, worker
from wash_machine_parts import TANK_DOCK


BASE = Path.cwd()
SOURCE = BASE / "蔬菜平斜联合输送线_喷淋清洗版"
OUTPUT = BASE / "胡萝卜去根清洗提升包装一体机"
SOURCE_DATA = (
    ("沥水清洗平带", "平段", "喷淋_沥水平带", "一体_沥水清洗平带", "一体平带_", 36, (0, 0, 0), WORKING),
    ("喷淋与排水", "喷淋排水", "喷淋_罩体与双盘排水", "一体_喷淋与排水", "一体喷淋_", 56, (0, 0, 0), ""),
    ("移动集水桶", "移动集水", "喷淋_80L移动集水桶", "一体_80L移动集水桶", "一体水箱_", 18, TANK_DOCK, ""),
    ("平斜主动接驳", "主动接驳", "喷淋_主动接驳", "一体_主动接驳", "一体接驳_", 28, (0, 0, 0), ""),
    ("20度提升机", "斜段", "喷淋_20度斜带", "一体_20度提升机", "一体提升_", 42, (SHIFT, 0, 0), WORKING),
)


class ComponentBatch:
    def __init__(self):
        self.placements = []

    def put(self, key, label, x, y, z, rotation=IDENTITY, fixed=True):
        self.placements.append((key, label, (x, y, z), rotation, fixed))

    def insert(self, machine):
        paths = tuple(str(machine.paths[key]) for key, *_ in self.placements)
        positions = tuple(value for _, _, xyz, orient, _ in self.placements
                          for value in (*orient, *(coord / 1000 for coord in xyz), 1, 0, 0, 0))
        names = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BSTR, paths)
        transforms = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, positions)
        systems = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BSTR, ("",) * len(paths))
        try:
            raw = machine.api.AddComponents3(names, transforms, systems)
        except pywintypes.com_error:
            return False
        if raw is None or len(raw) != len(paths):
            return False
        for item, path, (_, label, xyz, _, fixed) in zip(raw, paths, self.placements):
            component = _wrap(require(item, f"未创建组件 {label}。"), COMPONENT)
            require(Path(component.GetPathName()) == Path(path), f"组件 {label} 引用有误。")
            check_position(component, xyz)
            require(component.Select4(False, None, False), f"未能选择 {label}。")
            if component.IsFixed() and not fixed:
                machine.api.UnfixComponent()
            component.Name2 = label
            machine.doc.ClearSelection2(True)
            require(component.Name2.rsplit("-", 1)[0] == label, f"未能命名 {label}。")
            machine.components[label] = component
            machine.component_ids[label] = component.GetID()
            if fixed:
                machine.static.append(component)
        machine.fix_static()
        return True


def build_cell(sw, file, part_template, assembly_template, make, place, validate):
    if file.is_file():
        return
    folder = file.parent / "零件"
    folder.mkdir(parents=True, exist_ok=True)
    library = PartLibrary(sw, folder, part_template, True)
    make(library)
    batch = ComponentBatch()
    place(batch)
    print(f"正在批量插入 {file.stem} 的 {len(batch.placements)} 个组件。", flush=True)
    cell = new_assembly(sw, assembly_template, Conveyor, library.parts)
    try:
        inserted = batch.insert(cell)
        if inserted:
            print(f"已布置 {file.stem}，开始工作位与动作位置校核。", flush=True)
            check_rebuild(cell.doc)
            assert_no_interference(cell, file.stem)
            validate(cell)
            standard_view(cell.doc)
            save(cell.doc, file)
            print(f"已保存 {file.name}，{len(cell.components)} 个组件。", flush=True)
    finally:
        close_assembly(cell)
    if not inserted:
        print("本机批量插入接口不可用，切换到逐零件插入。", flush=True)
        build_module(sw, file, part_template, assembly_template, make, place, validate)


def verify_interfaces():
    tip_x, tip_y, _ = world(RUN + 210, -53, 0)
    tip_x += SHIFT
    gaps = tuple(tip_y + nominal * sin(ANGLE) - 1335 for nominal in (-TRAVEL, 0, TRAVEL))
    overlap = tip_x - TRAVEL * cos(ANGLE) - 4014
    require(overlap >= 3 and min(gaps) > 30 and max(gaps) < 45, "斜段接料搭接或高度不符。")
    require(2 < -124 - (-128) < 6, "去根机与进料过渡板接缝有误。")
    print(f"高端溜板名义尖端 ({tip_x:.2f}, {tip_y:.2f}) mm，张紧行程两端落差 "
          f"{min(gaps):.2f}–{max(gaps):.2f} mm，至接料带承载面的最小搭接 {overlap:.2f} mm。", flush=True)


def total(sw, out, template, stations):
    path = out / "胡萝卜去根清洗提升包装一体机.SLDASM"
    paths = {name: detail[0] for name, detail in stations.items()}
    if not path.is_file():
        for name, (source, _, configuration) in stations.items():
            open_model(sw, source, 2, configuration)
            print(f"已解析 {name}。", flush=True)
        machine = new_assembly(sw, template, Conveyor, paths)
        try:
            for name, (_, xyz, _) in stations.items():
                machine.put(name, name, *xyz)
            machine.fix_static()
            check_rebuild(machine.doc)
            check_refs(machine.doc, machine, out, len(paths))
            assert_no_interference(machine, "胡萝卜一体机工作位")
            standard_view(machine.doc)
            save(machine.doc, path)
        finally:
            close_assembly(machine)
    doc = open_model(sw, path, 2)
    machine = Conveyor(sw, doc, {})
    check_rebuild(doc)
    check_refs(doc, machine, out, len(paths))
    assert_no_interference(machine, "一体机重开后工作位")
    print(f"总装已重开并通过校核：{path}", flush=True)


def run(out, phase):
    verify_interfaces()
    sw = worker.batch_session()
    part_tpl = require(sw.GetDocumentTemplate(1, "", 0, 0, 0), "缺少零件模板。")
    asm_tpl = require(sw.GetDocumentTemplate(2, "", 0, 0, 0), "缺少装配模板。")
    root = out / "去根" / "一体_胡萝卜去根机.SLDASM"
    pack = out / "包装" / "一体_自动称重与预制袋包装机.SLDASM"
    same_names = sw.GetUserPreferenceToggle(18)
    try:
        sw.SetUserPreferenceToggle(18, False)
        if phase in {"all", "root"}:
            from carrot_root_parts import make, place, verify
            build_cell(sw, root, part_tpl, asm_tpl, make, place, verify)
        if phase in {"all", "pack"}:
            from carrot_pack_parts import make, place, verify
            build_cell(sw, pack, part_tpl, asm_tpl, make, place, verify)
        if phase in {"all", "total"}:
            require(root.is_file() and pack.is_file(), "两端子装配必须先保存。")
            stations = {"自动去根机": (root, (0, 0, 0), "")}
            for name, folder, old, new, prefix, count, xyz, cfg in SOURCE_DATA:
                dest = out / folder / f"{new}.SLDASM"
                copy_subassembly(sw, SOURCE / folder / f"{old}.SLDASM", dest, prefix, count)
                stations[name] = dest, xyz, cfg
            stations["自动预制袋包装机"] = pack, (0, 0, 0), ""
            total(sw, out, asm_tpl, stations)
    finally:
        sw.SetUserPreferenceToggle(18, same_names)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--phase", choices=("all", "root", "pack", "total"), default="all")
    ap.add_argument("--out", type=Path, default=OUTPUT)
    args = ap.parse_args()
    asyncio.run(worker.call(lambda: run(args.out.resolve(), args.phase)))
