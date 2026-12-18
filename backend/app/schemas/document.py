"""Pydantic v2 schemas for document metadata, OCR results, and human review queue."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.document import DocumentType, OCRStatus, VerificationStatus


class DocumentBase(BaseModel):
    """Shared document attributes."""

    model_config = ConfigDict(str_strip_whitespace=True)

    document_type: DocumentType
    original_filename: str = Field(min_length=1, max_length=255)
    mime_type: str = Field(min_length=3, max_length=100)
    file_size_bytes: int = Field(gt=0)


class DocumentCreate(DocumentBase):
    """Internal creation schema after uploading object to private S3/R2."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    lead_id: UUID
    s3_key: str = Field(min_length=1, max_length=512)
    s3_bucket: str = Field(min_length=1, max_length=128)
    uploaded_by_id: UUID | None = None


class DocumentOCRUpdate(BaseModel):
    """Schema used by background workers or OCR parsers to persist structured output."""

    model_config = ConfigDict(extra="forbid")

    ocr_status: OCRStatus
    ocr_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    extracted_data: dict[str, Any] | None = None
    ocr_error: str | None = None


class DocumentVerifyRequest(BaseModel):
    """Human-in-the-loop verification action from the review queue."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    verification_status: VerificationStatus
    rejection_reason: str | None = Field(default=None, max_length=500)
    corrected_data: dict[str, Any] | None = None

    @model_validator(mode="after")
    def require_reason_on_rejection(self) -> "DocumentVerifyRequest":
        """Require a human-readable reason when rejecting or requesting reupload."""
        if (
            self.verification_status
            in {VerificationStatus.REJECTED, VerificationStatus.NEEDS_REUPLOAD}
            and not self.rejection_reason
        ):
            raise ValueError(
                "rejection_reason is required when status is rejected or needs_reupload"
            )
        return self


class DocumentRead(BaseModel):
    """Serialized document metadata and AI extraction state."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    lead_id: UUID
    uploaded_by_id: UUID | None
    verified_by_id: UUID | None
    document_type: DocumentType
    original_filename: str
    mime_type: str
    file_size_bytes: int
    s3_key: str
    s3_bucket: str
    ocr_status: OCRStatus
    ocr_confidence: float | None
    extracted_data: dict[str, Any] | None
    ocr_error: str | None
    celery_task_id: str | None
    verification_status: VerificationStatus
    rejection_reason: str | None
    verified_at: datetime | None
    created_at: datetime
    updated_at: datetime


class DocumentPresignedURLResponse(BaseModel):
    """Short-lived pre-signed URL for viewing or downloading a private document."""

    document_id: UUID
    url: str
    expires_in_seconds: int


class DocumentListResponse(BaseModel):
    """Paginated list of documents."""

    items: list[DocumentRead]
    total: int
