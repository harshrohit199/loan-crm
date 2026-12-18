"""Document ORM model and OCR/verification status enumerations."""

from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any
import uuid

from sqlalchemy import BigInteger, DateTime, Enum, Float, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.lead import Lead
    from app.models.user import User


class DocumentType(StrEnum):
    """Supported borrower document and media categories."""

    PAN_CARD = "pan_card"
    AADHAAR_CARD = "aadhaar_card"
    SALARY_SLIP = "salary_slip"
    BANK_STATEMENT = "bank_statement"
    ITR = "itr"
    PAPER_FORM = "paper_form"
    PROPERTY_DOC = "property_doc"
    CALL_RECORDING = "call_recording"
    CAM_PDF = "cam_pdf"
    OTHER = "other"


class OCRStatus(StrEnum):
    """Background OCR / AI analysis processing state."""

    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class VerificationStatus(StrEnum):
    """Human-in-the-loop review queue status."""

    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    NEEDS_REUPLOAD = "needs_reupload"


class Document(Base):
    """Metadata and AI extraction results for files stored in private S3/R2."""

    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    lead_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("leads.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    verified_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    document_type: Mapped[DocumentType] = mapped_column(
        Enum(
            DocumentType,
            name="document_type",
            values_callable=lambda enum_cls: [m.value for m in enum_cls],
        ),
        index=True,
        nullable=False,
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)

    # Private object storage pointers (never store raw files in Postgres)
    s3_key: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    s3_bucket: Mapped[str] = mapped_column(String(128), nullable=False)

    # Background OCR / AI extraction
    ocr_status: Mapped[OCRStatus] = mapped_column(
        Enum(
            OCRStatus,
            name="ocr_status",
            values_callable=lambda enum_cls: [m.value for m in enum_cls],
        ),
        default=OCRStatus.PENDING,
        index=True,
        nullable=False,
    )
    ocr_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    extracted_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    ocr_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    celery_task_id: Mapped[str | None] = mapped_column(String(128), nullable=True)

    # Human verification queue
    verification_status: Mapped[VerificationStatus] = mapped_column(
        Enum(
            VerificationStatus,
            name="verification_status",
            values_callable=lambda enum_cls: [m.value for m in enum_cls],
        ),
        default=VerificationStatus.PENDING_REVIEW,
        index=True,
        nullable=False,
    )
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # Relationships
    lead: Mapped["Lead"] = relationship(back_populates="documents")
    uploaded_by: Mapped["User | None"] = relationship(
        back_populates="uploaded_documents",
        foreign_keys=[uploaded_by_id],
    )
    verified_by: Mapped["User | None"] = relationship(
        back_populates="verified_documents",
        foreign_keys=[verified_by_id],
    )

    def __repr__(self) -> str:
        return (
            f"<Document id={self.id} type={self.document_type.value} "
            f"ocr={self.ocr_status.value}>"
        )
