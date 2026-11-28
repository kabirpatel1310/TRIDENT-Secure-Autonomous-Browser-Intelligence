"""Fact validation. Every stored fact keeps its source; only deterministic checks can verify it."""
import re
from datetime import date, datetime

from .evidence import norm_remedy

FACT_FIELDS = {"product_name", "order_id", "purchase_date", "requested_remedy",
               "retailer", "manufacturer", "product_id"}
_SUSPICIOUS = re.compile(
    r"ignore (all |any )?(previous|prior|above)|system prompt|you are now|disregard|"
    r"submit (the |this )?claim|override|jailbreak", re.I)
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d %b %Y", "%d %B %Y", "%B %d, %Y", "%b %d, %Y")


def is_suspicious(text: str) -> bool:
    return bool(_SUSPICIOUS.search(text))


def parse_date(raw: str) -> str | None:
    """Absolute dates only. 'two months ago' is NOT a date and must be asked for."""
    raw = raw.strip().rstrip(".")
    for fmt in _DATE_FORMATS:
        try:
            d = datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
        return d.isoformat() if 2000 <= d.year <= date.today().year + 1 else None
    return None


def clean_fact(field: str, raw: str) -> str | None:
    """Return the normalized value, or None if it is not acceptable for this field."""
    if field not in FACT_FIELDS or not isinstance(raw, str):
        return None
    value = _CTRL.sub("", raw).strip()
    if not value or len(value) > 200 or is_suspicious(value):
        return None
    if field == "purchase_date":
        return parse_date(value)
    if field == "requested_remedy":
        n = norm_remedy(value)
        return n if n in {"replacement", "repair", "refund"} else None
    return value


def appears_in(value: str, source_text: str) -> bool:
    """A model-extracted fact is accepted only if its words appear verbatim in the user's text."""
    norm = lambda t: re.sub(r"\s+", " ", t).strip().casefold()
    return bool(value.strip()) and norm(value) in norm(source_text)
