"""Deterministic parsers for Indian currency shorthand and 10-digit mobile numbers."""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re

_CURRENCY_MULTIPLIERS: dict[str, Decimal] = {
    "k": Decimal("1000"),
    "thousand": Decimal("1000"),
    "l": Decimal("100000"),
    "lac": Decimal("100000"),
    "lacs": Decimal("100000"),
    "lakh": Decimal("100000"),
    "lakhs": Decimal("100000"),
    "cr": Decimal("10000000"),
    "crore": Decimal("10000000"),
    "crores": Decimal("10000000"),
    "m": Decimal("1000000"),
    "mn": Decimal("1000000"),
    "million": Decimal("1000000"),
}

_CURRENCY_PATTERN = re.compile(
    r"^\s*(?P<number>(?:\d+(?:\.\d+)?|\.\d+))\s*(?P<unit>[a-zA-Z]+)?\s*$"
)
_INDIAN_MOBILE_10_REGEX = re.compile(r"^[6-9]\d{9}$")
_TWO_DP = Decimal("0.01")


def parse_indian_currency(
    value: str | int | float | Decimal,
    *,
    allow_zero: bool = True,
) -> Decimal:
    """Parse Indian currency strings like '65k', '1.2L', '1.5 cr', '₹80,000' into INR Decimal."""
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, int) and not isinstance(value, bool):
        result = Decimal(value)
    elif isinstance(value, float):
        result = Decimal(str(value))
    elif isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Currency value cannot be empty")

        # Strip common Indian currency prefixes/suffixes and grouping commas
        cleaned = re.sub(r"(?i)\b(?:inr|rs)(?:\.|\b)\s*", "", cleaned)
        cleaned = cleaned.replace("₹", "")
        cleaned = re.sub(r"/-\s*$", "", cleaned)
        cleaned = cleaned.replace(",", "").strip()

        if cleaned.startswith("-"):
            raise ValueError(f"Currency value cannot be negative: {value!r}")

        match = _CURRENCY_PATTERN.match(cleaned)
        if not match:
            raise ValueError(f"Unrecognized Indian currency format: {value!r}")

        number_str = match.group("number")
        unit = (match.group("unit") or "").lower()

        try:
            base = Decimal(number_str)
        except InvalidOperation as exc:
            raise ValueError(f"Invalid numeric value in currency: {value!r}") from exc

        if unit:
            multiplier = _CURRENCY_MULTIPLIERS.get(unit)
            if multiplier is None:
                raise ValueError(f"Unsupported currency unit {unit!r} in {value!r}")
            result = base * multiplier
        else:
            result = base
    else:
        raise TypeError(f"Unsupported currency input type: {type(value).__name__}")

    if not result.is_finite():
        raise ValueError(f"Currency value must be finite: {value!r}")
    if result < 0 or (not allow_zero and result == 0):
        raise ValueError(f"Currency value must be positive: {value!r}")

    return result.quantize(_TWO_DP, rounding=ROUND_HALF_UP)


def try_parse_indian_currency(
    value: str | int | float | Decimal | None,
    *,
    allow_zero: bool = True,
) -> Decimal | None:
    """Safely parse Indian currency input, returning None when input is None or blank."""
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    return parse_indian_currency(value, allow_zero=allow_zero)


def validate_indian_phone(
    phone: str,
    *,
    include_country_code: bool = True,
) -> str:
    """Validate and normalize a 10-digit Indian mobile number (+91XXXXXXXXXX or XXXXXXXXXX)."""
    if not isinstance(phone, str) or not phone.strip():
        raise ValueError("Phone number cannot be empty")

    stripped = re.sub(r"[\s\-().]", "", phone.strip())
    if stripped.startswith("+"):
        digits = stripped[1:]
        if not digits.isdigit():
            raise ValueError(f"Invalid phone number characters: {phone!r}")
        # Require explicit +91 for E.164 Indian mobile input
        if len(digits) == 12 and digits.startswith("91"):
            mobile_10 = digits[2:]
        else:
            raise ValueError(f"Expected +91 followed by 10 digits: {phone!r}")
    else:
        if not stripped.isdigit():
            raise ValueError(f"Phone number must contain digits only: {phone!r}")
        if len(stripped) == 10:
            mobile_10 = stripped
        elif len(stripped) == 11 and stripped.startswith("0"):
            mobile_10 = stripped[1:]
        elif len(stripped) == 12 and stripped.startswith("91"):
            mobile_10 = stripped[2:]
        else:
            raise ValueError(f"Expected a 10-digit Indian mobile number: {phone!r}")

    if not _INDIAN_MOBILE_10_REGEX.match(mobile_10):
        raise ValueError(
            f"Indian mobile number must be 10 digits starting with 6-9: {phone!r}"
        )

    return f"+91{mobile_10}" if include_country_code else mobile_10


def is_valid_indian_phone(phone: str) -> bool:
    """Return True if input is a valid 10-digit Indian mobile number."""
    try:
        validate_indian_phone(phone)
        return True
    except ValueError:
        return False
