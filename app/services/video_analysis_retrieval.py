"""Internal retrieval only; no HTTP endpoint or public URL."""
import hashlib
import os
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path

MAX_BYTES = 750 * 1024 * 1024
BLOCK = 256 * 1024

@contextmanager
def staged_video(store, name, *, remote_enabled, scratch=None):
    """Stage one original, verify length and available SHA256, clean up."""
    local = store.local_path(name)
    body = None
    try:
        remote = None
        if remote_enabled or name.startswith("r2__"):
            try:
                remote = store.client.get_object(Bucket=store.bucket, Key=store.key(name))
            except Exception as exc:
                code = str(getattr(exc, "response", {}).get("Error", {}).get("Code", ""))
                if code not in {"404", "NoSuchKey", "NotFound"} or name.startswith("r2__"):
                    raise
        if remote is not None:
            body = remote["Body"]
            size = int(remote["ContentLength"])
            expected = remote.get("Metadata", {}).get("sha256")
            source = "r2"
        else:
            body = local.open("rb")
            size = os.fstat(body.fileno()).st_size
            expected = None
            source = "local"
        if not 0 < size <= MAX_BYTES:
            raise ValueError("Invalid video size")
        root = Path(scratch or tempfile.gettempdir())
        if shutil.disk_usage(root).free < size + 64 * 1024 * 1024:
            raise RuntimeError("Insufficient temporary disk space")
        with tempfile.TemporaryDirectory(prefix="gcie-video-", dir=root) as directory:
            path = Path(directory) / ("original" + local.suffix.lower())
            digest = hashlib.sha256()
            count = 0
            with path.open("xb") as out:
                while True:
                    chunk = body.read(BLOCK)
                    if not chunk:
                        break
                    count += len(chunk)
                    if count > size:
                        raise ValueError("Video length mismatch")
                    digest.update(chunk)
                    out.write(chunk)
            if count != size or (expected and digest.hexdigest() != expected.lower()):
                raise ValueError("Video integrity mismatch")
            body.close()
            body = None
            yield path, {"source": source, "bytes": count, "sha256": digest.hexdigest(),
                         "remote_checksum_verified": bool(expected)}
    finally:
        if body is not None:
            body.close()

def authorized_original(db, video_id, student_id, session_id):
    from app.models import SessionVideo, CoachingSession
    from app.swing_analysis_store import OBSERVATION_ONLY_SOURCE
    video = db.get(SessionVideo, video_id)
    session = db.get(CoachingSession, session_id)
    if (not video or not session or session.student_id != student_id
        or video.student_id != student_id or video.session_id != session_id
        or video.video_type != "original_swing" or video.source == OBSERVATION_ONLY_SOURCE
        or not video.stored_filename):
        raise ValueError("Original video association not verified")
    return video

@contextmanager
def stage_development_job(db, job):
    from app.services.video_queue_config import development_queue
    from app.services.media_storage import r2_enabled
    from app.video_store import VIDEO_STORAGE
    development_queue()  # fail closed outside mounted Dev service
    video = authorized_original(db, job["video_id"], job["student_id"], job["session_id"])
    with staged_video(VIDEO_STORAGE, video.stored_filename, remote_enabled=r2_enabled()) as result:
        yield result
