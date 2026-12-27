"""通过 SOLIDWORKS 2024 API 建立 20° 斜带、梳齿交接件和联合输送线。"""

import argparse
import asyncio
from math import cos, hypot, isclose, pi, radians, sin, tan
from pathlib import Path
from shutil import copy2

from build_vegetable_conveyor import (
    ALONG_X, ALONG_Y, ASSEMBLY, BELT, BRUSHED, COMPONENT, CONCENTRIC, CONFIG,
    DIMENSION, DISPLAY_DIMENSION, DISTANCE, DRIVE, GUARD, HARDWARE, IDENTITY,
    LOCK, POLYMER, ROLLER, STEEL, TAKEUP_CHECK, TURN_AROUND, WORKING,
    Conveyor, PartLibrary, bore, check_position,
    check_rebuild, circle, component_plane, flat_face, hexagon, interference,
    interface, polygon, position, quadrant, rectangle, reference_planes,
    require, save, transform,
)
from sw_mcp_server import IID_FEATURE, IID_MODEL_DOC, _wrap, worker


ANGLE = radians(20)
RISE = 600.0
RUN = RISE / sin(ANGLE)
RADIUS = 53.0
WIDTH = 400.0
LOW_X = 1700 + RADIUS * sin(ANGLE)
LOW_Y = 800 - RADIUS * cos(ANGLE)
CLEAT_WIDTH = 36.0
CLEAT_Z = (-168, -120, -72, -24, 24, 72, 120, 168)
FINGERS = (-192, -144, -96, -48, 0, 48, 96, 144, 192)
ROWS = 32
PATH_LENGTH = 2 * RUN + 2 * pi * RADIUS
PITCH = PATH_LENGTH / ROWS
SWEEP = 84.0
TRAVEL = 15.0
GUIDE_TRAVEL_MATE = "高端张紧限距 30 mm"
WORK_POSITION = "高端工作位置"


def about_z(angle):
    return (cos(angle), sin(angle), 0, -sin(angle), cos(angle), 0, 0, 0, 1)


TILT = about_z(ANGLE)


def compose(first, second):
    return tuple(sum(first[3 * row + k] * second[3 * k + col] for k in range(3))
                 for row in range(3) for col in range(3))


def world(s, n, z):
    return LOW_X + s * cos(ANGLE) - n * sin(ANGLE), LOW_Y + s * sin(ANGLE) + n * cos(ANGLE), z


def belt_loop(r):
    return [((0, r), (RUN, r)), ((RUN, r), (RUN, -r), (RUN + r, 0)),
            ((RUN, -r), (0, -r)), ((0, -r), (0, r), (-r, 0))]


def belt_station(distance):
    """返回挡条足迹所处的点、切向和外法向，依次经过上带、高端、回程、低端。"""
    arc = pi * RADIUS
    if distance < RUN:
        return (distance, RADIUS), (1, 0), (0, 1)
    if distance < RUN + arc:
        a = (distance - RUN) / RADIUS
        return (RUN + RADIUS * sin(a), RADIUS * cos(a)), (cos(a), -sin(a)), (sin(a), cos(a))
    if distance < 2 * RUN + arc:
        return (2 * RUN + arc - distance, -RADIUS), (-1, 0), (0, -1)
    a = (distance - 2 * RUN - arc) / RADIUS
    return (-RADIUS * sin(a), -RADIUS * cos(a)), (-cos(a), sin(a)), (-sin(a), -cos(a))


def cleat_profiles():
    segments = []
    for row in range(ROWS):
        (x, y), (tx, ty), (nx, ny) = belt_station((row + 0.5) * PITCH)
        segments.extend(polygon((x + t * tx + n * nx, y + t * ty + n * ny)
                                 for t, n in ((-3, -1), (3, -1), (2, 30), (-2, 30))))
    return segments


def legs():
    for label, s in (("低", 220), ("高", RUN - 220)):
        x, y, _ = world(s, -134, 0)
        yield label, x, y - 20 * tan(ANGLE)


def chute_level(s):
    return 18 + (s - 88) * (-71 / 122)


def make_incline_parts(lib):
    p, box, tube = lib.part, lib.prism, lib.tube
    belt = [("3 mm闭环带基体", belt_loop(53) + belt_loop(50), -200, 200)]
    fl = cleat_profiles()
    belt.extend((f"分段挡条列 {i + 1}", fl, z - CLEAT_WIDTH / 2, z + CLEAT_WIDTH / 2)
                for i, z in enumerate(CLEAT_Z))
    p("belt", "斜段_分段挡条闭环带", BELT, *belt)

    tube("rail", "斜段_倾斜方管纵梁", 40, RUN + 100)
    tube("cross", "斜段_横撑", 40, 450)
    (_, x1, _), (_, x2, _) = tuple(legs())
    tube("brace", "斜段_下部水平纵撑", 40, x2 - x1 - 40)
    for label, _, y in legs():
        tube("leg" + label, f"斜段_{label}端支腿", 40, y - 20)
    p("wedge", "斜段_支腿斜接座", STEEL,
      ("20度楔座", polygon(((-20, 0), (20, 0), (20, 40 * tan(ANGLE)))), -20, 20))
    p("foot", "斜段_可调地脚", HARDWARE, ("底盘", circle(38), 0, 9),
      ("调节六方", hexagon(19), 9, 20), ("地脚杆", circle(12), 20, 55))
    box("link_pad", "斜段_接驳连接座", 28, 20, 4)

    box("deck", "斜段_上带承托板", RUN - 118, 3, 400, BRUSHED)
    box("bed_cross", "斜段_承托板横梁", 22, 12, 490)
    box("bed_post", "斜段_承托板支撑柱", 22, 129, 20)
    box("guide", "斜段_长导料板", RUN - 160, 65, 4, POLYMER)
    box("guide_post", "斜段_导料板支撑柱", 18, 59, 10)
    box("guide_tab", "斜段_导料板连接片", 18, 16, 9)

    for key, title, end in (("head", "高端主动滚筒", 355), ("tail", "低端从动滚筒", 284)):
        p(key, f"斜段_{title}", ROLLER, ("Ø100滚筒", circle(50), -220, 220),
          ("轴与Ø20轴颈", circle(10), -284, end))
    p("bearing", "斜段_6204 轴承尺寸件", HARDWARE, ("轴承包络", circle(23.5) + circle(10), -7, 7))
    p("ring", "斜段_轴承挡圈", BRUSHED, ("挡圈", circle(23.5) + circle(11), -2, 2))
    p("slide", "斜段_高端轴承滑块", BRUSHED,
      ("配合面和轴承孔", rectangle(84, 76) + circle(23.5), -11, 11))
    p("bearing_seat", "斜段_低端轴承座", STEEL,
      ("低端带孔座", rectangle(84, 76) + circle(23.5), -11, 11))
    box("seat_post", "斜段_低端轴承安装座", 76, 56, 22)
    box("takeup_post", "斜段_张紧支座", 108, 47, 22)
    box("track", "斜段_高端导槽板", 140, 9, 22, HARDWARE)
    p("anchor", "斜段_张紧固定座", STEEL,
      ("调节通孔", rectangle(22, 94) + circle(5.5), -9, 9))
    p("screw", "斜段_张紧螺杆", BRUSHED, ("调节杆", circle(5), -45, 45),
      ("六方头", hexagon(9), -53, -45))
    p("nut", "斜段_张紧锁紧螺母", HARDWARE, ("锁紧螺母", hexagon(9) + circle(5), -3.5, 3.5))

    p("edge_wheel", "斜段_回程窄托辊", ROLLER, ("Ø40窄轮", circle(20), -4, 4),
      ("悬臂轴", circle(6), -4, 43))
    p("wheel_mount", "斜段_窄托辊支座", STEEL,
      ("支座与轴孔", rectangle(44, 49, y=3.5) + circle(6), -10, 10))

    p("guard", "斜段_挡条回转弧罩", GUARD,
      ("带端弧罩", quadrant(88, 92), -224, 224))
    box("guard_tab", "斜段_长护罩连接板", 53, 3, 23, GUARD)
    p("shaft_guard", "斜段_驱动轴护套", GUARD, ("护套", circle(26) + circle(23), -9, 9))
    holes = sum((circle(4, x, y) for x in (-46, 46) for y in (-35, 35)), [])
    p("gearbox", "斜段_空心轴减速箱", DRIVE,
      ("箱体及通孔", rectangle(144, 104) + circle(10) + holes, -38, 38))
    p("motor", "斜段_减速电机外形", DRIVE, ("安装法兰", circle(46), 0, 13),
      ("定子壳", circle(41), 13, 146), ("后端罩", circle(38), 146, 157))
    side = (41**2 - 20**2)**0.5
    saddle = [((-20, side), (-20, 63)), ((-20, 63), (20, 63)),
              ((20, 63), (20, side)), ((20, side), (-20, side), (0, 41))]
    p("motor_cover", "斜段_电机接线盒", HARDWARE, ("接线盒与弧底", saddle, -37, 37))
    box("torque", "斜段_移动扭力臂", 22, 8, 60, HARDWARE)
    p("torque_riser", "斜段_扭力臂立座", HARDWARE, ("外形", rectangle(10, 32), -8, 7))
    p("case_bolt", "斜段_箱体连接螺栓", HARDWARE,
      ("螺杆", circle(4), -18, 0), ("六角头", hexagon(7.5), 0, 5))

    y1, y2 = chute_level(88), chute_level(210)
    p("chute", "斜段_出料溜板", BRUSHED,
      ("下倾溜板", polygon(((88, y1 - 3), (210, y2 - 3), (210, y2), (88, y1))), -204, 204))
    p("chute_side", "斜段_溜板侧挡板", POLYMER,
      ("随动侧挡", polygon(((88, y1), (210, y2), (210, y2 + 48), (88, y1 + 48))), -2, 2))
    u, v = 134, 150
    p("chute_cross", "斜段_溜板横托", STEEL,
      ("贴合溜板斜面", polygon(((u, -38), (v, -38), (v, chute_level(v) - 3), (u, chute_level(u) - 3))), -224, 224))
    p("chute_arm", "斜段_溜板挂臂", STEEL,
      ("支臂外形", polygon(((37, -48), (150, -48), (150, -38), (47, -38), (47, -26), (37, -26))), -11.5, 11.5))


def make_transfer_parts(lib):
    p, box = lib.part, lib.prism
    upper = ((-24, 0), (-20, 0), (-20, 20), (20, 20), (20, 0), (24, 0), (24, 24), (-24, 24))
    p("clamp_up", "交接_方管上夹座", STEEL, ("对合夹座", polygon(upper), -8, 8))
    p("clamp_down", "交接_方管下夹座", STEEL,
      ("对合夹座", polygon((x, -y) for x, y in upper), -8, 8))
    p("ear", "交接_夹座紧固耳", STEEL,
      ("连接耳及孔", rectangle(16, 12) + circle(3.2), -2, 2))
    p("bolt", "交接_夹座螺栓", HARDWARE, ("螺杆", circle(3), -12, 0), ("六方头", hexagon(5.5), 0, 5))
    p("nut", "交接_夹座螺母", HARDWARE, ("六方螺母", hexagon(5.5) + circle(3), -2, 2))
    box("tie", "交接_纵向连接板", 177, 14, 6)
    box("post", "交接_梳齿板支柱", 16, 154, 6)
    box("tab", "交接_梳齿板支承角码", 16, 4, 78)
    p("bridge", "交接_整体梳齿过渡板", BRUSHED,
      ("连续承接面", rectangle(34, 3), -204, 204),
      *((f"梳齿 {i + 1}", rectangle(44, 3, x=39), z - 4, z + 4) for i, z in enumerate(FINGERS)))
    box("rail", "交接_侧挡板", 83, 65, 5, POLYMER)


def place_transfer(machine):
    machine.put("bridge", "带间梳齿过渡板", 1626, 798.5, 0)
    for side, name in ((-1, "左"), (1, "右")):
        def put(key, label, x, y, z, rotation=IDENTITY):
            return machine.put(key, name + label, x, y, side * z, rotation)

        put("clamp_up", "上夹座", 1609, 615, 245, ALONG_X)
        put("clamp_down", "下夹座", 1609, 615, 245, ALONG_X)
        for z in (215, 275):
            put("ear", f"上紧固耳 {z}", 1609, 617, z, ALONG_Y)
            put("ear", f"下紧固耳 {z}", 1609, 613, z, ALONG_Y)
            put("bolt", f"夹紧螺栓 {z}", 1609, 619, z, ALONG_Y)
            put("nut", f"夹紧螺母 {z}", 1609, 609, z, ALONG_Y)
        put("tie", "两机连接板", 1689.5, 632, 272)
        put("post", "过渡板立柱", 1626, 716, 272)
        put("tab", "过渡板承托耳", 1626, 795, 236)
        put("rail", "交接挡板", 1650.5, 832.5, 206.5)


def place_incline(machine):
    followers = {"左": [], "右": []}

    def put(key, label, s, n, z, rotation=IDENTITY, fixed=True):
        return machine.put(key, label, *world(s, n, z), compose(rotation, TILT), fixed=fixed)

    def follow(key, label, s, n, z, side="右", rotation=IDENTITY):
        followers[side].append(label)
        return put(key, label, s, n, z, rotation, False)

    put("belt", "斜带与分段挡条", 0, 0, 0)
    put("deck", "倾斜承托板", RUN / 2, 48.5, 0)
    for s, label in ((185, "低"), (RUN / 2, "中"), (RUN - 185, "高")):
        put("cross", f"斜机架横撑 {label}", s, -114, 0)
        put("bed_cross", f"承托板横梁 {label}", s, 41, 0)
    put("tail", "低端从动滚筒", 0, 0, 0, fixed=False)
    put("head", "高端主动滚筒", RUN, 0, 0, fixed=False)
    put("guard", "低端夹点弧罩", 0, 0, 0, TURN_AROUND)
    follow("guard", "高端夹点弧罩", RUN, 0, 0)

    for side, name in ((-1, "左"), (1, "右")):
        put("rail", f"{name}斜纵梁", RUN / 2, -114, side * 245, ALONG_X)
        for label, x, y in legs():
            machine.put("leg" + label, f"{label}端{name}支腿", x, (y + 20) / 2, side * 245, ALONG_Y)
            machine.put("wedge", f"{label}端{name}斜接座", x, y, side * 245)
            machine.put("foot", f"{label}端{name}可调地脚", x, 0, side * 245, ALONG_Y)
        _, x1, _ = tuple(legs())[0]
        _, x2, _ = tuple(legs())[1]
        machine.put("brace", f"{name}纵向下撑", (x1 + x2) / 2, 250, side * 245, ALONG_X)
        machine.put("link_pad", f"{name}平斜连接座", 1754, 630, side * 267)

        put("guide", f"{name}斜导料板", RUN / 2, 95.5, side * 205)
        for s, label in ((185, "低"), (RUN / 2, "中"), (RUN - 185, "高")):
            put("bed_post", f"{name}托板支柱 {label}", s, -29.5, side * 235)
            put("guide_post", f"{name}导料立柱 {label}", s, 76.5, side * 221)
            put("guide_tab", f"{name}导料夹片 {label}", s, 92, side * 211.5)

        put("seat_post", f"低端{name}轴承底座", 0, -66, side * 258)
        put("bearing_seat", f"低端{name}轴承座", 0, 0, side * 258)
        put("bearing", f"低端{name}轴承", 0, 0, side * 258)
        put("guard_tab", f"低端{name}护罩支板", -66.5, -1, side * 235.5)
        put("takeup_post", f"高端{name}滑轨支座", RUN, -70.5, side * 258)
        for v, layer in ((-42.5, "下"), (42.5, "上")):
            put("track", f"高端{name}{layer}导槽", RUN, v, side * 258)
        put("anchor", f"高端{name}张紧固定座", RUN + 79, 0, side * 258, ALONG_X)
        put("slide", f"高端{name}张紧滑块", RUN, 0, side * 258, fixed=False)
        follow("bearing", f"高端{name}轴承", RUN, 0, side * 258, name)
        follow("screw", f"高端{name}张紧螺杆", RUN + 87, 0, side * 258, name, compose(TURN_AROUND, ALONG_X))
        for offset, location in ((-9, "内"), (9, "外")):
            put("ring", f"低端{name}{location}挡圈", 0, 0, side * (258 + offset))
            follow("ring", f"高端{name}{location}挡圈", RUN, 0, side * (258 + offset), name)
        for x, location in ((66.5, "内"), (91.5, "外")):
            put("nut", f"高端{name}{location}锁紧螺母", RUN + x, 0, side * 258, ALONG_X)
        follow("guard_tab", f"高端{name}护罩支板", RUN + 66.5, -1, side * 235.5, name)

        for s, station in ((500, "前"), (RUN - 500, "后")):
            put("wheel_mount", f"{station}{name}回程支座", s, -73, side * 227)
            put("edge_wheel", f"{station}{name}回程窄托辊", s, -73, side * 194,
                TURN_AROUND if side < 0 else IDENTITY, fixed=False)
        follow("chute_side", f"出料{name}挡板", RUN, 0, side * 206, name)
        follow("chute_arm", f"出料{name}溜板挂臂", RUN, 0, side * 235.5, name)

    for label, x, _ in legs():
        machine.put("cross", f"{label}端下部横撑", x, 250, 0)
    follow("gearbox", "高端空心轴减速箱", RUN, 0, 327)
    follow("motor", "高端减速电机", RUN + 28, 0, 365)
    follow("motor_cover", "高端电机接线盒", RUN + 28, 0, 442)
    follow("shaft_guard", "高端输出轴护套", RUN, 0, 280)
    follow("torque", "随动减速机扭力臂", RUN - 46, -56, 299)
    follow("torque_riser", "随动扭力臂立座", RUN - 37, -36, 277)
    for x in (-46, 46):
        for n in (-35, 35):
            follow("case_bolt", f"减速机箱体螺栓 {x} {n}", RUN + x, n, 289, rotation=TURN_AROUND)
    follow("chute", "高端下倾出料溜板", RUN, 0, 0)
    follow("chute_cross", "出料溜板随动横托", RUN, 0, 0)
    return followers


def feature(machine, name):
    return _wrap(require(machine.api.FeatureByName(name), f"缺少配合 {name}"), IID_FEATURE)


def check_incline_mode(machine, checking):
    for label, suppressed in ((GUIDE_TRAVEL_MATE, not checking), (WORK_POSITION, checking)):
        require(feature(machine, label).IsSuppressed2(1, None) == (suppressed,), f"{label} 的配置抑制状态错误。")
    require(machine.components["斜带与分段挡条"].GetSuppression2() == (0 if checking else 2), "皮带抑制状态错误。")
    check_rebuild(machine.doc)


def incline_mates(machine, followers):
    doc, c = machine.doc, machine.components
    _wrap(doc.GetActiveConfiguration(), CONFIG).Name = WORKING
    front = reference_planes(doc)[0].GetSpecificFeature2()
    for name in ("低端", "高端"):
        roller = c[name + ("从动滚筒" if name == "低端" else "主动滚筒")]
        machine.mate(f"{name}滚筒轴颈同心", 1, CONCENTRIC, bore(roller, 10), bore(c[f"{name}右轴承"], 10),
                     MateAlignment=0, LockRotation=False)
        machine.coincide(f"{name}滚筒轴向定位", component_plane(roller, 0), front)

    for side, name in ((-1, "左"), (1, "右")):
        for place in ("前", "后"):
            wheel, seat = c[f"{place}{name}回程窄托辊"], c[f"{place}{name}回程支座"]
            machine.mate(f"{place}{name}回程托辊同心", 1, CONCENTRIC, bore(wheel, 6), bore(seat, 6),
                         MateAlignment=0 if side > 0 else 1, LockRotation=False)
            machine.coincide(f"{place}{name}托辊轴向定位", flat_face(wheel, 2, 43),
                             flat_face(seat, 2, side * 10))
        slider, guide = c[f"高端{name}张紧滑块"], c[f"高端{name}下导槽"]
        machine.coincide(f"{name}张紧滑块底面导向", flat_face(slider, 1, -38), flat_face(guide, 1, 4.5), True)
        machine.coincide(f"{name}张紧滑块侧面导向", flat_face(slider, 2, side * 11), flat_face(guide, 2, side * 11))
        for label in followers[name]:
            machine.mate(f"{label}随张紧滑座", 16, LOCK, slider, c[label])

    master = c["高端右张紧滑块"]
    end_face = flat_face(master, 0, 42)
    machine.coincide("高端双侧滑块同步", end_face, flat_face(c["高端左张紧滑块"], 0, 42))
    anchor = flat_face(c["高端右张紧固定座"], 2, 9)
    gap = 46.0
    limit = machine.mate(GUIDE_TRAVEL_MATE, 5, DISTANCE, end_face, anchor, MateAlignment=0,
                         FlipDimension=False, Distance=gap / 1000, MinimumDistance=(gap - TRAVEL) / 1000,
                         MaximumDistance=(gap + TRAVEL) / 1000)
    require(_wrap(limit.GetDefinition(), DISTANCE).IsAdvancedMate, "高端限距配合未建立。")
    check_position(master, world(RUN, 0, 258))
    require(doc.AddConfiguration3(TAKEUP_CHECK, "高端驱动、护罩和出料槽随滑座，皮带暂抑制", "", 128), "新配置失败。")
    machine.activate(TAKEUP_CHECK)
    require(c["斜带与分段挡条"].SetSuppression2(0) == 2, "无法抑制检查配置中的皮带。")
    machine.activate(WORKING)
    require(feature(machine, GUIDE_TRAVEL_MATE).SetSuppression2(0, 1, None), "无法为工作位置抑制限距。")
    anchor = flat_face(c["高端右张紧固定座"], 2, 9)
    end_face = flat_face(c["高端右张紧滑块"], 0, 42)
    machine.mate(WORK_POSITION, 5, DISTANCE, end_face, anchor, MateAlignment=0,
                 FlipDimension=False, Distance=gap / 1000)
    machine.activate(TAKEUP_CHECK)
    require(feature(machine, WORK_POSITION).SetSuppression2(0, 1, None), "检查配置无法解除工作位置。")
    check_incline_mode(machine, True)
    machine.activate(WORKING)
    check_incline_mode(machine, False)


def assert_no_interference(machine, case):
    issues = interference(machine)
    require(not issues, f"{case}检测到实体穿透（mm³）：{issues}")


def validate_incline(machine, followers):
    c, doc = machine.components, machine.doc
    for label, s in (("低端从动滚筒", 0), ("高端主动滚筒", RUN)):
        item = c[label]
        point = world(s, 0, 0)
        check_position(item, point)
        turned = about_z(ANGLE + radians(15))
        require(item.SetTransformAndSolve3(transform(machine.math, point, turned), True), f"{label}无法转动。")
        require(isclose(item.Transform2.ArrayData[1], turned[1], abs_tol=1e-5), f"{label}的转角不符。")
        check_position(item, point)
        require(item.SetTransformAndSolve3(transform(machine.math, point, TILT), True), f"{label}无法复位。")
    for side, label in ((-1, "左"), (1, "右")):
        rot = TURN_AROUND if side < 0 else IDENTITY
        for s, prefix in ((500, "前"), (RUN - 500, "后")):
            check_position(c[f"{prefix}{label}回程窄托辊"], world(s, -73, side * 194))
            require(isclose(c[f"{prefix}{label}回程窄托辊"].Transform2.ArrayData[8], rot[8]), "窄托辊轴向反转。")
    assert_no_interference(machine, "斜机工作位")

    moving = {label: position(c[label]) for group in followers.values() for label in group}
    moving.update({label: position(c[label]) for label in ("高端右张紧滑块", "高端左张紧滑块", "高端主动滚筒")})
    machine.activate(TAKEUP_CHECK)
    check_incline_mode(machine, True)
    limit = feature(machine, GUIDE_TRAVEL_MATE)
    data = _wrap(limit.GetDefinition(), DISTANCE)
    low, high = data.MinimumDistance, data.MaximumDistance
    require(isclose((high - low) * 1000, 2 * TRAVEL), "张紧总行程应为30 mm。")
    require(limit.SetSuppression2(0, 1, None), "端点检查无法暂时解除限距。")
    drive = machine.mate("行程验证临时驱动", 5, DISTANCE, flat_face(c["高端右张紧滑块"], 0, 42),
                         flat_face(c["高端右张紧固定座"], 2, 9), MateAlignment=0,
                         FlipDimension=False, Distance=(low + high) / 2)
    disp = _wrap(drive.GetFirstDisplayDimension(), DISPLAY_DIMENSION)
    dimension = _wrap(disp.GetDimension2(0), DIMENSION)
    for distance, delta in ((high, -TRAVEL), (low, TRAVEL)):
        require(dimension.SetSystemValue3(distance, 1, None) == 0, "行程验证无法设置驱动尺寸。")
        check_rebuild(doc)
        for label, (x, y, z) in moving.items():
            check_position(c[label], (x + delta * cos(ANGLE), y + delta * sin(ANGLE), z))
        check_position(c["低端从动滚筒"], world(0, 0, 0))
        assert_no_interference(machine, f"高端张紧 {delta:+g} mm")
    print("通过：主动、从动滚筒可转动，高端滑座和随动件在两个行程端点无干涉，低端位置保持。", flush=True)


def open_model(sw, path, kind, config=""):
    raw, code, warning = sw.OpenDoc6(str(path), kind, 65 if kind == 2 else 1, config, 0, 0)
    model = _wrap(require(raw and not code and raw, f"无法打开{path.name}，错误 {code}，警告 {warning}。"), IID_MODEL_DOC)
    require(Path(model.GetPathName()).resolve() == path.resolve(), f"打开了同名异路径模型：{path.name}")
    return model


def load_parts(machine):
    machine.load()


def copy_flat(sw, target):
    source = Path.cwd() / "蔬菜平带输送机" / "蔬菜平带输送机.SLDASM"
    require(source.is_file(), f"请先在工作目录生成平带总装：{source}")
    paths = sw.GetDocumentDependencies2(str(source), True, False, False)
    children = {Path(name) for name in paths[1::2]}
    require(len(children) == 38 and all(child.is_file() for child in children), "原平带的磁盘引用不完整。")
    parts = target.parent / "零件"
    parts.mkdir(parents=True)
    staged = target.with_stem("平段_重新绑定中")
    copy2(source, staged)
    for child in sorted(children):
        new_path = parts / ("平段_" + child.name)
        copy2(child, new_path)
        require(sw.ReplaceReferencedDocument(str(staged), str(child), str(new_path)), f"无法复制引用{child.name}。")
    require(not target.exists(), f"平段副本已存在：{target}")
    staged.rename(target)


def build_subassembly(sw, directory, template, assembly_template, file, incline, parts_only=False):
    folder = directory / "零件"
    folder.mkdir(parents=True, exist_ok=True)
    lib = PartLibrary(sw, folder, template, True)
    (make_incline_parts if incline else make_transfer_parts)(lib)
    print(f"{file.stem}的 {len(lib.parts)} 个零件已准备。", flush=True)
    if parts_only:
        return
    require(not file.exists(), f"目标已存在：{file.name}")
    doc = _wrap(require(sw.NewDocument(assembly_template, 0, 0, 0), "新建子装配失败。"), IID_MODEL_DOC)
    machine = Conveyor(sw, doc, lib.parts)
    naming = sw.GetUserPreferenceToggle(18)
    try:
        sw.SetUserPreferenceToggle(18, False)
        load_parts(machine)
        machine.api.EnableAssemblyRebuild = False
        try:
            followers = (place_incline if incline else place_transfer)(machine)
        finally:
            machine.api.EnableAssemblyRebuild = True
        machine.fix_static()
        print(f"已布置 {file.stem} 的 {len(machine.components)} 个实例。", flush=True)
        if incline:
            incline_mates(machine, followers)
        else:
            check_rebuild(doc)
            assert_no_interference(machine, "交接组件")
        doc.ShowNamedView2("", 7)
        doc.ViewZoomtofit2()
        save(doc, file)
        print(f"已保存 {file.name}，共 {len(machine.components)} 个实例。", flush=True)
        if incline:
            validate_incline(machine, followers)  # 文件已保存，校核临时配合仅留在内存。
    finally:
        sw.SetUserPreferenceToggle(18, naming)
        sw.CloseDoc(doc.GetTitle())
        machine.close_loaded()


def check_transfer_geometry():
    # 梳齿底面最低点为 y=797，连续板止于 x=1643，齿尖止于 x=1687。
    comb_clearance = hypot(LOW_X - 1687, 797 - LOW_Y) - RADIUS
    sweep_clearance = hypot(LOW_X - 1643, 797 - LOW_Y) - SWEEP
    lateral = min(abs(finger - cleat) - CLEAT_WIDTH / 2 - 4 for finger in FINGERS for cleat in CLEAT_Z)
    require(comb_clearance >= 3 and sweep_clearance >= 3 and lateral >= 2, "交界梳齿的扫掠包络间隙不足。")
    require(isclose(RUN * sin(ANGLE), 600), "斜带名义提升高度有误。")
    print(f"包络校核：齿尖与光带至少 {comb_clearance:.2f} mm，连续板与挡条回转包络 {sweep_clearance:.2f} mm，齿侧 {lateral:.2f} mm。", flush=True)


def check_line_refs(machine, root):
    items = [_wrap(raw, COMPONENT) for raw in machine.api.GetComponents(False) or ()]
    top = machine.api.GetComponentCount(True)
    refs = {Path(item.GetPathName()).resolve() for item in items}
    require(top == 3 and len(refs) > 60, "联合线没有完整挂载三套子装配。")
    require(all(path.is_file() and path.is_relative_to(root) for path in refs), "联合输送线存在输出目录外引用。")
    require(all(item.GetModelDoc2() for item in items), "联合输送线存在未解析组件。")
    print(f"联合总装有 {top} 套子装配、{len(items)} 个含子层实例和 {len(refs)} 个本地引用文件。", flush=True)


def build_line(sw, root, template, flat, incline, transfer):
    target = root / "平斜联合输送线.SLDASM"
    require(not target.exists(), "联合总装文件已存在。")
    sources = {"平段输送机": flat, "20度爬坡输送机": incline, "梳齿交接与连接组件": transfer}
    loaded = {label: open_model(sw, path, 2, WORKING if label != "梳齿交接与连接组件" else "")
              for label, path in sources.items()}
    doc = _wrap(require(sw.NewDocument(template, 0, 0, 0), "无法建立联合总装。"), IID_MODEL_DOC)
    machine = Conveyor(sw, doc, sources)
    sw.ActivateDoc3(doc.GetTitle(), False, 0, 0)
    try:
        for label, path in sources.items():
            raw = machine.api.AddComponent5(str(path), 0, "", False, "", 0, 0, 0)
            comp = _wrap(require(raw, f"无法插入{label}。"), COMPONENT)
            doc.ClearSelection2(True)
            if comp.IsFixed():
                comp.Select4(False, None, False)
                machine.api.UnfixComponent()
                doc.ClearSelection2(True)
            comp.Transform2 = transform(machine.math, (0, 0, 0))
            check_position(comp, (0, 0, 0))
            machine.static.append(comp)
        machine.fix_static()
        check_transfer_geometry()
        check_rebuild(doc)
        check_line_refs(machine, root)
        assert_no_interference(machine, "联合总装工作位")
        doc.ShowNamedView2("", 7)
        doc.ViewZoomtofit2()
        save(doc, target)
        print(f"已保存联合总装：{target}", flush=True)
    finally:
        sw.CloseDoc(doc.GetTitle())
        for model in loaded.values():
            sw.CloseDoc(model.GetTitle())
    doc = open_model(sw, target, 2)
    check_rebuild(doc)
    check_line_refs(Conveyor(sw, doc, {}), root)
    print("联合总装已重新打开，重建通过。", flush=True)


def run(root, phase):
    sw = worker.batch_session()
    template = require(sw.GetDocumentTemplate(1, "", 0, 0, 0), "缺少零件模板。")
    assy_template = require(sw.GetDocumentTemplate(2, "", 0, 0, 0), "缺少装配模板。")
    flat = root / "平段" / "平段_蔬菜平带输送机.SLDASM"
    incline = root / "斜段" / "蔬菜斜带输送机.SLDASM"
    transfer = root / "交接组件" / "平斜交接组件.SLDASM"
    if phase in ("parts", "incline", "all"):
        build_subassembly(sw, incline.parent, template, assy_template, incline, True, phase == "parts")
    if phase in ("transfer", "all"):
        build_subassembly(sw, transfer.parent, template, assy_template, transfer, False)
    if phase in ("line", "all"):
        if not flat.is_file():
            copy_flat(sw, flat)
        build_line(sw, root, assy_template, flat, incline, transfer)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--phase", choices=("parts", "incline", "transfer", "line", "all"), default="all")
    args = parser.parse_args()
    asyncio.run(worker.call(lambda: run(args.root.resolve(), args.phase)))
