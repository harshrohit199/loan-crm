"""Deterministic FOIR, LTV, EMI, and loan eligibility math (NO LLM arithmetic)."""

from decimal import Decimal, ROUND_HALF_UP

from app.models.lead import EmploymentType, LoanType
from app.schemas.eligibility import EligibilityRequest, EligibilityResult

_TWO_DP = Decimal("0.01")
_HUNDRED = Decimal("100")
_TWELVE_HUNDRED = Decimal("1200")

# Conservative default LTV caps for secured loan categories
DEFAULT_LTV_LIMITS: dict[LoanType, Decimal] = {
    LoanType.HOME_LOAN: Decimal("80.00"),
    LoanType.LOAN_AGAINST_PROPERTY: Decimal("65.00"),
    LoanType.AUTO_LOAN: Decimal("85.00"),
}

# Reasonable indicative annual rates when computing quick lead-level snapshots
DEFAULT_INDICATIVE_RATES: dict[LoanType, Decimal] = {
    LoanType.HOME_LOAN: Decimal("8.75"),
    LoanType.LOAN_AGAINST_PROPERTY: Decimal("10.25"),
    LoanType.AUTO_LOAN: Decimal("9.50"),
    LoanType.EDUCATION_LOAN: Decimal("10.00"),
    LoanType.PERSONAL_LOAN: Decimal("12.50"),
    LoanType.BUSINESS_LOAN: Decimal("14.00"),
    LoanType.OTHER: Decimal("12.00"),
}

DEFAULT_TENURE_MONTHS: dict[LoanType, int] = {
    LoanType.HOME_LOAN: 240,
    LoanType.LOAN_AGAINST_PROPERTY: 180,
    LoanType.AUTO_LOAN: 60,
    LoanType.EDUCATION_LOAN: 84,
    LoanType.PERSONAL_LOAN: 48,
    LoanType.BUSINESS_LOAN: 36,
    LoanType.OTHER: 48,
}


def _round_currency(value: Decimal) -> Decimal:
    return value.quantize(_TWO_DP, rounding=ROUND_HALF_UP)


def calculate_emi(
    principal: Decimal,
    annual_interest_rate: Decimal,
    tenure_months: int,
) -> Decimal:
    """Compute monthly reducing-balance EMI in INR using exact Decimal math."""
    if principal <= 0:
        raise ValueError("principal must be positive")
    if annual_interest_rate < 0:
        raise ValueError("annual_interest_rate cannot be negative")
    if tenure_months <= 0:
        raise ValueError("tenure_months must be positive")

    if annual_interest_rate == 0:
        return _round_currency(principal / Decimal(tenure_months))

    monthly_rate = annual_interest_rate / _TWELVE_HUNDRED
    compound_factor = (Decimal("1") + monthly_rate) ** tenure_months
    emi = (principal * monthly_rate * compound_factor) / (compound_factor - Decimal("1"))
    return _round_currency(emi)


def calculate_max_principal_from_emi(
    max_emi: Decimal,
    annual_interest_rate: Decimal,
    tenure_months: int,
) -> Decimal:
    """Invert the EMI formula to compute maximum borrowable principal from allowed EMI."""
    if tenure_months <= 0:
        raise ValueError("tenure_months must be positive")
    if annual_interest_rate < 0:
        raise ValueError("annual_interest_rate cannot be negative")
    if max_emi <= 0:
        return Decimal("0.00")

    if annual_interest_rate == 0:
        return _round_currency(max_emi * Decimal(tenure_months))

    monthly_rate = annual_interest_rate / _TWELVE_HUNDRED
    compound_factor = (Decimal("1") + monthly_rate) ** tenure_months
    principal = max_emi * (compound_factor - Decimal("1")) / (monthly_rate * compound_factor)
    return _round_currency(principal)


def calculate_foir(monthly_income: Decimal, total_monthly_obligations: Decimal) -> Decimal:
    """Compute Fixed Obligation to Income Ratio (FOIR) as a percentage (0-100+)."""
    if monthly_income <= 0:
        raise ValueError("monthly_income must be positive")
    if total_monthly_obligations < 0:
        raise ValueError("total_monthly_obligations cannot be negative")
    return _round_currency((total_monthly_obligations / monthly_income) * _HUNDRED)


def calculate_ltv(loan_amount: Decimal, property_value: Decimal) -> Decimal:
    """Compute Loan-to-Value (LTV) ratio as a percentage."""
    if loan_amount <= 0:
        raise ValueError("loan_amount must be positive")
    if property_value <= 0:
        raise ValueError("property_value must be positive")
    return _round_currency((loan_amount / property_value) * _HUNDRED)


def evaluate_eligibility(request: EligibilityRequest) -> EligibilityResult:
    """Evaluate deterministic FOIR, LTV, and maximum eligible loan amount."""
    notes: list[str] = []

    estimated_emi = calculate_emi(
        principal=request.requested_amount,
        annual_interest_rate=request.annual_interest_rate,
        tenure_months=request.tenure_months,
    )
    proposed_total_emi = _round_currency(request.existing_monthly_emi + estimated_emi)
    foir_percent = calculate_foir(request.monthly_income, proposed_total_emi)

    max_allowed_total_emi = _round_currency(
        request.monthly_income * (request.max_foir_limit / _HUNDRED)
    )
    max_new_emi = max(Decimal("0.00"), _round_currency(max_allowed_total_emi - request.existing_monthly_emi))
    max_eligible_by_income = calculate_max_principal_from_emi(
        max_emi=max_new_emi,
        annual_interest_rate=request.annual_interest_rate,
        tenure_months=request.tenure_months,
    )

    is_foir_within_limit = foir_percent <= request.max_foir_limit
    if not is_foir_within_limit:
        notes.append(
            f"FOIR {foir_percent}% exceeds policy limit of {request.max_foir_limit}%."
        )

    effective_ltv_limit = request.max_ltv_limit or DEFAULT_LTV_LIMITS.get(request.loan_type)
    ltv_percent: Decimal | None = None
    is_ltv_within_limit = True
    max_eligible_amount = max_eligible_by_income

    if request.property_value is not None:
        ltv_percent = calculate_ltv(request.requested_amount, request.property_value)
        if effective_ltv_limit is not None:
            max_eligible_by_ltv = _round_currency(
                request.property_value * (effective_ltv_limit / _HUNDRED)
            )
            max_eligible_amount = min(max_eligible_by_income, max_eligible_by_ltv)
            is_ltv_within_limit = ltv_percent <= effective_ltv_limit
            if not is_ltv_within_limit:
                notes.append(
                    f"LTV {ltv_percent}% exceeds limit of {effective_ltv_limit}%."
                )
    elif request.loan_type in {LoanType.HOME_LOAN, LoanType.LOAN_AGAINST_PROPERTY}:
        notes.append("Property value missing; LTV check deferred pending valuation.")

    if request.cibil_score is not None and request.cibil_score < 650:
        notes.append(
            f"CIBIL score {request.cibil_score} is below prime threshold (650); manual review advised."
        )

    is_eligible = (
        is_foir_within_limit
        and is_ltv_within_limit
        and max_eligible_amount >= request.requested_amount
    )

    return EligibilityResult(
        estimated_emi=estimated_emi,
        proposed_total_emi=proposed_total_emi,
        foir_percent=foir_percent,
        ltv_percent=ltv_percent,
        max_allowed_emi=max_allowed_total_emi,
        max_eligible_amount=max_eligible_amount,
        is_foir_within_limit=is_foir_within_limit,
        is_ltv_within_limit=is_ltv_within_limit,
        is_eligible=is_eligible,
        notes=notes,
    )


def compute_lead_eligibility_snapshot(
    *,
    monthly_income: Decimal | None,
    existing_monthly_emi: Decimal | None,
    requested_amount: Decimal | None,
    loan_type: LoanType,
    employment_type: EmploymentType | None = None,
    tenure_months: int | None = None,
    property_value: Decimal | None = None,
    cibil_score: int | None = None,
) -> EligibilityResult | None:
    """Compute an indicative EligibilityResult for a lead when income and amount are present."""
    if monthly_income is None or monthly_income <= 0:
        return None
    if requested_amount is None or requested_amount <= 0:
        return None

    resolved_tenure = tenure_months or DEFAULT_TENURE_MONTHS.get(loan_type, 48)
    resolved_rate = DEFAULT_INDICATIVE_RATES.get(loan_type, Decimal("12.00"))

    request = EligibilityRequest(
        monthly_income=monthly_income,
        existing_monthly_emi=existing_monthly_emi or Decimal("0.00"),
        requested_amount=requested_amount,
        tenure_months=resolved_tenure,
        annual_interest_rate=resolved_rate,
        loan_type=loan_type,
        employment_type=employment_type or EmploymentType.SALARIED,
        property_value=property_value,
        cibil_score=cibil_score,
    )
    return evaluate_eligibility(request)
