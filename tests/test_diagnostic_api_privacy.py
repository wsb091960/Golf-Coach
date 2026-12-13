from unittest.mock import Mock
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.routers.diagnostic_api import build_router, MAX_BODY_BYTES
from app.gcie import diagnostic_authorization

def test_private_request_boundary(monkeypatch):
    monkeypatch.setattr(diagnostic_authorization,"owner_email",lambda:"coach@example.test")
    service=Mock()
    service.create.return_value={"id":"a"}
    app=FastAPI()
    @app.middleware("http")
    async def identity(request,call_next):
        request.state.golf_owner="coach@example.test"
        return await call_next(request)
    app.include_router(build_router(service,lambda:True))
    url="/api/performance-diagnostic/assessments"
    with TestClient(app) as client:
        for response in (
            client.post(url,json={"assessment_id":"a","student_id":"s","private":"sensitive student note"}),
            client.post(url,content=b'{"private":"sensitive student note"',headers={"content-type":"application/json"}),
        ):
            assert response.status_code==422
            assert "sensitive student note" not in response.text
            assert response.headers["cache-control"]=="no-store"
        response=client.post(url,content=b"x"*(MAX_BODY_BYTES+1))
        assert response.status_code==413
        assert response.headers["cache-control"]=="no-store"
        response=client.post(url,content=iter([b"x"*32768,b"x"*32768,b"x"]),headers={"content-type":"application/json"})
        assert response.status_code==413
        service.create.assert_not_called()
        assert client.post(url,json={"assessment_id":"a","student_id":"s"}).status_code==200
        service.create.assert_called_once()
