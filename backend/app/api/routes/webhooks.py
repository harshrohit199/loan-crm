"""External webhook routes (n8n Instagram loan chatbot intake)."""

from decimal import Decimal
import hmac
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import AliasChoices, BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.models.audit_log import AuditAction
from app.models.lead import EmploymentType, Lead, LeadSource, LeadStage, LoanType
from app.schemas.eligibility import EligibilityResult
from app.schemas.lead import LeadRead
from app.services.audit import record_audit_log
from app.services.eligibility import compute_lead_eligibility_snapshot
from app.services.parser import try_parse_indian_currency, validate_indian_phone

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])

_LOAN_TYPE_ALIASES: dict[str, LoanType] = {
    "home": LoanType.HOME_LOAN,
    "home loan": LoanType.HOME_LOAN,
    "home_loan": LoanType.HOME_LOAN,
    "housing": LoanType.HOME_LOAN,
    "housing loan": LoanType.HOME_LOAN,
    "hl": LoanType.HOME_LOAN,
    "lap": LoanType.LOAN_AGAINST_PROPERTY,
    "loan against property": LoanType.LOAN_AGAINST_PROPERTY,
    "loan_against_property": LoanType.LOAN_AGAINST_PROPERTY,
    "mortgage": LoanType.LOAN_AGAINST_PROPERTY,
    "personal": LoanType.PERSONAL_LOAN,
    "personal loan": LoanType.PERSONAL_LOAN,
    "personal_loan": LoanType.PERSONAL_LOAN,
    "pl": LoanType.PERSONAL_LOAN,
    "business": LoanType.BUSINESS_LOAN,
    "business loan": LoanType.BUSINESS_LOAN,
    "business_loan": LoanType.BUSINESS_LOAN,
    "bl": LoanType.BUSINESS_LOAN,
    "msme": LoanType.BUSINESS_LOAN,
    "auto": LoanType.AUTO_LOAN,
    "auto loan": LoanType.AUTO_LOAN,
    "auto_loan": LoanType.AUTO_LOAN,
    "car loan": LoanType.AUTO_LOAN,
    "education": LoanType.EDUCATION_LOAN,
    "education loan": LoanType.EDUCATION_LOAN,
    "education_loan": LoanType.EDUCATION_LOAN,
    "other": LoanType.OTHER,
}

_EMPLOYMENT_ALIASES: dict[str, EmploymentType] = {
    "salaried": EmploymentType.SALARIED,
    "salary": EmploymentType.SALARIED,
    "employed": EmploymentType.SALARIED,
    "self_employed_professional": EmploymentType.SELF_EMPLOYED_PROFESSIONAL,
    "self employed professional": EmploymentType.SELF_EMPLOYED_PROFESSIONAL,
    "professional": EmploymentType.SELF_EMPLOYED_PROFESSIONAL,
    "self_employed_business": EmploymentType.SELF_EMPLOYED_BUSINESS,
    "self employed business": EmploymentType.SELF_EMPLOYED_BUSINESS,
    "self employed": EmploymentType.SELF_EMPLOYED_BUSINESS,
    "business": EmploymentType.SELF_EMPLOYED_BUSINESS,
    "other": EmploymentType.OTHER,
}


def _normalize_loan_type(raw: str | LoanType | None) -> LoanType:
    if isinstance(raw, LoanType):
        return raw
    if not raw:
        return LoanType.PERSONAL_LOAN
    key = " ".join(raw.strip().lower().replace("-", " ").split())
    return _LOAN_TYPE_ALIASES.get(key, LoanType.OTHER)


def _normalize_employment_type(raw: str | EmploymentType | None) -> EmploymentType | None:
    if raw is None or isinstance(raw, EmploymentType):
        return raw
    key = " ".join(raw.strip().lower().replace("-", " ").split())
    return _EMPLOYMENT_ALIASES.get(key, EmploymentType.OTHER)


async def verify_n8n_api_key(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> None:
    """Authenticate n8n webhook requests using constant-time comparison on X-API-Key."""
    configured_key = settings.N8N_WEBHOOK_API_KEY
    if not configured_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="N8N_WEBHOOK_API_KEY is not configured",
        )
    if not x_api_key or not hmac.compare_digest(x_api_key.strip(), configured_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-API-Key header",
        )


class N8nInstagramLeadPayload(BaseModel):
    """Payload pushed by the n8n Instagram loan chatbot."""

    model_config = ConfigDict(str_strip_whitespace=True, populate_by_name=True, extra="allow")

    name: str = Field(
        min_length=2,
        max_length=150,
        validation_alias=AliasChoices("name", "full_name"),
    )
    phone: str = Field(min_length=10, max_length=25)
    email: EmailStr | None = None
    city: str | None = Field(default=None, max_length=100)
    loan_type: str | LoanType = LoanType.PERSONAL_LOAN

    # Optional financial fields at top level OR nested inside eligibility_criteria
    requested_amount: str | int | float | Decimal | None = None
    monthly_income: str | int | float | Decimal | None = None
    existing_monthly_emi: str | int | float | Decimal | None = None
    property_value: str | int | float | Decimal | None = None
    employment_type: str | EmploymentType | None = None
    tenure_months: int | None = Field(default=None, ge=3, le=480)
    cibil_score: int | None = Field(default=None, ge=300, le=900)

    instagram_user_id: str | None = Field(
        default=None,
        max_length=128,
        validation_alias=AliasChoices("instagram_user_id", "external_source_id", "sender_id"),
    )
    instagram_handle: str | None = Field(default=None, max_length=100)
    eligibility_criteria: dict[str, Any] | None = None
    notes: str | None = None

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        """Validate and normalize 10-digit Indian mobile number."""
        return validate_indian_phone(value)


class N8nInstagramWebhookResponse(BaseModel):
    """Response returned to n8n after persisting an Instagram lead."""

    lead: LeadRead
    eligibility: EligibilityResult | None = None


def _parse_int_field(value: Any, *, field_name: str, minimum: int, maximum: int) -> int | None:
    if value is None or value == "":
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid integer for {field_name}: {value!r}") from exc
    if parsed < minimum or parsed > maximum:
        raise ValueError(f"{field_name} must be between {minimum} and {maximum}")
    return parsed


@router.post(
    "/n8n/instagram",
    response_model=N8nInstagramWebhookResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(verify_n8n_api_key)],
)
async def receive_n8n_instagram_lead(
    payload: N8nInstagramLeadPayload,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> N8nInstagramWebhookResponse:
    """Ingest a qualified Instagram chatbot lead from n8n directly into Postgres."""
    criteria = payload.eligibility_criteria or {}

    raw_requested = (
        payload.requested_amount
        if payload.requested_amount is not None
        else criteria.get("requested_amount") or criteria.get("loan_amount")
    )
    raw_income = (
        payload.monthly_income
        if payload.monthly_income is not None
        else criteria.get("monthly_income") or criteria.get("income")
    )
    raw_emi = (
        payload.existing_monthly_emi
        if payload.existing_monthly_emi is not None
        else criteria.get("existing_monthly_emi") or criteria.get("existing_emi")
    )
    raw_property = (
        payload.property_value
        if payload.property_value is not None
        else criteria.get("property_value")
    )

    try:
        requested_amount = try_parse_indian_currency(raw_requested, allow_zero=False)
        monthly_income = try_parse_indian_currency(raw_income, allow_zero=True)
        existing_emi = try_parse_indian_currency(raw_emi, allow_zero=True) or Decimal("0.00")
        property_value = try_parse_indian_currency(raw_property, allow_zero=False)
        cibil_score = (
            payload.cibil_score
            if payload.cibil_score is not None
            else _parse_int_field(
                criteria.get("cibil_score"),
                field_name="cibil_score",
                minimum=300,
                maximum=900,
            )
        )
        tenure_months = (
            payload.tenure_months
            if payload.tenure_months is not None
            else _parse_int_field(
                criteria.get("tenure_months"),
                field_name="tenure_months",
                minimum=3,
                maximum=480,
            )
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    resolved_loan_type = _normalize_loan_type(payload.loan_type)
    resolved_employment = _normalize_employment_type(
        payload.employment_type or criteria.get("employment_type")
    )
    resolved_city = payload.city or criteria.get("city")

    eligibility_snapshot = compute_lead_eligibility_snapshot(
        monthly_income=monthly_income,
        existing_monthly_emi=existing_emi,
        requested_amount=requested_amount,
        loan_type=resolved_loan_type,
        employment_type=resolved_employment,
        tenure_months=tenure_months,
        property_value=property_value,
        cibil_score=cibil_score,
    )

    raw_payload = payload.model_dump(mode="json")
    lead = Lead(
        full_name=payload.name,
        phone=payload.phone,
        email=str(payload.email) if payload.email else None,
        city=str(resolved_city)[:100] if resolved_city else None,
        source=LeadSource.INSTAGRAM,
        stage=LeadStage.NEW,
        loan_type=resolved_loan_type,
        employment_type=resolved_employment,
        requested_amount=requested_amount,
        monthly_income=monthly_income,
        existing_monthly_emi=existing_emi,
        property_value=property_value,
        tenure_months=tenure_months,
        cibil_score=cibil_score,
        foir_percent=eligibility_snapshot.foir_percent if eligibility_snapshot else None,
        ltv_percent=eligibility_snapshot.ltv_percent if eligibility_snapshot else None,
        max_eligible_amount=(
            eligibility_snapshot.max_eligible_amount if eligibility_snapshot else None
        ),
        external_source_id=payload.instagram_user_id or payload.instagram_handle,
        notes=payload.notes,
        raw_intake_payload=raw_payload,
    )

    db.add(lead)
    await db.flush()
    record_audit_log(
        db,
        action=AuditAction.WEBHOOK_RECEIVED,
        entity_type="lead",
        entity_id=lead.id,
        lead_id=lead.id,
        changes={
            "provider": "n8n_instagram",
            "source": LeadSource.INSTAGRAM.value,
            "loan_type": resolved_loan_type.value,
        },
        request=request,
    )
    await db.commit()
    await db.refresh(lead)

    return N8nInstagramWebhookResponse(
        lead=LeadRead.model_validate(lead),
        eligibility=eligibility_snapshot,
    )
