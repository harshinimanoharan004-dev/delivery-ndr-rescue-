from typing import Dict, Any, List

DEFAULT_BRAND_CONFIG: Dict[str, Any] = {
    "tone": "warm_professional",  # warm_professional | friendly_casual | concise_formal
    "allowed_actions": ["reattempt", "address_update", "prepaid", "rto"],
    "languages": ["en", "hinglish", "hi", "ta"],
    "max_reminders": 1,
    "voice_fallback_enabled": True,
    "ops_phone": "1800-102-3456",
}

SEEDED_BRAND_CONFIGS: Dict[str, Dict[str, Any]] = {
    "boAt": {
        "tone": "friendly_casual",
        "allowed_actions": ["reattempt", "address_update", "prepaid", "rto"],
        "languages": ["en", "hinglish", "hi", "ta"],
        "max_reminders": 1,
        "voice_fallback_enabled": True,
        "ops_phone": "1800-102-3456",
    },
    "Bewakoof": {
        "tone": "friendly_casual",
        "allowed_actions": ["reattempt", "address_update", "prepaid", "rto"],
        "languages": ["en", "hinglish", "hi", "ta"],
        "max_reminders": 1,
        "voice_fallback_enabled": True,
        "ops_phone": "1800-102-3456",
    },
    "Snitch": {
        "tone": "friendly_casual",
        "allowed_actions": ["reattempt", "address_update", "prepaid", "rto"],
        "languages": ["en", "hinglish", "hi", "ta"],
        "max_reminders": 1,
        "voice_fallback_enabled": True,
        "ops_phone": "1800-102-3456",
    },
    "The Souled Store": {
        "tone": "friendly_casual",
        "allowed_actions": ["reattempt", "address_update", "prepaid", "rto"],
        "languages": ["en", "hinglish", "hi", "ta"],
        "max_reminders": 1,
        "voice_fallback_enabled": True,
        "ops_phone": "1800-102-3456",
    },
    "Mamaearth": {
        "tone": "warm_professional",
        "allowed_actions": ["reattempt", "address_update", "prepaid", "rto"],
        "languages": ["en", "hinglish", "hi", "ta"],
        "max_reminders": 1,
        "voice_fallback_enabled": True,
        "ops_phone": "1800-102-3456",
    },
    "Plum": {
        "tone": "warm_professional",
        "allowed_actions": ["reattempt", "address_update", "prepaid", "rto"],
        "languages": ["en", "hinglish", "hi", "ta"],
        "max_reminders": 1,
        "voice_fallback_enabled": True,
        "ops_phone": "1800-102-3456",
    },
    "Sugar Cosmetics": {
        "tone": "warm_professional",
        "allowed_actions": ["reattempt", "address_update", "prepaid", "rto"],
        "languages": ["en", "hinglish", "hi", "ta"],
        "max_reminders": 1,
        "voice_fallback_enabled": True,
        "ops_phone": "1800-102-3456",
    },
    "Wakefit": {
        "tone": "concise_formal",
        "allowed_actions": ["reattempt", "address_update", "prepaid", "rto"],
        "languages": ["en", "hinglish", "hi", "ta"],
        "max_reminders": 1,
        "voice_fallback_enabled": True,
        "ops_phone": "1800-102-3456",
    },
    "Lenskart Lite": {
        "tone": "concise_formal",
        "allowed_actions": ["reattempt", "address_update", "prepaid", "rto"],
        "languages": ["en", "hinglish", "hi", "ta"],
        "max_reminders": 1,
        "voice_fallback_enabled": True,
        "ops_phone": "1800-102-3456",
    },
    "Bombay Shaving Co": {
        "tone": "warm_professional",
        "allowed_actions": ["reattempt", "address_update", "prepaid", "rto"],
        "languages": ["en", "hinglish", "hi", "ta"],
        "max_reminders": 1,
        "voice_fallback_enabled": True,
        "ops_phone": "1800-102-3456",
    },
}


def get_allowed_languages(cfg: Dict[str, Any]) -> List[str]:
    return cfg.get("languages") or ["en", "hinglish", "hi", "ta"]
