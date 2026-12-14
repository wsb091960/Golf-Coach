import hashlib
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from contextlib import contextmanager
from app.services.video_analysis_queue import VideoQueue
from app.services.video_analysis_results import process_one
from app.services.video_analysis_read import read_results, REVISION
from app.services.video_analysis_retrieval import staged_video

class IntegrationTests(unittest.TestCase):
    def test_four_jobs_two_decodes(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            q=VideoQueue(root/"queue.db")
            paths=[]
            for rate in (30,60):
                p=root/f"{rate}.mp4"
                subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",
                    f"color=c=blue:s=64x64:r={rate}","-t","1","-c:v","mpeg4",str(p)],check=True)
                paths.append(p)
            videos=[SimpleNamespace(id=str(i),title=str(i)) for i in range(4)]
            for v in videos:
                q.enqueue(v.id,"s","l",REVISION)
            store=SimpleNamespace(local_path=lambda name:root/name)
            @contextmanager
            def stage(db,job):
                p=paths[int(job["video_id"])//2]
                with staged_video(store,p.name,remote_enabled=False) as result:
                    yield result
            with patch("app.services.video_queue_config.development_queue",return_value=q), patch(
                "app.services.video_analysis_retrieval.stage_development_job",side_effect=stage):
                outcomes=[process_one(None) for _ in videos]
                self.assertIsNone(process_one(None))
            self.assertEqual(sum(not x["reused"] for x in outcomes),2)
            rows=read_results(VideoQueue(q.path),"s","l",videos)
            self.assertEqual([x["status"] for x in rows],["processed"]*4)
            self.assertEqual([x["result"]["frame_count"] for x in rows],[30,30,60,60])
            self.assertEqual([len(x["duplicates"]) for x in rows],[1]*4)
            with q.transaction() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM video_results").fetchone()[0],2)
                self.assertEqual(db.execute("SELECT count(*) FROM video_result_links").fetchone()[0],4)
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0],"ok")
