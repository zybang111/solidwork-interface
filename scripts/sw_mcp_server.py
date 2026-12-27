"""通过本机 SOLIDWORKS 的 COM 类型库为 Python 和 MCP 提供建模接口。"""
from __future__ import annotations

import asyncio
import atexit
import concurrent.futures
import logging
import math
import os
import queue
import re
import subprocess
import sys
import threading
import winreg
from pathlib import Path
from typing import Any, Callable

import pythoncom
from mcp.server.fastmcp import FastMCP

PROG_ID = os.environ.get("SW_PROGID", "SldWorks.Application")
LOG_PATH = Path(os.environ.get("SW_MCP_LOG", str(Path(__file__).parent.parent / "sw_mcp.log")))
TIMEOUT = int(os.environ.get("SW_MCP_TIMEOUT", "120"))
logging.basicConfig(filename=LOG_PATH, level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s", encoding="utf-8")
log = logging.getLogger("sw_mcp")
mcp = FastMCP("solidworks-local", instructions=(
    "所有 SOLIDWORKS COM 操作在单一 STA 线程串行执行。长度参数一律毫米。"
    "创建草图/特征会修改当前文档；保存、导出、关闭前核对路径和目标文档。"
    "不覆盖既有文件，除非调用者显式设置 allow_overwrite=true。"
    "创建草图前先创建或确认活动零件，并在 sw_create_sketch 中指定基准面和轮廓。"
))


class SWError(RuntimeError):
    pass


def installation():
    """从同一个 COM 注册项获取服务器和类型库，避免混用并存的版本。"""
    if not re.fullmatch(r"SldWorks\.Application(?:\.\d+)?", PROG_ID, re.IGNORECASE):
        raise SWError("SW_PROGID 应为 SldWorks.Application 或带版本号的 ProgID。")
    try:
        clsid = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, PROG_ID + r"\CLSID")
        server = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, rf"CLSID\{clsid}\LocalServer32")
    except OSError as exc:
        raise SWError(f"无法读取 {PROG_ID} 的 COM 注册信息，请检查 SOLIDWORKS 安装或 SW_PROGID。") from exc

    # LocalServer32 既可能带引号，也可能包含空格、启动参数或环境变量。
    match = re.match(r'^\s*"?(.+?\.exe)"?(?:\s|$)', os.path.expandvars(server), re.IGNORECASE)
    if not match:
        raise SWError(f"无法解析 {PROG_ID} 的 LocalServer32 路径。")
    executable = Path(match.group(1)).resolve()
    override = os.environ.get("SW_EXE")
    if override and Path(override).expanduser().resolve() != executable:
        raise SWError(f"SW_EXE 与 {PROG_ID} 注册的 {executable} 不一致，请指定对应的 SW_PROGID。")
    if not executable.is_file():
        raise SWError(f"SOLIDWORKS 注册路径无效：{executable}")
    library = executable.with_name("sldworks.tlb")
    if not library.is_file():
        raise SWError(f"找不到 SOLIDWORKS API 类型库：{library}")
    return executable, library


class COMWorker:
    """One dedicated STA owns every COM reference and call."""
    def __init__(self) -> None:
        self.q: queue.Queue = queue.Queue()
        self.thread = threading.Thread(target=self._run, name="SOLIDWORKS-COM-STA", daemon=True)
        self.thread.start()

    def _run(self) -> None:
        pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
        self.sw = None
        self.executable = None
        try:
            while True:
                job = self.q.get()
                if job is None:
                    break
                fn, future = job
                if future.set_running_or_notify_cancel():
                    try:
                        future.set_result(fn())
                    except BaseException as exc:
                        log.exception("COM operation failed")
                        future.set_exception(exc)
        finally:
            self.sw = None
            pythoncom.CoUninitialize()

    def _prepare_type_library(self) -> None:
        if self.executable is not None:
            return
        from win32com.client import gencache
        executable, library = installation()
        try:
            guid, lcid, _, major, minor, _ = pythoncom.LoadTypeLib(str(library)).GetLibAttr()
            module = gencache.EnsureModule(str(guid), lcid, major, minor, bForDemand=False)
            if module is None:
                raise SWError("pywin32 未生成接口包装。")
        except Exception as exc:
            raise SWError(f"加载类型库 {library} 失败：{exc}") from exc
        self.executable = executable

    async def call(self, fn: Callable[[], Any]) -> Any:
        fut: concurrent.futures.Future = concurrent.futures.Future()
        self.q.put((fn, fut))
        try:
            return await asyncio.wait_for(asyncio.wrap_future(fut), timeout=TIMEOUT)
        except asyncio.TimeoutError as exc:
            raise SWError(f"COM 操作超过 {TIMEOUT} 秒；操作可能仍在 SOLIDWORKS 内执行，请先检查软件状态。") from exc

    def connect(self, launch: bool = False):
        import win32com.client
        import pywintypes
        self._prepare_type_library()
        if self.sw is not None:
            try:
                self.sw.RevisionNumber()
                return self.sw
            except pywintypes.com_error:
                self.sw = None
        try:
            self.sw = _wrap(win32com.client.GetActiveObject(PROG_ID), IID_SLDWORKS)
        except pywintypes.com_error as exc:
            if not launch:
                raise SWError(f"没有可连接的 {PROG_ID} 会话。") from exc
            try:
                self.sw = _wrap(win32com.client.Dispatch(PROG_ID), IID_SLDWORKS)
                self.sw.Visible = True
            except Exception as exc:
                self.sw = None
                raise SWError(f"COM 启动 {PROG_ID} 失败：{exc}") from exc
        return self.sw

    def active_doc(self, launch: bool = False):
        sw = self.connect(launch=launch)
        doc = sw.ActiveDoc
        if doc is None:
            raise SWError("文档操作失败：当前没有活动文档。")
        return sw, _wrap(doc, IID_MODEL_DOC)

    def batch_session(self):
        """批量建模会切换活动文档和临时配置，先保护已有编辑。"""
        sw = self.connect(launch=True)
        for raw in sw.GetDocuments() or ():
            doc = _wrap(raw, IID_MODEL_DOC)
            if doc.GetSaveFlag() or not doc.GetPathName():
                raise SWError(f"批量操作已停止，请先处理未保存的文档：{doc.GetTitle()}")
        return sw


worker = COMWorker()

IID_SLDWORKS = "{83A33D22-27C5-11CE-BFD4-00400513BB57}"
IID_MODEL_DOC = "{B90793FB-EF3D-4B80-A5C4-99959CDB6CEB}"
IID_FEATURE = "{83A33D38-27C5-11CE-BFD4-00400513BB57}"
IID_FEATURE_MANAGER = "{6B39655E-381B-4BD0-89F5-640D48593F15}"
IID_MODEL_EXTENSION = "{99F4D4AF-F268-4EE1-8C55-041F7BECF879}"
IID_SKETCH_MANAGER = "{9CE9DACE-E595-4D8F-B893-5AE4899517DE}"


def _wrap(obj, iid: str):
    if obj is None:
        return None
    import pywintypes
    import win32com.client
    return win32com.client.Dispatch(obj, resultCLSID=pywintypes.IID(iid))


def _method_value(obj, name):
    value = getattr(obj, name)
    return value() if callable(value) else value


def _shutdown_worker() -> None:
    try:
        worker.q.put_nowait(None)
        worker.thread.join(timeout=5)
    except Exception:
        pass


atexit.register(_shutdown_worker)


def _doc_summary(doc):
    kind = int(_method_value(doc, "GetType"))
    return {"name": str(_method_value(doc, "GetTitle")), "type": {1: "part", 2: "assembly", 3: "drawing"}.get(kind, f"unknown:{kind}"),
            "path": str(_method_value(doc, "GetPathName") or ""), "dirty": bool(_method_value(doc, "GetSaveFlag"))}


def _require_part(doc):
    if int(_method_value(doc, "GetType")) != 1:
        raise SWError("文档操作失败：当前活动文档不是零件（part）。")


def _positive(value, name):
    try:
        value = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} 必须是数值。") from exc
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} 必须是大于 0 的有限数值（毫米）。")
    return value


def _sw_process_running() -> bool:
    try:
        result = subprocess.run(["tasklist", "/FI", "IMAGENAME eq SLDWORKS.exe", "/FO", "CSV", "/NH"],
                                capture_output=True, timeout=5, check=False)
        return b"sldworks.exe" in result.stdout.lower()
    except Exception:
        return False


def _validate_path(path: str, suffixes: tuple[str, ...], overwrite: bool = False) -> Path:
    if not path or not str(path).strip():
        raise ValueError("文件路径不能为空。")
    p = Path(path).expanduser().resolve()
    if p.suffix.lower() not in suffixes:
        raise ValueError(f"文件扩展名必须是：{', '.join(suffixes)}")
    if not p.parent.is_dir():
        raise ValueError(f"目标目录不存在：{p.parent}")
    if p.exists() and not overwrite:
        raise SWError(f"为防止覆盖，目标文件已存在：{p}。确认后再次调用并设置 allow_overwrite=true。")
    return p


@mcp.tool()
async def sw_get_status() -> dict:
    """检查 SOLIDWORKS 是否已运行并可通过 COM 连接；返回活动文档名称/类型。只读，不会启动软件。"""
    def op():
        try:
            sw = worker.connect(False)
        except SWError as exc:
            if worker.executable is None:
                return {"ok": False, "state": "installation_error", "error": str(exc)}
            running = _sw_process_running()
            return {"ok": False, "state": "com_connection_failed" if running else "not_running",
                    "error": ("SOLIDWORKS 进程正在运行，但 COM 连接失败；检查用户/权限级别和 COM 注册。" if running else str(exc))}
        try:
            doc = sw.ActiveDoc
            return {"ok": True, "state": "connected", "version": str(_method_value(sw, "RevisionNumber")),
                    "document": _doc_summary(_wrap(doc, IID_MODEL_DOC)) if doc is not None else None}
        except Exception as exc:
            return {"ok": False, "state": "com_connected_document_error", "error": f"文档操作失败：{exc}"}
    return await worker.call(op)


@mcp.tool()
async def sw_create_part() -> dict:
    """创建并激活新零件文档（修改 SOLIDWORKS 状态）。需要已安装的默认零件模板；若软件未运行，允许 COM 启动本机 SOLIDWORKS。"""
    def op():
        sw = worker.connect(True)
        try:
            template = sw.GetDocumentTemplate(1, "", 0, 0, 0)
            if not template:
                raise SWError("文档操作失败：SOLIDWORKS 未配置默认零件模板；请在系统选项中设置 Part 模板后重试。")
            doc = sw.NewDocument(template, 0, 0, 0)
            if doc is None:
                raise SWError("文档操作失败：ISldWorks.NewDocument 未返回文档对象。")
            return {"ok": True, "document": _doc_summary(_wrap(doc, IID_MODEL_DOC))}
        except SWError:
            raise
        except Exception as exc:
            raise SWError(f"文档操作失败：创建零件失败：{exc}") from exc
    return await worker.call(op)


@mcp.tool()
async def sw_create_sketch(plane: str, shape: str, width_mm: float = 0, height_mm: float = 0,
                           diameter_mm: float = 0, center_x_mm: float = 0, center_y_mm: float = 0,
                           name: str = "") -> dict:
    """在活动零件的指定基准面创建矩形或圆形草图（会修改文档）。长度单位均为毫米；矩形居中于所给中心点；圆用直径。plane 使用该模型中的基准面特征名，例如 Front Plane。"""
    if not plane.strip(): raise ValueError("plane 不能为空。")
    shape = shape.lower().strip()
    if shape not in ("rectangle", "circle"): raise ValueError("shape 仅支持 rectangle 或 circle。")
    if shape == "rectangle":
        w, h = _positive(width_mm, "width_mm"), _positive(height_mm, "height_mm")
    else: d = _positive(diameter_mm, "diameter_mm")
    cx, cy = float(center_x_mm) / 1000, float(center_y_mm) / 1000
    if not math.isfinite(cx) or not math.isfinite(cy):
        raise ValueError("草图中心坐标必须为有限数值。")
    def op():
        _, doc = worker.active_doc()
        _require_part(doc)
        try:
            sm = _wrap(doc.SketchManager, IID_SKETCH_MANAGER)
            if sm.ActiveSketch is not None:
                raise SWError("请先完成当前正在编辑的草图。")
            ext = _wrap(doc.Extension, IID_MODEL_EXTENSION)
            if not ext.SelectByID2(plane, "PLANE", 0, 0, 0, False, 0, None, 0):
                raise SWError(f"文档操作失败：找不到或无法选择基准面 {plane!r}。请传入特征树中的准确名称。")
            sm.InsertSketch(True)
            if sm.ActiveSketch is None:
                raise SWError("无法进入指定基准面上的草图。")
            try:
                if shape == "rectangle":
                    entity = sm.CreateCenterRectangle(cx, cy, 0, cx + w / 2000, cy + h / 2000, 0)
                else:
                    entity = sm.CreateCircleByRadius(cx, cy, 0, d / 2000)
                if entity is None:
                    raise SWError("SOLIDWORKS 未创建草图轮廓。")
            finally:
                sm.InsertSketch(True)
                doc.ClearSelection2(True)
            feat = _wrap(doc.FeatureByPositionReverse(0), IID_FEATURE)
            if name and feat is not None:
                feat.Name = name
            rebuild = doc.EditRebuild3
            if callable(rebuild): rebuild()
            return {"ok": True, "shape": shape, "name": str(feat.Name if feat is not None else name),
                    "plane": plane, "units": "mm", "profile": ({"width": w, "height": h} if shape == "rectangle" else {"diameter": d})}
        except SWError: raise
        except Exception as exc: raise SWError(f"文档操作失败：创建草图失败：{exc}") from exc
    return await worker.call(op)


@mcp.tool()
async def sw_extrude(depth_mm: float, direction: str = "normal", operation: str = "boss") -> dict:
    """拉伸活动零件末尾的草图，会修改模型。depth_mm 为正数毫米，direction=normal|reverse，operation=boss|cut。"""
    depth = _positive(depth_mm, "depth_mm")
    if direction not in ("normal", "reverse"): raise ValueError("direction 仅支持 normal 或 reverse。")
    if operation not in ("boss", "cut"): raise ValueError("operation 仅支持 boss 或 cut。")
    def op():
        _, doc = worker.active_doc(); _require_part(doc)
        try:
            doc.ClearSelection2(True)
            feat = _wrap(doc.FeatureByPositionReverse(0), IID_FEATURE)
            if feat is None or feat.GetTypeName2() != "ProfileFeature":
                raise SWError("文档操作失败：末尾特征不是草图。请先创建草图，并确保它是最新特征。")
            if not feat.Select2(False, 0):
                raise SWError("无法选择要拉伸的草图。")
            fm = _wrap(doc.FeatureManager, IID_FEATURE_MANAGER)
            dist = depth / 1000.0
            reverse = direction == "reverse"
            if operation == "boss":
                result = fm.FeatureExtrusion3(True, False, reverse, 0, 0, dist, dist,
                    False, False, False, False, 0, 0, False, False, False, False,
                    True, True, True, 0, 0, False)
            else:
                result = fm.FeatureCut3(True, False, reverse, 0, 0, dist, dist,
                    False, False, False, False, 0.0, 0.0, False, False, False, False,
                    False, True, True, False, False, False, 0, 0.0, False)
            if result is None:
                raise SWError("拉伸 API 返回空特征，请核对草图轮廓和拉伸方向。")
            result = _wrap(result, IID_FEATURE)
            doc.ClearSelection2(True)
            if not doc.EditRebuild3():
                raise SWError("拉伸后重建失败，请核对最新特征。")
            code, warning = result.GetErrorCode2()
            if code:
                raise SWError(f"特征 {result.Name} 状态码为 {code}，警告标记为 {warning}。")
            return {"ok": True, "feature": str(result.Name), "operation": operation, "depth_mm": depth, "direction": direction}
        except SWError: raise
        except Exception as exc: raise SWError(f"文档操作失败：拉伸失败：{exc}") from exc
    return await worker.call(op)


@mcp.tool()
async def sw_save_document(path: str, allow_overwrite: bool = False) -> dict:
    """将当前文档保存为 .SLDPRT 或 .SLDASM。必须检查目标路径；存在文件时默认拒绝，只有用户明确确认覆盖后才设 allow_overwrite=true。"""
    p = _validate_path(path, (".sldprt", ".sldasm"), allow_overwrite)
    def op():
        sw, doc = worker.active_doc()
        typ = int(_method_value(doc, "GetType"))
        if (p.suffix.lower() == ".sldprt" and typ != 1) or (p.suffix.lower() == ".sldasm" and typ != 2):
            raise SWError("文档操作失败：目标扩展名与活动文档类型不匹配。")
        try:
            # IModelDocExtension.SaveAs returns (success, errors, warnings) through IDispatch.
            ext = _wrap(doc.Extension, IID_MODEL_EXTENSION)
            result = ext.SaveAs(str(p), 0, 1, None, 0, 0)
            if isinstance(result, tuple):
                success, errors, warnings = result
            else:
                success, errors, warnings = bool(result), 0 if result else -1, 0
            if not success and not errors:
                errors = -1
            if errors: raise SWError(f"文档操作失败：保存失败，SOLIDWORKS 错误码 {errors}，警告码 {warnings}。")
            if not p.exists(): raise SWError("文档操作失败：API 未报告错误，但目标文件不存在。")
            return {"ok": True, "path": str(p), "warnings": warnings}
        except SWError: raise
        except Exception as exc: raise SWError(f"文档操作失败：保存失败：{exc}") from exc
    return await worker.call(op)


@mcp.tool()
async def sw_export_document(path: str, allow_overwrite: bool = False) -> dict:
    """导出当前零件/装配为 STEP (.step/.stp)。不覆盖既有文件，除非用户明确确认并设置 allow_overwrite=true。"""
    p = _validate_path(path, (".step", ".stp"), allow_overwrite)
    def op():
        sw, doc = worker.active_doc()
        try:
            # SaveAs uses the destination extension to select the installed translator.
            ext = _wrap(doc.Extension, IID_MODEL_EXTENSION)
            result = ext.SaveAs(str(p), 0, 1, None, 0, 0)
            if isinstance(result, tuple): success, errors, warnings = result
            else: success, errors, warnings = bool(result), 0 if result else -1, 0
            if not success or int(errors): raise SWError(f"导出失败：SOLIDWORKS 错误码 {errors}，警告码 {warnings}。")
            if not p.exists(): raise SWError("导出失败：API 未报告错误，但目标文件不存在。")
            return {"ok": True, "path": str(p), "format": p.suffix.lower(), "warnings": int(warnings)}
        except SWError: raise
        except Exception as exc: raise SWError(f"导出失败：{exc}") from exc
    return await worker.call(op)


@mcp.tool()
async def sw_get_feature_tree() -> dict:
    """读取活动文档特征树，只读。"""
    def op():
        _, doc = worker.active_doc()
        try:
            items, feat = [], doc.FirstFeature()
            while feat is not None:
                feat = _wrap(feat, IID_FEATURE)
                code, warning = feat.GetErrorCode2()
                items.append({"name": str(feat.Name), "type": feat.GetTypeName2(),
                              "error_code": int(code), "warning": bool(warning)})
                feat = feat.GetNextFeature()
                if len(items) >= 500: break
            return {"ok": True, "document": _doc_summary(doc), "features": items, "truncated": len(items) >= 500}
        except Exception as exc: raise SWError(f"文档操作失败：读取特征树失败：{exc}") from exc
    return await worker.call(op)


@mcp.tool()
async def sw_close_document(name: str, confirm_discard: bool = False) -> dict:
    """关闭指定标题的文档。脏文档必须先保存；确认丢弃所有未保存修改后才可设置 confirm_discard=true。任何文档都不会被静默丢弃。"""
    if not name.strip(): raise ValueError("name 不能为空，需使用 sw_get_status 返回的文档标题。")
    def op():
        sw, doc = worker.active_doc()
        info = _doc_summary(doc)
        if info["name"] != name:
            raise SWError(f"为避免误关文档，活动文档是 {info['name']!r}，与指定名称不符。")
        if info["dirty"] and not confirm_discard:
            raise SWError("文档有未保存修改。请先调用 sw_save_document；只有用户明确选择丢弃后才可用 confirm_discard=true。")
        try:
            sw.CloseDoc(info["name"])
            return {"ok": True, "closed": info["name"], "discarded_changes": bool(info["dirty"])}
        except Exception as exc: raise SWError(f"文档操作失败：关闭失败：{exc}") from exc
    return await worker.call(op)


def self_check() -> int:
    """只读检查注册信息、类型库及当前会话。未启动软件时仍可完成安装。"""
    print(f"Python {sys.version.split()[0]}，解释器 {sys.executable}")
    print(f"COM ProgID 为 {PROG_ID}")
    try:
        status = asyncio.run(sw_get_status())
        if status["state"] == "installation_error":
            print(status["error"], file=sys.stderr)
            return 2
        print(f"SOLIDWORKS 程序 {worker.executable}，API 类型库已加载。")
        if status["state"] == "not_running":
            print("not_running：SOLIDWORKS 尚未启动。建模时可由 COM 启动。")
            return 0
        if not status["ok"]:
            print(status["error"], file=sys.stderr)
            return 3
        print(f"connected：SOLIDWORKS 版本 {status['version']}。")

        def templates():
            sw = worker.connect(False)
            return [sw.GetDocumentTemplate(kind, "", 0, 0, 0) for kind in (1, 2)]

        missing = []
        for name, path in zip(("零件", "装配体"), asyncio.run(worker.call(templates))):
            if path and Path(path).is_file():
                print(f"{name}模板 {path}")
            else:
                missing.append(name)
        if missing:
            print(f"缺少{'、'.join(missing)}模板，请在 SOLIDWORKS 系统选项中设置。", file=sys.stderr)
            return 5
        return 0
    except Exception as exc:
        print(f"环境自检失败：{exc}", file=sys.stderr)
        return 4


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        raise SystemExit(self_check())
    mcp.run(transport="stdio")
