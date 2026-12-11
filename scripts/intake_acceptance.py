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
        from app.routers import auth as owner, swing_analysis_workspace, videos
        from app.models import SwingAnalysis
        from datetime import timedelta
        Base.metadata.create_all(engine)
        now = [time.time()]
        app = FastAPI()
        app.add_middleware(GolfOwnerAuthMiddleware)
        p.install(app, lambda: now[0])
        app.include_router(swing_analysis_workspace.router)
        app.include_router(videos.router)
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
        def submit(invite, lesson_ref=None):
            secret={"token":invite["url"].split("#token=")[1]}
            path="/learn/upload-access/redeem"
            assert c.post(path,json=secret,headers={"origin":"https://example.org"}).status_code==403
            assert c.post(path,json=secret).status_code==200
            assert c.post(path,json=secret).status_code==410
            assert c.post("/learn/submit").status_code==409
            def put(slot):
                return c.post("/learn/clip?slot="+slot,content=video,headers={"Content-Type":"video/quicktime" if slot=="DTL2" else "video/mp4","X-Clip-Filename":"swing%20"+slot+(".mov" if slot=="DTL2" else ".mp4")})
            assert put("XX").status_code==422
            for slot in sorted(p.SLOTS):
                response=put(slot)
                assert response.status_code==200 and response.json()["duplicate"] is False, response.status_code
            assert put("FO1").json()["duplicate"] is True
            assert c.post("/learn/submit?onform_consent=true").status_code==200
            assert put("FO1").status_code==403
            with SessionLocal() as db:
                lesson = db.get(p.IntakeLesson, lesson_ref) if lesson_ref else db.query(p.IntakeLesson).filter_by(submitted=True).one()
                rows=db.query(SessionVideo).filter_by(session_id=lesson.session_id).all()
                assert len(rows)==4
                for row in rows:
                    assert db.get(CoachingSession,row.session_id).student_id==row.student_id
                    assert db.get(CRMStudentLink,1).student_id==row.student_id
                    assert storage.read_bytes(row.stored_filename)==video
                analyses=db.query(SwingAnalysis).filter_by(session_id=lesson.session_id).all()
                assert len(analyses)==len({a.original_video_id for a in analyses})==4
                ref=lesson.id
                route="/swing-analysis/"+analyses[0].id+"/coaching"
                assert c.get(route).status_code==401 and c.get("/coach/intake").status_code==401
                assert c.post("/coach/intake/"+ref+"/under_review").status_code==401
                login=secrets.token_hex(32)
                db.add(owner.GolfSession(token_hash=owner.digest(login),owner_email=owner.owner_email(),
                                           expires_at=owner.now_utc()+timedelta(minutes=5)))
                db.commit()
                coach=TestClient(app,base_url=p.ORIGIN,headers={"origin":p.ORIGIN},follow_redirects=False)
                coach.cookies.set(owner.SESSION_COOKIE,login)
                queue=coach.get("/coach/intake")
                assert queue.status_code==200 and "Video Received" in queue.text and "Open swing analysis" in queue.text
                stage_url="/coach/intake/"+ref+"/"
                assert coach.post(stage_url+"completed").status_code==409
                assert coach.post(stage_url+"under_review",headers={"origin":"https://example.org"}).status_code==403
                assert coach.post(stage_url+"under_review",headers={"origin":"null","sec-fetch-site":"same-site"}).status_code==403
                assert coach.post(stage_url+"under_review",headers={"origin":"null","sec-fetch-site":"same-origin"}).status_code==303
                assert "Under Review" in coach.get("/coach/intake").text
                page=coach.get(route)
                assert page.status_code==200 and page.text.count("data-video-player")==4
                assert "data-video-timeline" in page.text and "0.25×" in page.text and "data-video-speed" in page.text
                if not live:
                    from unittest.mock import patch
                    from fastapi.responses import Response
                    evidence_url = "/swing-analysis/"+analyses[0].id+"/workspace/lesson-evidence"
                    image = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jVxkAAAAASUVORK5CYII=")
                    media = {}
                    with patch.object(swing_analysis_workspace.ONFORM_STORAGE,"save_bytes",side_effect=lambda key,data,mime:media.update({key:data})), patch.object(swing_analysis_workspace.ONFORM_STORAGE,"response",side_effect=lambda req,key:Response(media[key])):
                        files = {"screenshot":("overlay.png",image,"image/png")}
                        attrs = {"kind":"overlay","position":"P7","seconds":"1.25"}
                        assert c.post(evidence_url,files=files,data=attrs).status_code == 401
                        for denied in ({"origin":"null"}, {"origin":"null","sec-fetch-site":"same-site"}, {"origin":"https://attacker.example","sec-fetch-site":"same-origin"}):
                            assert coach.post(evidence_url,files=files,data=attrs,headers=denied).status_code==403
                        for position in ("P7","P6"):
                            attrs["position"] = position
                            reply = coach.post(evidence_url,files=files,data=attrs,headers={"origin":"null","sec-fetch-site":"same-origin"})
                            assert reply.status_code == 303, reply.text
                        import hashlib
                        key = hashlib.sha256(image).hexdigest()
                        review_url=evidence_url.replace("lesson-evidence","lesson-review")
                        form={"action":"approve","source":key}
                        assert coach.post(review_url,data=form).status_code==409
                        draft={**form,"action":"draft","observation":"Lead wrist visible","problem":"Check start line","drill":"Start-line gate","raw":"−11","basis":"estimated","units":"degrees"}
                        assert c.post(review_url,data=draft).status_code==401
                        for denied in ({"origin":"null"}, {"origin":"null","sec-fetch-site":"same-site"}, {"origin":"https://attacker.example","sec-fetch-site":"same-origin"}):
                            assert coach.post(review_url,data=draft,headers=denied).status_code==403
                        for headers in ({"origin":p.ORIGIN}, {"origin":"null","sec-fetch-site":"same-origin"}):
                            assert coach.post(review_url,data=draft,headers=headers).status_code==303
                        assert "Approved lesson report" not in coach.get(route).text
                        assert coach.post(review_url,data=form,headers={"origin":"null","sec-fetch-site":"same-origin"}).status_code==303
                        assert "Approved lesson report" in coach.get(route).text
                        assert len(media)==1
                        saved = next(iter(media))
                        private_url=evidence_url.replace("lesson-evidence","onform-screenshot/")+saved
                        assert coach.get(private_url).content==image and c.get(private_url).status_code==401
                        assert "P6" in coach.get(route).text
                        assert coach.get(private_url.replace(analyses[0].id,analyses[1].id,1)).status_code==404
                        # Distinct valid PNGs for all ten positions; insert a unique
                        # ancillary text chunk before IEND without changing pixels.
                        import struct, zlib
                        def position_png(position):
                            payload = b"Position\\x00" + position.encode("ascii")
                            chunk = b"tEXt" + payload
                            return image[:-12] + struct.pack(">I",len(payload)) + chunk + struct.pack(">I",zlib.crc32(chunk)&0xffffffff) + image[-12:]
                        expected = {}
                        for n in range(1,11):
                            position = f"P{n}"
                            data = position_png(position)
                            digest = hashlib.sha256(data).hexdigest()
                            fields = {"kind":"overlay" if n%2 else "numerical","position":position,"seconds":str(n/10),"ocr_text":position}
                            upload = {"screenshot":(position+".png",data,"image/png")}
                            for _ in range(2):
                                reply = coach.post(evidence_url,files=upload,data=fields)
                                assert reply.status_code==303, (position,reply.text)
                            measurement = {"action":"draft","source":digest,"raw":str(n),"corrected":str(n+1),"units":"degrees","basis":"measured" if n%2 else "estimated","confidence":"high","observation":"Synthetic test evidence","problem":"Synthetic test only","drill":"Synthetic test only"}
                            assert coach.post(review_url,data=measurement).status_code==303
                            expected[digest]=(position,data,fields,measurement)
                        assert len(media)==11
                        for invalid in ("P0","P11","not-a-position"):
                            assert coach.post(evidence_url,files=files,data={**attrs,"position":invalid}).status_code==422
                        with SessionLocal() as db:
                            persisted=db.get(SwingAnalysis,analyses[0].id)
                            records=json.loads(persisted.extra_metrics_json)["lesson_onform_evidence"]
                            assert len(records)==11
                            scoped={row["sha256"]:row for row in records}
                            for digest,(position,data,fields,measurement) in expected.items():
                                row=scoped[digest]
                                assert row["position"]==position and row["seconds"]==float(fields["seconds"])
                                assert row["kind"]==fields["kind"] and row["ocr_text"]==position
                                assert row["analysis_id"]==persisted.id and row["student_id"]==persisted.student_id
                                assert row["session_id"]==persisted.session_id and row["video_id"]==persisted.original_video_id
                                assert row["lesson_id"]==ref
                                assert len(row["reviews"])==1
                                for field in ("raw","corrected","units","basis","confidence"):
                                    assert row["reviews"][0][field]==measurement[field]
                                assert row["reviews"][0]["approved"] is False
                                url=evidence_url.replace("lesson-evidence","onform-screenshot/")+row["stored_filename"]
                                assert coach.get(url).content==data
                                assert c.get(url).status_code==401
                                assert coach.get(url.replace(analyses[0].id,analyses[1].id,1)).status_code==404
                        other_review=review_url.replace(analyses[0].id,analyses[1].id,1)
                        assert coach.post(other_review,data={"action":"approve","source":next(iter(expected))}).status_code==404
                        # Exercise GCIE-generated drafts through the actual review endpoint.
                        for digest,(position,data,fields,measurement) in expected.items():
                            generated={**measurement,"pattern":"push-draw","handedness":"right","club":"driver"}
                            assert coach.post(review_url,data={**generated,"pattern":"invalid"}).status_code==422
                            assert coach.post(review_url,data={**generated,"basis":"invalid"}).status_code==422
                            assert coach.post(review_url,data=generated).status_code==303
                            with SessionLocal() as db:
                                records=json.loads(db.get(SwingAnalysis,analyses[0].id).extra_metrics_json)["lesson_onform_evidence"]
                                review=next(row for row in records if row["sha256"]==digest)["reviews"][-1]
                                plan=review["gcie_draft"]
                                assert not review["approved"]
                                assert digest in plan and f"Swing position: {position};" in plan
                                assert "measurement basis: "+measurement["basis"] in plan
                                assert "PGA teaching framework" in plan and "fourteen principles" in plan
                                assert "PROVISIONAL / UNVERIFIED" in plan and "NOT measurements" in plan
                            assert coach.post(review_url,data={"action":"approve","source":digest}).status_code==303
                            with SessionLocal() as db:
                                records=json.loads(db.get(SwingAnalysis,analyses[0].id).extra_metrics_json)["lesson_onform_evidence"]
                                assert next(row for row in records if row["sha256"]==digest)["reviews"][-1]["approved"]


                for row in rows:
                    url="/sessions/"+row.session_id+"/videos/"+row.id
                    assert url+"/stream" in page.text and url+"/download" in page.text
                    assert c.get(url+"/download").status_code==401
                    assert row.original_filename.startswith("swing ")
                    assert c.get(url+"/stream").status_code==401
                    assert coach.post(url+"/delete").status_code==409
                    if live:
                        response=coach.get(url+"/stream",headers={"Range":"bytes=0-31"})
                        assert response.status_code==206 and response.content==video[:32]
                assert coach.post(stage_url+"completed").status_code==303
                assert "Completed" in coach.get("/coach/intake").text
                assert coach.post(stage_url+"under_review").status_code==409
                assert call("lesson-status",{"lesson_id":ref})["stage"]=="completed"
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
            assert call("lesson-status",payload)["stage"]=="awaiting_video"
            submit(a)
            assert call("lesson-status",payload)["submitted"]
            payload["lesson_id"]=str(uuid.uuid4())
            b=call("lessons",payload)
            assert a!=b
            now[0]+=604801
            assert c.post("/learn/upload-access/redeem",json={"token":b["url"].split("#token=")[1]}).status_code==410
            with SessionLocal() as db:
                assert db.query(Student).count()==1 and db.query(CoachingSession).count()==2
            # Repeat the four-clip workflow starting from a coach-selected student.
            with SessionLocal() as db:
                sid = db.query(Student).one().id
                login = secrets.token_hex(32)
                db.add(owner.GolfSession(token_hash=owner.digest(login), owner_email=owner.owner_email(),
                                         expires_at=owner.now_utc()+timedelta(minutes=5)))
                db.commit()
            manual = TestClient(app, base_url=p.ORIGIN, headers={"origin":p.ORIGIN}, follow_redirects=False)
            manual.cookies.set(owner.SESSION_COOKIE, login)
            ref = str(uuid.uuid4())
            create = {"student_id":sid, "request_id":ref}
            assert c.post("/coach/video-lessons/create", data=create).status_code == 401
            # Safari can send a null Origin for a same-origin navigation.
            for headers in (
                {"origin": "null", "sec-fetch-site": "same-origin"},
                {"origin": p.ORIGIN},
            ):
                assert manual.post("/coach/video-lessons/create", data=create, headers=headers).status_code == 303
            for headers in (
                {"origin": "null"},
                {"origin": "null", "sec-fetch-site": "same-site"},
                {"origin": "https://attacker.example", "sec-fetch-site": "same-origin"},
            ):
                assert manual.post("/coach/video-lessons/create", data=create, headers=headers).status_code == 403
            assert c.post("/coach/video-lessons/create", data=create,
                          headers={"origin": "null", "sec-fetch-site": "same-origin"}).status_code == 401
            assert c.post("/learn/upload-access/redeem", json={"token": "invalid"},
                          headers={"origin": "null", "sec-fetch-site": "same-origin"}).status_code == 403
            url = f"/coach/video-lessons/{ref}/invitation"
            form = {"action":"generate","request_id":str(uuid.uuid4())}
            import re
            def link():
                reply = manual.post(url, data=form)
                assert reply.status_code == 200
                return re.search(r'id="invite" readonly value="([^"]+)"', reply.text).group(1)
            first = link()
            assert link() == first
            assert manual.post(url, data={**form, "action":"revoke"}).status_code == 303
            assert c.post("/learn/upload-access/redeem", json={"token":first.split("#token=")[1]}).status_code == 410
            form["action"] = "renew"
            replacement = link()
            assert replacement != first
            submit({"url":replacement}, ref)
        finally:
            with SessionLocal() as db:
                for row in db.query(SessionVideo):
                    storage.delete(row.stored_filename)
        print("INTAKE PASS: scoped access, replay, expiry, 4 clips, byte readback, dedup, student mapping, submit, cleanup. Live R2:",live,flush=True)

if __name__=="__main__":
    run("--live" in sys.argv, "--bridge" in sys.argv)
