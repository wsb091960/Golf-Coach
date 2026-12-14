"""Internal Dev-only processing worker; not automatically started."""
import json
import time
from collections import Counter

def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS video_results (
        student_id TEXT NOT NULL, session_id TEXT NOT NULL,
        revision TEXT NOT NULL, sha256 TEXT NOT NULL, payload TEXT NOT NULL,
        PRIMARY KEY(student_id,session_id,revision,sha256))""")
    db.execute("""CREATE TABLE IF NOT EXISTS video_result_links (
        job_id TEXT PRIMARY KEY, sha256 TEXT NOT NULL)""")

def active(db, job):
    return db.execute("""SELECT * FROM video_jobs WHERE id=? AND token=?
        AND status='processing' AND lease_until>?""",
        (job["id"],job["token"],time.time())).fetchone()

def cached(queue, job, digest):
    with queue.transaction() as db:
        schema(db)
        row = active(db,job)
        if row is None:
            raise RuntimeError("Lease lost")
        result = db.execute("""SELECT payload FROM video_results WHERE
            student_id=? AND session_id=? AND revision=? AND sha256=?""",
            (row["student_id"],row["session_id"],row["revision"],digest)).fetchone()
        return json.loads(result[0]) if result else None

def complete(queue, job, digest, payload):
    encoded = json.dumps(payload,allow_nan=False)
    with queue.transaction() as db:
        schema(db)
        row = active(db,job)
        if row is None:
            return False
        db.execute("""INSERT OR IGNORE INTO video_results VALUES (?,?,?,?,?)""",
            (row["student_id"],row["session_id"],row["revision"],digest,encoded))
        db.execute("INSERT INTO video_result_links VALUES (?,?)",(row["id"],digest))
        db.execute("""UPDATE video_jobs SET status='processed', token=NULL,
            lease_until=NULL WHERE id=?""",(row["id"],))
        return True

def renew(queue, job, seconds=300):
    with queue.transaction() as db:
        if active(db,job) is None:
            raise RuntimeError("Lease lost")
        db.execute("UPDATE video_jobs SET lease_until=? WHERE id=?",
                   (time.time()+seconds,job["id"]))

def process_one(db):
    from app.services.video_queue_config import development_queue
    from app.services.video_analysis_retrieval import stage_development_job
    from app.services.video_analysis_processing import probe_video
    from app.services.video_analysis_frames import prepared_frames
    queue = development_queue()
    job = queue.claim(lease_seconds=300)
    if job is None:
        return None
    try:
        with stage_development_job(db,job) as (path,info):
            digest = info["sha256"]
            renew(queue,job)
            payload = cached(queue,job,digest)
            reused = payload is not None
            if not reused:
                meta = probe_video(path)
                counts = Counter()
                dimensions = set()
                last = time.monotonic()
                for frame,image in prepared_frames(path,meta):
                    counts[frame["timestamp_status"]] += 1
                    dimensions.add((image.shape[1],image.shape[0]))
                    if time.monotonic()-last >= 30:
                        renew(queue,job)
                        last = time.monotonic()
                if not counts:
                    raise ValueError("No decoded frames")
                payload = {"metadata":meta,"timestamp_counts":dict(counts),
                           "dimensions":sorted(dimensions),"frame_count":sum(counts.values()),
                           "orientation_visually_verified":False}
        if not complete(queue,job,digest,payload):
            raise RuntimeError("Lease lost before completion")
        return {"job_id":job["id"],"reused":reused,"status":"processed"}
    except Exception:
        queue.finish(job["id"],job["token"],False)
        raise
