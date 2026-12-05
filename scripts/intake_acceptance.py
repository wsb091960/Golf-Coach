"""Isolated acceptance. Disposable SQLite database, synthetic media and no live mail."""
import base64, os, secrets, sys, tempfile, time, uuid, json
from pathlib import Path
from unittest.mock import Mock
from fastapi import FastAPI
from fastapi.testclient import TestClient

def run(live=False, bridge=False):
    if live and (os.getenv("RENDER_SERVICE_NAME") != "golf-coach-pr31-r2-dev" or os.getenv("MEDIA_STORAGE_BACKEND") != "r2"):
        raise RuntimeError("Wrong acceptance target")
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(DATABASE_URL="sqlite:///"+tmp+"/isolated.db", GOLF_INTAKE_DEV="1",
            GOLF_PUBLIC_URL="https://golf-coach-pr31-r2-dev.onrender.com", GOLF_INTAKE_SYNC_KEY=secrets.token_hex(32),
            GOLF_INTAKE_SIGNING_KEY=secrets.token_hex(32), MEDIA_STORAGE_BACKEND="r2")
        from app.intake import portal as p
        from app.routers.auth import GolfOwnerAuthMiddleware
        from app.video_store import VIDEO_STORAGE as storage
        from app.database import Base, SessionLocal, engine
        from app.models import Student, CoachingSession, SessionVideo, CRMStudentLink
        Base.metadata.create_all(engine)
        now = [time.time()]
        app = FastAPI()
        app.add_middleware(GolfOwnerAuthMiddleware)
        p.install(app, lambda: now[0])
        if not live:
            storage._client = Mock()
            storage.save_file = lambda name, path, mime: objects.update({name:path.read_bytes()})
            storage.read_bytes = lambda name: objects[name]
            storage.delete = lambda name: objects.pop(name)
        objects = {}
        auth = {"X-Intake-Key":os.environ["GOLF_INTAKE_SYNC_KEY"]}
        c = TestClient(app, base_url=p.ORIGIN, headers={"origin":p.ORIGIN})
        video = base64.b64decode(Path(__file__).with_name("green.mp4.b64").read_bytes())
        def call(action, payload):
            r=c.post("/integrations/crm/"+action, json=payload, headers=auth)
            assert r.status_code==200, (action, r.status_code)
            return r.json()
        def submit(invite):
            secret={"token":invite["url"].split("#token=")[1]}
            path="/learn/upload-access/redeem"
            assert c.post(path,json=secret,headers={"origin":"https://example.org"}).status_code==403
            assert c.post(path,json=secret).status_code==200
            assert c.post(path,json=secret).status_code==410
            assert c.post("/learn/submit").status_code==409
            def put(slot):
                return c.post("/learn/clip?slot="+slot,content=video,headers={"Content-Type":"video/mp4"})
            assert put("XX").status_code==422
            for slot in sorted(p.SLOTS):
                response=put(slot)
                assert response.status_code==200 and response.json()["duplicate"] is False, response.status_code
            assert put("FO1").json()["duplicate"] is True
            assert c.post("/learn/submit").status_code==200
            assert put("FO1").status_code==403
            with SessionLocal() as db:
                rows=db.query(SessionVideo).all()
                assert len(rows)==4
                for row in rows:
                    assert db.get(CoachingSession,row.session_id).student_id==row.student_id
                    assert db.get(CRMStudentLink,1).student_id==row.student_id
                    assert storage.read_bytes(row.stored_filename)==video
            return {"ok":True}
        try:
            if bridge:
                for line in sys.stdin:
                    action,payload=json.loads(line)
                    result=submit(payload) if action=="submit" else call(action,payload)
                    print(json.dumps(result),flush=True)
                return
            payload=dict(lesson_id=str(uuid.uuid4()),crm_contact_id=1,first_name="Test",last_name="Golfer",
                email="acceptance@example.com",lesson_type="Free video golf lesson")
            assert c.post("/integrations/crm/lessons",json=payload).status_code==403
            assert c.post("/learn/submit").status_code==403
            assert c.get("/learn/upload").status_code==200
            a=call("lessons",payload)
            assert call("lessons",payload)==a
            submit(a)
            assert call("lesson-status",payload)["submitted"]
            payload["lesson_id"]=str(uuid.uuid4())
            b=call("lessons",payload)
            assert a!=b
            now[0]+=604801
            assert c.post("/learn/upload-access/redeem",json={"token":b["url"].split("#token=")[1]}).status_code==410
            with SessionLocal() as db:
                assert db.query(Student).count()==1 and db.query(CoachingSession).count()==2
        finally:
            with SessionLocal() as db:
                for row in db.query(SessionVideo):
                    storage.delete(row.stored_filename)
        print("INTAKE PASS: scoped access, replay, expiry, 4 clips, byte readback, dedup, student mapping, submit, cleanup. Live R2:",live,flush=True)

if __name__=="__main__":
    run("--live" in sys.argv, "--bridge" in sys.argv)
