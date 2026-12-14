import unittest
from fractions import Fraction
from unittest.mock import patch
import numpy as np
from app.services.video_analysis_frames import normalize_orientation, prepared_frames, duplicate_groups

class FrameTests(unittest.TestCase):
    def test_rotation(self):
        image=np.arange(18,dtype=np.uint8).reshape(2,3,3)
        np.testing.assert_array_equal(normalize_orientation(image,-90),np.rot90(image,-1))
        np.testing.assert_array_equal(normalize_orientation(image,90),np.rot90(image,1))
        with self.assertRaises(ValueError):
            normalize_orientation(image,45)
    def test_timestamps(self):
        image=np.zeros((2,3,3),dtype=np.uint8)
        times=[Fraction(0),Fraction(1,60),Fraction(1,60),Fraction(0),None]
        with patch("app.services.video_analysis_frames.iter_frames",return_value=iter((i,t,image) for i,t in enumerate(times))):
            result=list(prepared_frames("test",{"rotation_metadata":[{"rotation":-90}]}))
        self.assertEqual([m["timestamp_status"] for m,_ in result],["valid","valid","duplicate","regression","missing"])
        self.assertEqual([m["timestamp"] for m,_ in result],times)
        self.assertEqual(result[0][1].shape,(3,2,3))
    def test_duplicates(self):
        base={"student_id":"s","session_id":"l","sha256":"a"*64}
        rows=[dict(base,video_id="a"),dict(base,video_id="b"),dict(base,video_id="c",session_id="other")]
        self.assertEqual(duplicate_groups(rows),[["a","b"]])
