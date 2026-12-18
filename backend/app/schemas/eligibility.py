"""Pydantic v2 schemas for deterministic FOIR/LTV eligibility and lender matching."""

from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.lead import EmploymentType, LoanType
from app.models.lender import LenderType


class EligibilityRequest(BaseModel):
    """Input parameters for deterministic loan eligibility math (no LLM arithmetic)."""

    model_config = ConfigDict(extra="forbid")

    monthly_income: Decimal = Field(gt=0, le=Decimal("100000000.00"))
    existing_monthly_emi: Decimal = Field(default=Decimal("0.00"), ge=0)
    requested_amount: Decimal = Field(gt=0, le=Decimal("1000000000.00"))
    tenure_months: int = Field(default=60, ge=3, le=480)
    annual_interest_rate: Decimal = Field(default=Decimal("10.50"), gt=0, le=Decimal("45.00"))
    loan_type: LoanType = LoanType.PERSONAL_LOAN
    employment_type: EmploymentType = EmploymentType.SALARIED
    property_value: Decimal | None = Field(default=None, gt=0)
    cibil_score: int | None = Field(default=None, ge=300, le=900)
    max_foir_limit: Decimal = Field(default=Decimal("55.00"), gt=0, le=Decimal("85.00"))
    max_ltv_limit: Decimal | None = Field(default=None, gt=0, le=Decimal("100.00"))


class EligibilityResult(BaseModel):
    """Deterministic FOIR, LTV, EMI, and maximum eligible loan amount output."""

    estimated_emi: Decimal
    proposed_total_emi: Decimal
    foir_percent: Decimal
    ltv_percent: Decimal | None = None
    max_allowed_emi: Decimal
    max_eligible_amount: Decimal
    is_foir_within_limit: bool
    is_ltv_within_limit: bool
    is_eligible: bool
    notes: list[str] = Field(default_factory=list)


class LenderMatchItem(BaseModel):
    """Single lender evaluation result for a lead."""

    lender_id: UUID
    lender_name: str
    lender_code: str
    lender_type: LenderType
    eligible: bool
    match_score: float = Field(ge=0.0, le=100.0)
    max_eligible_amount: Decimal
    estimated_emi: Decimal | None = None
    interest_rate_min: Decimal | None = None
    interest_rate_max: Decimal | None = None
    turnaround_days: int | None = None
    reasons: list[str] = Field(default_factory=list)
    failed_rules: list[str] = Field(default_factory=list)


class LenderMatchResponse(BaseModel):
    """Combined deterministic eligibility calculation and ranked lender matches."""

    lead_id: UUID
    eligibility: EligibilityResult
    matches: list[LenderMatchItem]
