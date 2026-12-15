import os as _os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from app.services.job_artifact_location import LocationUnavailable
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

# 导入各个模块的路由
from app.api.routes_analysis import router as analysis_router
from app.api.routes_analysis_modules import router as analysis_modules_router
from app.api.routes_analysis_roster import router as analysis_roster_router
from app.api.routes_calibration import manual_router as manual_calibration_router
from app.api.routes_calibration import router as calibration_router
from app.api.routes_camera import router as camera_router
from app.api.routes_coding_actions import router as coding_actions_router
from app.api.routes_field_sessions import router as field_sessions_router
from app.api.routes_metric_court_scene import router as metric_court_scene_router
from app.api.routes_prerecorded_imports import router as prerecorded_imports_router
from app.api.routes_recording import router as recording_router
from app.api.routes_scoring_calibration import router as scoring_calibration_router
from app.api.routes_segment_editing import router as segment_editing_router
from app.api.routes_segment_editing import router2 as analysis_batch_router
from app.api.routes_showcase import router as showcase_router
from app.api.routes_storage import router as storage_router
from app.api.routes_sync_recording import router as sync_recording_router
from app.api.routes_timeline_events import router as timeline_events_router
from app.api.routes_vidat import router as vidat_router
from app.api.routes_video import router as video_router

# 导入配置和日志设置
from app.core.config import get_settings
from app.core.api_auth import local_documentation_enabled, require_api_token, validate_api_auth_configuration
from app.core.logging import configure_logging
from app.core.upload_limit import UploadBodyLimitMiddleware
from app.database import init_db
from app.services.mock_analysis import (
    recover_zombie_jobs,
    start_analysis_worker,
    start_tmp_cleanup_scheduler,
    stop_analysis_worker,
    stop_tmp_cleanup_scheduler,
)
from app.services.prerecorded_import_service import prerecorded_import_service
from app.services.timing_backfill import start_timing_backfill

# 配置日志系统
configure_logging()
# 获取应用设置
settings = get_settings()
validate_api_auth_configuration()


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize durable services before serving requests and stop workers on exit."""
    init_db()
    recover_zombie_jobs()
    start_tmp_cleanup_scheduler()
    start_analysis_worker()
    _cleanup_stale_leases()
    # 扫描未完成的导入任务，恢复在后台执行。
    prerecorded_import_service.start_recovery()
    # 异步后台补写缺失的 registered video PTS sidecar；失败仅告警，不阻塞启动
    start_timing_backfill()
    try:
        yield
    finally:
        stop_analysis_worker()
        stop_tmp_cleanup_scheduler()


# 初始化 FastAPI 应用
app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="匹克球视频上传、标定及运动分析的 MVP 后端基础框架。",
    lifespan=lifespan,
    docs_url=None,
    openapi_url=None,
    redoc_url=None,
)


def _require_local_documentation(request: Request) -> None:
    if not local_documentation_enabled(request):
        raise HTTPException(status_code=404, detail="Not Found")


@app.get("/openapi.json", include_in_schema=False)
async def local_openapi(request: Request):
    _require_local_documentation(request)
    return JSONResponse(app.openapi())


@app.get("/docs", include_in_schema=False)
async def local_swagger(request: Request):
    _require_local_documentation(request)
    return get_swagger_ui_html(openapi_url="/openapi.json", title=f"{settings.app_name} API")


@app.get("/redoc", include_in_schema=False)
async def local_redoc(request: Request):
    _require_local_documentation(request)
    return get_redoc_html(openapi_url="/openapi.json", title=f"{settings.app_name} API")

# 添加跨域资源共享 (CORS) 中间件
@app.exception_handler(LocationUnavailable)
async def artifact_location_unavailable(request: Request, exc: LocationUnavailable):
    return JSONResponse(status_code=503, content={"code": exc.code, "message": str(exc), "details": None})


app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_headers=["*"],
    allow_methods=["*"],
    allow_origins=settings.cors_origins,
)


app.add_middleware(UploadBodyLimitMiddleware)

# 注册各个功能模块的路由
app.include_router(video_router)
app.include_router(storage_router)
app.include_router(prerecorded_imports_router)
app.include_router(vidat_router)
app.include_router(calibration_router)
app.include_router(manual_calibration_router)
app.include_router(metric_court_scene_router)
app.include_router(camera_router)
app.include_router(recording_router)
app.include_router(sync_recording_router)
app.include_router(showcase_router)
app.include_router(analysis_router)
app.include_router(analysis_modules_router)
app.include_router(analysis_roster_router)
app.include_router(field_sessions_router)
app.include_router(timeline_events_router)
app.include_router(coding_actions_router)
app.include_router(segment_editing_router)
app.include_router(analysis_batch_router)
app.include_router(scoring_calibration_router)

# 挂载双摄短录测试首帧静态目录
_TEST_FRAMES_DIR = str(settings.resolved_static_test_frames_dir)
_os.makedirs(_TEST_FRAMES_DIR, exist_ok=True)
app.mount("/api/sync-recordings/test-frames", StaticFiles(directory=_TEST_FRAMES_DIR), name="test_frames")


@app.middleware("http")
async def protect_api_routes(request: Request, call_next):
    """Protect every /api route and mount at one boundary, without per-route decorators."""
    path = request.url.path
    is_api_path = path == "/api" or path.startswith("/api/")
    is_manual_calibration_path = path == "/calibration" or path.startswith("/calibration/")
    if (is_api_path or is_manual_calibration_path) and request.method != "OPTIONS":
        try:
            require_api_token(authorization=request.headers.get("authorization"))
        except HTTPException as exc:
            return JSONResponse(
                status_code=exc.status_code,
                content={"detail": exc.detail},
                headers=exc.headers,
            )
    return await call_next(request)


def _cleanup_stale_leases() -> None:
    try:
        from app.camera.camera_lease_service import CameraLeaseManager
        from app.database import get_session_factory

        mgr = CameraLeaseManager(get_session_factory)
        mgr.cleanup_stale_leases()
    except Exception:
        pass
    try:
        from app.camera.capture_recovery import recover_orphan_recordings

        recover_orphan_recordings()
    except Exception:
        pass


@app.get("/health")
def health_check() -> dict[str, str]:
    """
    健康检查接口，用于确认服务是否正常运行
    """
    return {"status": "ok"}
