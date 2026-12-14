"""Bounded frame preparation; original timestamps and pixels remain traceable."""
from collections import defaultdict
from app.services.video_analysis_processing import iter_frames

def normalize_orientation(image, rotation):
    import cv2
    angle = float(rotation) % 360
    if angle == 0:
        return image
    codes = {90: cv2.ROTATE_90_COUNTERCLOCKWISE,
             180: cv2.ROTATE_180,
             270: cv2.ROTATE_90_CLOCKWISE}
    if angle not in codes:
        raise ValueError("Unsupported camera rotation")
    return cv2.rotate(image, codes[angle])

def rotation_from_metadata(meta):
    angles = [float(item["rotation"]) for item in meta.get("rotation_metadata", [])
              if "rotation" in item]
    if len(set(angles)) > 1:
        raise ValueError("Conflicting camera rotation metadata")
    return angles[0] if angles else 0

def prepared_frames(path, meta, max_frames=15000):
    """Stream frames in decode order; flag missing or non-increasing PTS."""
    rotation = rotation_from_metadata(meta)
    previous = None
    for index, timestamp, image in iter_frames(path, max_frames=max_frames):
        if timestamp is None:
            status = "missing"
        elif previous is not None and timestamp <= previous:
            status = "duplicate" if timestamp == previous else "regression"
        else:
            status = "valid"
        if timestamp is not None:
            previous = timestamp
        yield {"index": index, "timestamp": timestamp, "timestamp_status": status,
               "rotation": rotation}, normalize_orientation(image, rotation)

def duplicate_groups(records):
    """Compare verified content hashes within a caller-authorized session."""
    groups = defaultdict(list)
    for record in records:
        digest = record["sha256"].lower()
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("Invalid content hash")
        key = (record["student_id"], record["session_id"], digest)
        if record["video_id"] not in groups[key]:
            groups[key].append(record["video_id"])
    return [ids for ids in groups.values() if len(ids) > 1]
