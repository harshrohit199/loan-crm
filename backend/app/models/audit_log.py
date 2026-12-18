"""AuditLog ORM model for immutable compliance and activity tracking."""

from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any
import uuid

from sqlalchemy import DateTime, Enum, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.lead import Lead
    from app.models.user import User


class AuditAction(StrEnum):
    """Auditable system and user events."""

    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"
    STAGE_CHANGE = "stage_change"
    ASSIGNMENT = "assignment"
    DOC_UPLOAD = "doc_upload"
    DOC_VERIFY = "doc_verify"
    DOC_REJECT = "doc_reject"
    OCR_COMPLETE = "ocr_complete"
    ELIGIBILITY_CALC = "eligibility_calc"
    LENDER_MATCH = "lender_match"
    CAM_GENERATED = "cam_generated"
    LOGIN = "login"
    WEBHOOK_RECEIVED = "webhook_received"


class AuditLog(Base):
    """Append-only audit trail for CRM actions and compliance."""

    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    lead_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("leads.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    action: Mapped[AuditAction] = mapped_column(
        Enum(
            AuditAction,
            name="audit_action",
            values_callable=lambda enum_cls: [m.value for m in enum_cls],
        ),
        index=True,
        nullable=False,
    )
    entity_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    changes: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        index=True,
        nullable=False,
    )

    # Relationships
    actor: Mapped["User | None"] = relationship(
        back_populates="audit_logs",
        foreign_keys=[actor_id],
    )
    lead: Mapped["Lead | None"] = relationship(
        back_populates="audit_logs",
        foreign_keys=[lead_id],
    )

    def __repr__(self) -> str:
        return (
            f"<AuditLog id={self.id} action={self.action.value} "
            f"entity={self.entity_type}:{self.entity_id}>"
        )
