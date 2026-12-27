"""用 SOLIDWORKS 2024 COM API 生成和验证蔬菜平带输送机。"""

import argparse
import asyncio
from math import cos, isclose, pi, sin, sqrt
from pathlib import Path

import pythoncom
import pywintypes
from win32com.client import VARIANT

from build_bearing_6204 import IID_BODY, IID_PART_DOC, IID_SURFACE, require
from sw_mcp_server import (
    IID_FEATURE,
    IID_FEATURE_MANAGER,
    IID_MODEL_DOC,
    IID_MODEL_EXTENSION,
    IID_SKETCH_MANAGER,
    SWError,
    _wrap,
    worker,
)


ASSEMBLY = "{83A33D35-27C5-11CE-BFD4-00400513BB57}"
COMPONENT = "{655D6F2A-5441-45D1-8CBA-D35FB26988E4}"
MATH = "{F7D97F80-162E-11D4-AEAB-00C04FA0AC51}"
FACE = "{4A8BA4D8-DA25-4B75-8E2D-4922B74D81ED}"
CONFIG = "{83A33D98-27C5-11CE-BFD4-00400513BB57}"
COINCIDENT = "{503A86BF-A37D-4A55-B8EC-ED180851AE29}"
CONCENTRIC = "{D9E1EBDD-2E8B-424F-9401-0A3C8ED7FAAD}"
DISTANCE = "{943EED8D-E13B-4459-BD59-EBCC3F60B915}"
LOCK = "{5129B8FE-36E6-457B-AF59-FB56D304DE1E}"
INTERFERENCE_MANAGER = "{EAE282BD-588A-4C1B-AD99-5FE6081C4585}"
INTERFERENCE = "{F04EC279-EDF3-4A8E-BF87-E3237CBCCD8C}"
DISPLAY_DIMENSION = "{83A33DA1-27C5-11CE-BFD4-00400513BB57}"
DIMENSION = "{83A33D3A-27C5-11CE-BFD4-00400513BB57}"
WORKING = "工作配置"
TAKEUP_CHECK = "张紧检查"

LENGTH = 1500
BELT_WIDTH = 400
BELT_HEIGHT = 800
BELT_THICKNESS = 3
DRUM_RADIUS = 50
DRUM_Y = BELT_HEIGHT - DRUM_RADIUS - BELT_THICKNESS
TRAVEL = 15

STEEL = (0.63, 0.68, 0.71)
BRUSHED = (0.77, 0.80, 0.81)
ROLLER = (0.43, 0.49, 0.53)
HARDWARE = (0.32, 0.37, 0.42)
BELT = (0.13, 0.46, 0.68)
GUARD = (0.94, 0.66, 0.19)
DRIVE = (0.23, 0.36, 0.40)
POLYMER = (0.86, 0.88, 0.83)

IDENTITY = (1, 0, 0, 0, 1, 0, 0, 0, 1)
# SOLIDWORKS 用行向量，矩阵的三行分别是零件的 X、Y、Z 轴在总装中的方向。
ALONG_X = (0, 0, -1, 0, 1, 0, 1, 0, 0)
ALONG_Y = (1, 0, 0, 0, 0, -1, 0, 1, 0)
TURN_AROUND = (-1, 0, 0, 0, 1, 0, 0, 0, -1)


def interface(obj, iid):
    dispatch = obj._oleobj_.QueryInterface(pywintypes.IID(iid), pythoncom.IID_IDispatch)
    return _wrap(dispatch, iid)


def as_point(point):
    return point[0] / 1000, point[1] / 1000, 0.0


def rectangle(width, height, x=0, y=0):
    a, b = width / 2, height / 2
    return polygon(((x - a, y - b), (x + a, y - b), (x + a, y + b), (x - a, y + b)))


def polygon(points):
    points = tuple(points)
    return list(zip(points, points[1:] + points[:1]))


def circle(radius, x=0, y=0):
    return [((x, y), radius)]


def flat_loop(radius):
    return [((0, radius), (LENGTH, radius)),
            ((LENGTH, radius), (LENGTH, -radius), (LENGTH + radius, 0)),
            ((LENGTH, -radius), (0, -radius)),
            ((0, -radius), (0, radius), (-radius, 0))]


def quadrant(inside, outside):
    return [((outside, 0), (0, -outside), (outside / sqrt(2), -outside / sqrt(2))),
            ((0, -outside), (0, -inside)),
            ((0, -inside), (inside, 0), (inside / sqrt(2), -inside / sqrt(2))),
            ((inside, 0), (outside, 0))]


def hexagon(radius):
    return polygon((radius * cos(step * pi / 3), radius * sin(step * pi / 3)) for step in range(6))


def transfer_lip():
    # 唇板保留带面齐平的上表面，减薄靠近滚筒的下边缘以避开滚筒包络。
    return polygon(((25.5, -1.5), (55.5, -1.5), (69.5, 0.6), (69.5, 1.5), (25.5, 1.5)))


def reference_planes(doc):
    planes = []
    feature = doc.FirstFeature()
    while feature is not None and len(planes) < 3:
        feature = _wrap(feature, IID_FEATURE)
        if feature.GetTypeName2() == "RefPlane":
            planes.append(feature)
        feature = feature.GetNextFeature()
    require(len(planes) == 3, "模板缺少三个基准面。")
    return planes


def extrude(doc, plane, name, profile, start, end):
    doc.ClearSelection2(True)
    require(plane.Select2(False, 0), f"无法选择{name}的草图基准面。")
    sm = _wrap(doc.SketchManager, IID_SKETCH_MANAGER)
    sm.InsertSketch(True)
    require(sm.ActiveSketch, f"无法进入{name}的草图。")
    try:
        sm.AddToDB = True
        for segment in profile:
            if isinstance(segment[1], (int, float)):
                entity = sm.CreateCircleByRadius(*as_point(segment[0]), segment[1] / 1000)
            elif len(segment) == 2:
                entity = sm.CreateLine(*as_point(segment[0]), *as_point(segment[1]))
            else:
                entity = sm.Create3PointArc(*(value for point in segment for value in as_point(point)))
            require(entity, f"无法绘制{name}的截面。")
    finally:
        sm.AddToDB = False
        sm.InsertSketch(True)
    doc.ClearSelection2(True)
    sketch = _wrap(doc.FeatureByPositionReverse(0), IID_FEATURE)
    sketch.Name = f"{name}截面"
    require(sketch.Select2(False, 0), f"无法选择{name}的截面。")
    manager = _wrap(doc.FeatureManager, IID_FEATURE_MANAGER)
    feature = manager.FeatureExtrusion3(
        True, False, False, 0, 0, (end - start) / 1000, 0.0,
        False, False, False, False, 0.0, 0.0, False, False, False, False,
        True, True, True, 3 if start else 0, abs(start) / 1000, start < 0,
    )
    feature = _wrap(require(feature, f"无法拉伸{name}。"), IID_FEATURE)
    feature.Name = name
    doc.ClearSelection2(True)


def solids(doc):
    return [_wrap(item, IID_BODY) for item in interface(doc, IID_PART_DOC).GetBodies2(0, False) or ()]


def save(doc, file, *, overwrite=False):
    require(overwrite or not file.exists(), f"目标文件已存在：{file}")
    extension = _wrap(doc.Extension, IID_MODEL_EXTENSION)
    ok, errors, warnings = extension.SaveAs(str(file), 0, 1, None, 0, 0)
    require(ok and not errors and file.is_file(), f"保存 {file.name} 失败，错误 {errors}，警告 {warnings}。")


def close_own(sw, doc):
    sw.CloseDoc(doc.GetTitle())


def set_appearance(doc, color):
    values = (*color, 0.28, 0.78, 0.38, 0.32, 0.0, 0.0)
    doc.MaterialPropertyValues = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, values)
    actual = doc.MaterialPropertyValues
    require(all(isclose(a, b, abs_tol=0.004) for a, b in zip(actual[:3], color)) and not actual[7],
            f"{doc.GetTitle()}的外观未正确写入。")


class PartLibrary:
    def __init__(self, sw, folder, template, reuse, *, overwrite=False):
        self.sw = sw
        self.folder = folder
        self.template = template
        self.reuse = reuse
        self.overwrite = overwrite
        self.parts = {}

    def part(self, key, name, color, *features):
        path = self.folder / f"{name}.SLDPRT"
        self.parts[key] = path
        if self.reuse and path.is_file():
            return
        require(not self.sw.GetOpenDocumentByName(path.name), f"请先处理已打开的同名零件：{path.name}")
        doc = _wrap(require(self.sw.NewDocument(self.template, 0, 0, 0), f"无法创建{name}。"), IID_MODEL_DOC)
        try:
            plane = reference_planes(doc)[0]
            for label, profile, start, end in features:
                extrude(doc, plane, label, profile, start, end)
            require(doc.ForceRebuild3(False), f"{name}重建失败。")
            require(len(solids(doc)) == 1, f"{name}未合并为单一实体。")
            set_appearance(doc, color)
            doc.ShowNamedView2("", 7)
            doc.ViewZoomtofit2()
            save(doc, path, overwrite=self.overwrite)
        finally:
            close_own(self.sw, doc)

    def prism(self, key, name, width, height, depth, color=STEEL):
        self.part(key, name, color, ("外形", rectangle(width, height), -depth / 2, depth / 2))

    def tube(self, key, name, size, length):
        section = rectangle(size, size) + rectangle(size - 4, size - 4)
        self.part(key, name, STEEL, ("方管截面", section, -length / 2, length / 2))


def make_parts(library):
    part, prism, tube = library.part, library.prism, library.tube
    tube("rail", "机架纵梁", 40, 1740)
    tube("cross", "机架横撑", 40, 450)
    tube("leg", "机架支腿", 40, 575)
    tube("brace", "下部纵撑", 40, 1050)
    part("foot", "可调地脚", HARDWARE, ("圆底盘", circle(38), 0, 9),
         ("地脚调节六方", hexagon(19), 9, 20), ("伸入支腿的调节杆", circle(12), 20, 55))

    part("belt", "闭环输送带", BELT, ("平带闭环截面", flat_loop(53) + flat_loop(50), -200, 200))
    part("head", "主动滚筒与输出轴", ROLLER, ("包胶滚筒", circle(50), -220, 220),
         ("滚筒轴与两侧轴颈", circle(10), -284, 355))
    part("tail", "从动滚筒与轴", ROLLER, ("从动滚筒", circle(50), -220, 220),
         ("滚筒轴与两侧轴颈", circle(10), -284, 284))
    part("return", "回程托辊", ROLLER, ("托辊筒体", circle(25), -218, 218),
         ("托辊芯轴", circle(8), -246, 246))
    part("return_mount", "回程托辊支座", STEEL,
         ("开孔支座", rectangle(48, 55, y=-6.5) + circle(8), -10, 10))

    part("bearing", "6204 轴承简化件", HARDWARE, ("20×47×14 轴承包络", circle(23.5) + circle(10), -7, 7))
    part("retainer", "轴承挡圈", BRUSHED, ("挡圈", circle(23.5) + circle(11), -2, 2))
    part("head_case", "主动端轴承座", STEEL, ("轴承座与通孔", rectangle(84, 76) + circle(23.5), -11, 11))
    prism("head_post", "主动端轴承安装座", 76, 74, 22)
    part("slide", "从动端张紧滑块", BRUSHED, ("导向面与轴承孔", rectangle(84, 76) + circle(23.5), -11, 11))
    prism("tail_post", "从动端下导轨支座", 104, 65, 22)
    prism("track", "从动端滑块导轨", 140, 9, 22, HARDWARE)
    part("anchor", "张紧螺杆固定座", STEEL,
         ("螺杆通孔与固定座", rectangle(22, 94) + circle(5.5), -9, 9))
    part("screw", "张紧调节螺杆", BRUSHED, ("调节杆", circle(5), -45, 45),
         ("外六角调节头", hexagon(9), -53, -45))
    part("lock_nut", "张紧锁紧螺母", HARDWARE, ("螺母", hexagon(9) + circle(5), -3.5, 3.5))

    prism("deck", "输送带承托板", 1376, 3, 400, BRUSHED)
    prism("deck_beam", "托板横梁", 24, 12, 490)
    prism("deck_post", "托板支撑立柱", 24, 147, 20)
    prism("guide", "侧向导料板", 1280, 46, 4, POLYMER)
    prism("guide_post", "导料板安装柱", 20, 34, 10)
    prism("guide_tab", "导料板安装连接片", 20, 16, 4)
    part("transfer", "进出料过渡板", BRUSHED, ("外形", rectangle(51, 3), -204, 204),
         ("薄边过渡唇板", transfer_lip(), -204, 204))
    prism("transfer_post", "过渡板支承柱", 20, 158, 18)
    prism("transfer_arm", "过渡板支承角码", 21, 4, 36)

    part("end_guard", "端部夹点弧形护罩", GUARD, ("带端包覆弧", quadrant(62, 65), -224, 224))
    prism("end_tab", "防护罩连接板", 27, 3, 23, GUARD)
    part("shaft_guard", "驱动轴过渡护罩", GUARD, ("轴护套", circle(26) + circle(23), -9, 9))
    gearbox_holes = sum((circle(4, x, y) for x in (-46, 46) for y in (-35, 35)), [])
    part("gearbox", "空心轴减速箱外形", DRIVE,
         ("带输出孔和安装孔的箱体", rectangle(144, 104) + circle(10) + gearbox_holes, -38, 38))
    part("motor", "减速电机外形", DRIVE, ("电机法兰", circle(46), 0, 13),
         ("电机定子壳", circle(41), 13, 146), ("后端罩", circle(38), 146, 157))
    saddle_y = sqrt(41**2 - 20**2)
    saddle = [((-20, saddle_y), (-20, 63)), ((-20, 63), (20, 63)),
              ((20, 63), (20, saddle_y)), ((20, saddle_y), (-20, saddle_y), (0, 41))]
    part("motor_cover", "电机接线盒", HARDWARE, ("弧面底座与接线盒", saddle, -37, 37))
    prism("torque_arm", "减速箱扭力臂", 42, 8, 84, HARDWARE)
    prism("torque_post", "扭力臂机架支座", 42, 52, 20)
    part("case_bolt", "减速箱安装螺栓", HARDWARE, ("螺杆", circle(4), -18, 0),
         ("六角头", hexagon(7.5), 0, 5))


def transform(math, position, rotation=IDENTITY):
    values = (*rotation, *(value / 1000 for value in position), 1, 0, 0, 0)
    return require(math.CreateTransform(VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, values)), "无法创建装配变换。")


class Conveyor:
    def __init__(self, sw, doc, paths):
        self.sw = sw
        self.doc = doc
        self.api = interface(doc, ASSEMBLY)
        self.math = _wrap(sw.GetMathUtility(), MATH)
        self.paths = paths
        self.loaded = {}
        self.components = {}
        self.component_ids = {}
        self.static = []

    def load(self):
        # 预载零件只需模型数据。逐个创建图形窗口会耗尽大型装配会话的 GDI 资源。
        self.sw.DocumentVisible(False, 1)
        try:
            for key, path in self.paths.items():
                require(not self.sw.GetOpenDocumentByName(str(path)), f"零件已经打开，请先关闭：{path.name}")
                model, errors, _ = self.sw.OpenDoc6(str(path), 1, 1, "", 0, 0)
                loaded = _wrap(require(model and not errors and model, f"加载{key}失败，错误 {errors}。"), IID_MODEL_DOC)
                require(Path(loaded.GetPathName()).resolve() == path.resolve(), f"{key} 已打开同名异路径模型。")
                self.loaded[key] = loaded
        finally:
            self.sw.DocumentVisible(True, 1)
        active, errors = self.sw.ActivateDoc3(self.doc.GetTitle(), False, 0, 0)
        require(active and not errors, f"无法激活新装配体，错误 {errors}。")

    def close_loaded(self):
        for key in self.loaded:
            opened = self.sw.GetOpenDocumentByName(str(self.paths[key]))
            if opened:
                model = _wrap(opened, IID_MODEL_DOC)
                if Path(model.GetPathName()).resolve() == self.paths[key].resolve():
                    close_own(self.sw, model)

    def put(self, key, label, x, y, z, rotation=IDENTITY, fixed=True):
        component = _wrap(require(self.api.AddComponent5(str(self.paths[key]), 0, "", False, "", 0, 0, 0),
                                  f"无法插入{label}。"), COMPONENT)
        self.doc.ClearSelection2(True)
        if component.IsFixed():
            require(component.Select4(False, None, False), f"无法选择{label}。")
            self.api.UnfixComponent()
            self.doc.ClearSelection2(True)
        require(not component.IsFixed(), f"{label}仍处于固定状态。")
        component.Transform2 = transform(self.math, (x, y, z), rotation)
        actual = component.Transform2.ArrayData[9:12]
        require(all(isclose(a * 1000, b, abs_tol=0.001) for a, b in zip(actual, (x, y, z))),
                f"{label}的初始位置错误：{actual}。")
        require(component.Select4(False, None, False), f"无法选择组件{label}。")
        component.Name2 = label
        self.doc.ClearSelection2(True)
        require(component.Name2.rsplit("-", 1)[0] == label, f"无法设置组件名称{label}。")
        self.components[label] = component
        self.component_ids[label] = component.GetID()
        if fixed:
            self.static.append(component)
        return component

    def fix_static(self):
        self.doc.ClearSelection2(True)
        for index, component in enumerate(self.static):
            require(component.Select4(bool(index), None, False), f"无法选择{component.Name2}。")
        self.api.FixComponent()
        self.doc.ClearSelection2(True)
        require(all(item.IsFixed() for item in self.static), "有静态组件未固定。")

    def activate(self, name):
        activate_configuration(self.doc, name)
        wrappers = [_wrap(obj, COMPONENT) for obj in self.api.GetComponents(True)]
        by_id = {component.GetID(): component for component in wrappers}
        for label, identifier in self.component_ids.items():
            self.components[label] = require(by_id.get(identifier), f"配置{name}缺少组件{label}。")

    def mate(self, label, kind, iid, first, second, **parameters):
        self.doc.ClearSelection2(True)
        data = _wrap(require(self.api.CreateMateData(kind), f"无法初始化{label}。"), iid)
        data.EntitiesToMate = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, (first, second))
        for parameter, value in parameters.items():
            setattr(data, parameter, value)
        feature = _wrap(require(self.api.CreateMate(data), f"无法创建{label}。"), IID_FEATURE)
        feature.Name = label
        code, warning = feature.GetErrorCode2()
        require(not code, f"{label}的 SOLIDWORKS 状态码为 {code}，警告 {warning}。")
        return feature

    def coincide(self, label, first, second, opposed=False):
        return self.mate(label, 0, COINCIDENT, first, second, MateAlignment=int(opposed))


def component_plane(component, index):
    model = _wrap(component.GetModelDoc2(), IID_MODEL_DOC)
    name = reference_planes(model)[index].Name
    feature = _wrap(require(component.FeatureByName(name), f"{component.Name2}缺少基准面 {name}。"), IID_FEATURE)
    return feature.GetSpecificFeature2()


def component_face(component, criterion):
    model = _wrap(component.GetModelDoc2(), IID_MODEL_DOC)
    for body in solids(model):
        for item in body.GetFaces():
            face = _wrap(item, FACE)
            surface = _wrap(face.GetSurface(), IID_SURFACE)
            if criterion(face, surface):
                return require(component.GetCorrespondingEntity(face), f"无法引用{component.Name2}的配合面。")
    raise SWError(f"{component.Name2}缺少要求的配合面。")


def bore(component, radius):
    return component_face(component, lambda _, surf: surf.IsCylinder()
                          and isclose(surf.CylinderParams[-1] * 1000, radius, abs_tol=0.001))


def flat_face(component, axis, offset):
    def matches(face, surf):
        if not surf.IsPlane():
            return False
        box = face.GetBox()
        return all(isclose(box[index] * 1000, offset, abs_tol=0.005) for index in (axis, axis + 3))

    return component_face(component, matches)


def place_components(machine):
    add = machine.put
    add("belt", "闭环输送带", 0, DRUM_Y, 0)
    add("deck", "上带承托板", 750, 795.5, 0)
    add("cross", "驱动侧机架横撑", 1295, 615, 0)
    add("cross", "机架中部横撑", 750, 615, 0)
    add("cross", "进料侧机架横撑", 205, 615, 0)
    for x in (205, 1295):
        add("cross", f"下部横撑 {x}", x, 250, 0)
    for x in (220, 750, 1280):
        add("deck_beam", f"托板横梁 {x}", x, 788, 0)
    add("transfer", "进料过渡板", -98.5, 798.5, 0)
    add("transfer", "出料过渡板", 1582.5, 798.5, 0, TURN_AROUND)
    add("head", "出料端主动滚筒", LENGTH, DRUM_Y, 0, fixed=False)
    add("tail", "进料端从动滚筒", 0, DRUM_Y, 0, fixed=False)
    for x in (450, 1050):
        add("return", f"回程托辊 {x}", x, 669, 0, fixed=False)
    add("end_guard", "出料端夹点护罩", LENGTH, DRUM_Y, 0)
    add("end_guard", "进料端夹点护罩", 0, DRUM_Y, 0, TURN_AROUND, fixed=False)

    for side, suffix in ((-1, "左"), (1, "右")):
        add("rail", f"{suffix}侧机架纵梁", 750, 615, side * 245, ALONG_X)
        add("brace", f"{suffix}侧下部纵撑", 750, 250, side * 245, ALONG_X)
        for x in (205, 1295):
            add("leg", f"{suffix}侧支腿 {x}", x, 307.5, side * 245, ALONG_Y)
            add("foot", f"{suffix}侧可调地脚 {x}", x, 0, side * 245, ALONG_Y)
        for x in (220, 750, 1280):
            add("deck_post", f"{suffix}侧托板立柱 {x}", x, 708.5, side * 235)
            add("guide_post", f"{suffix}侧导料柱 {x}", x, 811, side * 216)
            add("guide_tab", f"{suffix}侧导料连接片 {x}", x, 818, side * 209)
        add("guide", f"{suffix}侧导料板", 750, 825, side * 205)
        for x, label in ((-105, "进料"), (1589, "出料")):
            add("transfer_post", f"{label}{suffix}侧过渡板立柱", x, 714, side * 215)
            add("transfer_arm", f"{label}{suffix}侧过渡板角码", x, 795, side * 213)

        add("head_post", f"主动端{suffix}轴承安装座", LENGTH, 672, side * 258)
        add("head_case", f"主动端{suffix}轴承座", LENGTH, DRUM_Y, side * 258)
        add("tail_post", f"从动端{suffix}下导轨支座", 0, 667.5, side * 258)
        add("track", f"从动端{suffix}下导轨", 0, 704.5, side * 258)
        add("track", f"从动端{suffix}上导轨", 0, 789.5, side * 258)
        add("anchor", f"从动端{suffix}调节螺杆固定座", -79, DRUM_Y, side * 258, ALONG_X)
        add("slide", f"从动端{suffix}轴承滑块", 0, DRUM_Y, side * 258, fixed=False)
        add("screw", f"从动端{suffix}张紧螺杆", -87, DRUM_Y, side * 258, ALONG_X, fixed=False)
        add("lock_nut", f"从动端{suffix}外锁紧螺母", -91.5, DRUM_Y, side * 258, ALONG_X)
        add("lock_nut", f"从动端{suffix}内锁紧螺母", -66.5, DRUM_Y, side * 258, ALONG_X)

        for x, label, fixed in ((LENGTH, "主动端", True), (0, "从动端", False)):
            add("bearing", f"{label}{suffix}轴承", x, DRUM_Y, side * 258, fixed=fixed)
            for offset, ring in ((-9, "内"), (9, "外")):
                add("retainer", f"{label}{suffix}轴承{ring}挡圈", x, DRUM_Y, side * (258 + offset), fixed=fixed)
            add("end_tab", f"{label}{suffix}护罩连接板", x + (51 if fixed else -51), 746, side * 235.5,
                fixed=fixed)
        for x in (450, 1050):
            add("return_mount", f"{suffix}侧托辊支座 {x}", x, 669, side * 236)

    add("shaft_guard", "驱动轴过渡护罩", LENGTH, DRUM_Y, 280)
    add("gearbox", "侧装空心轴减速箱", LENGTH, DRUM_Y, 327)
    add("motor", "电机与法兰", 1528, DRUM_Y, 365)
    add("motor_cover", "电机接线盒", 1528, DRUM_Y, 442)
    add("torque_arm", "驱动组件扭力臂", 1430, 691, 287)
    add("torque_post", "扭力臂机架安装座", 1430, 661, 255)
    for x in (1454, 1546):
        for y in (712, 782):
            add("case_bolt", f"减速箱连接螺栓 {x} {y}", x, y, 289, TURN_AROUND)


def create_mates(machine):
    doc, c = machine.doc, machine.components
    active = _wrap(doc.GetActiveConfiguration(), CONFIG)
    active.Name = WORKING
    assembly_front, _, _ = reference_planes(doc)

    for label, roll, holder, radius in (
        ("主动滚筒", "出料端主动滚筒", "主动端右轴承", 10),
        ("从动滚筒", "进料端从动滚筒", "从动端右轴承", 10),
        ("前回程托辊", "回程托辊 450", "右侧托辊支座 450", 8),
        ("后回程托辊", "回程托辊 1050", "右侧托辊支座 1050", 8),
    ):
        machine.mate(f"{label}轴颈同心", 1, CONCENTRIC, bore(c[roll], radius), bore(c[holder], radius),
                     LockRotation=False, MateAlignment=0)
        machine.coincide(f"{label}轴向定位", component_plane(c[roll], 0), assembly_front.GetSpecificFeature2())

    for direction, side in ((-1, "左"), (1, "右")):
        slider = c[f"从动端{side}轴承滑块"]
        track = c[f"从动端{side}下导轨"]
        machine.coincide(f"{side}滑块下导向", flat_face(slider, 1, -38), flat_face(track, 1, 4.5), True)
        machine.coincide(f"{side}滑块侧导向", flat_face(slider, 2, direction * 11),
                         flat_face(track, 2, direction * 11))
        for label in (f"从动端{side}轴承", f"从动端{side}轴承内挡圈", f"从动端{side}轴承外挡圈",
                      f"从动端{side}张紧螺杆", f"从动端{side}护罩连接板"):
            machine.mate(f"{label}随滑块", 16, LOCK, slider, c[label])

    master, slave = c["从动端右轴承滑块"], c["从动端左轴承滑块"]
    master_end = flat_face(master, 0, 42)
    machine.coincide("双侧滑块同步", master_end, flat_face(slave, 0, 42))
    machine.mate("尾部弧罩随滑块", 16, LOCK, master, c["进料端夹点护罩"])

    # 左侧固定座的局部端面经旋转后落在装配 X=-70 mm。
    anchor = flat_face(c["从动端右调节螺杆固定座"], 2, 9)
    gap = 70 + 42
    limit = machine.mate("尾部张紧行程 30 mm", 5, DISTANCE, master_end, anchor,
                         MateAlignment=0, FlipDimension=True, Distance=gap / 1000,
                         MinimumDistance=(gap - TRAVEL) / 1000, MaximumDistance=(gap + TRAVEL) / 1000)
    limits = _wrap(limit.GetDefinition(), DISTANCE)
    require(limits.IsAdvancedMate and isclose((limits.MaximumDistance - limits.MinimumDistance) * 1000, 30),
            "张紧配合未保留 30 mm 限距行程。")

    require(doc.AddConfiguration3(TAKEUP_CHECK, "抑制皮带，检查两侧张紧滑块同步位移", "", 128), "无法创建张紧检查配置。")
    machine.activate(TAKEUP_CHECK)
    require(c["闭环输送带"].SetSuppression2(0) == 2, "无法在检查配置抑制输送带。")
    machine.activate(WORKING)
    require(c["闭环输送带"].GetSuppression2() == 2, "工作配置中的输送带未解析。")
    require(limit.SetSuppression2(0, 1, None), "无法在工作配置抑制限距配合。")
    master_end = flat_face(c["从动端右轴承滑块"], 0, 42)
    anchor = flat_face(c["从动端右调节螺杆固定座"], 2, 9)
    nominal = machine.mate("尾部工作位置", 5, DISTANCE, master_end, anchor,
                           MateAlignment=0, FlipDimension=True, Distance=gap / 1000)
    machine.activate(TAKEUP_CHECK)
    nominal = _wrap(require(machine.api.FeatureByName(nominal.Name), "无法读取尾部工作位置配合。"), IID_FEATURE)
    require(nominal.SetSuppression2(0, 1, None), "无法在检查配置解除尾部工作位置配合。")
    check_mate_states(machine.api, checking=True)
    check_rebuild(doc)
    machine.activate(WORKING)
    check_mate_states(machine.api, checking=False)


def check_mate_states(api, checking):
    for name, expected in (("尾部工作位置", checking), ("尾部张紧行程 30 mm", not checking)):
        mate = _wrap(require(api.FeatureByName(name), f"无法读取配合{name}。"), IID_FEATURE)
        require(mate.IsSuppressed2(1, None) == (expected,), f"配合{name}的配置抑制状态有误。")


def interference(machine):
    manager = _wrap(machine.api.InterferenceDetectionManager, INTERFERENCE_MANAGER)
    manager.TreatCoincidenceAsInterference = False
    manager.TreatSubAssembliesAsComponents = False
    manager.IncludeMultibodyPartInterferences = False
    manager.IgnoreHiddenBodies = False
    try:
        findings = []
        for item in manager.GetInterferences() or ():
            issue = _wrap(item, INTERFERENCE)
            names = [_wrap(component, COMPONENT).Name2 for component in issue.Components]
            if issue.Volume * 1e9 > 0.002:
                findings.append((names, round(issue.Volume * 1e9, 4)))
        return findings
    finally:
        manager.Done()


def position(component):
    return tuple(value * 1000 for value in component.Transform2.ArrayData[9:12])


def activate_configuration(doc, name):
    if _wrap(doc.GetActiveConfiguration(), CONFIG).Name != name:
        doc.ShowConfiguration2(name)
    actual = _wrap(doc.GetActiveConfiguration(), CONFIG).Name
    require(actual == name, f"无法激活配置{name}，当前为{actual}。")


def check_position(component, expected):
    measured = position(component)
    require(all(isclose(a, b, abs_tol=0.02) for a, b in zip(measured, expected)),
            f"{component.Name2} 应位于 {expected} mm，实测 {measured} mm。")


def check_rebuild(doc):
    require(doc.ForceRebuild3(False), f"配置 {doc.GetActiveConfiguration().Name} 重建失败。")
    feature = doc.FirstFeature()
    while feature is not None:
        feature = _wrap(feature, IID_FEATURE)
        if feature.GetTypeName2() == "MateGroup":
            mate = feature.GetFirstSubFeature()
            while mate is not None:
                mate = _wrap(mate, IID_FEATURE)
                code, warning = mate.GetErrorCode2()
                require(not code, f"配合 {mate.Name} 出错，状态 {code}，警告 {warning}。")
                mate = mate.GetNextSubFeature()
        feature = feature.GetNextFeature()


def validate_motion(machine):
    c, doc = machine.components, machine.doc
    machine.activate(WORKING)
    check_rebuild(doc)
    belt, head, tail = (c[label] for label in ("闭环输送带", "出料端主动滚筒", "进料端从动滚筒"))
    check_position(head, (LENGTH, DRUM_Y, 0))
    check_position(tail, (0, DRUM_Y, 0))
    require(belt.GetSuppression2() == 2, "工作配置未完整显示输送带。")

    belt_body = solids(_wrap(belt.GetModelDoc2(), IID_MODEL_DOC))[0]
    top_ok, _, y_top, _ = belt_body.GetExtremePoint(0, 1, 0)
    side1_ok, *left = belt_body.GetExtremePoint(0, 0, -1)
    side2_ok, *right = belt_body.GetExtremePoint(0, 0, 1)
    require(top_ok and side1_ok and side2_ok, "无法读取输送带尺寸。")
    height = y_top * 1000 + position(belt)[1]
    width = (right[2] - left[2]) * 1000
    require(isclose(height, BELT_HEIGHT, abs_tol=0.001) and isclose(width, BELT_WIDTH, abs_tol=0.001),
            f"输送带高度或带宽有误：{height}、{width} mm。")

    angle = pi / 12
    turn = (cos(angle), sin(angle), 0, -sin(angle), cos(angle), 0, 0, 0, 1)
    for item in (head, tail, c["回程托辊 450"], c["回程托辊 1050"]):
        center = position(item)
        require(item.SetTransformAndSolve3(transform(machine.math, center, turn), True), f"{item.Name2}无法转动。")
        check_position(item, center)
        require(isclose(item.Transform2.ArrayData[1], sin(angle), abs_tol=1e-5), f"{item.Name2}的旋转量有误。")
        require(item.SetTransformAndSolve3(transform(machine.math, center), True), f"{item.Name2}无法回到初始位置。")

    normal_issues = interference(machine)
    require(not normal_issues, f"工作位置发现实体穿透（mm³）：{normal_issues}")
    machine.activate(TAKEUP_CHECK)
    check_rebuild(doc)
    require(c["闭环输送带"].GetSuppression2() == 0, "张紧检查配置的输送带仍显示。")
    master = c["从动端右轴承滑块"]
    tail = c["进料端从动滚筒"]
    limit = _wrap(require(machine.api.FeatureByName("尾部张紧行程 30 mm"), "无法读取张紧限距配合。"), IID_FEATURE)
    limits = _wrap(limit.GetDefinition(), DISTANCE)
    low, high = limits.MinimumDistance, limits.MaximumDistance
    nominal = (low + high) / 2
    # 用临时驱动尺寸求解两个限位，保留交付文件中的自由限距配合。
    require(limit.SetSuppression2(0, 1, None), "无法为端点校核暂时抑制限距。")
    anchor = flat_face(c["从动端右调节螺杆固定座"], 2, 9)
    driving = machine.mate("端点校核临时驱动", 5, DISTANCE, flat_face(master, 0, 42), anchor,
                           MateAlignment=0, FlipDimension=True, Distance=nominal)
    displayed = _wrap(driving.GetFirstDisplayDimension(), DISPLAY_DIMENSION)
    dimension = _wrap(displayed.GetDimension2(0), DIMENSION)
    for x in (-TRAVEL, TRAVEL, 0):
        require(dimension.SetSystemValue3(nominal + x / 1000, 1, None) == 0, f"无法设定张紧位置 {x} mm。")
        check_rebuild(doc)
        check_position(master, (x, DRUM_Y, 258))
        check_position(c["从动端左轴承滑块"], (x, DRUM_Y, -258))
        check_position(tail, (x, DRUM_Y, 0))
        check_position(c["进料端夹点护罩"], (x, DRUM_Y, 0))
        if x:
            issues = interference(machine)
            require(not issues, f"张紧位置 {x} mm 发现实体穿透（mm³）：{issues}")
    print("四根滚筒/托辊可旋转，滑块在 -15/0/+15 mm 同步位移，工作位和端点未检出超过 0.002 mm³ 的干涉。", flush=True)


def verify_saved(sw, target, parts, expected_components, expected_parts):
    doc, errors, warnings = sw.OpenDoc6(str(target), 2, 65, WORKING, 0, 0)
    doc = _wrap(require(doc and not errors and doc, f"重新打开总装失败，错误 {errors}，警告 {warnings}。"), IID_MODEL_DOC)
    api = interface(doc, ASSEMBLY)
    components = [_wrap(item, COMPONENT) for item in api.GetComponents(True) or ()]
    refs = {Path(item.GetPathName()).resolve() for item in components}
    require(len(components) == expected_components and refs == expected_parts, "总装重开后的组件或零件清单有误。")
    require(all(path.is_file() and path.is_relative_to(parts) for path in refs), "有零件引用指向交付目录以外。")
    require(all(item.GetModelDoc2() for item in components), "有零件未完整解析。")
    try:
        for name in (WORKING, TAKEUP_CHECK):
            activate_configuration(doc, name)
            check_mate_states(api, checking=name == TAKEUP_CHECK)
            check_rebuild(doc)
    finally:
        close_own(sw, doc)
    reopened, errors, warnings = sw.OpenDoc6(str(target), 2, 65, WORKING, 0, 0)
    require(reopened and not errors, f"无法加载最终工作视图，错误 {errors}。")
    print(f"重开通过：{len(components)} 个实例，{len(refs)} 个本地零件文件，打开警告 {warnings}。", flush=True)


def build(folder, parts_only=False, reuse=False):
    target = folder / "蔬菜平带输送机.SLDASM"
    require(parts_only or not target.exists(), f"输出已存在：{target}。")
    sw = worker.batch_session()
    require(not sw.GetOpenDocumentByName(target.name), f"请先处理已打开的同名装配：{target.name}")
    part_template = require(sw.GetDocumentTemplate(1, "", 0, 0, 0), "缺少默认零件模板。")
    assembly_template = require(sw.GetDocumentTemplate(2, "", 0, 0, 0), "缺少默认装配体模板。")
    parts = folder / "零件"
    parts.mkdir(parents=True, exist_ok=reuse)
    library = PartLibrary(sw, parts, part_template, reuse)
    make_parts(library)
    print(f"零件建模完成，共 {len(library.parts)} 个文件。", flush=True)
    if parts_only:
        return
    doc = _wrap(require(sw.NewDocument(assembly_template, 0, 0, 0), "无法创建装配体。"), IID_MODEL_DOC)
    machine = Conveyor(sw, doc, library.parts)
    rename_setting = sw.GetUserPreferenceToggle(18)  # swExtRefUpdateCompNames
    try:
        sw.SetUserPreferenceToggle(18, False)
        machine.load()
        machine.api.EnableAssemblyRebuild = False
        try:
            place_components(machine)
        finally:
            machine.api.EnableAssemblyRebuild = True
        machine.fix_static()
        print(f"总装插入 {len(machine.components)} 个组件。", flush=True)
        create_mates(machine)
        check_rebuild(doc)
        doc.ShowNamedView2("", 7)
        doc.ViewZoomtofit2()
        save(doc, target)
        print(f"总装已保存，开始验证：{target}", flush=True)
        validate_motion(machine)
    finally:
        sw.SetUserPreferenceToggle(18, rename_setting)
        close_own(sw, doc)
        machine.close_loaded()
    verify_saved(sw, target, parts, len(machine.components), set(library.parts.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="尚未存在的输出目录")
    parser.add_argument("--parts-only", action="store_true")
    parser.add_argument("--reuse", action="store_true", help="继续使用同目录下已生成的零件")
    args = parser.parse_args()
    asyncio.run(worker.call(lambda: build(args.folder.resolve(), args.parts_only, args.reuse)))
