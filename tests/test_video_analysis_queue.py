import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app.services.video_analysis_queue import VideoQueue

class QueueTests(unittest.TestCase):
    def test_lifecycle(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "queue.db"
            q = VideoQueue(path)
            a = q.enqueue("v1","s","l","r1")
            self.assertEqual(a["id"], q.enqueue("v1","s","l","r1")["id"])
            with self.assertRaises(ValueError):
                q.enqueue("v1","other","l","r1")
            q.enqueue("v2","s","l","r1")
            job = VideoQueue(path).claim()
            self.assertIsNotNone(job)
            self.assertIsNone(q.claim())
            self.assertFalse(q.finish(job["id"],"wrong",True))
            self.assertTrue(q.finish(job["id"],job["token"],True))
            self.assertIsNotNone(q.claim())

    def test_recovery_and_retry_limit(self):
        with tempfile.TemporaryDirectory() as d:
            q = VideoQueue(Path(d)/"queue.db")
            with patch("app.services.video_analysis_queue.time.time", return_value=100):
                q.enqueue("v","s","l","r")
                first = q.claim(10)
            with patch("app.services.video_analysis_queue.time.time", return_value=111):
                second = q.claim(10)
                self.assertEqual(second["attempts"],2)
                self.assertFalse(q.finish(first["id"],first["token"],True))
            with patch("app.services.video_analysis_queue.time.time", return_value=122):
                third = q.claim(10)
                self.assertEqual(third["attempts"],3)
                self.assertTrue(q.finish(third["id"],third["token"],False))
                self.assertIsNone(q.claim())
                self.assertEqual(q.enqueue("v","s","l","r")["status"],"failed")

if __name__ == "__main__":
    unittest.main()
