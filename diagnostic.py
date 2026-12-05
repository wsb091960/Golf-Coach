"""One supervised, development-only R2 multipart acceptance run.

This utility only reads/deletes keys under DIAGNOSTIC_PREFIX, a reserved path
that is separate from all Golf Coach media keys. It never retries an upload.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

DEV = "golf-coach-pr31-r2-dev"
BUCKET = "wsbco-golf-videos"
DIAGNOSTIC_PREFIX = "diagnostics/golf-coach-pr31/"


def guard(env):
    if (
        env.get("RENDER_SERVICE_NAME") != DEV
        or env.get("R2_DIAGNOSTIC_ENABLED") != "1"
        or env.get("MEDIA_STORAGE_BACKEND") != "r2"
        or env.get("R2_BUCKET") != BUCKET
        or env.get("RENDER_EXTERNAL_HOSTNAME") != DEV + ".onrender.com"
    ):
        raise RuntimeError("Diagnostic disabled or wrong environment")


def put(url, data):
    if urlsplit(url).scheme != "https":
        raise RuntimeError("HTTPS required")
    with urlopen(Request(url, data=data, method="PUT"), timeout=60) as response:
        return response.headers["ETag"]


def _error_fields(exc):
    """Return provider code/status only; never include request or credential data."""
    response = getattr(exc, "response", {}) or {}
    provider_code = str((response.get("Error") or {}).get("Code") or "")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", provider_code):
        provider_code = ""
    status = (response.get("ResponseMetadata") or {}).get("HTTPStatusCode")
    return {"error_type": type(exc).__name__, "provider_code": provider_code,
            "http_status": status if isinstance(status, int) else None}


def _uploads(client, bucket):
    """List every pending upload under the reserved diagnostic path."""
    uploads = []
    key_marker = None
    upload_id_marker = None
    while True:
        args = {"Bucket": bucket, "Prefix": DIAGNOSTIC_PREFIX}
        if key_marker:
            args["KeyMarker"] = key_marker
        if upload_id_marker:
            args["UploadIdMarker"] = upload_id_marker
        page = client.list_multipart_uploads(**args)
        uploads.extend(item for item in page.get("Uploads", [])
                       if str(item.get("Key", "")).startswith(DIAGNOSTIC_PREFIX))
        if not page.get("IsTruncated"):
            return uploads
        key_marker = page.get("NextKeyMarker")
        upload_id_marker = page.get("NextUploadIdMarker")
        if not key_marker:
            raise RuntimeError("R2 returned an incomplete multipart pagination marker")


def _objects(client, bucket):
    objects = []
    token = None
    while True:
        args = {"Bucket": bucket, "Prefix": DIAGNOSTIC_PREFIX}
        if token:
            args["ContinuationToken"] = token
        page = client.list_objects_v2(**args)
        objects.extend(item for item in page.get("Contents", [])
                       if str(item.get("Key", "")).startswith(DIAGNOSTIC_PREFIX))
        if not page.get("IsTruncated"):
            return objects
        token = page.get("NextContinuationToken")
        if not token:
            raise RuntimeError("R2 returned an incomplete object pagination token")


def _clear_diagnostic_prefix(client, bucket):
    """Abort/delete only artifacts under the isolated, synthetic-test prefix."""
    for upload in _uploads(client, bucket):
        client.abort_multipart_upload(
            Bucket=bucket, Key=upload["Key"], UploadId=upload["UploadId"]
        )
    if _uploads(client, bucket):
        raise RuntimeError("Diagnostic multipart cleanup could not be confirmed")
    for item in _objects(client, bucket):
        client.delete_object(Bucket=bucket, Key=item["Key"])
    if _objects(client, bucket):
        raise RuntimeError("Diagnostic object cleanup could not be confirmed")


def run(client_factory, env, upload=put):
    guard(env)
    client = client_factory()
    bucket = env["R2_BUCKET"]
    key = DIAGNOSTIC_PREFIX + uuid.uuid4().hex + ".bin"
    args = {"Bucket": bucket, "Key": key}
    uid = None
    report = {"passed": False, "diagnostic_prefix": DIAGNOSTIC_PREFIX,
              "object_key": key, "checks": [], "cleanup": []}
    stage = "cleanup_preflight"
    try:
        # Resolve the previous attempt's uncertain cleanup before making a new
        # multipart request. This prefix never contains student media.
        _clear_diagnostic_prefix(client, bucket)
        report["checks"].append("prior_diagnostic_cleanup")

        chunks = [b"A" * (5 * 1024 * 1024), b"B" * 1024]
        stage = "create_multipart_upload"
        uid = client.create_multipart_upload(
            **args, ContentType="application/octet-stream"
        )["UploadId"]
        report["checks"].append("multipart_created")

        parts = []
        for number, data in enumerate(chunks, 1):
            stage = "upload_part"
            url = client.generate_presigned_url(
                "upload_part",
                Params=dict(args, UploadId=uid, PartNumber=number),
                ExpiresIn=120,
            )
            etag = upload(url, data)
            if not etag:
                raise RuntimeError("Missing ETag")
            parts.append({"PartNumber": number, "ETag": etag})

            stage = "resume_reconciliation"
            remote = client.list_parts(**args, UploadId=uid)["Parts"]
            expected = [(part["PartNumber"], part["ETag"],
                         len(chunks[part["PartNumber"] - 1])) for part in parts]
            observed = [(part["PartNumber"], part["ETag"], part["Size"])
                        for part in remote]
            if observed != expected:
                raise RuntimeError("Part reconciliation failed")
            report["checks"].append("resume_reconciled" if number == 1
                                    else "multipart_second_part")

        stage = "complete_multipart_upload"
        client.complete_multipart_upload(
            **args, UploadId=uid, MultipartUpload={"Parts": parts}
        )
        uid = None

        stage = "private_readback_integrity"
        body = client.get_object(**args)["Body"]
        try:
            actual = body.read(sum(map(len, chunks)) + 1)
        finally:
            body.close()
        expected = b"".join(chunks)
        if (len(actual) != len(expected)
                or hashlib.sha256(actual).digest() != hashlib.sha256(expected).digest()):
            raise RuntimeError("Integrity mismatch")
        report["checks"].append("private_sha256_readback")
    except Exception as exc:
        report.update(_error_fields(exc))
        report["failed_stage"] = stage
    finally:
        # Also handles a lost create response by enumerating and aborting only
        # the exact reserved diagnostics prefix, then confirming it is empty.
        try:
            if uid:
                client.abort_multipart_upload(**args, UploadId=uid)
            _clear_diagnostic_prefix(client, bucket)
            report["checks"].append("deletion_and_cleanup_confirmed")
        except Exception as exc:
            fields = _error_fields(exc)
            report["cleanup"].append(fields.get("error_type", "cleanup_unconfirmed"))
            if fields.get("provider_code"):
                report["cleanup_provider_code"] = fields["provider_code"]
    report["passed"] = not report.get("failed_stage") and not report["cleanup"]
    if report["passed"]:
        report.pop("error_type", None)
        report.pop("provider_code", None)
        report.pop("http_status", None)
        report.pop("failed_stage", None)
    return report


if __name__ == "__main__":
    from app.services.media_storage import r2_client

    try:
        report = run(r2_client, os.environ)
    except Exception as exc:
        report = {"passed": False, **_error_fields(exc), "failed_stage": "preflight"}
    print(json.dumps(report), flush=True)
    raise SystemExit(0 if report["passed"] else 1)
