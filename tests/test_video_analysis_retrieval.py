import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from app.services.video_analysis_retrieval import staged_video

class RetrievalTests(unittest.TestCase):
    def test_remote(self):
        with tempfile.TemporaryDirectory() as d:
            data = b"video" * 100
            body = io.BytesIO(data)
            store = SimpleNamespace(local_path=lambda n: Path(d)/n, bucket="test",
                key=lambda n:n, client=SimpleNamespace(get_object=lambda **kw:{
                    "Body":body,"ContentLength":len(data),
                    "Metadata":{"sha256":hashlib.sha256(data).hexdigest()}}))
            with staged_video(store,"test.mp4",remote_enabled=True,scratch=d) as (p,m):
                self.assertEqual(p.read_bytes(),data)
                self.assertEqual(m["source"],"r2")
                self.assertTrue(m["remote_checksum_verified"])
            self.assertFalse(p.exists())
            self.assertTrue(body.closed)

    def test_corruption(self):
        with tempfile.TemporaryDirectory() as d:
            for size, checksum in [(4,None),(3,"bad")]:
                body=io.BytesIO(b"abc")
                store=SimpleNamespace(local_path=lambda n:Path(d)/n,bucket="test",
                    key=lambda n:n,client=SimpleNamespace(get_object=lambda **kw:{
                        "Body":body,"ContentLength":size,"Metadata":{"sha256":checksum}}))
                with self.assertRaises(ValueError):
                    with staged_video(store,"test.mp4",remote_enabled=True,scratch=d):
                        self.fail("Corrupt video accepted")
                self.assertTrue(body.closed)
                self.assertEqual(list(Path(d).iterdir()),[])

    def test_local_cleanup_on_consumer_error(self):
        with tempfile.TemporaryDirectory() as d:
            original=Path(d)/"test.mp4"
            original.write_bytes(b"abc")
            store=SimpleNamespace(local_path=lambda n:original)
            with self.assertRaises(RuntimeError):
                with staged_video(store,"test.mp4",remote_enabled=False,scratch=d) as (p,m):
                    self.assertEqual(m["source"],"local")
                    raise RuntimeError("consumer failed")
            self.assertFalse(p.exists())
            self.assertEqual(original.read_bytes(),b"abc")

    def test_remote_failure(self):
        def fail(**kw):
            raise RuntimeError("network failure")
        with tempfile.TemporaryDirectory() as d:
            store=SimpleNamespace(local_path=lambda n:Path(d)/n,bucket="test",
                key=lambda n:n,client=SimpleNamespace(get_object=fail))
            with self.assertRaises(RuntimeError):
                with staged_video(store,"test.mp4",remote_enabled=True,scratch=d):
                    self.fail("Unexpected retrieval")
            self.assertEqual(list(Path(d).iterdir()),[])
