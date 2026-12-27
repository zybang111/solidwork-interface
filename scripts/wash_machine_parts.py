"""喷淋罩、喷淋水路、排水和移动桶的 SOLIDWORKS 建模尺寸。"""

from math import atan, cos, hypot, isclose, pi, radians, sin, tan

import pythoncom
from win32com.client import VARIANT

from build_incline_line import about_z, assert_no_interference, compose, open_model
from build_vegetable_conveyor import (
    ALONG_X, ALONG_Y, BRUSHED, DRIVE, GUARD, HARDWARE, IDENTITY, POLYMER, ROLLER, STEEL,
    check_position, circle, hexagon, polygon, position, rectangle, require, transform,
)


WATER = (0.13, 0.53, 0.76)
CLEAR = (0.48, 0.75, 0.81)
CONTROL = (0.16, 0.24, 0.29)
TANK_DOCK = (1408, 85, -515)
OUT_X = 1408
OUT_Z = -485
ROWS = ((340, radians(-15)), (590, 0), (840, radians(15)))
TIPS = (-135, 0, 135)
LID_HINGE = (595, 1148.5, 323)
DRAWER = (1408, 605, -493)
MAIN_TRAY = (165, 750.1, 0)
HEAD_TRAY = (1390, 662, 0)


def about_x(angle):
    return (1, 0, 0, 0, cos(angle), sin(angle), 0, -sin(angle), cos(angle))


def ring(r, inside):
    return circle(r) + circle(inside)


def pipe(lib, key, title, length, diameter, thickness, color=WATER):
    return lib.part(key, title, color, ("管壁和通孔", ring(diameter / 2, diameter / 2 - thickness), 0, length))


def transparent(lib, key, value):
    model = open_model(lib.sw, lib.parts[key], 1)
    try:
        props = list(model.MaterialPropertyValues)
        if not isclose(props[7], value, abs_tol=0.01):
            props[7] = value
            model.MaterialPropertyValues = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, props)
            ok, errors, _ = model.Save3(1, 0, 0)
            require(ok and not errors, f"{key}透明外观保存失败。")
    finally:
        lib.sw.CloseDoc(model.GetTitle())


def tray(lib, key, title, length, half, slope, high, rim, notch):
    def floor(s):
        return high - slope * s

    def side(start, end):
        return polygon(((start, floor(start) - 0.2), (end, floor(end) - 0.2), (end, rim), (start, rim)))

    left, right = notch
    opening = min(17, rim - floor(left) - 2)
    weir = polygon(((0, floor(0) - 0.2), (left, floor(left) - 0.2), (left, floor(left) + opening),
                    (right, floor(right) + opening), (right, floor(right) - 0.2),
                    (length, floor(length) - 0.2), (length, rim), (0, rim)))
    bottom = polygon(((0, floor(0) - 1.5), (length, floor(length) - 1.5), (length, floor(length)), (0, floor(0))))
    lib.part(key, title, BRUSHED,
             ("纵向下倾底板", bottom, -half, half), ("远侧翻边", side(0, length), half - 1.5, half),
             ("出水侧翻边及溢出口", weir, -half, -half + 1.5),
             ("入口端封板", side(0, 1.5), -half, half),
             ("末端封板", side(length - 1.5, length), -half, half))


def chute(lib, key, title, width, fall, span):
    b, lip, wall = width / 2, 17, 1.5
    section = polygon(((-b, 0), (b, 0), (b, lip), (b - wall, lip), (b - wall, wall),
                       (-b + wall, wall), (-b + wall, lip), (-b, lip)))
    lib.part(key, title, BRUSHED, ("开口导水槽", section, -hypot(span, fall), 0))


def make_wash(lib):
    p, box = lib.part, lib.prism
    box("wear", "清洗_上带窄耐磨托条", 1350, 4.2, 14, POLYMER)
    box("leg_lower", "清洗_接水盘外置承托柱", 22, 147, 20)
    box("leg_upper", "清洗_罩体立柱", 22, 341, 20)
    box("foot", "清洗_原机架横向连接座", 28, 10, 65)
    box("hood_rail", "清洗_罩体上横长梁", 810, 12, 12)
    box("screen_clip", "清洗_透明挡水板安装片", 18, 12, 10.5)
    ports = sum((circle(11.5, x, 1084) for x, _ in ROWS), [])
    p("screen", "清洗_透明侧挡水板", CLEAR,
      ("带喷杆穿孔的挡水板", rectangle(810, 352, 595, 971) + ports, -1.5, 1.5))
    box("lid", "清洗_可翻透明罩盖", 810, 3, 638, CLEAR)
    box("lid_handle", "清洗_翻盖拉手握杆", 90, 12, 12, CONTROL)
    box("handle_foot", "清洗_翻盖拉手支脚", 12, 18, 12, CONTROL)
    box("curtain", "清洗_进出料上方挡水帘", 3, 225, 590, CLEAR)
    transparent(lib, "lid", 0.66)
    transparent(lib, "screen", 0.55)
    transparent(lib, "curtain", 0.32)
    p("hinge", "清洗_翻盖铰链轴套", BRUSHED, ("铰链轴承套", ring(4, 2), -15, 15))
    p("pin", "清洗_翻盖铰链销", HARDWARE, ("销轴", circle(2), -21, 21))

    tray(lib, "main_tray", "清洗_双坡主接水盘", 1260, 305, 0.02, 11, 25, (1198, 1248))
    tray(lib, "head_tray", "清洗_出料滚筒下滴水盘", 170, 223, 0.005, 0, 8, (12, 56))
    chute(lib, "main_chute", "清洗_主盘排水槽", 49, 70, 125)
    chute(lib, "head_chute", "清洗_滴水盘排水槽", 43, 27, 198)
    box("pan_carrier", "清洗_主盘下承托横梁", 20, 12, 635)
    p("pan_pad", "清洗_双坡盘承托垫块", POLYMER,
      ("隔振垫块", rectangle(18, 8), -10, 10))
    for x in (405, 1040):
        for sign in (-1, 1):
            height = pan_column_height(x, sign)
            box(f"pan_leg_{x}_{sign}", f"清洗_横托落座支柱_{x}_{sign:+}", 18, height, 10)
    box("tray_end_clip", "清洗_出料滴水盘支承臂", 12, 10, 82)
    box("receiver_side", "清洗_排水汇流箱两侧板", 2, 88, 198)
    box("receiver_near", "清洗_汇流箱进水侧低挡板", 170, 28, 2)
    box("receiver_upper", "清洗_滤篮抽口上挡板", 170, 45, 2)
    box("receiver_lower", "清洗_滤篮抽口下挡板", 170, 10, 2)
    p("receiver_base", "清洗_汇流箱DN40底出水座", BRUSHED,
      ("箱底和通孔", rectangle(174, 198) + circle(20), 0, 2))
    p("outlet", "清洗_DN40空气隔断出口", BRUSHED, ("竖向出水口", ring(22, 20), 0, 44))
    box("box_arm", "清洗_侧排水箱悬臂支架", 18, 18, 121)
    box("drawer_rail", "清洗_滤篮滑轨", 10, 5, 190)
    holes = sum((circle(1, x, y) for x in range(-72, 73, 8) for y in range(-80, 81, 8)), [])
    p("drawer", "清洗_2毫米孔抽拉滤篮", BRUSHED,
      ("Ø2滤孔阵列", rectangle(156, 174) + holes, 0, 2),
      ("滤篮立边", rectangle(156, 174) + rectangle(153, 171), 2, 22))
    box("drawer_handle", "清洗_滤篮抽拉把手", 94, 10, 14, CONTROL)
    box("drawer_stem", "清洗_滤篮把手短臂", 10, 10, 22, CONTROL)
    p("pan_sensor", "清洗_盘高液位探头", GUARD, ("感应端包络", circle(5), 0, 26))

    p("header", "清洗_DN15不锈钢喷杆", BRUSHED, ("横向总管与内孔", ring(9.5, 7.5), -285, 297))
    p("spray_cap", "清洗_喷杆快拆清洗端盖", CONTROL, ("密封帽", circle(10.5), -6, 0))
    p("nozzle", "清洗_316不锈钢65度扇形喷嘴", BRUSHED,
      ("喷口及通道", ring(4, 0.406), 0, 6), ("六方喷嘴体", hexagon(8) + circle(0.406), 6, 19),
      ("供水螺纹及通道包络", ring(5.5, 0.406), 19, 23.4))
    pipe(lib, "header_stub", "清洗_喷杆快拆接管", 55, 19, 2, BRUSHED)
    p("tee", "清洗_主管三通包络", WATER,
      ("三通体和支路孔", rectangle(28, 24) + circle(7.5), 0, 26))
    pipe(lib, "supply_span", "清洗_DN20分水主管", 222, 24, 2)
    p("union", "清洗_DN20快装活接", BRUSHED, ("活接外六方", hexagon(17) + circle(10), 0, 23))
    p("strainer", "清洗_进水过滤器", WATER, ("Y型过滤器外体", rectangle(47, 42) + circle(10), 0, 64))
    p("regulator", "清洗_减压阀", CONTROL, ("减压阀体", rectangle(48, 48) + circle(10), 0, 56))
    p("electrovalve", "清洗_常闭进水电磁阀", DRIVE,
      ("电磁阀阀体和进出孔", rectangle(46, 53) + circle(10), 0, 57))
    box("valve_spool", "清洗_24V电磁阀线圈", 34, 24, 30, CONTROL)
    p("pressure", "清洗_进水压力表", BRUSHED, ("表体", circle(23), 0, 13))
    p("gauge_neck", "清洗_压力表表座", BRUSHED, ("仪表接头", ring(6, 2), 0, 16))
    box("cabinet", "清洗_24V停喷联锁控制箱", 125, 120, 75, CONTROL)
    box("cabinet_arm", "清洗_控制箱机架联接片", 20, 30, 20.5)
    box("selector", "清洗_集水桶到位检测开关", 23, 22, 14, GUARD)
    box("dock_post", "清洗_到位开关吊架", 18, 173, 14)
    box("dock_ear", "清洗_到位开关连接片", 18, 10, 10)
    box("dock_base", "清洗_到位开关机架连接座", 18, 10, 15)
    p("speed", "清洗_滚筒转速感应器", GUARD, ("接近传感器", circle(7), 0, 31))


def place_drain(machine):
    put = machine.put
    fall = about_x(-atan(0.02))
    put("main_tray", "带间双坡汇流水盘", *MAIN_TRAY, fall)
    put("head_tray", "出料轴下滴水盘", *HEAD_TRAY, fall)
    put("main_chute", "主盘至滤篮导水槽", 1388, 726, -307, about_x(-atan(70 / 125)))
    put("head_chute", "滴水盘至滤篮导水槽", 1424, 655, -225, about_x(-atan(27 / 198)))
    for x in (405, 1040):
        underside = 11 - 0.02 * (x - 170) - 1.5
        put("pan_carrier", f"接水盘横托 {x}", *tray_local(x, underside - 14.25, 0), fall)
        for z in (-240, 240):
            put("pan_pad", f"接水盘垫块 {x} {z}", *tray_local(x, underside - 4.25, z), fall)
        for sign in (-1, 1):
            height = pan_column_height(x, sign)
            put(f"pan_leg_{x}_{sign}", f"接水盘横托支柱 {x} {sign}", x, 635 + height / 2, sign * 311)
            put("foot", f"接水盘横托机架连接座 {x} {sign}", x, 630, sign * 297.5)
    for sign in (-1, 1):
        put("tray_end_clip", f"滴水盘支臂 {sign}", 1396, 645, sign * 247)
    put("receiver_base", "汇流箱箱底", OUT_X, 590, OUT_Z, ALONG_Y)
    for x in (-86, 86):
        put("receiver_side", f"汇流箱侧板 {x}", OUT_X + x, 636, OUT_Z)
        put("drawer_rail", f"抽拉导轨 {x}", OUT_X + (80 if x > 0 else -80), 602.5, OUT_Z)
        put("box_arm", f"汇流箱固定臂 {x}", OUT_X + x, 609, -325.5)
    put("receiver_near", "汇流箱进水侧低挡", OUT_X, 606, -387)
    put("receiver_upper", "滤篮窗口上挡", OUT_X, 657.5, -583)
    put("receiver_lower", "滤篮窗口下挡", OUT_X, 597, -583)
    put("outlet", "DN40可见空气隔断出口", OUT_X, 546, OUT_Z, ALONG_Y)
    put("drawer", "可抽取2毫米滤篮", *DRAWER, ALONG_Y, fixed=False)
    for x in (-34, 34):
        put("drawer_stem", f"滤篮拉手支臂 {x}", DRAWER[0] + x, 620, -591, fixed=False)
    put("drawer_handle", "抽拉滤篮把手", DRAWER[0], 620, -609, fixed=False)
    put("pan_sensor", "主盘堵塞高液位检测", 1389, 765, -278, ALONG_Y)
    put("pan_sensor", "汇流箱堵塞高液位检测", 1352, 642, -541, ALONG_Y)


def tray_local(x, y, z):
    angle = -atan(0.02)
    return x, 750 + y * cos(angle) - z * sin(angle), y * sin(angle) + z * cos(angle)


def pan_column_height(x, sign):
    underside = 11 - 0.02 * (x - 170) - 1.5
    return tray_local(x, underside - 20.25, sign * 311 - 5)[1] - 635 - 0.24


def place_supply(machine):
    put = machine.put
    for index, (x, tilt) in enumerate(ROWS, 1):
        put("header", f"第{index}排横向喷杆", x, 1084, 0)
        put("spray_cap", f"第{index}排清洗端盖", x, 1084, -285)
        put("header_stub", f"第{index}排快拆接管", x, 1084, 297)
        put("tee", f"第{index}排供水三通", x, 1084, 352)
        for z in TIPS:
            tip_x = x + 23.4 * sin(tilt)
            turn = compose(about_z(radians(8)), compose(ALONG_Y, about_z(tilt)))
            put("nozzle", f"第{index}排65度扇形喷嘴 {z:+}", tip_x, 1050, z, turn)
    for x in (354, 604):
        put("supply_span", f"分水主管 {x}", x, 1084, 365, ALONG_X)
    # 阀组在罩体外侧，接至首段三通。X 为供水主管方向。
    for key, name, x in (("electrovalve", "常闭进水电磁阀", 269), ("regulator", "减压阀", 213),
                         ("strainer", "进水过滤器", 149), ("union", "DN20清水入口快装活接", 126)):
        put(key, name, x, 1084, 365, ALONG_X)
    put("valve_spool", "常闭阀24V线圈", 295, 1122.5, 365)
    put("gauge_neck", "分水支路压力表接头", 340, 1096, 365, ALONG_Y)
    put("pressure", "0.276 MPa工作压力表", 340, 1130, 371)
    put("cabinet", "停喷联锁控制箱", 214, 902, 388)
    put("cabinet_arm", "机架至停喷联锁控制箱", 220, 902, 340.25)
    put("selector", "移动桶到位检测开关", 1594, 427, -297)
    put("dock_post", "到位开关吊架", 1594, 505, -273)
    put("dock_ear", "到位开关固定片", 1594, 427, -285)
    put("dock_base", "到位开关机架连接座", 1594, 596.5, -272.5)
    put("speed", "平带停转检测器", 1498, 748, -317)


def place_wash(machine):
    put = machine.put
    for z in (-185, -92, 0, 92, 185):
        put("wear", f"上带开放托条 {z:+}", 750, 796.1, z)
    for side in (-1, 1):
        for x in (220, 750, 1280):
            put("foot", f"机架外伸连接座 {side} {x}", x, 630, side * 297.5)
            put("leg_lower", f"接水盘外置支柱 {side} {x}", x, 708.5, side * 320)
        for x in (220, 750):
            put("leg_upper", f"透明罩立柱 {side} {x}", x, 964.5, side * 320)
            put("screen_clip", f"侧挡水板安装片 {side} {x}", x, 974, side * 304.75)
        put("screen", f"透明侧挡水板 {side}", 0, 0, side * 298)
        put("hood_rail", f"罩盖支承长梁 {side}", 595, 1141, side * 310)
    for x in (191.5, 998.5):
        put("curtain", f"进出料上挡水帘 {x}", x, 1034.5, 0)
    put("lid", "可翻透明罩盖", 595, 1148.5, 0, fixed=False)
    for x in (561, 629):
        put("handle_foot", f"翻盖拉手支脚 {x}", x, 1159, -272, fixed=False)
    put("lid_handle", "翻盖拉手", 595, 1174, -272, fixed=False)
    for x in (370, 805):
        put("hinge", f"翻盖铰链套 {x}", x, 1148.5, 323, ALONG_X)
        put("pin", f"翻盖铰链销 {x}", x, 1148.5, 323, ALONG_X)
    place_supply(machine)
    place_drain(machine)


def make_tank(lib):
    p, box = lib.part, lib.prism
    p("tank", "清洗_80L移动集水箱体", (0.26, 0.48, 0.56),
      ("带底排孔的箱底", rectangle(554, 404) + circle(10, 150, 112), 0, 2),
      ("550乘400乘365内腔", rectangle(554, 404) + rectangle(550, 400), 2, 367))
    p("tank_lid", "清洗_集水箱可拆盖", BRUSHED,
      ("盖板及通气进水孔", rectangle(560, 410) + circle(30, 0, -30), 0, 3))
    p("funnel", "清洗_开放式空气隔断受水口", BRUSHED,
      ("开口受水环及内孔", ring(43, 30), 0, 11))
    p("cart_base", "清洗_移动桶框式底座", STEEL,
      ("框式车架", rectangle(596, 440) + rectangle(530, 374), 0, 12))
    box("caster_top", "清洗_脚轮安装板", 56, 7, 48)
    p("swivel", "清洗_脚轮转向座", HARDWARE, ("转向座包络", circle(16), 0, 10))
    p("fork", "清洗_脚轮转向叉", HARDWARE,
      ("脚轮叉侧板和轴孔", rectangle(43, 46, y=9) + circle(4), -3, 3))
    p("wheel", "清洗_刹车万向脚轮", (0.15, 0.18, 0.20), ("轮体及轴孔", ring(24, 4), -10, 10))
    p("axle", "清洗_脚轮轴", HARDWARE, ("Ø8轮轴", circle(4), -17, 17))
    box("brake", "清洗_脚轮锁止踏片", 28, 5, 19, CONTROL)
    box("push_grip", "清洗_移动桶推拉扶手", 410, 22, 22, CONTROL)
    box("push_post", "清洗_移动桶扶手立柱", 22, 383, 22)
    p("blowdown", "清洗_桶底排污阀", DRIVE,
      ("排污阀体及通道", rectangle(38, 34) + circle(10), 0, 24))
    p("drain_stub", "清洗_桶底排污短管", BRUSHED, ("底出水通孔", ring(12, 10), 0, 7))
    box("drain_handle", "清洗_排污阀手柄", 72, 6, 11, WATER)
    p("level", "清洗_桶内液位探头", GUARD, ("高液位传感器探杆", circle(5), 0, 69.55))
    p("level_long", "清洗_桶内预警液位探头", GUARD, ("预警传感器探杆", circle(5), 0, 92.27))
    box("dock_flag", "清洗_移动桶到位感应片", 40, 30, 4, GUARD)


def place_tank(machine):
    put = machine.put
    put("tank", "80升集水桶", 0, 0, 0, ALONG_Y)
    put("tank_lid", "带进水通气口的桶盖", 0, 367, 0, ALONG_Y)
    put("funnel", "开放式集水漏斗", 0, 370, 30, ALONG_Y)
    put("cart_base", "移动桶框式底座", 0, -12, 0, ALONG_Y)
    for x in (-258, 258):
        for z in (-192, 192):
            put("caster_top", f"脚轮安装板 {x} {z}", x, -15.5, z)
            put("swivel", f"脚轮转向座 {x} {z}", x, -29, z, ALONG_Y)
            put("wheel", f"脚轮 {x} {z}", x, -61, z)
            put("axle", f"脚轮轴 {x} {z}", x, -61, z)
            for k in (-13, 13):
                put("fork", f"脚轮叉 {x} {z} {k}", x, -61, z + k)
            put("brake", f"锁止踏片 {x} {z}", x + 33, -39, z)
    for x in (-192, 192):
        put("push_post", f"扶手立柱 {x}", x, 191.5, -225)
    put("push_grip", "移动桶推拉扶手", 0, 394, -225)
    put("drain_stub", "桶底通水短管", 150, -7, -112, ALONG_Y)
    put("blowdown", "桶底手动排污阀", 150, -31, -112, ALONG_Y)
    put("drain_handle", "排污阀手柄", 205, -19, -112)
    put("level", "65升停止液位", 128, 297.45, 40, ALONG_Y)
    put("level_long", "60升预警液位", 152, 274.73, 40, ALONG_Y)
    put("dock_flag", "移动桶到位感应片", 186, 342, 204)


def check_layout():
    half = (250 - 100) * tan(radians(32.5)) * cos(radians(8))
    require(half + 135 > 200 and 2 * half > 135, "喷嘴在最高物料处有覆盖缺口。")
    flow = 9 * 0.15 * 3.785411784
    require(isclose(550 * 400 * 365 / 1e6, 80, abs_tol=0.5), "箱体容量有误。")
    require(546 - (TANK_DOCK[1] + 381) >= 80, "集水口空气隔断不足。")
    print(f"名义流量 {flow:.2f} L/min，65 L停喷约 {65 / flow:.1f} min，"
          f"最高物料处全幅扇面覆盖，最小相邻搭接 {2 * half - 135:.0f} mm。", flush=True)


def shift_components(machine, names, offset):
    for name in names:
        item = machine.components[name]
        x, y, z = position(item)
        rotation = tuple(item.Transform2.ArrayData[:9])
        item.Transform2 = transform(machine.math, (x, y, z + offset), rotation)
        check_position(item, (x, y, z + offset))


def validate_wash(machine):
    names = ("可抽取2毫米滤篮", "滤篮拉手支臂 -34", "滤篮拉手支臂 34", "抽拉滤篮把手")
    for _ in range(4):
        shift_components(machine, names, -55)
        assert_no_interference(machine, "滤篮抽拉")
    shift_components(machine, names, 220)
    lid = ("可翻透明罩盖", "翻盖拉手支脚 561", "翻盖拉手支脚 629", "翻盖拉手")
    originals = {name: position(machine.components[name]) for name in lid}
    for angle in (radians(30), radians(60), radians(85), 0):
        for name, (x, y, z) in originals.items():
            dy, dz = y - LID_HINGE[1], z - LID_HINGE[2]
            target = (x, LID_HINGE[1] + dy * cos(angle) - dz * sin(angle),
                      LID_HINGE[2] + dy * sin(angle) + dz * cos(angle))
            item = machine.components[name]
            item.Transform2 = transform(machine.math, target, about_x(angle))
            check_position(item, target)
        assert_no_interference(machine, "罩盖翻开")
    for name in (*names, *lid):
        machine.static.append(machine.components[name])
    machine.fix_static()
    print("滤篮已无干涉抽出220 mm，罩盖已无干涉翻开85°。", flush=True)


def verify_service(machine):
    tank = machine.components["移动集水桶"]
    tank.Select4(False, None, False)
    machine.api.UnfixComponent()
    machine.doc.ClearSelection2(True)
    for step in (120, 240, 360, 480, 0):
        xyz = (TANK_DOCK[0], TANK_DOCK[1], TANK_DOCK[2] - step)
        tank.Transform2 = transform(machine.math, xyz)
        check_position(tank, xyz)
        assert_no_interference(machine, f"移动集水桶退出 {step} mm")
    machine.fix_static()
    print("移动集水桶向外退出480 mm并复位，全程按120 mm步距无干涉。", flush=True)
