"""Owner-only synthetic diagnostic preview; no persistence or student lookup."""
import os
from fastapi import APIRouter, HTTPException, Request
from fastapi.templating import Jinja2Templates

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

@router.get("/performance-diagnostic", name="performance_diagnostic")
def performance_diagnostic(request: Request):
    if os.getenv("GCIE_DIAGNOSTIC_PREVIEW") != "1":
        raise HTTPException(404)
    if not getattr(request.state, "golf_owner", None):
        raise HTTPException(403)
    return templates.TemplateResponse(request=request, name="diagnostic_preview.html", context={"page_title": "Performance Diagnostic"})
