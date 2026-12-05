import io

from diagnostic import DIAGNOSTIC_PREFIX, run


ENV = {
    "RENDER_SERVICE_NAME": "golf-coach-pr31-r2-dev",
    "RENDER_EXTERNAL_HOSTNAME": "golf-coach-pr31-r2-dev.onrender.com",
    "R2_DIAGNOSTIC_ENABLED": "1",
    "MEDIA_STORAGE_BACKEND": "r2",
    "R2_BUCKET": "wsbco-golf-videos",
}


class R2Error(Exception):
    response = {
        "Error": {"Code": "AccessDenied"},
        "ResponseMetadata": {"HTTPStatusCode": 403},
    }


class FakeBody(io.BytesIO):
    pass


class FakeR2:
    def __init__(self):
        self.uploads = {}
        self.objects = {}
        self.fail_create_after_accept = False
        self.fail_prefix_list = False

    def list_multipart_uploads(self, Bucket, Prefix, **kwargs):
        if self.fail_prefix_list:
            raise R2Error()
        return {"Uploads": [
            {"Key": key, "UploadId": upload_id}
            for upload_id, key in self.uploads.items()
            if key.startswith(Prefix)
        ], "IsTruncated": False}

    def list_objects_v2(self, Bucket, Prefix, **kwargs):
        return {"Contents": [
            {"Key": key} for key in self.objects if key.startswith(Prefix)
        ], "IsTruncated": False}

    def abort_multipart_upload(self, Bucket, Key, UploadId):
        self.uploads.pop(UploadId, None)

    def delete_object(self, Bucket, Key):
        self.objects.pop(Key, None)

    def create_multipart_upload(self, Bucket, Key, ContentType):
        self.uploads["u1"] = Key
        if self.fail_create_after_accept:
            raise R2Error()
        return {"UploadId": "u1"}

    def generate_presigned_url(self, operation, Params, ExpiresIn):
        return str(Params["PartNumber"])

    def list_parts(self, Bucket, Key, UploadId):
        upload = self.uploads_data[UploadId]
        return {"Parts": [
            {"PartNumber": number, "ETag": etag, "Size": len(data)}
            for number, (etag, data) in sorted(upload.items())
        ]}

    def complete_multipart_upload(self, Bucket, Key, UploadId, MultipartUpload):
        upload_id = UploadId
        upload = self.uploads_data.pop(upload_id)
        self.uploads.pop(upload_id, None)
        self.objects[Key] = b"".join(
            upload[part["PartNumber"]][1] for part in MultipartUpload["Parts"]
        )

    def get_object(self, Bucket, Key):
        return {"Body": FakeBody(self.objects[Key])}

    @property
    def uploads_data(self):
        if not hasattr(self, "_uploads_data"):
            self._uploads_data = {}
        return self._uploads_data


def uploader(client):
    def put(url, data):
        part = int(url)
        upload = client.uploads_data.setdefault("u1", {})
        etag = f"etag-{part}"
        upload[part] = (etag, data)
        return etag
    return put


def test_runner_uploads_resumes_verifies_and_removes_only_diagnostic_objects():
    client = FakeR2()
    # This unrelated object must be left untouched.
    client.objects["golf-coach/session_videos/student.mp4"] = b"student"
    report = run(lambda: client, ENV, uploader(client))
    assert report["passed"] is True
    assert "resume_reconciled" in report["checks"]
    assert "private_sha256_readback" in report["checks"]
    assert "deletion_and_cleanup_confirmed" in report["checks"]
    assert report["object_key"].startswith(DIAGNOSTIC_PREFIX)
    assert client.objects == {"golf-coach/session_videos/student.mp4": b"student"}
    assert client.uploads == {}


def test_lost_create_response_reports_safe_provider_code_and_cleans_prefix():
    client = FakeR2()
    client.fail_create_after_accept = True
    report = run(lambda: client, ENV, uploader(client))
    assert report["passed"] is False
    assert report["failed_stage"] == "create_multipart_upload"
    assert report["provider_code"] == "AccessDenied"
    assert report["http_status"] == 403
    assert report["cleanup"] == []
    assert client.uploads == {}


def test_failed_prefix_preflight_does_not_attempt_upload():
    client = FakeR2()
    client.fail_prefix_list = True
    report = run(lambda: client, ENV, uploader(client))
    assert report["passed"] is False
    assert report["failed_stage"] == "cleanup_preflight"
    assert report["provider_code"] == "AccessDenied"
    assert client.uploads == {}
    assert client.objects == {}
