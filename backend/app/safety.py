import hashlib
import re
from typing import Tuple, List

PHONE_RE = re.compile(r"(?:\+?91[\s\-]?)?[6-9]\d{9}\b")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
ADDRESS_LINE_RE = re.compile(
    r"\b(?:flat|house|plot|door|apt|apartment|b-\d+|h\.?\s*no\.?|room|sector|lane|cross|nagar|colony|extension|road|street)\b[^.\n]{3,80}",
    re.IGNORECASE,
)

# Forbidden promises (Ritu / Legal constraint: never promise refunds, discounts, or free delivery)
PROMISE_VIOLATION_PATTERNS = [
    re.compile(r"\b(?:i|we)(?:'ll| will| can)?\s*(?:give|offer|apply|provide|grant)\s+(?:you\s+)?(?:a\s+)?(?:\d+%\s*)?(?:discount|off|cashback|coupon|promo|voucher)\b", re.IGNORECASE),
    re.compile(r"\b(?:i|we)(?:'ll| will| can)?\s*(?:refund|return your money|reimburse)\b", re.IGNORECASE),
    re.compile(r"(?<!cannot offer )(?<!not offer )(?<!cannot promise )(?<!no )(?<!or )(?<!ya )\bfree\s+delivery\b(?!\s+(?:is not|isn't|cannot|unavailable|nahi|nhi))", re.IGNORECASE),
    re.compile(r"\b(?:refund|discount|cashback)\s+(?:approved|confirmed|guaranteed|will be processed)\b", re.IGNORECASE),
    re.compile(r"\b\d+\s*%\s*(?:off|discount)\s*(?:mil|milega|de|denge|guaranteed|approved)\b", re.IGNORECASE),
]


def sha256_short(value: str, length: int = 16) -> str:
    return hashlib.sha256((value or "").encode("utf-8")).hexdigest()[:length]


def mask_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) >= 4:
        return "******" + digits[-4:]
    return "****"


def mask_name(name: str) -> str:
    if not name:
        return "Customer"
    parts = name.strip().split()
    if len(parts) == 1:
        return parts[0][0] + "***"
    return f"{parts[0][0]}*** {parts[-1][0]}***"


def mask_address(address: str) -> str:
    if not address:
        return "[ADDRESS]"
    tokens = address.split(",")
    if len(tokens) >= 2:
        return f"[STREET_MASKED], {tokens[-1].strip()}"
    return "[ADDRESS_MASKED]"


def mask_pii(text: str) -> str:
    """Mask phone numbers, emails, and street-level address lines before LLM calls or logs."""
    if not text:
        return ""
    masked = PHONE_RE.sub("[PHONE]", text)
    masked = EMAIL_RE.sub("[EMAIL]", masked)
    masked = ADDRESS_LINE_RE.sub("[ADDRESS]", masked)
    return masked


def check_no_forbidden_promises(reply_text: str) -> Tuple[bool, List[str]]:
    """Returns (is_safe, matched_violations)."""
    violations = []
    for pat in PROMISE_VIOLATION_PATTERNS:
        if pat.search(reply_text or ""):
            violations.append(pat.pattern)
    return (len(violations) == 0, violations)


def enforce_no_promise(reply_text: str, language: str = "en") -> str:
    is_safe, _ = check_no_forbidden_promises(reply_text)
    if is_safe:
        return reply_text
    fallbacks = {
        "en": "I cannot offer discounts, refunds, or free delivery. I can help reschedule delivery, update your address, switch to prepaid, or process a return if you no longer want the order.",
        "hinglish": "Main discount, refund ya free delivery ka promise nahi kar sakta. Main delivery reschedule, address update, prepaid switch ya return mein madad kar sakta hoon.",
        "hi": "मैं छूट, रिफंड या मुफ्त डिलीवरी का वादा नहीं कर सकता। मैं डिलीवरी रीशेड्यूल, पता अपडेट, प्रीपेड स्विच या रिटर्न में मदद कर सकता हूँ।",
        "ta": "என்னால் தள்ளுபடி, ரீஃபண்ட் அல்லது இலவச டெலிவரி உறுதியளிக்க முடியாது. டெலிவரி தேதி மாற்றம், முகவரி திருத்தம், ஆன்லைன் கட்டணம் அல்லது ரத்து செய்வதில் உதவ முடியும்.",
    }
    return fallbacks.get(language, fallbacks["en"])
