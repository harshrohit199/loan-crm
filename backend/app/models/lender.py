"""Lender ORM model for institutional credit policies and matching rules."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING, Any
import uuid

from sqlalchemy import Boolean, DateTime, Enum, Integer, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.lead import Lead


class LenderType(StrEnum):
    """Category of lending institution."""

    PUBLIC_BANK = "public_bank"
    PRIVATE_BANK = "private_bank"
    NBFC = "nbfc"
    HFC = "hfc"
    FINTECH = "fintech"


class Lender(Base):
    """Partner bank or NBFC with deterministic underwriting rules and policy notes."""

    __tablename__ = "lenders"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    name: Mapped[str] = mapped_column(String(150), unique=True, index=True, nullable=False)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    lender_type: Mapped[LenderType] = mapped_column(
        Enum(
            LenderType,
            name="lender_type",
            values_callable=lambda enum_cls: [m.value for m in enum_cls],
        ),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)

    # Product & employment eligibility filters
    supported_loan_types: Mapped[list[str]] = mapped_column(
        JSONB,
        default=list,
        nullable=False,
    )
    supported_employment_types: Mapped[list[str]] = mapped_column(
        JSONB,
        default=list,
        nullable=False,
    )

    # Deterministic underwriting thresholds (INR / percentages)
    min_loan_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        default=Decimal("50000.00"),
        nullable=False,
    )
    max_loan_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        default=Decimal("50000000.00"),
        nullable=False,
    )
    min_monthly_income: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        default=Decimal("15000.00"),
        nullable=False,
    )
    min_cibil_score: Mapped[int] = mapped_column(Integer, default=650, nullable=False)
    max_foir_percent: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        default=Decimal("55.00"),
        nullable=False,
    )
    max_ltv_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)

    min_age: Mapped[int] = mapped_column(Integer, default=21, nullable=False)
    max_age: Mapped[int] = mapped_column(Integer, default=65, nullable=False)
    min_tenure_months: Mapped[int] = mapped_column(Integer, default=12, nullable=False)
    max_tenure_months: Mapped[int] = mapped_column(Integer, default=360, nullable=False)

    base_interest_rate_min: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    base_interest_rate_max: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    processing_fee_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    turnaround_days: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Qualitative policy text (for RAG / contextual matching) & structured rules
    policy_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    policy_rules: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)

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
    leads: Mapped[list["Lead"]] = relationship(
        back_populates="selected_lender",
        foreign_keys="[Lead.selected_lender_id]",
    )

    def __repr__(self) -> str:
        return f"<Lender id={self.id} code={self.code!r} active={self.is_active}>"
