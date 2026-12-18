"""Private S3-compatible / Cloudflare R2 object storage adapter using boto3."""

import asyncio
from pathlib import Path
import re
from typing import Any
from uuid import UUID, uuid4

import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import settings

_FILENAME_SAFE_RE = re.compile(r"[^A-Za-z0-9._-]+")


class StorageConfigurationError(RuntimeError):
    """Raised when S3/Cloudflare R2 credentials or bucket settings are missing."""


class StorageOperationError(RuntimeError):
    """Raised when an S3/Cloudflare R2 API call fails."""


def sanitize_filename(filename: str) -> str:
    """Strip directory traversal and unsafe characters from an uploaded filename."""
    basename = Path(filename).name.strip() or "document"
    cleaned = _FILENAME_SAFE_RE.sub("_", basename)
    return cleaned[:120]


class StorageService:
    """Async-friendly wrapper around boto3 S3 client wired for Cloudflare R2."""

    def __init__(self) -> None:
        self._client: Any | None = None

    def _ensure_configured(self) -> None:
        if not (
            settings.S3_ACCESS_KEY_ID
            and settings.S3_SECRET_ACCESS_KEY
            and settings.S3_BUCKET_NAME
        ):
            raise StorageConfigurationError(
                "Object storage is not configured. Set S3_ACCESS_KEY_ID, "
                "S3_SECRET_ACCESS_KEY, and S3_BUCKET_NAME."
            )

    def _get_client(self) -> Any:
        self._ensure_configured()
        if self._client is None:
            client_kwargs: dict[str, Any] = {
                "service_name": "s3",
                "aws_access_key_id": settings.S3_ACCESS_KEY_ID,
                "aws_secret_access_key": settings.S3_SECRET_ACCESS_KEY,
                "region_name": settings.S3_REGION or "auto",
                "config": BotoConfig(signature_version="s3v4"),
            }
            if settings.S3_ENDPOINT_URL:
                client_kwargs["endpoint_url"] = settings.S3_ENDPOINT_URL
            self._client = boto3.client(**client_kwargs)
        return self._client

    @staticmethod
    def build_object_key(lead_id: UUID, document_type: str, filename: str) -> str:
        """Generate a deterministic, collision-free private object key."""
        safe_name = sanitize_filename(filename)
        return f"leads/{lead_id}/{document_type}/{uuid4().hex}_{safe_name}"

    async def upload_bytes(
        self,
        *,
        key: str,
        data: bytes,
        content_type: str,
        metadata: dict[str, str] | None = None,
    ) -> tuple[str, str]:
        """Upload raw bytes privately to R2/S3 and return (bucket, key)."""
        client = self._get_client()
        bucket = settings.S3_BUCKET_NAME

        put_kwargs: dict[str, Any] = {
            "Bucket": bucket,
            "Key": key,
            "Body": data,
            "ContentType": content_type,
        }
        if metadata:
            put_kwargs["Metadata"] = metadata

        def _put() -> None:
            client.put_object(**put_kwargs)

        try:
            await asyncio.to_thread(_put)
        except (BotoCoreError, ClientError) as exc:
            raise StorageOperationError(f"Failed to upload object to R2/S3: {exc}") from exc

        return bucket, key

    async def generate_presigned_download_url(
        self,
        *,
        key: str,
        bucket: str | None = None,
        expires_in: int | None = None,
        download_filename: str | None = None,
    ) -> tuple[str, int]:
        """Generate a short-lived pre-signed GET URL for a private R2/S3 object."""
        client = self._get_client()
        target_bucket = bucket or settings.S3_BUCKET_NAME
        ttl = expires_in or settings.PRESIGNED_URL_EXPIRE_SECONDS

        params: dict[str, Any] = {
            "Bucket": target_bucket,
            "Key": key,
        }
        if download_filename:
            safe_name = sanitize_filename(download_filename)
            params["ResponseContentDisposition"] = f'inline; filename="{safe_name}"'

        def _presign() -> str:
            return client.generate_presigned_url(
                ClientMethod="get_object",
                Params=params,
                ExpiresIn=ttl,
            )

        try:
            url = await asyncio.to_thread(_presign)
        except (BotoCoreError, ClientError) as exc:
            raise StorageOperationError(
                f"Failed to generate pre-signed download URL: {exc}"
            ) from exc

        return url, ttl

    async def delete_object(self, *, key: str, bucket: str | None = None) -> None:
        """Delete an object from R2/S3."""
        client = self._get_client()
        target_bucket = bucket or settings.S3_BUCKET_NAME

        def _delete() -> None:
            client.delete_object(Bucket=target_bucket, Key=key)

        try:
            await asyncio.to_thread(_delete)
        except (BotoCoreError, ClientError) as exc:
            raise StorageOperationError(f"Failed to delete object from R2/S3: {exc}") from exc


storage_service = StorageService()
