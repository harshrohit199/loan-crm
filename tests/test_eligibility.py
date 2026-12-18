"""Unit tests for deterministic FOIR, LTV, EMI, and eligibility calculations."""

from decimal import Decimal

import pytest

from app.models.lead import EmploymentType, LoanType
from app.schemas.eligibility import EligibilityRequest
from app.services.eligibility import (
    calculate_emi,
    calculate_foir,
    calculate_ltv,
    calculate_max_principal_from_emi,
    compute_lead_eligibility_snapshot,
    evaluate_eligibility,
)


class TestDeterministicMathPrimitives:
    def test_calculate_emi_standard_reducing_balance(self) -> None:
        # ₹10,00,000 at 12% p.a. for 12 months => r = 0.01 => exact EMI = 88,848.79
        emi = calculate_emi(
            principal=Decimal("1000000.00"),
            annual_interest_rate=Decimal("12.00"),
            tenure_months=12,
        )
        assert emi == Decimal("88848.79")

    def test_calculate_emi_zero_interest(self) -> None:
        emi = calculate_emi(
            principal=Decimal("120000.00"),
            annual_interest_rate=Decimal("0.00"),
            tenure_months=12,
        )
        assert emi == Decimal("10000.00")

    def test_calculate_max_principal_round_trip(self) -> None:
        emi = calculate_emi(Decimal("500000.00"), Decimal("10.50"), 60)
        max_principal = calculate_max_principal_from_emi(emi, Decimal("10.50"), 60)
        assert abs(max_principal - Decimal("500000.00")) <= Decimal("1.00")

    def test_calculate_max_principal_zero_emi(self) -> None:
        assert (
            calculate_max_principal_from_emi(Decimal("0.00"), Decimal("10.00"), 36)
            == Decimal("0.00")
        )

    def test_calculate_foir_and_ltv(self) -> None:
        assert calculate_foir(Decimal("100000.00"), Decimal("45000.00")) == Decimal("45.00")
        assert calculate_ltv(Decimal("4000000.00"), Decimal("5000000.00")) == Decimal("80.00")

    def test_invalid_inputs_raise(self) -> None:
        with pytest.raises(ValueError):
            calculate_emi(Decimal("0"), Decimal("10"), 12)
        with pytest.raises(ValueError):
            calculate_foir(Decimal("0"), Decimal("1000"))
        with pytest.raises(ValueError):
            calculate_ltv(Decimal("1000"), Decimal("0"))


class TestEvaluateEligibility:
    def test_eligible_salaried_personal_loan(self) -> None:
        req = EligibilityRequest(
            monthly_income=Decimal("100000.00"),
            existing_monthly_emi=Decimal("5000.00"),
            requested_amount=Decimal("500000.00"),
            tenure_months=48,
            annual_interest_rate=Decimal("12.00"),
            loan_type=LoanType.PERSONAL_LOAN,
            employment_type=EmploymentType.SALARIED,
            cibil_score=760,
        )
        res = evaluate_eligibility(req)
        assert res.is_foir_within_limit is True
        assert res.is_ltv_within_limit is True
        assert res.is_eligible is True
        assert res.foir_percent < Decimal("55.00")
        assert res.max_eligible_amount >= Decimal("500000.00")

    def test_ineligible_due_to_high_existing_emi_foir_breach(self) -> None:
        req = EligibilityRequest(
            monthly_income=Decimal("60000.00"),
            existing_monthly_emi=Decimal("28000.00"),
            requested_amount=Decimal("500000.00"),
            tenure_months=36,
            annual_interest_rate=Decimal("14.00"),
            loan_type=LoanType.PERSONAL_LOAN,
        )
        res = evaluate_eligibility(req)
        assert res.is_foir_within_limit is False
        assert res.is_eligible is False
        assert any("FOIR" in note for note in res.notes)

    def test_home_loan_ltv_cap_restricts_eligibility(self) -> None:
        # Income supports ~70L+, but property is 50L -> 80% LTV caps max eligible at 40L
        req = EligibilityRequest(
            monthly_income=Decimal("250000.00"),
            existing_monthly_emi=Decimal("0.00"),
            requested_amount=Decimal("4500000.00"),
            property_value=Decimal("5000000.00"),
            tenure_months=240,
            annual_interest_rate=Decimal("8.75"),
            loan_type=LoanType.HOME_LOAN,
        )
        res = evaluate_eligibility(req)
        assert res.ltv_percent == Decimal("90.00")
        assert res.is_foir_within_limit is True
        assert res.is_ltv_within_limit is False
        assert res.is_eligible is False
        assert res.max_eligible_amount == Decimal("4000000.00")
        assert any("LTV" in note for note in res.notes)

    def test_low_cibil_adds_warning_note(self) -> None:
        req = EligibilityRequest(
            monthly_income=Decimal("100000.00"),
            requested_amount=Decimal("200000.00"),
            cibil_score=610,
        )
        res = evaluate_eligibility(req)
        assert any("CIBIL" in note for note in res.notes)

    def test_snapshot_helper_returns_none_when_incomplete(self) -> None:
        assert (
            compute_lead_eligibility_snapshot(
                monthly_income=None,
                existing_monthly_emi=Decimal("0"),
                requested_amount=Decimal("500000"),
                loan_type=LoanType.PERSONAL_LOAN,
            )
            is None
        )
        snapshot = compute_lead_eligibility_snapshot(
            monthly_income=Decimal("80000"),
            existing_monthly_emi=Decimal("5000"),
            requested_amount=Decimal("400000"),
            loan_type=LoanType.PERSONAL_LOAN,
        )
        assert snapshot is not None
        assert snapshot.is_eligible is True
