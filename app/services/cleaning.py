import hashlib
import re
from datetime import datetime

DATE_FORMATS = (
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%Y-%m-%d",
    "%d-%b-%y",
    "%d-%b-%Y",
    "%d %b %Y",
    "%d %b %y",
)


def parse_date(value: str):
    """Day-first parsing for Indian shipment files. 12/03/2025 is 12 March 2025."""
    text = (value or "").strip()
    if not text:
        return None
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Unrecognised date '{text}'. Use day-first formats such as 12/03/2025.")


def parse_number(value: str) -> float | None:
    text = (value or "").strip()
    if not text:
        return None
    text = text.replace(",", "").replace("₹", "").replace("$", "").replace(" ", "")
    text = re.sub(r"(?i)(inr|usd|eur|aed)", "", text)
    if not text:
        return None
    return float(text)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()
