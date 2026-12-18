"""Lead ORM model and pipeline/loan enumerations."""

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING, Any
import uuid

from sqlalchemy import Date, DateTime, Enum, ForeignKey, Integer, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.audit_log import AuditLog
    from app.models.document import Document
    from app.models.lender import Lender
    from app.models.user import User


class LeadSource(StrEnum):
    """Acquisition channel for the loan lead."""

    WALK_IN_QR = "walk_in_qr"
    RECEPTION = "reception"
    WHATSAPP = "whatsapp"
    INSTAGRAM = "instagram"
    REFERRAL = "referral"
    WEBSITE = "website"
    MANUAL = "manual"


class LeadStage(StrEnum):
    """CRM pipeline stage."""

    NEW = "new"
    CONTACTED = "contacted"
    DOCS_PENDING = "docs_pending"
    DOCS_REVIEW = "docs_review"
    ELIGIBILITY_CHECK = "eligibility_check"
    LENDER_SUBMITTED = "lender_submitted"
    SANCTIONED = "sanctioned"
    DISBURSED = "disbursed"
    REJECTED = "rejected"
    DROPPED = "dropped"


class LoanType(StrEnum):
    """Supported loan product categories."""

    HOME_LOAN = "home_loan"
    LOAN_AGAINST_PROPERTY = "loan_against_property"
    PERSONAL_LOAN = "personal_loan"
    BUSINESS_LOAN = "business_loan"
    AUTO_LOAN = "auto_loan"
    EDUCATION_LOAN = "education_loan"
    OTHER = "other"


class EmploymentType(StrEnum):
    """Applicant income / employment profile."""

    SALARIED = "salaried"
    SELF_EMPLOYED_PROFESSIONAL = "self_employed_professional"
    SELF_EMPLOYED_BUSINESS = "self_employed_business"
    OTHER = "other"


def _generate_reference_code() -> str:
    return f"LD-{uuid.uuid4().hex[:8].upper()}"


class Lead(Base):
    """Prospective borrower and loan application lifecycle record."""

    __tablename__ = "leads"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    reference_code: Mapped[str] = mapped_column(
        String(20),
        unique=True,
        index=True,
        default=_generate_reference_code,
        nullable=False,
    )
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    phone: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    alternate_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    pincode: Mapped[str | None] = mapped_column(String(10), nullable=True)

    # KYC summary fields (raw documents remain in private S3/R2 storage)
    pan_number: Mapped[str | None] = mapped_column(String(10), index=True, nullable=True)
    aadhaar_last4: Mapped[str | None] = mapped_column(String(4), nullable=True)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)

    # Classification & pipeline
    source: Mapped[LeadSource] = mapped_column(
        Enum(
            LeadSource,
            name="lead_source",
            values_callable=lambda enum_cls: [m.value for m in enum_cls],
        ),
        default=LeadSource.MANUAL,
        index=True,
        nullable=False,
    )
    stage: Mapped[LeadStage] = mapped_column(
        Enum(
            LeadStage,
            name="lead_stage",
            values_callable=lambda enum_cls: [m.value for m in enum_cls],
        ),
        default=LeadStage.NEW,
        index=True,
        nullable=False,
    )
    loan_type: Mapped[LoanType] = mapped_column(
        Enum(
            LoanType,
            name="loan_type",
            values_callable=lambda enum_cls: [m.value for m in enum_cls],
        ),
        default=LoanType.PERSONAL_LOAN,
        index=True,
        nullable=False,
    )
    employment_type: Mapped[EmploymentType | None] = mapped_column(
        Enum(
            EmploymentType,
            name="employment_type",
            values_callable=lambda enum_cls: [m.value for m in enum_cls],
        ),
        nullable=True,
    )
    employer_or_business_name: Mapped[str | None] = mapped_column(String(200), nullable=True)

    # Financial & deterministic eligibility figures (stored in INR)
    requested_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    monthly_income: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    existing_monthly_emi: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        default=Decimal("0.00"),
        server_default="0.00",
        nullable=False,
    )
    property_value: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    tenure_months: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cibil_score: Mapped[int | None] = mapped_column(Integer, nullable=True)

    foir_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    ltv_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    max_eligible_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)

    # Assignment & lender selection
    assigned_agent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    selected_lender_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("lenders.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )

    # External channel identifiers & structured metadata
    external_source_id: Mapped[str | None] = mapped_column(
        String(128),
        index=True,
        nullable=True,
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_intake_payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    ai_summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)

    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        index=True,
        nullable=False,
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
    assigned_agent: Mapped["User | None"] = relationship(
        back_populates="assigned_leads",
        foreign_keys=[assigned_agent_id],
    )
    selected_lender: Mapped["Lender | None"] = relationship(
        back_populates="leads",
        foreign_keys=[selected_lender_id],
    )
    documents: Mapped[list["Document"]] = relationship(
        back_populates="lead",
        cascade="all, delete-orphan",
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        back_populates="lead",
    )

    def __repr__(self) -> str:
        return (
            f"<Lead id={self.id} ref={self.reference_code!r} "
            f"stage={self.stage.value}>"
        )
