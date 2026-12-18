"""Unit tests for Indian currency parser and 10-digit Indian phone validator."""

from decimal import Decimal

import pytest

from app.services.parser import (
    is_valid_indian_phone,
    parse_indian_currency,
    try_parse_indian_currency,
    validate_indian_phone,
)


class TestParseIndianCurrency:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("65k", Decimal("65000.00")),
            ("65 K", Decimal("65000.00")),
            ("1.2L", Decimal("120000.00")),
            ("1.2 lakh", Decimal("120000.00")),
            ("2.5 lakhs", Decimal("250000.00")),
            ("3 lac", Decimal("300000.00")),
            ("1.5 cr", Decimal("15000000.00")),
            ("1.5Cr", Decimal("15000000.00")),
            ("2 crore", Decimal("20000000.00")),
            ("₹80,000", Decimal("80000.00")),
            ("₹ 12,50,000/-", Decimal("1250000.00")),
            ("Rs. 45,000", Decimal("45000.00")),
            ("INR 95000", Decimal("95000.00")),
            ("0", Decimal("0.00")),
            (75000, Decimal("75000.00")),
            (125000.5, Decimal("125000.50")),
            (Decimal("500000"), Decimal("500000.00")),
        ],
    )
    def test_valid_indian_currency_formats(self, raw: object, expected: Decimal) -> None:
        assert parse_indian_currency(raw) == expected

    @pytest.mark.parametrize(
        "invalid",
        ["", "   ", "-500", "₹-1000", "abc", "50x", "10 billion"],
    )
    def test_invalid_currency_raises_value_error(self, invalid: str) -> None:
        with pytest.raises(ValueError):
            parse_indian_currency(invalid)

    def test_disallow_zero_when_requested(self) -> None:
        with pytest.raises(ValueError):
            parse_indian_currency("0", allow_zero=False)

    def test_try_parse_handles_none_and_blank(self) -> None:
        assert try_parse_indian_currency(None) is None
        assert try_parse_indian_currency("   ") is None
        assert try_parse_indian_currency("1.5L") == Decimal("150000.00")


class TestValidateIndianPhone:
    @pytest.mark.parametrize(
        ("raw", "expected_e164", "expected_10"),
        [
            ("9876543210", "+919876543210", "9876543210"),
            ("+919876543210", "+919876543210", "9876543210"),
            ("+91 98765 43210", "+919876543210", "9876543210"),
            ("91-8123456789", "+918123456789", "8123456789"),
            ("07000123456", "+917000123456", "7000123456"),
            ("(+91) 69876-54321", "+916987654321", "6987654321"),
        ],
    )
    def test_valid_indian_phones(
        self, raw: str, expected_e164: str, expected_10: str
    ) -> None:
        assert validate_indian_phone(raw, include_country_code=True) == expected_e164
        assert validate_indian_phone(raw, include_country_code=False) == expected_10
        assert is_valid_indian_phone(raw) is True

    @pytest.mark.parametrize(
        "invalid",
        [
            "",
            "98765",
            "5876543210",
            "1234567890",
            "+14155552671",
            "+911234567890",
            "98765abc10",
        ],
    )
    def test_invalid_indian_phones(self, invalid: str) -> None:
        assert is_valid_indian_phone(invalid) is False
        with pytest.raises(ValueError):
            validate_indian_phone(invalid)
