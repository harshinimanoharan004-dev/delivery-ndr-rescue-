from datetime import datetime, timedelta, timezone
from typing import Dict, Optional, Tuple

IST = timezone(timedelta(hours=5, minutes=30))

WEEKDAYS_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
WEEKDAYS_HI = ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"]
WEEKDAYS_TA = ["திங்கள்", "செவ்வாய்", "புதன்", "வியாழன்", "வெள்ளி", "சனி", "ஞாயிறு"]

SLOTS_LABEL = {
    "en": {"morning": "morning", "afternoon": "afternoon", "evening": "evening"},
    "hinglish": {"morning": "subah", "afternoon": "dopahar", "evening": "shaam"},
    "hi": {"morning": "सुबह", "afternoon": "दोपहर", "evening": "शाम"},
    "ta": {"morning": "காலை", "afternoon": "மதியம்", "evening": "மாலை"},
}


def now_ist() -> datetime:
    return datetime.now(IST)


def resolve_valid_ist_date(day_offset: int = 1, base_dt: Optional[datetime] = None) -> Tuple[str, bool, str]:
    """
    Resolve requested day_offset to a valid IST delivery date (today..+3 days, no Sunday).
    Returns: (yyyy_mm_dd, shifted_from_sunday, weekday_name_en)
    """
    base = (base_dt or now_ist()).astimezone(IST).date()
    clamped_offset = max(0, min(3, int(day_offset)))
    target = base + timedelta(days=clamped_offset)
    shifted = False
    if target.weekday() == 6:  # Sunday
        shifted = True
        if clamped_offset < 3:
            target = target + timedelta(days=1)  # Monday
        else:
            target = target - timedelta(days=1)  # Saturday (still within today..+3)
    return (target.strftime("%Y-%m-%d"), shifted, WEEKDAYS_EN[target.weekday()])


def is_valid_delivery_date(date_str: str, base_dt: Optional[datetime] = None) -> bool:
    try:
        target = datetime.strptime(date_str, "%Y-%m-%d").date()
    except Exception:
        return False
    base = (base_dt or now_ist()).astimezone(IST).date()
    delta = (target - base).days
    return 0 <= delta <= 3 and target.weekday() != 6


def format_date_label(date_str: str, language: str = "en") -> str:
    d = datetime.strptime(date_str, "%Y-%m-%d").date()
    if language == "hi":
        return f"{WEEKDAYS_HI[d.weekday()]}, {date_str}"
    if language == "ta":
        return f"{WEEKDAYS_TA[d.weekday()]}, {date_str}"
    return f"{WEEKDAYS_EN[d.weekday()]}, {date_str}"


def format_slot_label(slot: str, language: str = "en") -> str:
    return SLOTS_LABEL.get(language, SLOTS_LABEL["en"]).get(slot, slot)
