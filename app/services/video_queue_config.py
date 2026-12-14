import os
from pathlib import Path
from app.services.video_analysis_queue import VideoQueue

DEV_SERVICE = "golf-coach-pr31-r2-dev"
DEV_DISK = Path("/opt/render/project/src/app/data")

def development_queue():
    if os.getenv("RENDER_SERVICE_NAME") != DEV_SERVICE:
        raise RuntimeError("Video queue is development only")
    if not DEV_DISK.is_mount():
        raise RuntimeError("Persistent development disk is not mounted")
    return VideoQueue(DEV_DISK / "video_analysis_queue.db")
