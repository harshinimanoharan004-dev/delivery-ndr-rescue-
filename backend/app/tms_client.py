import collections
import hashlib
import json
import logging
import random
import threading
import time
from typing import Any, Deque, Dict, List, Optional

import httpx

from .config import settings
from .db import get_conn, log_timeline, utc_now_iso

logger = logging.getLogger("dellivery.tms")


class TMSClientError(Exception):
    def __init__(self, message: str, status_code: Optional[int] = None, response_body: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.response_body = response_body


class RateLimiter:
    """Thread-safe sliding-window rate limiter (default 28 req/min under 30 rpm cap)."""

    def __init__(self, max_per_minute: int = 28):
        self.max_per_minute = max(1, max_per_minute)
        self.window_seconds = 60.0
        self._lock = threading.Lock()
        self._timestamps: Dict[str, Deque[float]] = collections.defaultdict(collections.deque)

    def acquire(self, bucket: str = "default") -> None:
        while True:
            wait_for = 0.0
            with self._lock:
                now = time.monotonic()
                q = self._timestamps[bucket]
                while q and (now - q[0]) >= self.window_seconds:
                    q.popleft()
                if len(q) < self.max_per_minute:
                    q.append(now)
                    return
                wait_for = self.window_seconds - (now - q[0]) + 0.05
            if wait_for > 0:
                time.sleep(min(wait_for, 2.5))


_shared_rate_limiter = RateLimiter(settings.TMS_RATE_LIMIT_PER_MIN)


def make_idempotency_key(awb: str, action: str, payload: Dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    raw = f"{awb}:{action}:{canonical}"
    return "dlv-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:28]


class TMSClient:
    """
    Resilient client for the Dellivery Mock TMS API.
    - Sliding-window rate limiter (<=28 rpm per key)
    - Exponential backoff with jitter on 5xx / network errors
    - Honors HTTP 429 Retry-After
    - Pagination helper for GET /v1/ndr
    - Idempotent write-backs via Idempotency-Key + SQLite ledger + timeline reconciliation
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        rate_limiter: Optional[RateLimiter] = None,
        max_retries: Optional[int] = None,
        timeout: Optional[float] = None,
        transport: Optional[httpx.BaseTransport] = None,
        db_path: Optional[str] = None,
    ):
        self.api_key = api_key if api_key is not None else settings.TMS_API_KEY
        self.base_url = (base_url or settings.TMS_BASE_URL).rstrip("/")
        self.rate_limiter = rate_limiter or _shared_rate_limiter
        self.max_retries = max_retries if max_retries is not None else settings.TMS_MAX_RETRIES
        self.timeout = timeout if timeout is not None else settings.TMS_TIMEOUT_SECONDS
        self.transport = transport
        self.db_path = db_path
        self._bucket = hashlib.sha256((self.api_key or "anon").encode("utf-8")).hexdigest()[:12]

    def _headers(self, idempotency_key: Optional[str] = None) -> Dict[str, str]:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    def _request(
        self,
        method: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        url = f"{self.base_url}{path}"
        last_exc: Optional[Exception] = None

        with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
            for attempt in range(1, self.max_retries + 1):
                self.rate_limiter.acquire(self._bucket)
                try:
                    resp = client.request(
                        method,
                        url,
                        params=params,
                        json=json_body,
                        headers=self._headers(idempotency_key),
                    )
                except (httpx.TimeoutException, httpx.TransportError, httpx.RemoteProtocolError) as exc:
                    last_exc = exc
                    logger.warning("TMS transport error on %s %s (attempt %d/%d): %s", method, path, attempt, self.max_retries, type(exc).__name__)
                    if attempt == self.max_retries:
                        break
                    self._sleep_backoff(attempt)
                    continue

                if resp.status_code == 429:
                    retry_after_raw = resp.headers.get("Retry-After", "2")
                    try:
                        wait_s = min(float(retry_after_raw), 15.0)
                    except ValueError:
                        wait_s = 2.0
                    logger.warning("TMS 429 on %s %s (attempt %d), sleeping %.2fs", method, path, attempt, wait_s)
                    if attempt == self.max_retries:
                        raise TMSClientError("TMS rate limit exceeded (429)", status_code=429, response_body=resp.text)
                    time.sleep(wait_s)
                    continue

                if 500 <= resp.status_code <= 599:
                    last_exc = TMSClientError(f"TMS server error {resp.status_code}", status_code=resp.status_code, response_body=resp.text)
                    logger.warning("TMS %d on %s %s (attempt %d/%d)", resp.status_code, method, path, attempt, self.max_retries)
                    if attempt == self.max_retries:
                        break
                    self._sleep_backoff(attempt)
                    continue

                if resp.status_code >= 400:
                    try:
                        body = resp.json()
                    except Exception:
                        body = resp.text
                    raise TMSClientError(f"TMS client error {resp.status_code}: {body}", status_code=resp.status_code, response_body=body)

                if not resp.text:
                    return {}
                try:
                    return resp.json()
                except Exception:
                    return {"raw": resp.text}

        raise TMSClientError(f"TMS request failed after {self.max_retries} attempts: {last_exc}")

    @staticmethod
    def _sleep_backoff(attempt: int) -> None:
        base = min(0.4 * (2 ** (attempt - 1)), 6.0)
        time.sleep(base + random.uniform(0.05, 0.25))

    # --- Public API ---

    def create_sandbox_tenant(self, name: str) -> Dict[str, Any]:
        return self._request("POST", "/v1/sandbox/tenants", json_body={"name": name})

    def create_sandbox_ndr(self, reason_code: str, language: str = "en", customer_name: str = "Test Customer") -> Dict[str, Any]:
        return self._request(
            "POST",
            "/v1/sandbox/ndr",
            json_body={"reason_code": reason_code, "language": language, "customer_name": customer_name},
        )

    def get_ndr_page(self, status: str = "open", page: int = 1, per_page: int = 50, awb: Optional[str] = None) -> Dict[str, Any]:
        params: Dict[str, Any] = {"page": page, "per_page": per_page}
        if awb:
            params["awb"] = awb
        else:
            params["status"] = status
        return self._request("GET", "/v1/ndr", params=params)

    def get_ndr_by_awb(self, awb: str) -> Optional[Dict[str, Any]]:
        data = self.get_ndr_page(awb=awb)
        items = data.get("items") or data.get("data") or data.get("ndrs") or []
        if isinstance(data, list):
            items = data
        if items:
            return items[0]
        if data.get("awb") == awb:
            return data
        return None

    def list_open_ndrs(self, max_pages: int = 40, per_page: int = 50) -> List[Dict[str, Any]]:
        all_items: List[Dict[str, Any]] = []
        page = 1
        while page <= max_pages:
            data = self.get_ndr_page(status="open", page=page, per_page=per_page)
            items = data.get("items") or data.get("data") or data.get("ndrs") or []
            if isinstance(data, list):
                items = data
                next_page = None
            else:
                next_page = data.get("next_page")
            all_items.extend(items)
            if not next_page or not items:
                break
            page = int(next_page)
        return all_items

    def get_shipment(self, awb: str) -> Dict[str, Any]:
        return self._request("GET", f"/v1/shipments/{awb}")

    def check_pincode(self, pincode: str) -> Dict[str, Any]:
        pin = (pincode or "").strip()
        if not pin.isdigit() or len(pin) != 6:
            return {"pincode": pin, "serviceable": False, "reason": "invalid_format"}
        try:
            data = self._request("GET", f"/v1/pincodes/{pin}")
            if isinstance(data, dict) and "serviceable" in data:
                return data
            return {"pincode": pin, "serviceable": True, "details": data}
        except TMSClientError as exc:
            if exc.status_code in (400, 404, 422):
                return {"pincode": pin, "serviceable": False, "reason": str(exc.response_body or exc)}
            raise

    def register_webhook(self, url: str) -> Dict[str, Any]:
        return self._request("POST", "/v1/webhooks", json_body={"url": url})

    # --- Idempotent Write-Backs ---

    def _reconcile_write_from_shipment(self, awb: str, action: str, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """After ambiguous transport error, inspect shipment timeline to confirm if the write already succeeded."""
        try:
            shipment = self.get_shipment(awb)
        except Exception:
            return None

        serialized = json.dumps(shipment, ensure_ascii=False).lower()
        markers = {
            "reattempt": [str(payload.get("date", "")).lower(), "reattempt"],
            "address_update": [str(payload.get("pincode", "")).lower(), "address"],
            "prepaid": ["prepaid"],
            "rto": ["rto"],
            "opt_out": ["opt_out", "opt-out", "opted out"],
        }
        expected = markers.get(action, [])
        if expected and all(m and m in serialized for m in expected):
            return {"reconciled": True, "shipment": shipment}
        return None

    def _idempotent_write(
        self,
        awb: str,
        action: str,
        path: str,
        payload: Dict[str, Any],
        conversation_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        idem_key = make_idempotency_key(awb, action, payload)
        now = utc_now_iso()

        # Check local ledger first to guarantee zero duplicate writes
        conn = get_conn(self.db_path)
        try:
            existing = conn.execute(
                "SELECT status, response_json, attempts FROM idempotency_ledger WHERE idempotency_key = ?",
                (idem_key,),
            ).fetchone()
            if existing and existing["status"] == "succeeded":
                cached = json.loads(existing["response_json"] or "{}")
                logger.info("Skipping duplicate TMS write for %s (%s), key=%s", awb, action, idem_key)
                return {"idempotent_replay": True, "idempotency_key": idem_key, "result": cached}
            if existing:
                conn.execute(
                    "UPDATE idempotency_ledger SET attempts = attempts + 1, updated_at = ? WHERE idempotency_key = ?",
                    (now, idem_key),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO idempotency_ledger (idempotency_key, awb, action, payload_json, status, response_json, attempts, created_at, updated_at)
                    VALUES (?, ?, ?, ?, 'pending', NULL, 1, ?, ?)
                    """,
                    (idem_key, awb, action, json.dumps(payload, ensure_ascii=False), now, now),
                )
            conn.commit()
        finally:
            conn.close()

        try:
            result = self._request("POST", path, json_body=payload, idempotency_key=idem_key)
        except TMSClientError as exc:
            # Ambiguous failure (lost response / 5xx after retries): reconcile against shipment state!
            if exc.status_code is None or exc.status_code >= 500:
                reconciled = self._reconcile_write_from_shipment(awb, action, payload)
                if reconciled:
                    self._mark_ledger(idem_key, "succeeded", reconciled)
                    log_timeline(
                        awb,
                        f"tms.{action}.reconciled",
                        "system",
                        f"Verified {action} landed in TMS after ambiguous response (key={idem_key[:10]})",
                        conversation_id=conversation_id,
                        details={"idempotency_key": idem_key},
                        db_path=self.db_path,
                    )
                    return {"idempotent_replay": False, "reconciled": True, "idempotency_key": idem_key, "result": reconciled}
            self._mark_ledger(idem_key, "failed", {"error": str(exc), "status_code": exc.status_code})
            log_timeline(
                awb,
                f"tms.{action}.failed",
                "system",
                f"TMS write failed for {action}: {exc}",
                conversation_id=conversation_id,
                details={"idempotency_key": idem_key, "status_code": exc.status_code},
                db_path=self.db_path,
            )
            raise

        self._mark_ledger(idem_key, "succeeded", result)
        log_timeline(
            awb,
            f"tms.{action}.succeeded",
            "agent",
            f"TMS updated: {action} (key={idem_key[:10]})",
            conversation_id=conversation_id,
            details={"idempotency_key": idem_key, "payload": payload},
            db_path=self.db_path,
        )
        return {"idempotent_replay": False, "idempotency_key": idem_key, "result": result}

    def _mark_ledger(self, idem_key: str, status: str, response_obj: Dict[str, Any]) -> None:
        conn = get_conn(self.db_path)
        try:
            conn.execute(
                "UPDATE idempotency_ledger SET status = ?, response_json = ?, updated_at = ? WHERE idempotency_key = ?",
                (status, json.dumps(response_obj, ensure_ascii=False), utc_now_iso(), idem_key),
            )
            conn.commit()
        finally:
            conn.close()

    def schedule_reattempt(self, awb: str, date: str, slot: str, note: str = "Customer confirmed via chat", conversation_id: Optional[str] = None) -> Dict[str, Any]:
        payload = {"date": date, "slot": slot, "note": note}
        return self._idempotent_write(awb, "reattempt", f"/v1/shipments/{awb}/reattempt", payload, conversation_id)

    def update_address(self, awb: str, line1: str, landmark: str, city: str, pincode: str, conversation_id: Optional[str] = None) -> Dict[str, Any]:
        payload = {"line1": line1, "landmark": landmark, "city": city, "pincode": pincode}
        return self._idempotent_write(awb, "address_update", f"/v1/shipments/{awb}/address", payload, conversation_id)

    def switch_to_prepaid(self, awb: str, conversation_id: Optional[str] = None) -> Dict[str, Any]:
        return self._idempotent_write(awb, "prepaid", f"/v1/shipments/{awb}/payment-mode", {"mode": "prepaid"}, conversation_id)

    def confirm_rto(self, awb: str, reason: str = "Customer declined delivery", conversation_id: Optional[str] = None) -> Dict[str, Any]:
        return self._idempotent_write(awb, "rto", f"/v1/shipments/{awb}/rto", {"reason": reason}, conversation_id)

    def opt_out(self, awb: str, conversation_id: Optional[str] = None) -> Dict[str, Any]:
        return self._idempotent_write(awb, "opt_out", f"/v1/shipments/{awb}/opt-out", {}, conversation_id)
