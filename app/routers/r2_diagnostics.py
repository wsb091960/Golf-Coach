"""Owner-only, development-only supervised R2 diagnostic interface."""
import fcntl
import json
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from diagnostic import guard, run
from app.routers.auth import owner_email, public_origin, same_origin_mutation
from app.services.media_storage import r2_client

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")
ROOT = Path("/opt/render/project/src/app/data")
CHECKS = (
    ("prior_diagnostic_cleanup", "Connection and isolated cleanup"),
    ("multipart_created", "Multipart upload created"),
    ("resume_reconciled", "Upload resume reconciliation"),
    ("multipart_second_part", "Second part verified"),
    ("private_sha256_readback", "Private readback and SHA-256 integrity"),
    ("deletion_and_cleanup_confirmed", "Deletion and cleanup verified"),
)

def enabled():
    try:
        guard(os.environ)
        return (public_origin() == "https://golf-coach-pr31-r2-dev.onrender.com"
                and ROOT.is_mount() and ROOT.is_dir())
    except RuntimeError:
        return False

def authorize(request):
    if not enabled():
        raise HTTPException(404, "Diagnostic unavailable")
    if not getattr(request.state, "golf_owner", None) or request.state.golf_owner != owner_email():
        raise HTTPException(403, "Owner access required")

def read_report():
    try:
        return json.loads((ROOT / "r2-diagnostic-status.json").read_text())
    except (OSError, ValueError):
        return {}

def save_report(report):
    with tempfile.NamedTemporaryFile(mode="w", dir=ROOT, delete=False) as f:
        name = f.name
        try:
            json.dump(report, f)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            Path(name).unlink(missing_ok=True)
            raise
    try:
        os.replace(name, ROOT / "r2-diagnostic-status.json")
    finally:
        Path(name).unlink(missing_ok=True)

def execute(acceptance_commit=None):
    # Cross-process lock protects the runner's reserved-prefix cleanup.
    with (ROOT / "r2-diagnostic.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise HTTPException(409, "A diagnostic is already running")
        old = read_report()
        if acceptance_commit and old.get("acceptance_commit") == acceptance_commit:
            return old
        if time.time() - old.get("started_epoch", 0) < 60:
            raise HTTPException(429, "Wait one minute between diagnostic runs")
        record = {"status": "running", "started_epoch": time.time(),
                  "last_success": old.get("last_success"), "checks": []}
        if acceptance_commit or old.get("acceptance_commit"):
            record["acceptance_commit"] = acceptance_commit or old["acceptance_commit"]
        save_report(record)
        try:
            result = run(r2_client, os.environ)
            record["checks"] = [key for key, _ in CHECKS if key in result.get("checks", [])]
            record["status"] = "passed" if result.get("passed") and len(record["checks"]) == len(CHECKS) else "failed"
        except Exception:
            record["status"] = "failed"
        record["finished"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        if record["status"] == "passed":
            record["last_success"] = record["finished"]
        save_report(record)
        return record

@router.get("/r2-diagnostics", response_class=HTMLResponse)
def page(request: Request):
    authorize(request)
    return templates.TemplateResponse(request=request, name="r2_diagnostics.html",
        context={"page_title": "R2 Storage Diagnostics", "report": read_report(), "checks": CHECKS})

@router.post("/r2-diagnostics/run")
def start(request: Request):
    authorize(request)
    if not same_origin_mutation(request):
        raise HTTPException(403, "Use the Golf Coach dashboard")
    execute()
    return RedirectResponse("/r2-diagnostics", status_code=303)

if __name__ == "__main__":
    # Explicit SHA-bound one-off development acceptance, never a public route.
    sha = os.getenv("RENDER_GIT_COMMIT", "")
    if not sha or os.getenv("R2_DIAGNOSTIC_ACCEPT_SHA") != sha or not enabled():
        print("GC-R2-DIAG-01 acceptance disabled or wrong environment", flush=True)
        raise SystemExit(2)
    report = execute(acceptance_commit=sha)
    passed = report.get("status") == "passed" and len(report.get("checks", [])) == len(CHECKS)
    print("GC-R2-DIAG-01 live acceptance:", "PASS" if passed else "FAIL",
          "checks", len(report.get("checks", [])), "of", len(CHECKS), flush=True)
    raise SystemExit(0 if passed else 1)
