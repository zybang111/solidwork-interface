"""用 SOLIDWORKS API 制作喷淋清洗版输送线。尺寸以毫米计。"""

import argparse
import asyncio
from pathlib import Path
from shutil import copy2

from build_incline_line import assert_no_interference, load_parts, open_model
from build_transfer_upgrade import SHIFT, check_geometry as check_transfer, copy_subassembly
from build_vegetable_conveyor import (
    COMPONENT, WORKING, Conveyor, PartLibrary, check_rebuild, circle,
    extrude, flat_loop, make_parts, place_components, create_mates, rectangle, reference_planes,
    require, save, set_appearance, solids, validate_motion,
)
from sw_mcp_server import IID_MODEL_DOC, _wrap, worker


BASE = Path.cwd()
SOURCE = BASE / "蔬菜平斜联合输送线_防卡料"
FOLDER = "蔬菜平斜联合输送线_喷淋清洗版"
BELT_RADIUS = 53.0
MESH_THICKNESS = 1.8
DRUM_RADIUS = BELT_RADIUS - MESH_THICKNESS
FLAT_SKIP = {"deck", "deck_post"}
RETURN_HEIGHT = 644


def return_arc(cx, side, radius):
    return ((cx, radius), (cx, -radius), (cx + side * radius, 0))


def make_mesh(sw, template, path):
    if path.is_file():
        return
    doc = _wrap(require(sw.NewDocument(template, 0, 0, 0), "无法新建网带。"), IID_MODEL_DOC)
    try:
        plane = reference_planes(doc)[0]
        edge = flat_loop(BELT_RADIUS) + flat_loop(DRUM_RADIUS)
        extrude(doc, plane, "左侧30 mm封边", edge, -200, -170)
        extrude(doc, plane, "右侧30 mm封边", edge, 170, 200)
        # 以疏化的开孔几何表达网面。实物网孔按选定带型的3 mm规格制造。
        bars = []
        for x in range(12, 1490, 40):
            for direction in (-1, 1):
                bars += rectangle(10, MESH_THICKNESS, x, direction * (BELT_RADIUS - MESH_THICKNESS / 2))
        extrude(doc, plane, "上下带开孔网面横丝（疏化）", bars, -170.05, 170.05)
        arcs = []
        for cx, side in ((0, -1), (1500, 1)):
            outer, inner = (return_arc(cx, side, r) for r in (BELT_RADIUS, DRUM_RADIUS))
            arcs.extend((outer, (outer[1], inner[1]), (inner[1], inner[0], inner[2]), (inner[0], outer[0])))
        extrude(doc, plane, "两端回转网面包络", arcs, -170.05, 170.05)
        bands = sum((rectangle(1500, MESH_THICKNESS, 750, sign * (BELT_RADIUS - MESH_THICKNESS / 2))
                     for sign in (-1, 1)), [])
        for z in range(-150, 151, 30):
            extrude(doc, plane, f"开孔网面纵丝 {z:+}（疏化）", bands, z - 3.5, z + 3.5)
        require(doc.ForceRebuild3(False) and len(solids(doc)) == 1, "闭环网带重建失败。")
        set_appearance(doc, (0.09, 0.61, 0.66))
        doc.ShowNamedView2("", 7)
        doc.ViewZoomtofit2()
        save(doc, path)
    finally:
        sw.CloseDoc(doc.GetTitle())


class WashFlatParts(PartLibrary):
    def part(self, key, name, color, *features):
        if key in FLAT_SKIP:
            return
        if key == "belt":
            path = self.folder / "清洗_400宽封边沥水网带.SLDPRT"
            make_mesh(self.sw, self.template, path)
            self.parts[key] = path
            return
        if key in {"head", "tail"}:
            features = (("Ø102.4包胶滚筒", circle(DRUM_RADIUS), -220, 220), features[1])
        if key == "return":
            features = (("Ø100回程托辊", circle(50), -218, 218), features[1])
        if key == "return_mount":
            features = (("贴合纵梁的轴座", rectangle(48, 28, y=5) + circle(8), -10, 10),)
        if key == "deck_beam":
            name = "开放承托横梁"
            features = (("横向承托截面", rectangle(24, 12), -315, 315),)
        revised = {"head", "tail", "return", "return_mount", "deck_beam"}
        if key not in revised:
            original = SOURCE / "平段" / "零件" / f"防卡平_平段_{name}.SLDPRT"
            path = self.folder / f"清洗平_{name}.SLDPRT"
            if not path.is_file():
                require(original.is_file(), f"源件缺失 {original.name}。")
                copy2(original, path)
        super().part(key, "清洗平_" + name, color, *features)


class WashFlat(Conveyor):
    def put(self, key, label, x, y, z, *args, **kwargs):
        if key in FLAT_SKIP or (key in {"transfer", "transfer_post", "transfer_arm"} and x > 1500):
            return
        if key in {"return", "return_mount"}:
            y = RETURN_HEIGHT
        return super().put(key, label, x, y, z, *args, **kwargs)


def new_assembly(sw, template, cls, paths):
    doc = _wrap(require(sw.NewDocument(template, 0, 0, 0), "无法创建装配体。"), IID_MODEL_DOC)
    return cls(sw, doc, paths)


def close_assembly(machine):
    machine.sw.CloseDoc(machine.doc.GetTitle())
    if machine.loaded:
        machine.close_loaded()
        return
    for path in machine.paths.values():
        if path.suffix.lower() != ".sldasm":
            continue
        raw = machine.sw.GetOpenDocumentByName(str(path))
        if raw is not None:
            model = _wrap(raw, IID_MODEL_DOC)
            if Path(model.GetPathName()).resolve() == path.resolve():
                machine.sw.CloseDoc(model.GetTitle())


def standard_view(doc):
    doc.ShowNamedView2("", 7)
    doc.ViewZoomtofit2()


def populate(machine, place):
    load_parts(machine)
    machine.api.EnableAssemblyRebuild = False
    try:
        place(machine)
    finally:
        machine.api.EnableAssemblyRebuild = True
    machine.fix_static()


def build_flat(sw, file, part_template, assembly_template):
    if file.is_file():
        return
    folder = file.parent / "零件"
    folder.mkdir(parents=True, exist_ok=True)
    library = WashFlatParts(sw, folder, part_template, True)
    make_parts(library)
    print(f"已准备平段 {len(library.parts)} 类本地零件。", flush=True)
    machine = new_assembly(sw, assembly_template, WashFlat, library.parts)
    try:
        populate(machine, place_components)
        create_mates(machine)
        check_rebuild(machine.doc)
        assert_no_interference(machine, "沥水网带平段工作位")
        standard_view(machine.doc)
        save(machine.doc, file)
        validate_motion(machine)
        print(f"已保存平段 {file.name}。", flush=True)
    finally:
        close_assembly(machine)


def build_module(sw, file, part_template, assembly_template, make, place, validate=None):
    if file.is_file():
        return
    folder = file.parent / "零件"
    folder.mkdir(parents=True, exist_ok=True)
    library = PartLibrary(sw, folder, part_template, True)
    make(library)
    print(f"已准备 {file.stem} 的 {len(library.parts)} 类零件。", flush=True)
    machine = new_assembly(sw, assembly_template, Conveyor, library.parts)
    try:
        populate(machine, place)
        print(f"已布置 {file.stem} 的 {len(machine.components)} 个组件，开始干涉检查。", flush=True)
        check_rebuild(machine.doc)
        assert_no_interference(machine, file.stem)
        if validate:
            validate(machine)
        standard_view(machine.doc)
        save(machine.doc, file)
        print(f"已保存 {file.name}，{len(machine.components)} 个组件。", flush=True)
    finally:
        close_assembly(machine)


def check_refs(doc, machine, root, count):
    parts = [_wrap(item, COMPONENT) for item in machine.api.GetComponents(False)]
    refs = {Path(item.GetPathName()).resolve() for item in parts}
    require(machine.api.GetComponentCount(True) == count, "总装顶层子装配数量有误。")
    require(all(path.is_file() and path.is_relative_to(root) for path in refs), "存在目录外或缺失的总装引用。")
    require(all(item.GetModelDoc2() for item in parts if item.GetSuppression2()), "存在未解析组件。")
    print(f"{doc.GetTitle()} 引用完整，{len(parts)} 个实例，{len(refs)} 个本地文件。", flush=True)


def build_total(sw, root, template, paths):
    from wash_machine_parts import TANK_DOCK, verify_service

    target = root / "平斜联合输送线_喷淋清洗版.SLDASM"
    if not target.is_file():
        for label, path in paths.items():
            open_model(sw, path, 2, WORKING if label in {"沥水平带", "20度斜带"} else "")
        machine = new_assembly(sw, template, Conveyor, paths)
        try:
            for label in paths:
                xyz = (SHIFT, 0, 0) if label == "20度斜带" else TANK_DOCK if label == "移动集水桶" else (0, 0, 0)
                machine.put(label, label, *xyz)
            machine.fix_static()
            check_rebuild(machine.doc)
            check_refs(machine.doc, machine, root, len(paths))
            assert_no_interference(machine, "喷淋清洗总装工作位")
            verify_service(machine)
            check_rebuild(machine.doc)
            assert_no_interference(machine, "喷淋清洗总装复位")
            standard_view(machine.doc)
            save(machine.doc, target)
        finally:
            close_assembly(machine)
    doc = open_model(sw, target, 2)
    check_rebuild(doc)
    check_refs(doc, Conveyor(sw, doc, {}), root, len(paths))
    print(f"总装已重开并重建：{target}", flush=True)


def run(root, phase):
    sw = worker.batch_session()
    part_template = require(sw.GetDocumentTemplate(1, "", 0, 0, 0), "缺少零件模板。")
    assembly_template = require(sw.GetDocumentTemplate(2, "", 0, 0, 0), "缺少装配模板。")
    flat = root / "平段" / "喷淋_沥水平带.SLDASM"
    wash = root / "喷淋排水" / "喷淋_罩体与双盘排水.SLDASM"
    tank = root / "移动集水" / "喷淋_80L移动集水桶.SLDASM"
    incline = root / "斜段" / "喷淋_20度斜带.SLDASM"
    bridge = root / "主动接驳" / "喷淋_主动接驳.SLDASM"
    naming = sw.GetUserPreferenceToggle(18)
    try:
        sw.SetUserPreferenceToggle(18, False)
        if phase in {"all", "flat"}:
            build_flat(sw, flat, part_template, assembly_template)
        if phase in {"all", "modules"}:
            from wash_machine_parts import make_tank, make_wash, place_tank, place_wash, validate_wash
            build_module(sw, wash, part_template, assembly_template, make_wash, place_wash, validate_wash)
            build_module(sw, tank, part_template, assembly_template, make_tank, place_tank)
        if phase in {"all", "total"}:
            from wash_machine_parts import check_layout
            check_layout()
            check_transfer()
            copy_subassembly(sw, SOURCE / "斜段" / "防卡斜段_蔬菜斜带输送机.SLDASM", incline, "清洗斜_", 42)
            copy_subassembly(sw, SOURCE / "主动接驳" / "防卡_主动接驳带.SLDASM", bridge, "清洗接驳_", 28)
            build_total(sw, root, assembly_template, {"沥水平带": flat, "喷淋罩与双盘排水": wash,
                        "移动集水桶": tank, "主动接驳带": bridge, "20度斜带": incline})
    finally:
        sw.SetUserPreferenceToggle(18, naming)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", type=Path, default=BASE / FOLDER)
    parser.add_argument("--phase", choices=("all", "flat", "modules", "total"), default="all")
    args = parser.parse_args()
    asyncio.run(worker.call(lambda: run(args.root.resolve(), args.phase)))
