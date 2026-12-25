import os
from dotenv import load_dotenv

load_dotenv()


class Settings:
    TMS_BASE_URL: str = os.getenv("TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net").rstrip("/")
    TMS_API_KEY: str = os.getenv("TMS_API_KEY", "")
    TMS_RATE_LIMIT_PER_MIN: int = int(os.getenv("TMS_RATE_LIMIT_PER_MIN", "28"))
    TMS_MAX_RETRIES: int = int(os.getenv("TMS_MAX_RETRIES", "5"))
    TMS_TIMEOUT_SECONDS: float = float(os.getenv("TMS_TIMEOUT_SECONDS", "15.0"))

    DATABASE_PATH: str = os.getenv(
        "DATABASE_PATH",
        os.path.join(os.path.dirname(os.path.dirname(__file__)), "ndr_rescue.db"),
    )

    ENABLE_EVAL_HOOKS: bool = os.getenv("ENABLE_EVAL_HOOKS", "true").lower() in ("1", "true", "yes")
    AUTO_POLL_ENABLED: bool = os.getenv("AUTO_POLL_ENABLED", "false").lower() in ("1", "true", "yes")
    AUTO_POLL_INTERVAL_SECONDS: int = int(os.getenv("AUTO_POLL_INTERVAL_SECONDS", "120"))

    # Optional LLM enhancement (deterministic multilingual engine works with 0 key)
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "none").lower()  # none | openai | gemini
    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    OPENAI_MODEL: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")

    # Unit economics assumptions (INR) for G1 cost per rescued shipment
    COST_WHATSAPP_TEMPLATE_INR: float = float(os.getenv("COST_WHATSAPP_TEMPLATE_INR", "0.80"))
    COST_WHATSAPP_SESSION_MSG_INR: float = float(os.getenv("COST_WHATSAPP_SESSION_MSG_INR", "0.12"))
    COST_LLM_PER_1K_TOKENS_INR: float = float(os.getenv("COST_LLM_PER_1K_TOKENS_INR", "0.05"))
    COST_VOICE_FALLBACK_INR: float = float(os.getenv("COST_VOICE_FALLBACK_INR", "2.50"))
    RTO_SAVED_VALUE_INR: float = float(os.getenv("RTO_SAVED_VALUE_INR", "175.00"))


settings = Settings()
