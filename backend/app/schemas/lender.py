"""Pydantic v2 schemas for partner lender rules and audit log records."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.audit_log import AuditAction
from app.models.lead import EmploymentType, LoanType
from app.models.lender import LenderType


class LenderBase(BaseModel):
    """Shared partner lender configuration fields."""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=2, max_length=150)
    code: str = Field(min_length=2, max_length=32)
    lender_type: LenderType
    is_active: bool = True
    supported_loan_types: list[LoanType] = Field(default_factory=list)
    supported_employment_types: list[EmploymentType] = Field(default_factory=list)
    min_loan_amount: Decimal = Field(default=Decimal("50000.00"), ge=0)
    max_loan_amount: Decimal = Field(default=Decimal("50000000.00"), gt=0)
    min_monthly_income: Decimal = Field(default=Decimal("15000.00"), ge=0)
    min_cibil_score: int = Field(default=650, ge=300, le=900)
    max_foir_percent: Decimal = Field(default=Decimal("55.00"), gt=0, le=Decimal("85.00"))
    max_ltv_percent: Decimal | None = Field(default=None, gt=0, le=Decimal("100.00"))
    min_age: int = Field(default=21, ge=18, le=80)
    max_age: int = Field(default=65, ge=21, le=90)
    min_tenure_months: int = Field(default=12, ge=3, le=480)
    max_tenure_months: int = Field(default=360, ge=3, le=480)
    base_interest_rate_min: Decimal | None = Field(default=None, gt=0, le=Decimal("50.00"))
    base_interest_rate_max: Decimal | None = Field(default=None, gt=0, le=Decimal("50.00"))
    processing_fee_percent: Decimal | None = Field(default=None, ge=0, le=Decimal("10.00"))
    turnaround_days: int | None = Field(default=None, ge=1, le=90)
    policy_notes: str | None = None
    policy_rules: dict[str, Any] | None = None


class LenderCreate(LenderBase):
    """Payload to register a new lender credit policy."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class LenderUpdate(BaseModel):
    """Partial update payload for a lender credit policy."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=150)
    lender_type: LenderType | None = None
    is_active: bool | None = None
    supported_loan_types: list[LoanType] | None = None
    supported_employment_types: list[EmploymentType] | None = None
    min_loan_amount: Decimal | None = Field(default=None, ge=0)
    max_loan_amount: Decimal | None = Field(default=None, gt=0)
    min_monthly_income: Decimal | None = Field(default=None, ge=0)
    min_cibil_score: int | None = Field(default=None, ge=300, le=900)
    max_foir_percent: Decimal | None = Field(default=None, gt=0, le=Decimal("85.00"))
    max_ltv_percent: Decimal | None = Field(default=None, gt=0, le=Decimal("100.00"))
    min_age: int | None = Field(default=None, ge=18, le=80)
    max_age: int | None = Field(default=None, ge=21, le=90)
    min_tenure_months: int | None = Field(default=None, ge=3, le=480)
    max_tenure_months: int | None = Field(default=None, ge=3, le=480)
    base_interest_rate_min: Decimal | None = Field(default=None, gt=0, le=Decimal("50.00"))
    base_interest_rate_max: Decimal | None = Field(default=None, gt=0, le=Decimal("50.00"))
    processing_fee_percent: Decimal | None = Field(default=None, ge=0, le=Decimal("10.00"))
    turnaround_days: int | None = Field(default=None, ge=1, le=90)
    policy_notes: str | None = None
    policy_rules: dict[str, Any] | None = None


class LenderRead(BaseModel):
    """Serialized lender policy response."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    code: str
    lender_type: LenderType
    is_active: bool
    supported_loan_types: list[str]
    supported_employment_types: list[str]
    min_loan_amount: Decimal
    max_loan_amount: Decimal
    min_monthly_income: Decimal
    min_cibil_score: int
    max_foir_percent: Decimal
    max_ltv_percent: Decimal | None
    min_age: int
    max_age: int
    min_tenure_months: int
    max_tenure_months: int
    base_interest_rate_min: Decimal | None
    base_interest_rate_max: Decimal | None
    processing_fee_percent: Decimal | None
    turnaround_days: int | None
    policy_notes: str | None
    policy_rules: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime


class AuditLogRead(BaseModel):
    """Serialized immutable audit log entry."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    actor_id: UUID | None
    lead_id: UUID | None
    action: AuditAction
    entity_type: str
    entity_id: str
    changes: dict[str, Any] | None
    ip_address: str | None
    user_agent: str | None
    created_at: datetime


class AuditLogListResponse(BaseModel):
    """Paginated list of audit log records."""

    items: list[AuditLogRead]
    total: int
