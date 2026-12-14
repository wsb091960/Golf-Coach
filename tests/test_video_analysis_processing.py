import tempfile
import subprocess
import unittest
from pathlib import Path
from app.services.video_analysis_processing import probe_video, iter_frames, frame_quality

class ProcessingTests(unittest.TestCase):
    def test_capture_rates(self):
        for fps in (30,60):
            with self.subTest(fps=fps), tempfile.TemporaryDirectory() as d:
                p=Path(d)/"sample.mp4"
                subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",
                    f"testsrc2=size=320x240:rate={fps}","-t","1","-c:v","mpeg4",str(p)],
                    check=True,timeout=30)
                meta=probe_video(p)
                self.assertEqual(meta["average_fps"],fps)
                self.assertEqual((meta["width"],meta["height"]),(320,240))
                timestamps=[]
                for i,t,image in iter_frames(p):
                    timestamps.append(t)
                    self.assertEqual(image.shape,(240,320,3))
                    if i==0:
                        self.assertGreater(frame_quality(image)["laplacian_variance"],0)
                self.assertEqual(len(timestamps),fps)
                self.assertTrue(all(b>a for a,b in zip(timestamps,timestamps[1:])))
                self.assertAlmostEqual(float(timestamps[1]-timestamps[0]),1/fps)
    def test_invalid_video(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"bad.mp4"
            p.write_bytes(b"not a video")
            with self.assertRaises(subprocess.CalledProcessError):
                probe_video(p)
