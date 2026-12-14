import tempfile
import unittest
from pathlib import Path
from app.services.video_analysis_queue import VideoQueue
from app.services.video_analysis_results import cached, complete, renew

class ResultsTests(unittest.TestCase):
    def test_reuse_and_isolation(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"queue.db"
            q=VideoQueue(p)
            q.enqueue("v1","s","l","r")
            j=q.claim()
            self.assertIsNone(cached(q,j,"a"*64))
            renew(q,j)
            self.assertTrue(complete(q,j,"a"*64,{"frame_count":495}))
            self.assertFalse(complete(q,j,"a"*64,{}))
            q=VideoQueue(p)
            q.enqueue("v2","s","l","r")
            j=q.claim()
            self.assertEqual(cached(q,j,"a"*64),{"frame_count":495})
            self.assertTrue(complete(q,j,"a"*64,{"frame_count":495}))
            q.enqueue("v3","other","l","r")
            j=q.claim()
            self.assertIsNone(cached(q,j,"a"*64))
            self.assertTrue(q.finish(j["id"],j["token"],False))
            with q.transaction() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM video_results").fetchone()[0],1)
                self.assertEqual(db.execute("SELECT count(*) FROM video_result_links").fetchone()[0],2)
    def test_expired_lease(self):
        with tempfile.TemporaryDirectory() as d:
            q=VideoQueue(Path(d)/"queue.db")
            q.enqueue("v","s","l","r")
            j=q.claim()
            with q.transaction() as db:
                db.execute("UPDATE video_jobs SET lease_until=0")
            self.assertFalse(complete(q,j,"a"*64,{}))
            with self.assertRaises(RuntimeError):
                renew(q,j)
            self.assertNotEqual(q.claim()["token"],j["token"])
