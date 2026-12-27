"""用 SOLIDWORKS COM API 创建并复核简化的 6204 深沟球轴承。"""

import argparse
import asyncio
import json
from pathlib import Path
from math import atan2, hypot, isclose, sqrt, tau

import pythoncom
import pywintypes

from sw_mcp_server import (
    IID_FEATURE,
    IID_FEATURE_MANAGER,
    IID_MODEL_DOC,
    IID_MODEL_EXTENSION,
    IID_SKETCH_MANAGER,
    SWError,
    _validate_path,
    _wrap,
    worker,
)


IID_PART_DOC = "{83A33D32-27C5-11CE-BFD4-00400513BB57}"
IID_BODY = "{3A075BFD-9962-4431-8321-7AF4903C55AD}"
IID_FACE = "{4A8BA4D8-DA25-4B75-8E2D-4922B74D81ED}"
IID_CIRCULAR_PATTERN = "{DBBF39DE-7AB5-11D4-AEB6-00C04FA0AC51}"
IID_SKETCH_SEGMENT = "{83A33DBF-27C5-11CE-BFD4-00400513BB57}"
IID_SURFACE = "{83A33D40-27C5-11CE-BFD4-00400513BB57}"

# 以下几何参数用毫米定义，传给 SOLIDWORKS 前换算为米。
BORE_RADIUS = 10.0
OUTER_RADIUS = 23.5
HALF_WIDTH = 7.0
BALL_COUNT = 8
BALL_RADIUS = 7.938 / 2
PITCH_RADIUS = 16.75
GROOVE_RADIUS = 4.12
CHAMFER = 1.0
ABS_TOL = 1e-5


def require(value, message):
    if not value:
        raise SWError(message)
    return value


def xyz(point):
    x, y = point
    return x / 1000, y / 1000, 0.0


def matches(measured, nominal):
    return isclose(measured, nominal, rel_tol=0, abs_tol=ABS_TOL)


def make_revolve(doc, plane, name, profile, arc, reference_axis=None):
    doc.ClearSelection2(True)
    require(plane.Select2(False, 0), f"无法选择{name}的基准面。")
    sketch_manager = _wrap(doc.SketchManager, IID_SKETCH_MANAGER)
    sketch_manager.InsertSketch(True)
    require(sketch_manager.ActiveSketch, f"无法为{name}创建草图。")
    try:
        # 直接写入草图几何，避免自动推理将靠近的端点吸附到其他实体。
        sketch_manager.AddToDB = True
        segment = None
        for start, end in zip(profile, profile[1:]):
            segment = require(sketch_manager.CreateLine(*xyz(start), *xyz(end)),
                              f"无法创建{name}的截面线段。")
        require(sketch_manager.Create3PointArc(*xyz(arc[0]), *xyz(arc[1]), *xyz(arc[2])),
                f"无法创建{name}的截面圆弧。")
    finally:
        sketch_manager.AddToDB = False
        sketch_manager.InsertSketch(True)

    doc.ClearSelection2(True)
    sketch = _wrap(doc.FeatureByPositionReverse(0), IID_FEATURE)
    sketch.Name = f"{name}截面"
    require(sketch.Select2(False, 0), f"无法选中{name}的截面。")
    # 环绕参考轴旋转。钢球以半圆截面的直径为旋转轴。
    axis = reference_axis or _wrap(segment, IID_SKETCH_SEGMENT)
    require(axis.Select2(True, 4), f"无法选中{name}的旋转轴。")
    manager = _wrap(doc.FeatureManager, IID_FEATURE_MANAGER)
    feature = require(manager.FeatureRevolve2(
        True, True, False, False, False, False, 0, 0, tau, 0.0,
        False, False, 0.0, 0.0, 0, 0.0, 0.0, False, False, False,
    ), f"SOLIDWORKS 未能旋转生成{name}。")
    feature = _wrap(feature, IID_FEATURE)
    feature.Name = name
    return feature


def make_ring(doc, plane, axis, name, wall_radius, shoulder_radius):
    side = 1 if wall_radius > shoulder_radius else -1
    groove_half_width = sqrt(GROOVE_RADIUS**2 - (shoulder_radius - PITCH_RADIUS)**2)
    upper_shoulder = (shoulder_radius, groove_half_width)
    lower_shoulder = (shoulder_radius, -groove_half_width)
    profile = [
        upper_shoulder,
        (shoulder_radius, HALF_WIDTH),
        (wall_radius - side * CHAMFER, HALF_WIDTH),
        (wall_radius, HALF_WIDTH - CHAMFER),
        (wall_radius, -HALF_WIDTH + CHAMFER),
        (wall_radius - side * CHAMFER, -HALF_WIDTH),
        (shoulder_radius, -HALF_WIDTH),
        lower_shoulder,
    ]
    arc = (lower_shoulder, upper_shoulder, (PITCH_RADIUS + side * GROOVE_RADIUS, 0.0))
    return make_revolve(doc, plane, name, profile, arc, axis)


def verify(doc):
    feature = doc.FirstFeature()
    modeled_features = []
    while feature is not None:
        feature = _wrap(feature, IID_FEATURE)
        code, is_warning = feature.GetErrorCode2()
        require(not code, f"特征 {feature.Name} 的状态码为 {code}，警告标记为 {is_warning}。")
        if feature.GetTypeName2() in {"RevSolid", "Revolution", "CirPattern", "RefAxis"}:
            modeled_features.append(feature.Name)
        feature = feature.GetNextFeature()

    part_dispatch = doc._oleobj_.QueryInterface(pywintypes.IID(IID_PART_DOC), pythoncom.IID_IDispatch)
    part = _wrap(part_dispatch, IID_PART_DOC)
    bodies = [_wrap(body, IID_BODY) for body in (part.GetBodies2(0, False) or ())]
    require(len(bodies) == BALL_COUNT + 2, f"实体数不符，实际为 {len(bodies)}。")

    def body_span(body, component):
        positive = [0.0, 0.0, 0.0]
        negative = [0.0, 0.0, 0.0]
        positive[component] = 1.0
        negative[component] = -1.0
        max_ok, *maximum = body.GetExtremePoint(*positive)
        min_ok, *minimum = body.GetExtremePoint(*negative)
        require(max_ok and min_ok, "无法读取实体极值点。")
        return (maximum[component] - minimum[component]) * 1000

    widths = [body_span(body, 1) for body in bodies]
    rings = [body for body, width in zip(bodies, widths) if matches(width, 2 * HALF_WIDTH)]
    balls = [body for body, width in zip(bodies, widths) if matches(width, 2 * BALL_RADIUS)]
    require(len(rings) == 2 and len(balls) == BALL_COUNT, f"两套圈或钢球的尺寸检查失败：{widths}")
    diameter = max(body_span(body, 0) for body in rings)
    require(matches(diameter, 2 * OUTER_RADIUS), f"轴承外径检查失败：{diameter} mm")

    def surfaces(body):
        return [_wrap(_wrap(face, IID_FACE).GetSurface(), IID_SURFACE) for face in body.GetFaces()]

    cylinder_radii = []
    for ring in rings:
        ring_surfaces = surfaces(ring)
        cylinder_radii.extend(face.CylinderParams[-1] * 1000 for face in ring_surfaces if face.IsCylinder())
        require(any(face.IsTorus() and matches(face.TorusParams[-1] * 1000, GROOVE_RADIUS)
                    for face in ring_surfaces), "未在套圈上找到设计半径的滚道。")
    bore = 2 * min(require(cylinder_radii, "未找到内孔圆柱面。"))
    require(matches(bore, 2 * BORE_RADIUS), f"轴承内径检查失败：{bore} mm")

    angles = []
    for ball in balls:
        ball_surfaces = surfaces(ball)
        require(len(ball_surfaces) == 1 and ball_surfaces[0].IsSphere(), "钢球的表面几何检查失败。")
        x, y, z, radius = (value * 1000 for value in ball_surfaces[0].SphereParams)
        require(matches(radius, BALL_RADIUS) and matches(y, 0) and matches(hypot(x, z), PITCH_RADIUS),
                "钢球直径或球心位置检查失败。")
        angles.append(atan2(z, x))
    angles.sort()
    require(all(matches(end - start, tau / BALL_COUNT)
                for start, end in zip(angles, angles[1:] + [angles[0] + tau])), "钢球的圆周间距检查失败。")

    return {"solid_bodies": len(bodies), "balls": len(balls), "ball_diameter_mm": 2 * BALL_RADIUS,
            "bore_mm": round(bore, 6), "outside_diameter_mm": round(diameter, 6),
            "width_mm": round(max(widths), 6), "features": modeled_features}


def create_geometry(doc):
    # 标准零件模板中的前三个基准面按前视、上视、右视排列，名称随本地化而变。
    planes = []
    feature = doc.FirstFeature()
    while feature is not None and len(planes) < 3:
        feature = _wrap(feature, IID_FEATURE)
        if feature.GetTypeName2() == "RefPlane":
            planes.append(feature)
        feature = feature.GetNextFeature()
    require(len(planes) == 3, "无法找到零件模板中的三个基准面。")
    front, _, right = planes
    doc.ClearSelection2(True)
    require(front.Select2(False, 0) and right.Select2(True, 0), "无法选中创建轴线的两基准面。")
    require(doc.InsertAxis2(True), "无法创建轴承中心轴。")
    axis = _wrap(doc.FeatureByPositionReverse(0), IID_FEATURE)
    axis.Name = "轴承中心轴"

    make_ring(doc, front, axis, "内圈", BORE_RADIUS, 14.5)
    make_ring(doc, front, axis, "外圈", OUTER_RADIUS, 19.0)
    lower = (PITCH_RADIUS, -BALL_RADIUS)
    upper = (PITCH_RADIUS, BALL_RADIUS)
    ball = make_revolve(doc, front, "钢球", [upper, lower],
                        (lower, upper, (PITCH_RADIUS + BALL_RADIUS, 0.0)))

    doc.ClearSelection2(True)
    ball_faces = require(ball.GetFaces(), "未找到钢球的实体表面。")
    ball_body = _wrap(_wrap(ball_faces[0], IID_FACE).GetBody(), IID_BODY)
    extension = _wrap(doc.Extension, IID_MODEL_EXTENSION)
    require(extension.SelectByID2(axis.Name, "AXIS", 0, 0, 0, False, 1, None, 0)
            and extension.SelectByID2(ball_body.Name, "SOLIDBODY", 0, 0, 0, True, 256, None, 0),
            "无法选中阵列轴和钢球实体。")
    manager = _wrap(doc.FeatureManager, IID_FEATURE_MANAGER)
    definition = _wrap(require(manager.CreateDefinition(5), "无法初始化圆周阵列。"), IID_CIRCULAR_PATTERN)  # swFmCirPattern
    definition.BodyPattern = True
    definition.EqualSpacing = True
    definition.Spacing = tau
    definition.TotalInstances = BALL_COUNT
    pattern = require(manager.CreateFeature(definition), "无法创建钢球圆周阵列。")
    _wrap(pattern, IID_FEATURE).Name = "钢球圆周阵列（8 颗）"
    doc.ClearSelection2(True)
    doc.ShowNamedView2("", 7)  # swIsometricView
    doc.ViewZoomtofit2()


def build(output):
    sw = worker.batch_session()
    require(not sw.GetOpenDocumentByName(output.name), f"已打开同名文件，请另选文件名：{output.name}")
    template = require(sw.GetDocumentTemplate(1, "", 0, 0.0, 0.0), "找不到默认零件模板。")
    doc = _wrap(require(sw.NewDocument(template, 0, 0.0, 0.0), "无法创建零件文档。"), IID_MODEL_DOC)
    try:
        create_geometry(doc)
        require(doc.ForceRebuild3(False), "SOLIDWORKS 重建失败。")
        verify(doc)
        if output.exists():
            raise SWError(f"目标文件已存在：{output}")
        extension = _wrap(doc.Extension, IID_MODEL_EXTENSION)
        success, errors, warnings = extension.SaveAs(str(output), 0, 1, None, 0, 0)
        require(success and not errors and output.is_file(), f"保存失败，错误码 {errors}，警告码 {warnings}。")
    finally:
        sw.CloseDoc(doc.GetTitle())

    reopened, errors, open_warnings = sw.OpenDoc6(str(output), 1, 1, "", 0, 0)
    require(reopened and not errors, f"保存后重新打开失败，错误码 {errors}，警告码 {open_warnings}。")
    doc = _wrap(reopened, IID_MODEL_DOC)
    require(Path(doc.GetPathName()).resolve() == output.resolve(), "重开后找到同名异路径零件。")
    return {"path": str(output), "solidworks_revision": sw.RevisionNumber(),
            "save_warnings": warnings, "open_warnings": open_warnings, **verify(doc)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", help="新建 .SLDPRT 的路径")
    output_path = _validate_path(parser.parse_args().output, (".sldprt",))
    result = asyncio.run(worker.call(lambda: build(output_path)))
    print(json.dumps(result, ensure_ascii=False, indent=2))
