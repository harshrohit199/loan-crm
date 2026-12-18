"""Unit tests for Cloudflare R2 / S3 storage service."""

from unittest.mock import MagicMock
import uuid

import pytest

from app.core.config import settings
from app.services.storage import (
    StorageConfigurationError,
    StorageService,
    sanitize_filename,
)


class TestStorageService:
    def test_sanitize_filename_prevents_traversal(self) -> None:
        assert sanitize_filename("../../etc/passwd") == "passwd"
        assert sanitize_filename("pan card (1).pdf") == "pan_card_1_.pdf"

    def test_build_object_key_structure(self) -> None:
        lead_id = uuid.uuid4()
        key = StorageService.build_object_key(lead_id, "pan_card", "my pan.jpg")
        assert key.startswith(f"leads/{lead_id}/pan_card/")
        assert key.endswith("_my_pan.jpg")

    @pytest.mark.asyncio
    async def test_raises_when_r2_credentials_missing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "S3_ACCESS_KEY_ID", None)
        monkeypatch.setattr(settings, "S3_SECRET_ACCESS_KEY", None)
        service = StorageService()
        with pytest.raises(StorageConfigurationError):
            await service.upload_bytes(
                key="leads/x/doc.pdf",
                data=b"pdf-bytes",
                content_type="application/pdf",
            )

    @pytest.mark.asyncio
    async def test_upload_and_presigned_download_url(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "S3_ENDPOINT_URL", "https://example.r2.cloudflarestorage.com")
        monkeypatch.setattr(settings, "S3_ACCESS_KEY_ID", "test-access-key")
        monkeypatch.setattr(settings, "S3_SECRET_ACCESS_KEY", "test-secret-key")
        monkeypatch.setattr(settings, "S3_BUCKET_NAME", "loan-crm-documents")
        monkeypatch.setattr(settings, "S3_REGION", "auto")

        mock_client = MagicMock()
        mock_client.generate_presigned_url.return_value = (
            "https://example.r2.cloudflarestorage.com/loan-crm-documents/key?X-Amz-Signature=abc"
        )

        service = StorageService()
        monkeypatch.setattr(service, "_get_client", lambda: mock_client)

        bucket, key = await service.upload_bytes(
            key="leads/123/pan_card/test.pdf",
            data=b"%PDF-1.4",
            content_type="application/pdf",
            metadata={"lead_id": "123"},
        )
        assert bucket == "loan-crm-documents"
        assert key == "leads/123/pan_card/test.pdf"
        mock_client.put_object.assert_called_once()

        url, ttl = await service.generate_presigned_download_url(
            key=key,
            bucket=bucket,
            expires_in=180,
            download_filename="pan.pdf",
        )
        assert "X-Amz-Signature=abc" in url
        assert ttl == 180
        mock_client.generate_presigned_url.assert_called_once()
