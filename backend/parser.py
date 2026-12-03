import io
import json
import re
from typing import Any


def _parse_amount(raw: str, suffix: str | None) -> float:
    cleaned = raw.replace(",", "").strip()
    val = float(cleaned)
    if suffix and suffix.lower() == "k":
        val *= 1000.0
    elif suffix and suffix.lower() in ("l", "lac", "lakh", "lakhs"):
        val *= 100000.0
    return round(val, 2)


def extract_text_from_upload(filename: str, raw_bytes: bytes) -> str:
    """Extract readable text from uploaded .pdf, .json, .csv, or .txt financial documents."""
    lower = (filename or "").lower()
    if lower.endswith(".pdf"):
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(raw_bytes))
            pages = [page.extract_text() or "" for page in reader.pages]
            text = "\n".join(p.strip() for p in pages if p.strip())
            if text:
                return text[:4000]
        except Exception:
            pass
        # Fallback: extract ASCII/UTF-8 printable fragments from PDF stream.
        decoded = raw_bytes.decode("latin-1", errors="ignore")
        fragments = re.findall(r"\(([^()]{3,200})\)", decoded)
        if fragments:
            return " ".join(fragments)[:4000]

    text = raw_bytes.decode("utf-8", errors="ignore").strip()
    if lower.endswith(".json"):
        try:
            parsed = json.loads(text)
            return json.dumps(parsed, indent=2)[:4000]
        except Exception:
            pass
    return text[:4000]


def extract_claims_from_text(text: str) -> list[dict[str, Any]]:
    """Extract underwriting claims from unstructured document snippets or bank messages."""
    claims: list[dict[str, Any]] = []
    seen_fields: set[str] = set()

    income_match = re.search(
        r"(?:monthly\s+(?:income|salary|credits?|inflows?)|salary|income|earnings?)"
        r"\s*(?:of|is|:|=|around|approx\.?)?\s*(?:rs\.?|inr|₹|\$)?\s*([\d,]+(?:\.\d+)?)\s*(k|l|lac|lakh|lakhs)?\b",
        text,
        re.IGNORECASE,
    )
    if income_match:
        val = _parse_amount(income_match.group(1), income_match.group(2))
        claims.append({"field": "monthly_income", "value": int(val) if val.is_integer() else val})
        seen_fields.add("monthly_income")

    emi_match = re.search(
        r"(?:existing\s+|monthly\s+|total\s+|active\s+)?(?:emi|installments?|obligations?)"
        r"\s*(?:of|is|:|=|at)?\s*(?:rs\.?|inr|₹|\$)?\s*([\d,]+(?:\.\d+)?)\s*(k|l|lac|lakh|lakhs)?\b",
        text,
        re.IGNORECASE,
    )
    if emi_match and "emi" not in seen_fields:
        val = _parse_amount(emi_match.group(1), emi_match.group(2))
        claims.append({"field": "emi", "value": int(val) if val.is_integer() else val})
        seen_fields.add("emi")

    score_match = re.search(
        r"(?:credit\s+score|cibil(?:\s+score)?|bureau\s+score|fico)\s*(?:of|is|:|=)?\s*(\d{3})\b",
        text,
        re.IGNORECASE,
    )
    if score_match:
        score = int(score_match.group(1))
        if 300 <= score <= 900:
            claims.append({"field": "credit_score", "value": score})
            seen_fields.add("credit_score")

    tenure_yr_match = re.search(
        r"(\d+(?:\.\d+)?)\s*(?:\+?\s*)?(?:years?|yrs?)\s*(?:of\s+)?(?:tenure|experience|service|employment|at\s+employer)?",
        text,
        re.IGNORECASE,
    )
    tenure_mo_match = re.search(
        r"(\d+)\s*(?:months?|mos?)\s*(?:of\s+)?(?:tenure|experience|service|employment)",
        text,
        re.IGNORECASE,
    )
    if tenure_yr_match:
        yrs = float(tenure_yr_match.group(1))
        claims.append({"field": "employment_years", "value": int(yrs) if yrs.is_integer() else yrs})
    elif tenure_mo_match:
        yrs = round(int(tenure_mo_match.group(1)) / 12.0, 2)
        claims.append({"field": "employment_years", "value": yrs})

    return claims
