"""Resumable S3-compatible multipart uploads for private Cloudflare R2 objects.

The caller persists the returned upload ID and expected file metadata in its
upload-session record. Upload IDs are not credentials; part URLs are short-lived
bearer URLs and must only be issued after the caller authorizes that session.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Iterable


MIN_PART_SIZE = 5 * 1024 * 1024
MAX_PARTS = 10_000
DEFAULT_URL_TTL_SECONDS = 900
SHA256_RE = re.compile(r"^[a-fA-F0-9]{64}$")


class MultipartUploadError(ValueError):
    """The multipart request is invalid or the stored object failed verification."""


def _part_number(value: Any) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise MultipartUploadError("Invalid multipart part number") from exc
    if number < 1 or number > MAX_PARTS:
        raise MultipartUploadError("Multipart part number must be between 1 and 10000")
    return number


class R2MultipartUploads:
    """S3-compatible multipart primitives; authorization and persistence stay above this layer."""

    def __init__(self, client: Any, bucket: str):
        if not bucket:
            raise ValueError("R2 bucket is required")
        self.client = client
        self.bucket = bucket

    @classmethod
    def from_media_store(cls, media_store: Any) -> "R2MultipartUploads":
        """Reuse the app's existing R2 credential/client configuration."""
        from app.services.media_storage import r2_enabled
        if not r2_enabled():
            raise RuntimeError("R2 multipart uploads require MEDIA_STORAGE_BACKEND=r2")
        return cls(media_store.client, media_store.bucket)

    def initiate(self, key: str, *, content_type: str, expected_size: int,
                 expected_sha256: str | None = None) -> str:
        if not key or key.startswith("/") or ".." in key.split("/"):
            raise MultipartUploadError("Invalid object key")
        if not content_type or len(content_type) > 255:
            raise MultipartUploadError("Invalid content type")
        if int(expected_size) <= 0:
            raise MultipartUploadError("Upload size must be positive")
        if expected_sha256 and not SHA256_RE.fullmatch(str(expected_sha256)):
            raise MultipartUploadError("Invalid SHA-256 digest")
        metadata = {"expected-size": str(int(expected_size))}
        if expected_sha256:
            metadata["sha256"] = expected_sha256.lower()
        response = self.client.create_multipart_upload(
            Bucket=self.bucket,
            Key=key,
            ContentType=content_type,
            Metadata=metadata,
        )
        upload_id = response.get("UploadId")
        if not upload_id:
            raise MultipartUploadError("R2 did not return a multipart upload ID")
        return str(upload_id)

    def presign_part(self, key: str, upload_id: str, part_number: int,
                     *, expires_in: int = DEFAULT_URL_TTL_SECONDS) -> str:
        number = _part_number(part_number)
        if not key or not upload_id or not 1 <= int(expires_in) <= 3600:
            raise MultipartUploadError("Invalid multipart signing request")
        return self.client.generate_presigned_url(
            "upload_part",
            Params={"Bucket": self.bucket, "Key": key, "UploadId": upload_id,
                    "PartNumber": number},
            ExpiresIn=int(expires_in),
            HttpMethod="PUT",
        )

    def list_parts(self, key: str, upload_id: str) -> list[dict[str, Any]]:
        if not key or not upload_id:
            raise MultipartUploadError("Invalid multipart upload reference")
        parts: list[dict[str, Any]] = []
        marker = 0
        while True:
            response = self.client.list_parts(
                Bucket=self.bucket, Key=key, UploadId=upload_id,
                PartNumberMarker=marker,
            )
            for part in response.get("Parts", []):
                parts.append({
                    "part_number": _part_number(part["PartNumber"]),
                    "etag": str(part["ETag"]),
                    "size": int(part["Size"]),
                })
            if not response.get("IsTruncated"):
                break
            next_marker = int(response.get("NextPartNumberMarker") or 0)
            if next_marker <= marker:
                raise MultipartUploadError("R2 returned an invalid multipart page marker")
            marker = next_marker
        parts.sort(key=lambda item: item["part_number"])
        return parts

    def complete(self, key: str, upload_id: str, *, expected_size: int,
                 expected_sha256: str | None = None,
                 expected_part_hashes: dict[int, str] | None = None,
                 submitted_parts: Iterable[dict[str, Any]]) -> dict[str, Any]:
        if expected_sha256 and not SHA256_RE.fullmatch(str(expected_sha256)):
            raise MultipartUploadError("Invalid SHA-256 digest")
        expected_size = int(expected_size)
        if expected_size <= 0:
            raise MultipartUploadError("Upload size must be positive")

        requested = []
        for part in submitted_parts:
            requested.append({
                "PartNumber": _part_number(part.get("part_number", part.get("PartNumber"))),
                "ETag": str(part.get("etag", part.get("ETag", ""))),
            })
        requested.sort(key=lambda item: item["PartNumber"])
        if not requested or len(requested) > MAX_PARTS:
            raise MultipartUploadError("Multipart upload has an invalid number of parts")
        if [part["PartNumber"] for part in requested] != list(range(1, len(requested) + 1)):
            raise MultipartUploadError("Multipart parts must be contiguous and start at 1")
        if any(not part["ETag"] for part in requested):
            raise MultipartUploadError("Every multipart part needs an ETag")

        remote_parts = self.list_parts(key, upload_id)
        if len(remote_parts) != len(requested):
            raise MultipartUploadError("Submitted parts do not match parts stored by R2")
        for submitted, remote in zip(requested, remote_parts):
            if submitted["PartNumber"] != remote["part_number"] or submitted["ETag"] != remote["etag"]:
                raise MultipartUploadError("Submitted parts do not match parts stored by R2")
        if any(part["size"] < MIN_PART_SIZE for part in remote_parts[:-1]):
            raise MultipartUploadError("Every non-final part must be at least 5 MiB")
        if remote_parts and any(
            part["size"] != remote_parts[0]["size"] for part in remote_parts[:-1]
        ):
            raise MultipartUploadError("All non-final parts must have the same size")
        actual_size = sum(part["size"] for part in remote_parts)
        if actual_size != expected_size:
            raise MultipartUploadError("Uploaded part sizes do not match the declared file size")

        self.client.complete_multipart_upload(
            Bucket=self.bucket, Key=key, UploadId=upload_id,
            MultipartUpload={"Parts": requested},
        )
        metadata = self.client.head_object(Bucket=self.bucket, Key=key)
        if int(metadata.get("ContentLength", -1)) != expected_size:
            self.client.delete_object(Bucket=self.bucket, Key=key)
            raise MultipartUploadError("Completed object size verification failed")

        digest = hashlib.sha256()
        response = self.client.get_object(Bucket=self.bucket, Key=key)
        body = response["Body"]
        part_hashes = expected_part_hashes or {}
        try:
            for part in remote_parts:
                remaining = part["size"]
                part_digest = hashlib.sha256()
                while remaining:
                    block = body.read(min(1024 * 1024, remaining))
                    if not block:
                        raise MultipartUploadError("Completed object ended before the declared parts")
                    remaining -= len(block)
                    digest.update(block)
                    part_digest.update(block)
                expected_part_hash = part_hashes.get(part["part_number"])
                if expected_part_hash and part_digest.hexdigest() != expected_part_hash.lower():
                    self.client.delete_object(Bucket=self.bucket, Key=key)
                    raise MultipartUploadError("Completed object part integrity verification failed")
            if body.read(1):
                self.client.delete_object(Bucket=self.bucket, Key=key)
                raise MultipartUploadError("Completed object contains bytes beyond the declared size")
        finally:
            body.close()
        verified_sha256 = digest.hexdigest()
        if expected_sha256 and verified_sha256 != expected_sha256.lower():
            self.client.delete_object(Bucket=self.bucket, Key=key)
            raise MultipartUploadError("Completed object SHA-256 verification failed")
        stored_sha256 = metadata.get("Metadata", {}).get("sha256")
        if expected_sha256 and stored_sha256 not in (None, expected_sha256.lower()):
            self.client.delete_object(Bucket=self.bucket, Key=key)
            raise MultipartUploadError("Completed object metadata does not match the declared SHA-256")
        return {"key": key, "size": expected_size, "sha256": verified_sha256,
                "etag": metadata.get("ETag")}

    def abort(self, key: str, upload_id: str) -> None:
        if not key or not upload_id:
            raise MultipartUploadError("Invalid multipart upload reference")
        self.client.abort_multipart_upload(Bucket=self.bucket, Key=key, UploadId=upload_id)
