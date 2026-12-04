import hashlib
import io

import pytest

from app.services.r2_multipart import MIN_PART_SIZE, MultipartUploadError, R2MultipartUploads


class FakeR2:
    def __init__(self):
        self.uploads = {}
        self.objects = {}
        self.deleted = []

    def create_multipart_upload(self, **kwargs):
        self.uploads["u1"] = {"key": kwargs["Key"], "parts": {}, "metadata": kwargs["Metadata"]}
        return {"UploadId": "u1"}

    def generate_presigned_url(self, operation, *, Params, ExpiresIn, HttpMethod):
        assert operation == "upload_part"
        assert ExpiresIn == 900 and HttpMethod == "PUT"
        return f"https://private.invalid/{Params['Key']}?part={Params['PartNumber']}"

    def list_parts(self, *, Bucket, Key, UploadId, PartNumberMarker):
        upload = self.uploads[UploadId]
        parts = [dict(PartNumber=n, ETag=etag, Size=len(data))
                 for n, (etag, data) in sorted(upload["parts"].items()) if n > PartNumberMarker]
        return {"Parts": parts, "IsTruncated": False}

    def complete_multipart_upload(self, *, Bucket, Key, UploadId, MultipartUpload):
        upload = self.uploads[UploadId]
        data = b"".join(upload["parts"][part["PartNumber"]][1]
                        for part in MultipartUpload["Parts"])
        self.objects[Key] = {"body": data, "metadata": upload["metadata"]}

    def head_object(self, *, Bucket, Key):
        obj = self.objects[Key]
        return {"ContentLength": len(obj["body"]), "Metadata": obj["metadata"], "ETag": '"finished"'}

    def get_object(self, *, Bucket, Key):
        return {"Body": io.BytesIO(self.objects[Key]["body"])}

    def delete_object(self, *, Bucket, Key):
        self.deleted.append(Key)
        self.objects.pop(Key, None)

    def abort_multipart_upload(self, **kwargs):
        self.uploads.pop(kwargs["UploadId"], None)


def start_upload(client, data):
    service = R2MultipartUploads(client, "private-bucket")
    digest = hashlib.sha256(data).hexdigest()
    upload_id = service.initiate("golf-coach/session_videos/clip.mp4",
        content_type="video/mp4", expected_size=len(data), expected_sha256=digest)
    return service, upload_id, digest


def add_part(client, number, data, etag=None):
    client.uploads["u1"]["parts"][number] = (etag or f'"part-{number}"', data)


def test_multipart_upload_resumes_and_verifies_full_object():
    client = FakeR2()
    data = b"a" * MIN_PART_SIZE + b"verified final part"
    service, upload_id, digest = start_upload(client, data)
    assert upload_id == "u1"
    assert service.presign_part("golf-coach/session_videos/clip.mp4", upload_id, 2).endswith("part=2")
    add_part(client, 1, data[:MIN_PART_SIZE])
    # A second API request can recover server-confirmed parts after a browser retry.
    resumed_parts = service.list_parts("golf-coach/session_videos/clip.mp4", upload_id)
    assert resumed_parts == [{"part_number": 1, "etag": '"part-1"', "size": MIN_PART_SIZE}]
    add_part(client, 2, data[MIN_PART_SIZE:])
    result = service.complete("golf-coach/session_videos/clip.mp4", upload_id,
        expected_size=len(data), expected_sha256=digest,
        submitted_parts=[{"part_number": 2, "etag": '"part-2"'},
                         {"part_number": 1, "etag": '"part-1"'}])
    assert result["size"] == len(data)
    assert result["sha256"] == digest
    assert not client.deleted


def test_rejects_unconfirmed_parts_and_wrong_total_before_completion():
    client = FakeR2()
    data = b"small"
    service, upload_id, digest = start_upload(client, data)
    add_part(client, 1, data)
    with pytest.raises(MultipartUploadError, match="do not match"):
        service.complete("golf-coach/session_videos/clip.mp4", upload_id,
            expected_size=len(data), expected_sha256=digest,
            submitted_parts=[{"part_number": 1, "etag": '"forged"'}])
    with pytest.raises(MultipartUploadError, match="declared file size"):
        service.complete("golf-coach/session_videos/clip.mp4", upload_id,
            expected_size=len(data) + 1, expected_sha256=digest,
            submitted_parts=[{"part_number": 1, "etag": '"part-1"'}])
    assert not client.objects


def test_deletes_object_when_actual_sha256_does_not_match():
    client = FakeR2()
    data = b"the client-provided digest is wrong"
    service, upload_id, _ = start_upload(client, data)
    add_part(client, 1, data)
    with pytest.raises(MultipartUploadError, match="SHA-256"):
        service.complete("golf-coach/session_videos/clip.mp4", upload_id,
            expected_size=len(data), expected_sha256="0" * 64,
            submitted_parts=[{"part_number": 1, "etag": '"part-1"'}])
    assert client.deleted == ["golf-coach/session_videos/clip.mp4"]


def test_deletes_completed_object_when_saved_part_checksum_does_not_match():
    client = FakeR2()
    data = b"the final object bytes are checked against the saved part digest"
    service, upload_id, _ = start_upload(client, data)
    add_part(client, 1, data)
    with pytest.raises(MultipartUploadError, match="part integrity"):
        service.complete("golf-coach/session_videos/clip.mp4", upload_id,
            expected_size=len(data), expected_part_hashes={1: "0" * 64},
            submitted_parts=[{"part_number": 1, "etag": '"part-1"'}])
    assert client.deleted == ["golf-coach/session_videos/clip.mp4"]


@pytest.mark.parametrize("key,size,digest", [("../unsafe.mp4", 10, "0" * 64),
    ("safe.mp4", 10, "bad"), ("safe.mp4", 0, "0" * 64)])
def test_rejects_invalid_object_metadata(key, size, digest):
    service = R2MultipartUploads(FakeR2(), "private-bucket")
    with pytest.raises(MultipartUploadError):
        service.initiate(key, content_type="video/mp4", expected_size=size, expected_sha256=digest)


def test_abort_discards_pending_upload():
    client = FakeR2()
    service, upload_id, _ = start_upload(client, b"video")
    service.abort("golf-coach/session_videos/clip.mp4", upload_id)
    assert upload_id not in client.uploads
