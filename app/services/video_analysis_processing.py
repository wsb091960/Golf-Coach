"""Internal video processing primitives; no automatic worker activation."""
import json
import subprocess
from fractions import Fraction

def probe_video(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_streams", "-show_format", "-of", "json", str(path)],
        capture_output=True, text=True, check=True, timeout=30)
    data = json.loads(result.stdout)
    if not data.get("streams"):
        raise ValueError("No video stream")
    stream = data["streams"][0]
    width, height = int(stream["width"]), int(stream["height"])
    if min(width,height) <= 0 or width*height > 4096*4096:
        raise ValueError("Unsupported video dimensions")
    def rate(key):
        try:
            value = Fraction(stream.get(key, "0/0"))
            return float(value) if value > 0 else None
        except (ValueError, ZeroDivisionError):
            return None
    duration = stream.get("duration", data.get("format", {}).get("duration"))
    return {"width":width,"height":height,"codec":stream.get("codec_name"),
            "average_fps":rate("avg_frame_rate"),"nominal_fps":rate("r_frame_rate"),
            "duration_seconds":float(duration) if duration not in (None,"N/A") else None,
            "time_base":stream.get("time_base"),
            "rotation_metadata":stream.get("side_data_list",[])}

def iter_frames(path, max_frames=15000):
    """Yield one decoded frame at a time; never synthesize missing timestamps."""
    import av
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        stream.thread_count = 1
        for index, frame in enumerate(container.decode(stream)):
            if index >= max_frames:
                raise ValueError("Frame processing limit exceeded")
            if frame.width*frame.height > 4096*4096:
                raise ValueError("Unsupported frame dimensions")
            timestamp = (frame.pts * frame.time_base
                         if frame.pts is not None and frame.time_base is not None else None)
            yield index, timestamp, frame.to_ndarray(format="bgr24")

def frame_quality(image):
    import cv2
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    return {"mean_brightness":float(gray.mean()),
            "laplacian_variance":float(cv2.Laplacian(gray,cv2.CV_64F).var())}
