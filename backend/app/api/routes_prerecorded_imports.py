"""预录双机位导入的文件选择、任务和素材接口。"""

from __future__ import annotations

import platform
import shutil
import subprocess
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.routing import APIRoute

from app.schemas.prerecorded_import import (
    ImportJob,
    PickFileRequest,
    PrecheckRequest,
    StartImportRequest,
    UpdateImportRequest,
)
from app.services.prerecorded_import_media import ImportErrorDetail
from app.services.prerecorded_import_service import PrerecordedImportService, prerecorded_import_service


class _ImportRoute(APIRoute):
    """把导入业务错误转换为约定的 FastAPI detail。"""

    def get_route_handler(self):
        original = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                return await original(request)
            except ImportErrorDetail as exc:
                raise HTTPException(status_code=exc.status, detail=exc.detail) from exc

        return handle


router = APIRouter(prefix="/api/prerecorded-imports", tags=["prerecorded-imports"], route_class=_ImportRoute)


def get_import_service() -> PrerecordedImportService:
    """提供应用共用的导入服务及单 worker。"""
    return prerecorded_import_service


def _run_picker(slot: str) -> str | None:
    """打开系统原生文件选择器；用户取消时返回空值。"""
    prompt = "选择 A 机位视频" if slot == "cam_1" else "选择 B 机位视频"
    system = platform.system()
    candidates = {"Darwin": ("osascript",), "Windows": ("powershell",)}.get(system, ("zenity", "kdialog"))
    command = next((item for item in candidates if shutil.which(item)), None)
    if command is None:
        raise RuntimeError("当前系统没有可用的原生文件选择器，请粘贴视频的绝对路径")
    if command == "osascript":
        args = [command, "-e", f'POSIX path of (choose file with prompt "{prompt}" of type {{"public.movie"}})']
    elif command == "powershell":
        script = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; "
            "$d=New-Object System.Windows.Forms.OpenFileDialog; "
            f"$d.Title='{prompt}'; "
            "$d.Filter='Video files|*.mp4;*.mov;*.m4v;*.mkv;*.avi;*.webm|All files|*.*'; "
            "if($d.ShowDialog() -eq 'OK'){ $d.FileName }; $d.Dispose()"
        )
        args = [command, "-NoProfile", "-STA", "-Command", script]
    elif command == "zenity":
        args = [command, "--file-selection", f"--title={prompt}"]
    else:
        args = [command, "--title", prompt, "--getopenfilename", str(Path.home())]
    result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", timeout=300, check=False)
    if result.returncode == 0:
        return result.stdout.rstrip("\r\n") or None
    if command == "osascript" and "(-128)" in result.stderr:
        return None
    if command in {"zenity", "kdialog"} and result.returncode == 1 and not result.stderr.strip():
        return None
    raise subprocess.CalledProcessError(result.returncode, args, stderr=result.stderr)


@router.post("/pick-file")
def pick_file(payload: PickFileRequest) -> dict:
    """选择 A 或 B 机位的本机文件。"""
    try:
        path = _run_picker(payload.slot)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
        raise HTTPException(status_code=503, detail="无法打开本地文件选择器，请粘贴绝对路径") from exc
    return {"canceled": path is None, "path": path or ""}


@router.get("/defaults")
def defaults(service: PrerecordedImportService = Depends(get_import_service)) -> dict:
    """返回优先使用的导入保存位置。"""
    return service.defaults()


@router.post("/precheck")
def precheck(payload: PrecheckRequest, service: PrerecordedImportService = Depends(get_import_service)) -> dict:
    """执行只读媒体和存储检查。"""
    return service.precheck(payload).public_payload()


@router.post("", status_code=202, responses={200: {"description": "返回已有素材"}})
def start_import(
    payload: StartImportRequest,
    response: Response,
    service: PrerecordedImportService = Depends(get_import_service),
) -> dict:
    """创建导入任务或返回已有任务、素材。"""
    result = service.start(payload)
    if result["status"] == "existing":
        response.status_code = 200
    return result


@router.get("/jobs/active")
def active_job(service: PrerecordedImportService = Depends(get_import_service)) -> dict[str, ImportJob | None]:
    """查询进行中的任务。"""
    return {"job": service.active_job()}


@router.get("/jobs/{job_id}")
def get_job(job_id: str, service: PrerecordedImportService = Depends(get_import_service)) -> ImportJob:
    """查询导入任务的阶段与进度。"""
    return service.get_job(job_id)


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str, service: PrerecordedImportService = Depends(get_import_service)) -> ImportJob:
    """请求在下一检查点停止导入。"""
    return service.cancel(job_id)


@router.get("")
def list_imports(service: PrerecordedImportService = Depends(get_import_service)) -> dict:
    """列出已完成的导入素材。"""
    return {"items": service.list_imports()}


@router.get("/{take_id}")
def get_import(take_id: str, service: PrerecordedImportService = Depends(get_import_service)) -> dict:
    """读取导入素材和两路来源。"""
    return service.get_import(take_id)


@router.patch("/{take_id}")
def update_import(
    take_id: str,
    payload: UpdateImportRequest,
    service: PrerecordedImportService = Depends(get_import_service),
) -> dict:
    """更新登记清单中的展示标题和日期。"""
    return service.update_import(take_id, payload)


@router.delete("/{take_id}")
def delete_import(take_id: str, service: PrerecordedImportService = Depends(get_import_service)) -> dict:
    """删除没有分析引用的导入素材。"""
    return service.delete_import(take_id)
