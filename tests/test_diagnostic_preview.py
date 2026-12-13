from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from app.routers import diagnostic_preview as preview

@pytest.mark.parametrize("flag,owner,status", [("0", "owner", 404), ("1", None, 403), ("0", None, 404)])
def test_preview_denied(monkeypatch, flag, owner, status):
    monkeypatch.setenv("GCIE_DIAGNOSTIC_PREVIEW", flag)
    request = SimpleNamespace(state=SimpleNamespace(golf_owner=owner))
    with pytest.raises(HTTPException) as exc:
        preview.performance_diagnostic(request)
    assert exc.value.status_code == status

def test_owner_preview(monkeypatch):
    monkeypatch.setenv("GCIE_DIAGNOSTIC_PREVIEW", "1")
    monkeypatch.setattr(preview.templates, "TemplateResponse", lambda **kw: kw)
    request = SimpleNamespace(state=SimpleNamespace(golf_owner="owner"))
    assert preview.performance_diagnostic(request)["name"] == "diagnostic_preview.html"
