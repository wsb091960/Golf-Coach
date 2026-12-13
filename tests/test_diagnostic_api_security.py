from datetime import timedelta
from unittest.mock import Mock
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.routers import auth
from app.routers.diagnostic_api import build_router

def test_real_middleware_security(monkeypatch):
    engine=create_engine("sqlite://",connect_args={"check_same_thread":False},poolclass=StaticPool)
    auth.GolfSession.__table__.create(engine)
    factory=sessionmaker(bind=engine)
    monkeypatch.setattr(auth,"SessionLocal",factory)
    monkeypatch.setenv("GOLF_OWNER_EMAIL","coach@example.test")
    with factory.begin() as db:
        for token,email,delta in [("a"*64,"coach@example.test",60),("b"*64,"coach@example.test",-60),("c"*64,"other@example.test",60)]:
            db.add(auth.GolfSession(token_hash=auth.digest(token),owner_email=email,expires_at=auth.now_utc()+timedelta(seconds=delta)))
    service=Mock()
    service.create.return_value={"id":"a"}
    service.audit_history.return_value={"events":[]}
    service.recover.return_value={"id":"a","student_id":"s","status":"draft"}
    enabled=[True]
    app=FastAPI()
    app.add_middleware(auth.GolfOwnerAuthMiddleware)
    app.include_router(build_router(service,lambda:enabled[0]))
    url="/api/performance-diagnostic/assessments"
    body={"assessment_id":"a","student_id":"s"}
    with TestClient(app,base_url="https://testserver") as client:
        for token in ("","bad","b"*64,"c"*64):
            client.cookies.set(auth.SESSION_COOKIE,token)
            assert client.get(url+"/a/audit").status_code==401
            assert client.get(url+"/a/recovery-context").status_code==401
            assert client.post(url,json=body,headers={"origin":auth.public_origin()}).status_code==401
        client.cookies.set(auth.SESSION_COOKIE,"a"*64)
        assert client.post(url,json=body,headers={"origin":"https://other.example"}).status_code==403
        service.create.assert_not_called()
        service.audit_history.assert_not_called()
        enabled[0]=False
        assert client.get(url+"/a/audit").status_code==404
        assert client.get(url+"/a/recovery-context").status_code==404
        service.recover.assert_not_called()
        enabled[0]=True
        context=client.get(url+"/a/recovery-context",headers={"X-Owner":"spoof@example.test"})
        assert context.status_code==200
        assert context.headers["cache-control"]=="no-store"
        assert context.json()=={"owner":"coach@example.test","studentId":"s","assessmentId":"a"}
        service.recover.return_value["status"]="approved"
        assert client.get(url+"/a/recovery-context").status_code==409
        response=client.post(url,json=body,headers={"origin":auth.public_origin()})
        assert response.status_code==200
        assert response.headers["cache-control"]=="no-store"
        assert client.get(url+"/a/audit").status_code==200
        service.audit_history.assert_called_once_with("coach@example.test","a")
    engine.dispose()
