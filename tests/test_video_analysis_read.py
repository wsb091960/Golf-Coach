import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from app.services.video_analysis_queue import VideoQueue
from app.services.video_analysis_results import complete
from app.services.video_analysis_read import read_results, REVISION

class ReadTests(unittest.TestCase):
    def test_scope(self):
        with tempfile.TemporaryDirectory() as d:
            q=VideoQueue(Path(d)/"q.db")
            for v in ("a","b"):
                q.enqueue(v,"s","l",REVISION)
                self.assertTrue(complete(q,q.claim(),"a"*64,{"frame_count":495}))
            videos=[SimpleNamespace(id=v,title=v) for v in ("a","b")]
            rows=read_results(q,"s","l",videos)
            self.assertEqual(rows[0]["duplicates"],["b"])
            self.assertEqual(rows[0]["result"]["frame_count"],495)
            self.assertNotIn("_digest",rows[0])
            self.assertIsNone(read_results(q,"other","l",videos)[0]["result"])
            self.assertIsNone(read_results(q,"s","other",videos)[0]["result"])
    def test_endpoint_denies(self):
        from fastapi import HTTPException
        from app.routers.swing_analysis_workspace import processing_results
        for owner,env,status in [(None,"golf-coach-pr31-r2-dev",403),("owner","prod",404)]:
            with patch.dict("os.environ",{"RENDER_SERVICE_NAME":env}):
                with self.assertRaises(HTTPException) as error:
                    processing_results(SimpleNamespace(state=SimpleNamespace(golf_owner=owner)),"a",None)
                self.assertEqual(error.exception.status_code,status)
