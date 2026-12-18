"""Pydantic v2 schemas for loan leads, walk-in QR intake, and pipeline updates."""

from datetime import date, datetime
from decimal import Decimal
import re
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.lead import EmploymentType, LeadSource, LeadStage, LoanType
from app.schemas.user import UserSummary

PAN_REGEX = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
PINCODE_REGEX = re.compile(r"^[1-9][0-9]{5}$")
AADHAAR_LAST4_REGEX = re.compile(r"^\d{4}$")


def _validate_indian_phone(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = re.sub(r"[\s\-()]", "", value)
    if cleaned.startswith("+"):
        digits = cleaned[1:]
    else:
        digits = cleaned
    if not digits.isdigit():
        raise ValueError("Phone number must contain only digits and optional leading '+'")
    if len(digits) == 10 and digits[0] in {"6", "7", "8", "9"}:
        return f"+91{digits}"
    if len(digits) == 12 and digits.startswith("91") and digits[2] in {"6", "7", "8", "9"}:
        return f"+{digits}"
    if 10 <= len(digits) <= 15:
        return f"+{digits}"
    raise ValueError("Invalid phone number length")


class LeadBase(BaseModel):
    """Shared borrower and loan request fields."""

    model_config = ConfigDict(str_strip_whitespace=True)

    full_name: str = Field(min_length=2, max_length=150)
    phone: str = Field(min_length=10, max_length=20)
    alternate_phone: str | None = Field(default=None, min_length=10, max_length=20)
    email: EmailStr | None = None
    city: str | None = Field(default=None, max_length=100)
    pincode: str | None = Field(default=None, max_length=10)

    pan_number: str | None = Field(default=None, max_length=10)
    aadhaar_last4: str | None = Field(default=None, max_length=4)
    date_of_birth: date | None = None

    loan_type: LoanType = LoanType.PERSONAL_LOAN
    employment_type: EmploymentType | None = None
    employer_or_business_name: str | None = Field(default=None, max_length=200)

    requested_amount: Decimal | None = Field(default=None, gt=0, le=Decimal("1000000000.00"))
    monthly_income: Decimal | None = Field(default=None, ge=0, le=Decimal("100000000.00"))
    existing_monthly_emi: Decimal = Field(
        default=Decimal("0.00"),
        ge=0,
        le=Decimal("100000000.00"),
    )
    property_value: Decimal | None = Field(default=None, gt=0, le=Decimal("2000000000.00"))
    tenure_months: int | None = Field(default=None, ge=3, le=480)
    cibil_score: int | None = Field(default=None, ge=300, le=900)
    notes: str | None = None

    @field_validator("phone", "alternate_phone")
    @classmethod
    def normalize_phone(cls, value: str | None) -> str | None:
        """Normalize Indian and international phone numbers to E.164 format."""
        return _validate_indian_phone(value)

    @field_validator("pan_number")
    @classmethod
    def validate_pan(cls, value: str | None) -> str | None:
        """Validate standard 10-character Indian PAN format."""
        if value is None:
            return None
        normalized = value.upper()
        if not PAN_REGEX.match(normalized):
            raise ValueError("PAN must match format AAAAA9999A")
        return normalized

    @field_validator("aadhaar_last4")
    @classmethod
    def validate_aadhaar_last4(cls, value: str | None) -> str | None:
        """Validate last 4 digits of Aadhaar (never store full Aadhaar number)."""
        if value is None:
            return None
        if not AADHAAR_LAST4_REGEX.match(value):
            raise ValueError("aadhaar_last4 must be exactly 4 digits")
        return value

    @field_validator("pincode")
    @classmethod
    def validate_pincode(cls, value: str | None) -> str | None:
        """Validate 6-digit Indian postal code."""
        if value is None:
            return None
        if not PINCODE_REGEX.match(value):
            raise ValueError("Pincode must be a valid 6-digit Indian postal code")
        return value


class LeadCreate(LeadBase):
    """Payload for staff creating a lead internally or at reception."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    source: LeadSource = LeadSource.MANUAL
    assigned_agent_id: UUID | None = None
    external_source_id: str | None = Field(default=None, max_length=128)


class WalkInLeadCreate(BaseModel):
    """Minimal public QR intake form payload for walk-in office visitors."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    full_name: str = Field(min_length=2, max_length=150)
    phone: str = Field(min_length=10, max_length=20)
    email: EmailStr | None = None
    city: str | None = Field(default=None, max_length=100)
    loan_type: LoanType = LoanType.PERSONAL_LOAN
    employment_type: EmploymentType | None = None
    requested_amount: Decimal | None = Field(default=None, gt=0, le=Decimal("1000000000.00"))
    requested_amount_text: str | None = Field(default=None, max_length=64)
    monthly_income_text: str | None = Field(default=None, max_length=64)
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, value: str) -> str:
        """Validate and normalize visitor phone number."""
        normalized = _validate_indian_phone(value)
        assert normalized is not None
        return normalized


class LeadUpdate(BaseModel):
    """Partial update payload for lead profile and financial details."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    phone: str | None = Field(default=None, min_length=10, max_length=20)
    alternate_phone: str | None = Field(default=None, min_length=10, max_length=20)
    email: EmailStr | None = None
    city: str | None = Field(default=None, max_length=100)
    pincode: str | None = Field(default=None, max_length=10)
    pan_number: str | None = Field(default=None, max_length=10)
    aadhaar_last4: str | None = Field(default=None, max_length=4)
    date_of_birth: date | None = None
    loan_type: LoanType | None = None
    employment_type: EmploymentType | None = None
    employer_or_business_name: str | None = Field(default=None, max_length=200)
    requested_amount: Decimal | None = Field(default=None, gt=0, le=Decimal("1000000000.00"))
    monthly_income: Decimal | None = Field(default=None, ge=0, le=Decimal("100000000.00"))
    existing_monthly_emi: Decimal | None = Field(
        default=None,
        ge=0,
        le=Decimal("100000000.00"),
    )
    property_value: Decimal | None = Field(default=None, gt=0, le=Decimal("2000000000.00"))
    tenure_months: int | None = Field(default=None, ge=3, le=480)
    cibil_score: int | None = Field(default=None, ge=300, le=900)
    selected_lender_id: UUID | None = None
    notes: str | None = None

    @field_validator("phone", "alternate_phone")
    @classmethod
    def normalize_phone(cls, value: str | None) -> str | None:
        return _validate_indian_phone(value)

    @field_validator("pan_number")
    @classmethod
    def validate_pan(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.upper()
        if not PAN_REGEX.match(normalized):
            raise ValueError("PAN must match format AAAAA9999A")
        return normalized

    @field_validator("aadhaar_last4")
    @classmethod
    def validate_aadhaar_last4(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not AADHAAR_LAST4_REGEX.match(value):
            raise ValueError("aadhaar_last4 must be exactly 4 digits")
        return value

    @field_validator("pincode")
    @classmethod
    def validate_pincode(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not PINCODE_REGEX.match(value):
            raise ValueError("Pincode must be a valid 6-digit Indian postal code")
        return value


class LeadStageUpdate(BaseModel):
    """Explicit stage transition request with optional note."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    stage: LeadStage
    reason: str | None = Field(default=None, max_length=500)


class LeadAssignRequest(BaseModel):
    """Assign or reassign a lead to a loan agent."""

    model_config = ConfigDict(extra="forbid")

    assigned_agent_id: UUID | None


class LeadRead(BaseModel):
    """Standard serialized Lead response."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    reference_code: str
    full_name: str
    phone: str
    alternate_phone: str | None
    email: EmailStr | None
    city: str | None
    pincode: str | None
    pan_number: str | None
    aadhaar_last4: str | None
    date_of_birth: date | None
    source: LeadSource
    stage: LeadStage
    loan_type: LoanType
    employment_type: EmploymentType | None
    employer_or_business_name: str | None
    requested_amount: Decimal | None
    monthly_income: Decimal | None
    existing_monthly_emi: Decimal
    property_value: Decimal | None
    tenure_months: int | None
    cibil_score: int | None
    foir_percent: Decimal | None
    ltv_percent: Decimal | None
    max_eligible_amount: Decimal | None
    assigned_agent_id: UUID | None
    selected_lender_id: UUID | None
    external_source_id: str | None
    notes: str | None
    ai_summary: dict[str, Any] | None
    last_activity_at: datetime
    created_at: datetime
    updated_at: datetime


class LeadDetailRead(LeadRead):
    """Lead response enriched with assigned agent summary."""

    assigned_agent: UserSummary | None = None


class LeadListResponse(BaseModel):
    """Paginated list of leads."""

    items: list[LeadRead]
    total: int
    page: int
    page_size: int
