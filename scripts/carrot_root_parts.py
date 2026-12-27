"""食品去根子装配及两端的轴行程校核。"""

from math import atan2, cos, hypot, radians, sin

from build_incline_line import about_z, assert_no_interference
from build_vegetable_conveyor import (
    ALONG_X, ALONG_Y, BRUSHED, DRIVE, GUARD, HARDWARE, IDENTITY, POLYMER, ROLLER, STEEL,
    check_position, circle, polygon, position, rectangle, require, transform,
)
from wash_machine_parts import CLEAR, CONTROL, about_x, transparent


INDEX_LENGTH = 940
INDEX_Y = 812
CUT_X = -1080
CUT_Z = -136
SHUTTLE_START, SHUTTLE_END = (-640, 738), (-143, 804)
SHUTTLE_ANGLE = atan2(66, 497)
SHUTTLE_RUN = hypot(66, 497)
SHUTTLE_R = 20
SHUTTLE_X = SHUTTLE_START[0] + SHUTTLE_R * sin(SHUTTLE_ANGLE)
SHUTTLE_Y = SHUTTLE_START[1] - SHUTTLE_R * cos(SHUTTLE_ANGLE)
ORANGE_BELT = (0.23, 0.53, 0.54)


def loop(length, radius):
    return [((0, radius), (length, radius)), ((length, radius), (length, -radius), (length + radius, 0)),
            ((length, -radius), (0, -radius)), ((0, -radius), (0, radius), (-radius, 0))]


def belt(lib, key, title, length, radius, width, thickness, color=ORANGE_BELT):
    lib.part(key, title, color, ("闭环带截面", loop(length, radius) + loop(length, radius - thickness), -width / 2, width / 2))


def roller(lib, key, title, radius, half, extension):
    lib.part(key, title, ROLLER, ("滚筒", circle(radius), -half, half), ("芯轴", circle(7), -extension, extension))


def collector(lib, key, label, width, height, depth, color=BRUSHED):
    lib.part(key, label, color, ("盒底", rectangle(width, depth), 0, 2),
             ("盒壁", rectangle(width, depth) + rectangle(width - 4, depth - 4), 2, height))


def put_moving(machine, names, transforms):
    components = [machine.components[name] for name in names]
    start = [position(item) for item in components]
    rotation = [tuple(item.Transform2.ArrayData[:9]) for item in components]
    try:
        for offsets, description in transforms:
            for item, xyz, rot in zip(components, start, rotation):
                dest = tuple(a + b for a, b in zip(xyz, offsets))
                item.Transform2 = transform(machine.math, dest, rot)
                check_position(item, dest)
            assert_no_interference(machine, description)
    finally:
        for item, xyz, rot in zip(components, start, rotation):
            item.Transform2 = transform(machine.math, xyz, rot)
            check_position(item, xyz)


def make(lib):
    p, box, tube = lib.part, lib.prism, lib.tube
    tube("base", "去根_贯通机架纵梁", 40, 1580)
    tube("pillar", "去根_支腿", 40, 577)
    tube("base_cross", "去根_机架横梁", 40, 450)
    box("foot", "去根_调平地脚", 76, 18, 76)
    p("dock", "去根_可拆定位连接板", STEEL,
      ("定位孔连接板", rectangle(96, 22) + circle(4, -30, 0) + circle(4, 30, 0), -3, 3))
    belt(lib, "index", "去根_分度托槽回转带", INDEX_LENGTH, 42, 256, 3)
    roller(lib, "index_roll", "去根_分度带滚筒", 39, 129, 153)
    roller(lib, "out_roll", "去根_出料短带鼻辊", 18, 200, 234)
    p("out_head", "去根_出料主动鼻辊及外伸轴", ROLLER, ("鼻辊", circle(18), -200, 200),
      ("联接外侧减速驱动的辊轴", circle(7), -242, 273))
    p("index_seat", "去根_分度辊轴座", STEEL, ("轴孔", rectangle(45, 58, y=-6) + circle(7), -8, 8))
    p("out_seat", "去根_短带鼻辊轴座", STEEL, ("轴孔", rectangle(44, 44, y=-12) + circle(7), -8, 8))
    p("v", "去根_胡萝卜V形定位托槽", POLYMER,
      ("V形口与连接底面", polygon(((-44, 8), (-44, 23), (0, 7), (44, 23), (44, 8), (16, 0), (-16, 0))), -132, 154))
    belt(lib, "out", "去根_400宽出料短带", SHUTTLE_RUN, SHUTTLE_R, 400, 2)
    p("lip", "去根_可拆洗段接驳薄板", BRUSHED,
      ("沿物流下倾刮料边", polygon(((-131, 802.9), (-128, 801.7), (-128, 800.6), (-131, 802.5))), -200, 200))
    box("out_skirt", "去根_短带防掉料边板", SHUTTLE_RUN + 12, 63, 4, POLYMER)
    p("trough", "去根_倾斜落料缓冲衬板", POLYMER,
      ("承接V槽翻落物料的软衬", polygon(((-618, 779), (-602, 759), (-566, 752), (-566, 756),
                                           (-600, 763), (-616, 784))), -200, 200))
    box("knife_frame", "去根_切刀门架立柱", 30, 438, 30)
    box("gantry", "去根_切刀门架横梁", 45, 35, 542)
    p("side", "去根_透明防护侧板", CLEAR,
      ("侧罩与废料通道让位", polygon(((-222, -153.5), (-58, -153.5), (-58, -112), (92, -112),
                                     (92, -153.5), (222, -153.5), (222, 153.5), (-222, 153.5))), -2, 2))
    box("roof", "去根_联锁检修罩顶", 444, 4, 512, CLEAR)
    transparent(lib, "side", 0.55)
    transparent(lib, "roof", 0.58)
    box("guard_gate", "去根_双门防护滑板", 6, 151, 344, GUARD)
    box("switch", "去根_防护门锁监测块", 22, 36, 20, GUARD)
    p("knife_body", "去根_切刀执行器", DRIVE,
      ("带滑杆通道执行器外形", rectangle(96, 44) + rectangle(32, 20), -44, 44))
    box("knife_rod", "去根_切刀滑杆", 30, 38, 18, BRUSHED)
    p("knife", "去根_封闭工位直切刀", BRUSHED,
      ("装配刀口截面", polygon(((-54, 0), (54, 0), (54, 66), (-54, 66))), -1.5, 1.5))
    box("anvil", "去根_刀口承托块", 87, 14, 7, POLYMER)
    box("clamp", "去根_随动压紧软垫", 52, 12, 153, POLYMER)
    box("clamp_act", "去根_压紧导杆架", 42, 72, 42, DRIVE)
    box("stop", "去根_5至20毫米根尾调节挡块", 86, 43, 4, GUARD)
    p("waste_chute", "去根_碎根侧排滑道", BRUSHED,
      ("带两侧挡边的滑槽", polygon(((-70, 0), (70, 0), (70, 19), (68, 19), (68, 2),
                                        (-68, 2), (-68, 19), (-70, 19))), -207, 0))
    collector(lib, "scrap", "去根_侧抽碎根盒", 245, 96, 200, (0.45, 0.53, 0.55))
    box("scrap_handle", "去根_废料盒拉手", 100, 18, 12, CONTROL)
    box("drive", "去根_分度伺服与短带减速驱动包络", 92, 62, 50, DRIVE)
    box("bracket", "去根_短带纵向机架", 535, 22, 12)
    box("stand", "去根_短带支架立柱", 15, 113, 14)


def bridge_xyz(s, n=0, z=0):
    a = SHUTTLE_ANGLE
    return SHUTTLE_X + s * cos(a) - n * sin(a), SHUTTLE_Y + s * sin(a) + n * cos(a), z


def place(m):
    put = m.put
    a = about_z(SHUTTLE_ANGLE)
    for z in (-245, 245):
        side = "左" if z < 0 else "右"
        put("base", f"{side}共基准纵梁", -910, 615, z, ALONG_X)
        put("dock", f"{side}可拆洗线连接板", -122, 615, 268 if z > 0 else -268)
        for x in (-1615, -930, -335):
            put("pillar", f"{side}支腿 {x}", x, 306.5, z, ALONG_Y)
            put("foot", f"{side}调平支脚 {x}", x, 9, z)
        put("out_skirt", f"{side}短带导向", *bridge_xyz(SHUTTLE_RUN / 2, 49, 204 if z > 0 else -204), a)
        put("bracket", f"{side}短带纵向支架", -390, 699, 232 if z > 0 else -232, a)
        for x in (-527, -314):
            put("stand", f"{side}短带支柱 {x}", x, 691.5, z)
        for x in (-1312, -882):
            put("knife_frame", f"{side}门架立柱 {x}", x, 854, z)
        put("side", f"{side}切刀侧罩", -1097, 918.5, 228 if z > 0 else -228)
    for x in (-1615, -930, -335):
        put("base_cross", f"机架横梁 {x}", x, 615, 0)
    for x in (-1312, -882):
        put("gantry", f"切刀门架横梁 {x}", x, 1090.5, 0)
    put("roof", "联锁防护顶", -1097, 1110, 0)
    for x in (-1368, -824):
        put("guard_gate", f"隔离门 {x}", x, 1029, 0)
        put("switch", f"门锁位置信号 {x}", x, 1059, 194)
    put("index", "分度闭环输送", -1620, INDEX_Y, 0)
    for x in (-1620, -680):
        put("index_roll", f"分度辊 {x}", x, INDEX_Y, 0)
        for z in (-140, 140):
            put("index_seat", f"分度辊座 {x} {z}", x, INDEX_Y, z)
    for x in range(-1560, -719, 120):
        label = f"分度V槽 {x}"
        put("v", label, x, 854, 0, fixed=x not in (-1200, -1080, -960))
        put("v", f"回程V槽 {x}", x, 770, 0, about_x(radians(180)))
    put("drive", "分度伺服驱动", -705, 806, 188)
    put("out", "400宽出料短带", SHUTTLE_X, SHUTTLE_Y, 0, a)
    for s in (0, SHUTTLE_RUN):
        end = "入料端" if s == 0 else "出料端"
        put("out_roll" if s == 0 else "out_head", f"短带{end}滚筒", *bridge_xyz(s), a)
        seat = 220 if s == 0 else 234
        for z in (-seat, seat):
            put("out_seat", f"短带{end}轴座 {z}", *bridge_xyz(s, 0, z), a)
    put("drive", "短出料带减速驱动", *bridge_xyz(SHUTTLE_RUN, 0, 298), a)
    put("trough", "去根出料柔性承接面", 15, 0, 0)
    put("lip", "平带进料接缝薄板", 0, 0, 0)
    put("knife_body", "封闭切刀执行器", CUT_X, 1047, CUT_Z, ALONG_Y)
    put("knife_rod", "与切刀同步的滑杆", CUT_X, 1007, CUT_Z, fixed=False)
    put("knife", "滑动切根刀", CUT_X, 922, CUT_Z, fixed=False)
    put("anvil", "刀口侧支承", CUT_X, 857, -144)
    put("clamp_act", "压爪导杆架", CUT_X, 1008, 18)
    put("clamp", "垂直压紧软爪", CUT_X, 950, -5, fixed=False)
    put("stop", "10毫米根尾端挡", CUT_X, 906, -148, fixed=False)
    put("waste_chute", "向侧面排下根屑", CUT_X, 833, -132, about_x(-atan2(109, 176)))
    put("scrap", "侧抽根屑盒", CUT_X, 620, -367, ALONG_Y, fixed=False)
    put("scrap_handle", "废料盒拉手", CUT_X, 675, -473, fixed=False)


def verify(machine):
    put_moving(machine, ("滑动切根刀", "与切刀同步的滑杆"), [((0, -28, 0), "切刀中间位"), ((0, -64, 0), "切刀下止点")])
    put_moving(machine, ("垂直压紧软爪",), [((0, -38, 0), "压紧机构下止点")])
    put_moving(machine, ("10毫米根尾端挡",), [((0, 0, 5), "5 mm端挡位"), ((0, 0, -10), "20 mm端挡位")])
    put_moving(machine, ("分度V槽 -1200", "分度V槽 -1080", "分度V槽 -960"), [((32, 0, 0), "V槽分度中间位")])
    put_moving(machine, ("侧抽根屑盒", "废料盒拉手"), [((0, 0, -100), "根屑盒抽拉中间位"), ((0, 0, -225), "根屑盒抽出")])
    machine.static.extend(item for item in machine.components.values() if not item.IsFixed())
    machine.fix_static()
    print("去根机构完成切刀、压爪、端挡、托槽和废料盒的指定位置检查。", flush=True)
