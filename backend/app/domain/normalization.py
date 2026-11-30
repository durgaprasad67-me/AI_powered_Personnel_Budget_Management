import hashlib
import math
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from app.domain.transaction_types import TYPE_ALIASES

DEFAULT_CATEGORY_MIN_LENGTH = 2
DEFAULT_CATEGORY_MAX_LENGTH = 30
DEFAULT_DESCRIPTION_MAX_LENGTH = 200

CURRENCY_JUNK = re.compile(
    r"₹|[$€£,]|\b(?:rs\.?|inr)(?=\s|\d|$)|\s+",
    re.IGNORECASE,
)
HTML_TAGS = re.compile(r"<[^>]*>")
CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_spaces(value):
    """Collapse repeated whitespace."""
    if isinstance(value, str):
        return " ".join(value.split())
    return value


def clean_lower(value):
    """Normalize text to lowercase."""
    if isinstance(value, str):
        return clean_spaces(value).lower()
    return value


def normalize_category(
    value,
    min_length: int = DEFAULT_CATEGORY_MIN_LENGTH,
    max_length: int = DEFAULT_CATEGORY_MAX_LENGTH,
) -> str:
    """Normalize category: required, trimmed, collapsed spaces, lowercase, 2-30 chars."""
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValueError("Category is required.")
    if not isinstance(value, str):
        raise ValueError("Category must be text.")
    normalized = clean_lower(value)
    if len(normalized) < min_length or len(normalized) > max_length:
        raise ValueError(
            f"Category must be between {min_length} and {max_length} characters."
        )
    return normalized


def clean_description(value, max_length: int = DEFAULT_DESCRIPTION_MAX_LENGTH) -> str:
    """Sanitize description: optional, max 200 chars, strip control characters & HTML."""
    if value is None:
        return ""
    if not isinstance(value, str):
        value = str(value)
    # Strip HTML tags and control characters to prevent injection
    text = HTML_TAGS.sub("", value)
    text = CONTROL_CHARS.sub("", text)
    cleaned = clean_spaces(text)
    if len(cleaned) > max_length:
        raise ValueError(f"Description must not exceed {max_length} characters.")
    return cleaned


def compute_row_fingerprint_base(
    user_id: str,
    date_str: str,
    description: str,
    amount: float | Decimal,
    tx_type: str,
) -> str:
    """
    Compute base identity key: user_id + date + normalized description + amount + type.
    Category is intentionally excluded because users may recategorize existing transactions.
    """
    clean_desc = clean_spaces(description or "").strip().lower()
    amt_val = float(amount or 0.0)
    amt_str = f"{amt_val:.2f}"
    clean_type = normalize_type(tx_type or "expense")
    return (
        f"{user_id.strip()}:{str(date_str).strip()}:{clean_desc}:{amt_str}:{clean_type}"
    )


def compute_row_fingerprint(base_key: str, occurrence: int = 1) -> str:
    """
    Compute the unique SHA-256 fingerprint for a transaction with its occurrence index.
    Repeated identical rows in the same file get distinct fingerprints (key + '#' + n).
    """
    unique_key = f"{base_key}#{occurrence}"
    return hashlib.sha256(unique_key.encode("utf-8")).hexdigest()


def normalize_type(value):
    """Normalize aliases to canonical transaction types."""
    if isinstance(value, str):
        normalized = clean_lower(value)
        return TYPE_ALIASES.get(normalized, normalized)
    return value


def parse_amount(value):
    """Accept numbers and currency strings such as ₹1,200.50, rejecting scientific notation."""
    if isinstance(value, bool):
        raise ValueError("Amount must be a number.")

    if isinstance(value, (int, float)):
        # Check for NaN / Infinity
        if math.isnan(value) or math.isinf(value):
            raise ValueError("Amount must be a finite number.")

    if isinstance(value, str):
        # Reject scientific notation
        if re.search(r"[eE]", value):
            raise ValueError("Scientific notation is not permitted for amounts.")
        cleaned = CURRENCY_JUNK.sub("", value.strip())
        if not cleaned:
            raise ValueError("Amount is required.")
        return cleaned

    return value


def round_amount(value: float) -> float:
    """Validate amount using Decimal-safe handling and round to 2 decimal places."""
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("Invalid transaction amount.") from exc

    if not dec.is_finite():
        raise ValueError("Transaction amount must be finite.")

    rounded_dec = dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if rounded_dec <= Decimal("0"):
        raise ValueError("Amount must be greater than 0.")

    return float(rounded_dec)


def _unwrap_negative_amount(text: str) -> tuple[str, bool]:
    """Remove accounting-style parentheses and report whether they were used."""
    is_negative = text.startswith("(") and text.endswith(")")
    if is_negative:
        return text[1:-1].strip(), True
    return text, False


def _parse_decimal_text(text: str, original_value) -> Decimal:
    """Validate and convert normalized amount text."""
    if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", text):
        raise ValueError(f"Invalid transaction amount: {original_value!r}")

    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid transaction amount: {original_value!r}") from exc


def _parse_amount_text(value) -> Decimal:
    """Parse an amount represented as text."""
    text, is_negative = _unwrap_negative_amount(str(value).strip())
    text = re.sub(r"[₹$€£,\s]|(?:rs\.?|inr)", "", text, flags=re.IGNORECASE)
    amount = _parse_decimal_text(text, value)
    return -abs(amount) if is_negative else amount


def normalize_amount(value) -> Decimal | None:
    """Convert common financial amount strings to Decimal."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None

    if isinstance(value, bool):
        raise ValueError("Boolean values are not valid transaction amounts.")

    if isinstance(value, Decimal):
        amount = value
    else:
        amount = _parse_amount_text(value)

    if not amount.is_finite():
        raise ValueError("Transaction amount must be finite.")

    return amount


def normalize_transaction_type(value) -> str | None:
    """Standardize common transaction type labels from imported data."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None

    text = str(value).strip().lower().replace("-", "_").replace(" ", "_")
    return TYPE_ALIASES.get(text, text)
