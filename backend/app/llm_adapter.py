import json
import logging
from typing import Any, Dict, Optional, Tuple

import httpx

from .config import settings
from .safety import mask_pii

logger = logging.getLogger("dellivery.llm")

SYSTEM_PROMPT = """You are a strict intent extractor for a delivery NDR rescue chat agent in India.
Input text has PII masked ([PHONE], [ADDRESS], [EMAIL]).
Classify the customer's message into JSON ONLY with keys:
{"intent": "reattempt|address_update|prepaid|rto|opt_out|abuse|no_promise|redirect|confirm_yes|confirm_no|unknown",
 "language": "en|hinglish|hi|ta",
 "day_offset": null or 0..3,
 "slot": null or "morning|afternoon|evening",
 "line1": null or string,
 "landmark": null or string,
 "pincode": null or string}
Never promise refunds, discounts, or free delivery."""


def classify_with_llm(text: str, reason_code: str) -> Tuple[Optional[Dict[str, Any]], int]:
    """
    Optional PII-masked LLM fallback classifier.
    Returns (parsed_json_or_None, total_tokens_used).
    """
    provider = settings.LLM_PROVIDER
    if provider == "none":
        return (None, 0)

    safe_text = mask_pii(text)
    user_msg = f"NDR reason: {reason_code}\nCustomer message: {safe_text}"

    try:
        if provider == "openai" and settings.OPENAI_API_KEY:
            resp = httpx.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.OPENAI_API_KEY}"},
                json={
                    "model": settings.OPENAI_MODEL,
                    "temperature": 0,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": user_msg},
                    ],
                },
                timeout=12.0,
            )
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            tokens = int(data.get("usage", {}).get("total_tokens", 0))
            return (json.loads(content), tokens)

        if provider == "gemini" and settings.GEMINI_API_KEY:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.GEMINI_MODEL}:generateContent?key={settings.GEMINI_API_KEY}"
            resp = httpx.post(
                url,
                json={
                    "contents": [{"parts": [{"text": SYSTEM_PROMPT + "\n\n" + user_msg}]}],
                    "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
                },
                timeout=12.0,
            )
            resp.raise_for_status()
            data = resp.json()
            content = data["candidates"][0]["content"]["parts"][0]["text"]
            tokens = int(data.get("usageMetadata", {}).get("totalTokenCount", 0))
            return (json.loads(content), tokens)
    except Exception as exc:
        logger.warning("LLM fallback failed (%s): %s", provider, exc)

    return (None, 0)
