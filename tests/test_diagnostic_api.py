from fastapi import FastAPI
from fastapi.testclient import TestClient
from unittest.mock import Mock
from app.routers.diagnostic_api import build_router
from app.gcie import diagnostic_authorization

def test_api_boundary(monkeypatch):
    monkeypatch.setattr(diagnostic_authorization,"owner_email",lambda:"coach@example.test")
    service=Mock()
    service.create.return_value={"id":"a","revision":1}
    service.read.return_value={"id":"a"}
    enabled=[False]
    principal=[None]
    app=FastAPI()
    @app.middleware("http")
    async def identity(request,call_next):
        request.state.golf_owner=principal[0]
        return await call_next(request)
    app.include_router(build_router(service,lambda:enabled[0]))
    client=TestClient(app)
    url="/api/performance-diagnostic/assessments"
    body={"assessment_id":"a","student_id":"s"}
    assert client.post(url,json=body).status_code==404
    enabled[0]=True
    assert client.post(url,json=body,headers={"X-Owner":"coach@example.test"}).status_code==403
    service.create.assert_not_called()
    principal[0]="coach@example.test"
    assert client.post(url,json={**body,"principal":"coach@example.test"}).status_code==422
    response=client.post(url,json=body)
    assert response.status_code==200
    assert response.headers["cache-control"]=="no-store"
    service.create.assert_called_once_with("coach@example.test",assessment_id="a",student_id="s",session_id=None)
    assert client.post(url+"/a/approve",json={"revision":True}).status_code==422
    service.approve_draft.assert_not_called()
    service.read.side_effect=LookupError()
    assert client.get(url+"/a").status_code==404
    service.read.side_effect=ValueError("private detail")
    response=client.get(url+"/a")
    assert response.status_code==409
    assert "private detail" not in response.text
