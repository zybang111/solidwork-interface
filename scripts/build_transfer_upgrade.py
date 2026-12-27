"""用 SOLIDWORKS API 制作平斜输送线的独立防卡料改版。"""

import argparse
import asyncio
from math import atan2, cos, hypot, pi, radians, sin, sqrt
from pathlib import Path
from shutil import copy2

from build_incline_line import ANGLE, LOW_X, LOW_Y, SWEEP, about_z, assert_no_interference, compose, load_parts, open_model, world
from build_vegetable_conveyor import (
    ALONG_X, ASSEMBLY, BRUSHED, COMPONENT, CONCENTRIC, DRIVE, HARDWARE,
    POLYMER, ROLLER, STEEL, TAKEUP_CHECK, TURN_AROUND, WORKING, Conveyor, PartLibrary,
    activate_configuration, bore, check_position, check_rebuild, circle, component_plane,
    interface, polygon, position, rectangle, reference_planes, require, save, transform,
)
from sw_mcp_server import IID_MODEL_DOC, _wrap, worker


SOURCE = Path.cwd() / "蔬菜平斜联合输送线"
SHIFT = 450.0
INLET = (1571.0, 774.0)
OUTLET = (2160.0, 873.0)
RUN = hypot(OUTLET[0] - INLET[0], OUTLET[1] - INLET[1])
SLOPE = atan2(OUTLET[1] - INLET[1], OUTLET[0] - INLET[0])
ROTATION = about_z(SLOPE)
NOSE = 13.0
BASE = INLET[0] + NOSE * sin(SLOPE), INLET[1] - NOSE * cos(SLOPE)
DRIVE_S = 281.0
# 半径正负决定绕行方向。反向压辊由带的外表面接触。
PULLEYS = ((0, 0, 13), (RUN, 0, 13), (DRIVE_S + 61, -35, -15),
           (DRIVE_S, -98, 34), (DRIVE_S - 61, -35, -15))
ROLLS = (("nose", "进料小鼻辊", 7), ("nose", "出料小鼻辊", 7),
         ("snub", "出料侧反向压辊", 8), ("drive", "中置主动滚筒", 11),
         ("snub", "进料侧反向压辊", 8))
CHUTE = ((1517, 798.75), (1520, 799.15), (1527, 797.15), (1566, 777.28),
         (1566, 775.95), (1527, 795.80), (1520, 798.0))
BRIDGE_BELT = (0.09, 0.62, 0.54)


def bridge(s, n, z=0):
    return BASE[0] + s * cos(SLOPE) - n * sin(SLOPE), BASE[1] + s * sin(SLOPE) + n * cos(SLOPE), z


def belt_path(offset):
    wheels = [(x, y, radius + offset) for x, y, radius in PULLEYS]
    lines = []
    for (ax, ay, ar), (bx, by, br) in zip(wheels, wheels[1:] + wheels[:1]):
        distance = hypot(bx - ax, by - ay)
        ux, uy = (bx - ax) / distance, (by - ay) / distance
        k = (ar - br) / distance
        nx, ny = k * ux - sqrt(1 - k * k) * uy, k * uy + sqrt(1 - k * k) * ux
        lines.append(((ax + ar * nx, ay + ar * ny), (bx + br * nx, by + br * ny)))
    profile, wraps = [], []
    for index, line in enumerate(lines):
        start, end = lines[index - 1][1], line[0]
        x, y, radius = wheels[index]
        a, b = (atan2(p[1] - y, p[0] - x) for p in (start, end))
        delta = -((a - b) % (2 * pi)) if radius > 0 else (b - a) % (2 * pi)
        middle = a + delta / 2
        profile.extend(((start, end, (x + abs(radius) * cos(middle), y + abs(radius) * sin(middle))), line))
        wraps.append(abs(delta) * 180 / pi)
    return profile, wraps


def make_parts(lib):
    p, box, tube = lib.part, lib.prism, lib.tube
    outer, _ = belt_path(0)
    inner, _ = belt_path(-2)
    p("belt", "防卡_400宽主动接驳闭环带", BRIDGE_BELT, ("五辊闭环带截面", outer + inner, -200, 200))
    for key, label, radius, shaft, end in (("nose", "小直径鼻辊", 11, 7, 243),
                                           ("snub", "背面压辊", 15, 8, 243),
                                           ("drive", "包胶驱动滚筒", 32, 11, 243)):
        p(key, "防卡_" + label, ROLLER, ("滚动表面", circle(radius), -200, 200),
          ("通轴及轴颈", circle(shaft), -280 if key == "drive" else -end, end))
        p(key + "_bearing", "防卡_" + label + "轴承", HARDWARE,
          ("轴承包络", circle(shaft + 4) + circle(shaft), -6, 6))
    cheek = polygon(((-6, -32), (185, -32), (205, -54), (236, -118),
                     (329, -118), (356, -55), (376, -32), (RUN + 21, -32),
                     (RUN + 21, 16), (-18, 16), (-18, -6), (-6, -11)))
    holes = sum((circle(shaft + 4, x, y) for (_, _, shaft), (x, y, _) in zip(ROLLS, PULLEYS)), [])
    p("cheek", "防卡_接驳带轴承侧板", STEEL, ("端辊和中置驱动安装孔", cheek + holes, -6, 6))
    box("slider", "防卡_上带全宽托板", RUN - 68, 4, 400, BRUSHED)
    box("slider_rail", "防卡_托板横撑", 21, 9, 406)
    p("slide", "防卡_平带出料短滑板", BRUSHED, ("减薄入口与下倾滑面", polygon(CHUTE), -203, 203))
    x1, x2 = 1542, 1552
    y1, y2 = chute_bottom(x1), chute_bottom(x2)
    p("slide_cross", "防卡_短滑板贴合横托", STEEL,
      ("托梁与板底贴合", polygon(((x1, y1 - 5), (x2, y2 - 5), (x2, y2), (x1, y1))), -203, 203))

    x_low, y_low, _ = world(80, 63, 0)
    x_high, y_high, _ = world(80, 128, 0)
    nose_x, nose_y, _ = bridge(RUN, 0)
    side = polygon(((1390, 802), (1500, 801), (1520, 799), (1553, 775), (1587, 770),
                    (2030, 845), (2086, 783), (2124, 787), (2150, 804),
                    (2192, 819), (x_low + SHIFT - 0.45, y_low),
                    (x_high + SHIFT - 0.45, y_high), (2175, 930), (2105, 930),
                    (1605, 852), (1553, 850), (1460, 871), (1390, 848)))
    p("skirt", "防卡_连续防落料侧导板", POLYMER,
      ("平段至斜段连续轮廓", side + circle(9, nose_x, nose_y), -2, 2))
    p("shaft_sleeve", "防卡_卸料端轴颈隔离套", POLYMER,
      ("静止套环", circle(9) + circle(7.6), -2, 2))
    box("skirt_tab", "防卡_侧导板外接片", 18, 18, 17)
    box("slide_tab", "防卡_短滑板托架连接舌", 15, 6, 54)
    tube("rail", "防卡_接驳机架纵梁", 40, 524)
    box("flat_link", "防卡_平段机架拼接板", 77, 26, 6)
    box("incline_link", "防卡_斜段机架拼接板", 106, 14, 6)
    box("incline_standoff", "防卡_斜端拼接板垫块", 34, 14, 4)
    for x in (1638, 1950, 2035):
        height = support_top(x) - 635
        box(f"support_{x}", f"防卡_轴承侧板机架支柱_{x}", 24, height, 27)
    box("slide_post", "防卡_短滑板支承立柱", 14, 147, 20)
    box("drive_tray", "防卡_下置驱动接料护板", 190, 2, 444, BRUSHED)
    box("tray_side", "防卡_接料护板翻边", 190, 24, 2, BRUSHED)
    box("tray_bracket", "防卡_接料护板安装耳", 18, 15, 14)
    p("gear", "防卡_中置空心轴减速电机", DRIVE,
      ("空心轴齿轮箱外形", rectangle(86, 76) + circle(11), 0, 59),
      ("偏置电机法兰", circle(27, 14, 0), 59, 70),
      ("电机壳体", circle(25, 14, 0), 70, 149))


def chute_bottom(x):
    return 795.80 + (x - 1527) * (775.95 - 795.80) / (1566 - 1527)


def support_top(x):
    return (x - BASE[0]) * sin(SLOPE) / cos(SLOPE) + BASE[1] - 14 / cos(SLOPE)


def place(machine):
    def moving(key, name, s, n, z=0, fixed=True):
        return machine.put(key, name, *bridge(s, n, z), ROTATION, fixed=fixed)

    put = machine.put
    moving("belt", "400宽平滑接驳带", 0, 0)
    moving("slider", "上带全宽承托板", RUN / 2, 9)
    put("gear", "中置减速电机", *bridge(DRIVE_S, -98, -236), compose(TURN_AROUND, ROTATION))
    moving("drive_tray", "中置驱动下方接料护板", DRIVE_S, -138.5)
    for s in (70, 280, RUN - 70):
        moving("slider_rail", f"承托横梁 {s:.0f}", s, 2.5)
    for (key, label, _), (s, n, _) in zip(ROLLS, PULLEYS):
        moving(key, label, s, n, fixed=False)
        for sign, side in ((-1, "左"), (1, "右")):
            moving(key + "_bearing", f"{label}{side}轴承", s, n, sign * 230)
    put("slide", "无齿短斜接料滑板", 0, 0, 0)
    put("slide_cross", "滑板下贴合横托", 0, 0, 0)
    for sign, side in ((-1, "左"), (1, "右")):
        moving("cheek", side + "侧整体轴承侧板", 0, 0, sign * 230)
        put("skirt", side + "侧连续挡板", 0, 0, sign * 205)
        moving("shaft_sleeve", side + "侧卸料轴颈隔离", RUN, 0, sign * 205)
        for s in (70, 107, 280, 418, RUN - 70):
            moving("skirt_tab", f"{side}侧导板连片 {s}", s, 12, sign * 215.5)
        put("rail", side + "侧机架延伸梁", 1882, 615, sign * 245, ALONG_X)
        put("flat_link", side + "侧平段连接板", 1620, 615, sign * 268)
        put("incline_link", side + "侧斜段连接板", 2165, 630, sign * 272)
        put("incline_standoff", side + "侧斜段连接垫块", 2127, 630, sign * 267)
        for x in (1638, 1950, 2035):
            put(f"support_{x}", f"{side}侧机架支柱 {x}", x, (635 + support_top(x)) / 2, sign * 249.5)
        put("slide_post", side + "侧滑板安装立柱", 1565, 708.5, sign * 258)
        put("slide_tab", side + "侧滑板连接舌", 1550.5, 778, sign * 234)
        moving("tray_side", side + "侧接料护板翻边", DRIVE_S, -125.5, sign * 221)
        moving("tray_bracket", side + "侧接料盘吊耳", DRIVE_S, -125.5, sign * 229)


def add_mates(machine):
    front = reference_planes(machine.doc)[0].GetSpecificFeature2()
    for _, label, shaft in ROLLS:
        roller, holder = machine.components[label], machine.components[label + "右轴承"]
        machine.mate(label + "轴颈同心", 1, CONCENTRIC, bore(roller, shaft), bore(holder, shaft),
                     LockRotation=False, MateAlignment=0)
        machine.coincide(label + "轴向定位", component_plane(roller, 0), front)


def build_bridge(sw, target, part_template, assembly_template, rebuild):
    if target.is_file() and not rebuild:
        return
    folder = target.parent / "零件"
    folder.mkdir(parents=True, exist_ok=True)
    lib = PartLibrary(sw, folder, part_template, not rebuild, overwrite=rebuild)
    make_parts(lib)
    print(f"接驳零件已保存，共 {len(lib.parts)} 类。", flush=True)
    doc = _wrap(require(sw.NewDocument(assembly_template, 0, 0, 0), "无法建立接驳带装配。"), IID_MODEL_DOC)
    machine = Conveyor(sw, doc, lib.parts)
    try:
        load_parts(machine)
        machine.api.EnableAssemblyRebuild = False
        try:
            place(machine)
        finally:
            machine.api.EnableAssemblyRebuild = True
        machine.fix_static()
        add_mates(machine)
        check_rebuild(doc)
        assert_no_interference(machine, "主动接驳子装配")
        for _, label, _ in ROLLS:
            roller = machine.components[label]
            center = position(roller)
            for angle in (SLOPE + pi / 12, SLOPE):
                require(roller.SetTransformAndSolve3(transform(machine.math, center, about_z(angle)), True),
                        f"{label}未通过自由转动检查。")
                check_position(roller, center)
                require(abs(roller.Transform2.ArrayData[1] - sin(angle)) < 1e-5, f"{label}旋转角不符。")
        doc.ShowNamedView2("", 7)
        doc.ViewZoomtofit2()
        save(doc, target, overwrite=rebuild)
        print(f"接驳装配已保存，{len(machine.components)} 个实例，5 个滚筒自由转动。", flush=True)
    finally:
        sw.CloseDoc(doc.GetTitle())
        machine.close_loaded()


def copy_subassembly(sw, source, target, prefix, count):
    if target.is_file():
        return
    require(source.is_file(), f"上一阶段的子装配缺失：{source}")
    child_dir = target.parent / "零件"
    child_dir.mkdir(parents=True, exist_ok=True)
    reference_data = sw.GetDocumentDependencies2(str(source), True, False, False)
    children = {Path(path) for path in (reference_data or ())[1::2]}
    require(len(children) == count and all(path.is_file() for path in children), f"{source.name}的磁盘引用不完整。")
    staged = target.with_stem(prefix + "重新绑定中")
    require(not staged.exists(), f"已有重绑暂存文件，请核对前次输出：{staged}")
    for child in children:
        require(not (child_dir / (prefix + child.name)).exists(), f"目标零件已存在：{child.name}")
    copy2(source, staged)
    for child in sorted(children):
        copied = child_dir / (prefix + child.name)
        copy2(child, copied)
        require(sw.ReplaceReferencedDocument(str(staged), str(child), str(copied)), f"未能复制引用 {child.name}。")
    staged.rename(target)
    print(f"已独立复制 {target.name} 及 {count} 个零件。", flush=True)


def remove_original_flat_lip(sw, flat):
    model = open_model(sw, flat, 2, WORKING)
    api = interface(model, ASSEMBLY)
    labels = set()
    try:
        for configuration in (TAKEUP_CHECK, WORKING):
            activate_configuration(model, configuration)
            removed = set()
            for raw in api.GetComponents(True):
                comp = _wrap(raw, COMPONENT)
                if not any(text in Path(comp.GetPathName()).stem for text in ("进出料过渡板", "过渡板支承")):
                    continue
                name = comp.Name2
                if configuration == TAKEUP_CHECK:
                    if position(comp)[0] > 1500:
                        labels.add(comp.GetID())
                if comp.GetID() in labels:
                    require(comp.SetSuppression2(0) == 2, f"无法替换原{configuration}中的 {name}。")
                    removed.add(comp.GetID())
            require(len(removed) == 5, f"原出料滑板及支架识别到 {len(removed)} 项。")
            check_rebuild(model)
        ok, errors, warnings = model.Save3(1, 0, 0)
        require(ok and not errors, f"平段改版保存失败，错误 {errors}，警告 {warnings}。")
    finally:
        sw.CloseDoc(model.GetTitle())


def check_geometry():
    # 斜带直线段与低端回转的全相位挡条包络。投影判据包住整个回转包络。
    nx, ny = -sin(ANGLE), cos(ANGLE)
    x, y, _ = bridge(RUN, 0)
    sweep_clearance = (x - LOW_X - SHIFT) * nx + (y - LOW_Y) * ny - SWEEP - NOSE
    require(sweep_clearance >= 6, "出料小鼻辊及上方带体的挡条扫掠余量不足。")
    # 在斜带端部附近，带身各点离包络的距离在最下游鼻辊最小。
    for s, n, radius in PULLEYS[:-1]:
        x, y, _ = bridge(s, n)
        if s < RUN - 100:
            require(x + abs(radius) < LOW_X + SHIFT - SWEEP, "桥内置滚筒靠近斜段扫掠包络。")
    chute_clearance = min(hypot(1517 - 1500, 798.75 - 747), hypot(1520 - 1500, 798.0 - 747),
                          hypot(1527 - 1500, 795.80 - 747)) - 53
    require(chute_clearance >= 1, "平段带面与滑板薄边的间隙不足。")
    tail_clearance = hypot(BASE[0] - 1566, BASE[1] - 775.95) - NOSE
    require(tail_clearance >= 2, "滑板出料边与接驳鼻辊间隙不足。")
    _, wraps = belt_path(-1)
    require(wraps[3] >= 130, "中置驱动包角不足。")
    drop = OUTLET[1] - (800 + (OUTLET[0] - 1700 - SHIFT) * sin(ANGLE) / cos(ANGLE))
    print(f"几何校核：斜带挡条全相位最小理论余量 {sweep_clearance:.2f} mm，"
          f"滑板两端间隙 {chute_clearance:.2f}/{tail_clearance:.2f} mm，"
          f"中置驱动包角 {wraps[3]:.1f}°，出口名义落差 {drop:.1f} mm。", flush=True)


def check_references(doc, root):
    api = interface(doc, ASSEMBLY)
    items = [_wrap(raw, COMPONENT) for raw in api.GetComponents(False)]
    refs = {Path(item.GetPathName()).resolve() for item in items}
    require(api.GetComponentCount(True) == 3, "总装必须包含三套子装配。")
    require(all(path.is_relative_to(root) and path.is_file() for path in refs), "总装有外部或丢失引用。")
    suppressed = [item for item in items if item.GetSuppression2() == 0]
    require(len(suppressed) == 5, f"工作配置中抑制了 {len(suppressed)} 个零件，应仅替换原出料件 5 个。")
    require(all(item.GetModelDoc2() for item in items if item.GetSuppression2() != 0), "总装有未解析组件。")
    require(all("梳齿" not in path.name for path in refs), "仍包含旧梳齿机构。")
    print(f"总装引用已验证，{len(items) - len(suppressed)} 个启用实例、{len(refs)} 个本地文件。", flush=True)


def build_line(sw, root, template, flat, incline, transfer):
    target = root / "平斜联合输送线_防卡料.SLDASM"
    paths = {"平段输送机": flat, "20度斜段输送机": incline, "动力接驳带与连续侧导板": transfer}
    for label, path in paths.items():
        open_model(sw, path, 2, "" if path == transfer else WORKING)
    doc = _wrap(require(sw.NewDocument(template, 0, 0, 0), "无法建立防卡料总装。"), IID_MODEL_DOC)
    machine = Conveyor(sw, doc, paths)
    try:
        sw.ActivateDoc3(doc.GetTitle(), False, 0, 0)
        for label, path in paths.items():
            machine.put(label, label, SHIFT if path == incline else 0, 0, 0)
        machine.fix_static()
        check_rebuild(doc)
        check_references(doc, root)
        assert_no_interference(machine, "防卡料联合总装工作位")
        doc.ShowNamedView2("", 7)
        doc.ViewZoomtofit2()
        save(doc, target)
    finally:
        sw.CloseDoc(doc.GetTitle())
        for path in paths.values():
            opened = sw.GetOpenDocumentByName(str(path))
            if opened is not None:
                sw.CloseDoc(_wrap(opened, IID_MODEL_DOC).GetTitle())
    doc = open_model(sw, target, 2)
    check_rebuild(doc)
    check_references(doc, root)
    print(f"已重新打开防卡料总装：{target}", flush=True)


def run(root, phase):
    check_geometry()
    if phase == "geometry":
        return
    sw = worker.batch_session()
    part_template = require(sw.GetDocumentTemplate(1, "", 0, 0, 0), "缺少零件模板。")
    assembly_template = require(sw.GetDocumentTemplate(2, "", 0, 0, 0), "缺少装配模板。")
    flat = root / "平段" / "防卡平段_蔬菜平带输送机.SLDASM"
    incline = root / "斜段" / "防卡斜段_蔬菜斜带输送机.SLDASM"
    transfer = root / "主动接驳" / "防卡_主动接驳带.SLDASM"
    naming = sw.GetUserPreferenceToggle(18)
    try:
        sw.SetUserPreferenceToggle(18, False)
        if phase in ("all", "bridge", "rebuild-bridge"):
            build_bridge(sw, transfer, part_template, assembly_template, phase == "rebuild-bridge")
        if phase in ("all", "line"):
            first_copy = not flat.is_file()
            copy_subassembly(sw, SOURCE / "平段" / "平段_蔬菜平带输送机.SLDASM", flat, "防卡平_", 38)
            if first_copy:
                remove_original_flat_lip(sw, flat)
            copy_subassembly(sw, SOURCE / "斜段" / "蔬菜斜带输送机.SLDASM", incline, "防卡斜_", 42)
            build_line(sw, root, assembly_template, flat, incline, transfer)
    finally:
        sw.SetUserPreferenceToggle(18, naming)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--phase", choices=("all", "geometry", "bridge", "rebuild-bridge", "line"), default="all")
    args = parser.parse_args()
    asyncio.run(worker.call(lambda: run(args.root.resolve(), args.phase)))
