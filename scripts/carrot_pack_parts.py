"""400 mm 接料沥水、12 工位组合称重和预制袋包装子装配。"""

from math import atan, radians

from build_incline_line import about_z, compose, assert_no_interference
from build_vegetable_conveyor import (
    ALONG_X, ALONG_Y, BRUSHED, DRIVE, GUARD, HARDWARE, IDENTITY, POLYMER, ROLLER,
    STEEL, TURN_AROUND, circle, polygon, rectangle,
    check_position, position, transform,
)
from carrot_root_parts import belt, collector, put_moving, roller
from wash_machine_parts import CLEAR, CONTROL, WATER, about_x, chute, transparent, tray


CELLS = tuple(74 * (i - 5.5) for i in range(12))
WET_COLOR = (0.09, 0.60, 0.62)
PACK_COLOR = (0.34, 0.46, 0.65)
DROP_COLOR = (0.76, 0.80, 0.68)
RECOVERY_START, RECOVERY_END = 5786, 6048


def guide_level(x):
    return 1214 - (x - 5560) * 257 / 530


def wall_span(p0, p1, bottom=1, top=40):
    return polygon(((p0, guide_level(p0) - bottom), (p1, guide_level(p1) - bottom),
                    (p1, guide_level(p1) + top), (p0, guide_level(p0) + top)))


def mesh(lib):
    from build_vegetable_conveyor import extrude, reference_planes, require, save, set_appearance, solids
    from sw_mcp_server import IID_MODEL_DOC, _wrap
    from carrot_root_parts import loop

    path = lib.folder / "包装_400宽接料沥水网带.SLDPRT"
    lib.parts["wet"] = path
    if path.is_file():
        return
    doc = _wrap(require(lib.sw.NewDocument(lib.template, 0, 0, 0), "无法新建接料网带。"), IID_MODEL_DOC)
    try:
        plane = reference_planes(doc)[0]
        run = 598
        edges = loop(run, 26) + loop(run, 24)
        extrude(doc, plane, "两侧封边之左", edges, -200, -178)
        extrude(doc, plane, "两侧封边之右", edges, 178, 200)
        cross = sum((rectangle(9, 2, x, y) for x in range(16, 592, 35) for y in (-25, 25)), [])
        extrude(doc, plane, "上下开孔网面横条", cross, -178.05, 178.05)
        ends = []
        for x, k in ((0, -1), (run, 1)):
            ends.extend((((x, 26), (x, -26), (x + k * 26, 0)), ((x, -26), (x, -24)),
                         ((x, -24), (x, 24), (x + k * 24, 0)), ((x, 24), (x, 26))))
        extrude(doc, plane, "两端小径辊回转包络", ends, -178.05, 178.05)
        bars = rectangle(run, 2, run / 2, 25) + rectangle(run, 2, run / 2, -25)
        for z in range(-150, 151, 30):
            extrude(doc, plane, f"疏化纵网条 {z}", bars, z - 3, z + 3)
        require(doc.ForceRebuild3(False) and len(solids(doc)) == 1, "接料闭环网带重建失败。")
        set_appearance(doc, WET_COLOR)
        doc.ShowNamedView2("", 7)
        doc.ViewZoomtofit2()
        save(doc, path)
    finally:
        lib.sw.CloseDoc(doc.GetTitle())


def make(lib):
    p, box, tube = lib.part, lib.prism, lib.tube
    tube("rail", "包装_底座主纵梁", 40, 3540)
    tube("beam", "包装_宽机架横梁", 40, 960)
    tube("leg", "包装_机架立脚", 40, 585)
    tube("pillar", "包装_上部机架立柱", 40, 550)
    box("foot", "包装_不锈钢调平脚", 80, 15, 80)
    p("coupler", "包装_提升机可拆定位座", HARDWARE,
      ("沿两台机架接口的折线连接板", polygon(((3830, 1214), (3900, 1235), (4070, 1166),
                                              (4070, 1186), (3900, 1255), (3830, 1233))), -3, 3))
    box("wet_face", "包装_接料网带支架与侧挡", 532, 85, 5)
    mesh(lib)
    roller(lib, "wet_roll", "包装_接料网带滚筒", 24, 200, 234)
    belt(lib, "twin", "包装_差速理料带", 350, 21, 190, 2, PACK_COLOR)
    p("twin_roll", "包装_差速带滚轮", ROLLER, ("滚筒", circle(19), -95, 95),
      ("内短外长的滚轮轴", circle(7), -97, 127))
    belt(lib, "shuttle", "包装_横移分配短带", 280, 16, 68, 2, PACK_COLOR)
    roller(lib, "shuttle_roll", "包装_横移架滚轮", 14, 34, 46)
    p("wet_lip", "包装_接料带至理料带溜板", DROP_COLOR,
      ("小间隙过渡", polygon(((4624, 1333.2), (4657, 1321.3), (4657, 1322.2), (4624, 1335))), -198, 198))
    p("short_lip", "包装_理料带至横移带溜板", DROP_COLOR,
      ("单列到横移短带的舌板", polygon(((5023, 1319.8), (5053, 1315.1), (5053, 1316.0), (5023, 1320.7))), -34, 34))
    box("guide", "包装_差速宽到窄导向板", 365, 48, 4, POLYMER)
    box("gate", "包装_单根放行挡料门", 6, 39, 73, GUARD)
    box("gate_post", "包装_挡料门执行器", 35, 52, 82, DRIVE)
    box("shuttle_plate", "包装_横移分配座", 278, 12, 96)
    box("cross_track", "包装_横移线轨", 26, 15, 932)
    box("drive", "包装_减速机与驱动包络", 76, 48, 32, DRIVE)
    p("bearing", "包装_套装轴承座", STEEL, ("轴承座及通孔", rectangle(43, 48) + circle(7), -8, 8))
    p("weigh", "包装_整根胡萝卜V形称重槽", POLYMER,
      ("敞开两端的V形称重槽", polygon(((-33, 20), (-33, 15), (0, -3), (33, 15),
                                         (33, 20), (0, 2))), 0, 273))
    box("load", "包装_单槽独立称重传感器", 34, 21, 34, DRIVE)
    box("weigh_post", "包装_单槽称重连接座", 32, 15.2, 34, STEEL)
    box("meter_door", "包装_单槽投料闸门", 4, 43, 61, GUARD)
    box("meter_drive", "包装_单槽独立闸门驱动", 32, 28, 28, CONTROL)
    belt(lib, "combine", "包装_成组向中心汇料带", 390, 16, 267, 2, WET_COLOR)
    roller(lib, "combine_roll", "包装_汇料输送辊", 14, 134, 150)
    p("center", "包装_中心长轴导料槽", DROP_COLOR,
      ("导向底面", polygon(((5560, 1211), (6090, 954), (6090, 957), (5560, 1214))), -32, 32),
      ("回收口上游挡边", wall_span(5560, RECOVERY_START), -36, -31.8),
      ("回收口下游挡边", wall_span(RECOVERY_END, 6090), -36, -31.8),
      ("连续侧挡边", wall_span(5560, 6090), 31.8, 36))
    p("recovery_gate", "包装_生料回收升降侧门", POLYMER,
      ("回收口滑板", wall_span(RECOVERY_START + 0.5, RECOVERY_END - 0.5, -0.5, 36), -1.8, 1.8))
    p("recovery_pusher", "包装_组合失败生料推板", DROP_COLOR,
      ("顺导料槽坡度的拨料面", wall_span(RECOVERY_START + 2, RECOVERY_END - 2, -4, 20), -1.5, 1.5))
    collector(lib, "raw_recovery", "包装_未组合胡萝卜回收盒", 322, 154, 254, POLYMER)
    p("spout", "包装_可伸入袋口的导料筒", POLYMER,
      ("料筒横截面", rectangle(68, 78) + rectangle(61, 71), 0, 82))
    box("spout_slide", "包装_插袋导料筒执行器", 167, 29, 36, DRIVE)
    box("mag", "包装_230乘350预制袋仓底板", 374, 4, 250, STEEL)
    box("mag_wall", "包装_袋仓紧固导片", 374, 56, 4)
    box("sample_pouch", "包装_230乘350透气袋轮廓", 350, 2, 230, CLEAR)
    transparent(lib, "sample_pouch", 0.45)
    box("pick_rail", "包装_负压取袋横向导轨", 32, 26, 635, STEEL)
    box("pick_carriage", "包装_真空取袋移动座", 86, 26, 100, DRIVE)
    p("pick_cup", "包装_吸袋与开袋吸盘", CONTROL, ("吸盘外形", circle(12), 0, 16))
    box("gripper", "包装_撑袋夹爪", 23, 23, 59, GUARD)
    box("bag_cradle", "包装_装袋斜托板", 345, 5, 254)
    box("jaw", "包装_热封冷却压条", 16, 8, 244, BRUSHED)
    box("jaw_act", "包装_封口压条执行器", 60, 60, 49, DRIVE)
    box("p_guard", "包装_联锁透明护门", 432, 322, 4, CLEAR)
    transparent(lib, "p_guard", 0.57)
    box("door_switch", "包装_联锁护门检测", 19, 34, 18, GUARD)
    belt(lib, "bag_out", "包装_定位封口送袋带", 592, 19, 260, 2, PACK_COLOR)
    belt(lib, "check", "包装_成品复称短带", 312, 19, 260, 2, WET_COLOR)
    roller(lib, "bag_roll", "包装_出袋复称滚筒", 17, 130, 150)
    box("reject", "包装_复称不合格分流板", 89, 49, 8, GUARD)
    collector(lib, "reject_box", "包装_不合格袋收集盒", 352, 170, 287)
    collector(lib, "waterbox", "包装_独立滴水收集斗", 214, 83, 158)
    tray(lib, "pan", "包装_接料段滴水盘", 656, 234, 0.02, 0, 27, (535, 579))
    chute(lib, "pan_chute", "包装_湿区独立排水槽", 42, 44, 118)
    box("io", "一体_共用操作联锁柜", 220, 195, 115, CONTROL)
    p("estop", "一体_包装端急停按头", (0.76, 0.18, 0.14), ("红色按头", circle(15), 0, 9))


def place(m):
    put = m.put
    for z in (-500, 500):
        put("rail", f"包装底座纵梁 {z}", 5740, 620, z, ALONG_X)
        for x in (4090, 4810, 5520, 6120, 6880, 7380):
            put("foot", f"包装区调平地脚 {x} {z}", x, 7.5, z)
            put("leg", f"包装区支腿 {x} {z}", x, 307.5, z, ALONG_Y)
        for x in (4090, 4810, 5520, 6120, 6880):
            put("pillar", f"上机架立柱 {x} {z}", x, 915, z, ALONG_Y)
    for x in (4090, 4810, 5520, 6120, 6880, 7380):
        put("beam", f"包装区下横撑 {x}", x, 620, 0)
    for x in (4090, 4810, 5520):
        put("beam", f"湿区及称重支承横撑 {x}", x, 1170, 0)
    put("beam", "12槽称重模块承托梁", 5490, 1230.5, 0)
    for z in (-268, 268):
        put("coupler", f"提升机可拆连接板 {z}", 0, 0, z)
    put("wet", "400宽650长接料沥水带", 4014, 1309, 0)
    for x in (4014, 4612):
        put("wet_roll", f"沥水接料滚筒 {x}", x, 1309, 0)
        for z in (-223, 223):
            put("bearing", f"沥水接料轴承包络 {x} {z}", x, 1309, z)
    for z in (-204.5, 204.5):
        put("wet_face", f"沥水接料侧挡与机架 {z}", 4338, 1348.5, z)
    put("pan", "包装接料区独立滴水盘", 3994, 1218, 0, about_x(-atan(0.02)))
    put("pan_chute", "滴水盘独立排水槽", 4551, 1199.5, -236, about_x(-atan(44 / 118)))
    put("waterbox", "包装湿区滴水收集斗", 4551, 1064, -364, ALONG_Y)
    put("wet_lip", "接料与理料过渡滑板", 0, 0, 0)
    for z in (-98, 98):
        put("twin", f"独立差速理料带 {z}", 4662, 1300, z)
        for x in (4662, 5012):
            put("twin_roll", f"差速理料小辊 {x} {z}", x, 1300, z, TURN_AROUND if z < 0 else IDENTITY)
        put("drive", f"差速理料伺服 {z}", 5013, 1285, z + (143 if z > 0 else -143))
    for k in (-1, 1):
        guide_rotation = (0.89, 0, -k * 0.4559605246, 0, 1, 0, k * 0.4559605246, 0, 0.89)
        put("guide", f"差速至单列渐缩导向 {k}", 4823, 1347, k * 123, guide_rotation)
    put("gate", "单根放行挡料门", 5002, 1399, 0, fixed=False)
    put("gate_post", "单根挡料门气缸架", 5002, 1445, 0)
    put("short_lip", "单列至横移短带短滑套", 0, 0, 0)
    for x in (5080, 5318):
        put("cross_track", f"横移行程导轨 {x}", x, 1247.5, 0)
    put("shuttle_plate", "横移导轨分配底座", 5200, 1261, 0, fixed=False)
    put("shuttle", "逐根横移分配送料带", 5060, 1299, 0, fixed=False)
    for x in (5060, 5340):
        put("shuttle_roll", f"横移分配小滚筒 {x}", x, 1299, 0, fixed=False)
    put("drive", "横移进料带伺服驱动", 5308, 1300, -65, fixed=False)
    for i, z in enumerate(CELLS, 1):
        put("weigh", f"第{i:02}独立称重槽", 5362, 1309, z, compose(ALONG_X, about_z(-atan(36 / 273))))
        put("load", f"第{i:02}槽独立称重传感器", 5490, 1261, z)
        put("weigh_post", f"第{i:02}槽称重托架", 5490, 1279.1, z)
        put("meter_door", f"第{i:02}工位投料门", 5643, 1295, z, fixed=i not in (1, 6, 12))
        put("meter_drive", f"第{i:02}闸门执行器", 5662, 1344, z)
    for sign, turn in ((1, ALONG_X), (-1, compose(ALONG_X, TURN_AROUND))):
        put("combine", f"顺序释放至中心汇料带 {sign}", 5700, 1204, sign * 446, turn)
        for z in (446, 56):
            put("combine_roll", f"中心汇料滚筒 {sign} {z}", 5700, 1204, sign * z, turn)
    put("center", "湿料长轴汇料与落袋槽", 0, 0, 0)
    put("recovery_gate", "最早入槽原料回收升降门", 0, 0, -34, fixed=False)
    put("recovery_pusher", "最早入槽原料侧拨板", 0, 0, 29, fixed=False)
    put("raw_recovery", "生料回收盒", 5921, 815, -168, ALONG_Y)
    put("spout", "可伸入袋口充填导料筒", 6100, 977, 0, compose(ALONG_X, about_z(radians(-23))), fixed=False)
    put("spout_slide", "料筒伸缩执行器", 6134, 1035, 0)
    put("mag", "预制袋仓底板", 5900, 890, 352, fixed=False)
    for z in (229, 475):
        put("mag_wall", f"预制袋仓边界 {z}", 5900, 920, z, fixed=False)
    put("sample_pouch", "袋仓内230乘350预制袋", 5900, 894, 352, fixed=False)
    put("pick_rail", "取袋横向导轨", 6000, 1135, 245)
    put("pick_carriage", "真空取袋横移座", 6000, 1109, 352, fixed=False)
    for z in (304, 400):
        put("pick_cup", f"取袋吸盘 {z}", 6000, 1080, z, ALONG_Y, fixed=False)
    for z in (-65, 65):
        put("gripper", f"袋口撑袋夹爪 {z}", 6200, 925, z)
        put("pick_cup", f"开袋对拉吸盘 {z}", 6200, 951, z, ALONG_Y)
    put("bag_cradle", "防湿封口斜托板", 6327, 867, 0, about_z(radians(-9)))
    put("bag_out", "充填后的定位送袋带", 6510, 817, 0)
    put("check", "成品出料电子复称带", 7146, 817, 0)
    for x in (6510, 7102, 7146, 7458):
        put("bag_roll", f"出袋或复称小滚筒 {x}", x, 817, 0)
    for x, name in ((6680, "热封"), (6920, "冷却")):
        put("jaw", name + "下压条", x, 842, 0)
        put("jaw", name + "上压条", x, 893, 0, fixed=False)
        put("jaw_act", name + "压条驱动", x, 937, 0)
        for z in (-151, 151):
            put("p_guard", f"{name}联锁区罩板 {z}", x + (-96 if x == 6680 else 98), 1001, z)
            put("door_switch", f"{name}防护门检测 {z}", x, 1125, z * 1.085)
    put("load", "成品复称独立传感器", 7300, 776, 0)
    put("reject", "复称出料分流拨板", 7480, 862, 144, fixed=False)
    put("reject_box", "不合格袋收集", 7500, 652, -334, ALONG_Y)
    put("io", "整线共用控制柜", 6208, 1022, 577.5)
    put("estop", "包装操作侧急停按钮", 6208, 1060, 635)


def verify(m):
    def exercise(names, points):
        put_moving(m, names, points)

    exercise(("单根放行挡料门",), [((0, -57, 0), "单根挡料门关闭")])
    exercise(("横移导轨分配底座", "逐根横移分配送料带", "横移分配小滚筒 5060",
              "横移分配小滚筒 5340", "横移进料带伺服驱动"),
             [((0, 0, z), f"横移分配位置 {z}") for z in (-407, -185, 185, 407)])
    for i in (1, 6, 12):
        exercise((f"第{i:02}工位投料门",), [((0, 62, 0), f"第{i}称重槽门开启")])
    recovery = m.components["最早入槽原料回收升降门"]
    try:
        recovery.Transform2 = transform(m.math, (0, 54, -34))
        check_position(recovery, (0, 54, -34))
        exercise(("最早入槽原料侧拨板",), [((0, 0, -67), "组合失败的生料侧推回收")])
    finally:
        recovery.Transform2 = transform(m.math, (0, 0, -34))
    exercise(("可伸入袋口充填导料筒",), [((45, -16, 0), "导料筒插袋工作位")])
    exercise(("真空取袋横移座", "取袋吸盘 304", "取袋吸盘 400"), [((0, 0, -352), "取袋横移交袋位")])
    exercise(("取袋吸盘 304", "取袋吸盘 400"), [((0, -185, 0), "取袋吸盘下降至袋仓")])
    exercise(("预制袋仓底板", "预制袋仓边界 229", "预制袋仓边界 475", "袋仓内230乘350预制袋"),
             [((0, 0, 170), "袋仓维护中间位"), ((0, 0, 330), "袋仓向外抽出")])
    exercise(("热封上压条", "冷却上压条"), [((0, -43, 0), "热封与冷却压条闭合位")])
    exercise(("复称出料分流拨板",), [((0, 0, -310), "不合格袋侧推端位")])
    m.static.extend(item for item in m.components.values() if not item.IsFixed())
    m.fix_static()
    assert_no_interference(m, "包装机构复位")
    print("包装机检查了单根挡料、横移、称重槽门、吸袋、充填和封口的指定装配位置。", flush=True)
