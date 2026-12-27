"""打开工作目录中的总装，检查排水维护及张紧端点对包装机的干涉。"""

import asyncio
from math import cos, sin

from build_carrot_line import OUTPUT, verify_interfaces
from build_incline_line import ANGLE, GUIDE_TRAVEL_MATE, TRAVEL, assert_no_interference, feature, open_model
from build_vegetable_conveyor import (
    COMPONENT, DIMENSION, DISPLAY_DIMENSION, DISTANCE, TAKEUP_CHECK, WORKING,
    Conveyor, check_position, check_rebuild, flat_face, position, require,
)
from build_wash_line import check_refs
from sw_mcp_server import IID_MODEL_DOC, _wrap, worker
from wash_machine_parts import verify_service


def bind_instances(machine):
    for item in machine.api.GetComponents(True):
        component = _wrap(item, COMPONENT)
        label = component.Name2.rsplit("-", 1)[0]
        machine.components[label] = component
        machine.component_ids[label] = component.GetID()


def validate_takeup(top):
    sw, doc = top.sw, top.doc
    incline = top.components["20度提升机"]
    model = _wrap(incline.GetModelDoc2(), IID_MODEL_DOC)

    def nested_tip():
        children = (_wrap(raw, COMPONENT) for raw in incline.GetChildren())
        return next(part for part in children if part.GetPathName().endswith("斜段_出料溜板.SLDPRT"))

    installed = position(nested_tip())
    slider = Conveyor(sw, model, {})
    bind_instances(slider)
    slider_name = "高端右张紧滑块"
    stop_name = "高端右张紧固定座"
    slide_tip = "高端下倾出料溜板"
    for label, suffix, right_side in ((slider_name, "斜段_高端轴承滑块.SLDPRT", True),
                                     (stop_name, "斜段_张紧固定座.SLDPRT", True),
                                     (slide_tip, "斜段_出料溜板.SLDPRT", False)):
        found = [part for part in slider.components.values()
                 if part.GetPathName().endswith(suffix) and (not right_side or position(part)[2] > 0)]
        require(len(found) == 1, f"无法按文件引用唯一定位 {label}，共找到 {len(found)} 个。")
        slider.components[label] = found[0]
        slider.component_ids[label] = found[0].GetID()
    original = position(slider.components[slide_tip])
    activated, status = sw.ActivateDoc3(model.GetTitle(), False, 0, 0)
    require(activated and not status, "未能切换到提升机检查配置。")
    slider.activate(TAKEUP_CHECK)
    limit = feature(slider, GUIDE_TRAVEL_MATE)
    desc = _wrap(limit.GetDefinition(), DISTANCE)
    minimum, maximum = desc.MinimumDistance, desc.MaximumDistance
    require(limit.SetSuppression2(0, 1, None), "无法临时解除张紧行程限距。")
    pilot = slider.mate("整机校核临时张紧驱动", 5, DISTANCE,
                        flat_face(slider.components[slider_name], 0, 42),
                        flat_face(slider.components[stop_name], 2, 9),
                        MateAlignment=0, FlipDimension=False, Distance=(minimum + maximum) / 2)
    display = _wrap(pilot.GetFirstDisplayDimension(), DISPLAY_DIMENSION)
    dimension = _wrap(display.GetDimension2(0), DIMENSION)
    for distance, delta in ((maximum, -TRAVEL), (minimum, TRAVEL)):
        sw.ActivateDoc3(model.GetTitle(), False, 0, 0)
        require(dimension.SetSystemValue3(distance, 1, None) == 0, "无法设置提升机张紧端点。")
        check_rebuild(model)
        x, y, z = original
        check_position(slider.components[slide_tip], (x + delta * cos(ANGLE), y + delta * sin(ANGLE), z))
        sw.ActivateDoc3(doc.GetTitle(), False, 0, 0)
        incline.ReferencedConfiguration = TAKEUP_CHECK
        doc.EditRebuild3()
        require(incline.ReferencedConfiguration == TAKEUP_CHECK, "整机未进入张紧检查配置。")
        x, y, z = installed
        check_position(nested_tip(), (x + delta * cos(ANGLE), y + delta * sin(ANGLE), z))
        assert_no_interference(top, f"整机提升机张紧 {delta:+g} mm")
        print(f"整机提升机张紧 {delta:+g} mm 实体校核完成。", flush=True)
    incline.ReferencedConfiguration = WORKING


def run():
    verify_interfaces()
    sw = worker.batch_session()
    assembly = OUTPUT / "胡萝卜去根清洗提升包装一体机.SLDASM"
    require(not sw.GetOpenDocumentByName(str(assembly)), "请先关闭待验证的总装，再执行临时动作校验。")
    same_names = sw.GetUserPreferenceToggle(18)
    try:
        sw.SetUserPreferenceToggle(18, False)
        doc = open_model(sw, assembly, 2)
        machine = Conveyor(sw, doc, {})
        bind_instances(machine)
        machine.static.extend(machine.components.values())
        model_path = machine.components["20度提升机"].GetPathName()
        try:
            check_refs(doc, machine, OUTPUT, 7)
            verify_service(machine)
            validate_takeup(machine)
        finally:
            sw.CloseDoc(doc.GetTitle())
            incline_doc = sw.GetOpenDocumentByName(model_path)
            if incline_doc:
                sw.CloseDoc(_wrap(incline_doc, IID_MODEL_DOC).GetTitle())
        reopened = open_model(sw, assembly, 2)
        restored = Conveyor(sw, reopened, {})
        bind_instances(restored)
        require(restored.components["20度提升机"].ReferencedConfiguration == WORKING, "交付文件未保留工作配置。")
        check_rebuild(reopened)
        check_refs(reopened, restored, OUTPUT, 7)
        print("已重开工作配置。临时张紧驱动和维护动作未保存至成品。", flush=True)
    finally:
        sw.SetUserPreferenceToggle(18, same_names)


if __name__ == "__main__":
    asyncio.run(worker.call(run))
