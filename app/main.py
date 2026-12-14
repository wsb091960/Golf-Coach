from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from app.routers.coach_assistant import router as coach_assistant_router

from app.database import Base, engine
from app.gcie import models as gcie_models
from app.gcie import generated_models as gcie_generated_models
from app.gcie.router import router as gcie_router
from app.routers.gapping import router as gapping_router
from app.routers.analysis import router as analysis_router
from app.routers.dashboard import router as dashboard_router
from app.routers.public_home import router as public_home_router
from app.routers.auth import router as auth_router, GolfOwnerAuthMiddleware
from app.routers.importer import router as importer_router
from app.routers.sessions import router as sessions_router
from app.routers.ball_flight_simulator import router as ball_flight_simulator_router
from app.routers.d_plane_lab import router as d_plane_lab_router
from app.routers.swing_geometry_lab import router as swing_geometry_lab_router
from app.routers.students import router as students_router
from app.routers.videos import router as videos_router
from app.routers.mediapipe_assets import router as mediapipe_assets_router
from app.routers.ocr_assets import router as ocr_assets_router
from app.routers.biomechanics import router as biomechanics_router
from app.routers import crm_sync as crm_sync_router
from app.mcp.simulator_server import mcp as simulator_mcp, http_app as simulator_mcp_http_app

APP_DIR = Path(__file__).resolve().parent
STATIC_DIR = APP_DIR / "static"

Base.metadata.create_all(bind=engine)

@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Mounted MCP applications do not start their own lifespan, so the host
    # must own the SDK session manager explicitly.
    async with simulator_mcp.session_manager.run():
        yield


app = FastAPI(
    title="WSBCO Golf Coach",
    version="5.3A",
    lifespan=lifespan,
)

app.add_middleware(GolfOwnerAuthMiddleware)

app.mount(
    "/static",
    StaticFiles(directory=str(STATIC_DIR)),
    name="static",
)

from app.routers.diagnostic_preview import router as diagnostic_preview_router
app.include_router(diagnostic_preview_router)
app.include_router(auth_router)
import os
from app.routers import coach_calendar
app.state.calendar_enabled = coach_calendar.enabled()
logging.getLogger("uvicorn.error").info("Coach Calendar enabled=%s", app.state.calendar_enabled)
if app.state.calendar_enabled:
    logging.getLogger("uvicorn.access").addFilter(coach_calendar.HideCode())
    app.include_router(coach_calendar.router)
    if os.getenv("GOLF_INTAKE_DEV") == "1":
        from app.routers import lesson_schedule
        app.include_router(lesson_schedule.router)
app.include_router(public_home_router)
app.include_router(dashboard_router)
app.include_router(coach_assistant_router)
app.include_router(students_router)
app.include_router(sessions_router)
app.include_router(gcie_router)
app.include_router(ball_flight_simulator_router)
app.include_router(d_plane_lab_router)
app.include_router(swing_geometry_lab_router)
app.include_router(importer_router)
app.include_router(analysis_router)
app.include_router(videos_router)
app.include_router(mediapipe_assets_router)
app.include_router(ocr_assets_router)
app.include_router(biomechanics_router)
app.include_router(gapping_router)

@app.get("/health", name="health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "app": "WSBCO Golf Coach",
        "version": app.version,
        "database": "sqlite",
    }

# Register the static workspace routes before the legacy /{analysis_id} route,
# so paths such as /swing-analysis/new are not treated as analysis IDs.
from app.routers import swing_analysis_workspace as swing_analysis_workspace_router
app.include_router(swing_analysis_workspace_router.router)

from app.routers import swing_analysis as swing_analysis_router
app.include_router(swing_analysis_router.router)

from app.routers import swing_analysis_launch as swing_analysis_launch_router
app.include_router(swing_analysis_launch_router.router)

from app.routers import swing_analysis_assist as swing_analysis_assist_router
app.include_router(swing_analysis_assist_router.router)

app.include_router(crm_sync_router.router)

# Stateless, metric-only MCP endpoint used by the standalone simulator.
# It has no connection to the student/session or CRM data workflows.
app.mount("/mcp", simulator_mcp_http_app, name="simulator_mcp")

if os.getenv("RENDER_SERVICE_NAME") == "golf-coach-pr31-r2-dev":
    from app.routers.r2_diagnostics import router as r2_diagnostics_router
    app.include_router(r2_diagnostics_router)
    if (os.getenv('RENDER_GIT_COMMIT') and os.getenv('R2_DIAGNOSTIC_ACCEPT_SHA') == os.getenv('RENDER_GIT_COMMIT')):
        import subprocess, sys
        try:
            result = subprocess.run([sys.executable, '-m', 'app.routers.r2_diagnostics'], timeout=180, check=False)
            print('GC-R2-DIAG-01 acceptance exit:', result.returncode, flush=True)
        except subprocess.TimeoutExpired:
            print('GC-R2-DIAG-01 acceptance timed out; cleanup not confirmed', flush=True)

if os.getenv("GOLF_INTAKE_DEV") == "1":
    from app.intake.portal import install
    install(app)
    from scripts.ipad_demo import install as install_ipad_demo
    install_ipad_demo()

# Explicit one-commit development probe. No public diagnostic endpoint.
if (os.getenv("RENDER_SERVICE_NAME") == "golf-coach-pr31-r2-dev"
        and os.getenv("RENDER_GIT_COMMIT")
        and os.getenv("GOLF_INTAKE_PROBE_SHA") == os.getenv("RENDER_GIT_COMMIT")):
    import subprocess, sys
    result = subprocess.run([sys.executable, "-m", "scripts.intake_acceptance", "--live"],
                            capture_output=True, timeout=180)
    print("05B private R2 acceptance:", "PASS (four byte comparisons, scope, expiry, workspace, lifecycle, HTTP 206, cleanup)"
          if result.returncode == 0 and b"Live R2: True" in result.stdout else "FAILED", flush=True)

# GC-SIM-02F: experimental simulator, development service only.
app.state.experimental_biomechanics_enabled = os.getenv("RENDER_SERVICE_NAME") == "golf-coach-pr31-r2-dev"
if app.state.experimental_biomechanics_enabled:
    from app.experimental_biomechanics.api import router as experimental_biomechanics_router
    app.include_router(experimental_biomechanics_router)

# One-time synthetic acceptance on the named development disk.
if app.state.calendar_enabled and os.getenv("GOLF_INTAKE_DEV") == "1":
    try:
        from scripts.calendar_acceptance import run
        run()
    except Exception as exc:
        print("GC-CALENDAR-03 failed", type(exc).__name__, getattr(exc,"status_code",0), flush=True)
