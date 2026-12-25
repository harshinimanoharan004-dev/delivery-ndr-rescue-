import json
import os
import sys
import tempfile
from datetime import datetime, timezone, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from app import config, db, main, service
from app.dates import is_valid_delivery_date, resolve_valid_ist_date
from app.safety import check_no_forbidden_promises, mask_pii
from app.tms_client import RateLimiter, TMSClient


@pytest.fixture()
def temp_db():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    orig = config.settings.DATABASE_PATH
    config.settings.DATABASE_PATH = path
    db.init_db(path)
    yield path
    config.settings.DATABASE_PATH = orig
    try:
        os.remove(path)
    except OSError:
        pass


def test_pii_masking():
    raw = "Call 9876543210 or email test@example.com at Flat 302, Shanti Apartments, Sector 21"
    masked = mask_pii(raw)
    assert "9876543210" not in masked
    assert "test@example.com" not in masked
    assert "[PHONE]" in masked
    assert "[EMAIL]" in masked
    assert "[ADDRESS]" in masked


def test_no_forbidden_promises():
    safe_ok, _ = check_no_forbidden_promises("I can reschedule your delivery for tomorrow evening.")
    assert safe_ok
    bad_ok, violations = check_no_forbidden_promises("I will give you a 10% discount if you accept the order.")
    assert not bad_ok
    assert violations


def test_ist_date_skips_sunday():
    # 2026-12-25 is Friday; +2 days is Sunday 2026-12-27
    friday = datetime(2026, 12, 25, 10, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    d_str, shifted, weekday = resolve_valid_ist_date(2, base_dt=friday)
    assert shifted is True
    assert d_str == "2026-12-28"  # Shifted to Monday
    assert weekday == "Monday"
    assert is_valid_delivery_date(d_str, base_dt=friday)
    assert not is_valid_delivery_date("2026-12-27", base_dt=friday)


def test_lost_response_idempotent_write_reconciles_once(temp_db):
    """Simulates a TMS that succeeds on the first write but drops the HTTP response."""
    server_writes = []
    seen_idem_keys = set()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path.endswith("/reattempt"):
            key = request.headers.get("Idempotency-Key")
            assert key, "Idempotency-Key header is required"
            if key not in seen_idem_keys:
                seen_idem_keys.add(key)
                server_writes.append(json.loads(request.content.decode("utf-8")))
                # Drop response on first attempt AFTER succeeding server-side!
                raise httpx.ReadTimeout("Simulated dropped response after write succeeded")
            return httpx.Response(200, json={"ok": True, "deduped": True})
        if request.method == "GET" and request.url.path.startswith("/v1/shipments/"):
            return httpx.Response(
                200,
                json={
                    "awb": "DLV123",
                    "timeline": [{"event": "reattempt", "date": server_writes[0]["date"]}] if server_writes else [],
                },
            )
        return httpx.Response(404)

    client = TMSClient(
        api_key="test-key",
        transport=httpx.MockTransport(handler),
        rate_limiter=RateLimiter(100),
        max_retries=2,
        db_path=temp_db,
    )
    res1 = client.schedule_reattempt("DLV123", "2026-12-26", "morning")
    assert res1["idempotency_key"].startswith("dlv-")
    assert len(server_writes) == 1

    # Second identical call hits local ledger — zero extra HTTP writes!
    res2 = client.schedule_reattempt("DLV123", "2026-12-26", "morning")
    assert res2["idempotent_replay"] is True
    assert len(server_writes) == 1


def test_pagination_and_5xx_retry(temp_db):
    calls = {"p1": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        page = request.url.params.get("page")
        if page == "1":
            calls["p1"] += 1
            if calls["p1"] == 1:
                return httpx.Response(500, json={"error": "flaky"})
            return httpx.Response(200, json={"items": [{"awb": "A1"}], "next_page": 2})
        return httpx.Response(200, json={"items": [{"awb": "A2"}], "next_page": None})

    client = TMSClient(
        api_key="test-key",
        transport=httpx.MockTransport(handler),
        rate_limiter=RateLimiter(100),
        max_retries=3,
        db_path=temp_db,
    )
    items = client.list_open_ndrs()
    assert [x["awb"] for x in items] == ["A1", "A2"]
    assert calls["p1"] == 2


def test_stop_opt_out_and_eval_hooks(temp_db):
    ndr = {
        "awb": "DLV999",
        "brand": "boAt",
        "reason_code": "CUSTOMER_NOT_REACHABLE",
        "cod_amount": 599,
        "customer": {"name": "Asha", "phone": "9876543210", "preferred_language": "en"},
        "address": {"line1": "12 Main Rd", "city": "Chennai", "pincode": "600020"},
    }
    started = service.create_conversation_from_ndr(ndr, db_path=temp_db)
    cid = started["conversation_id"]
    assert len(started["messages"]) == 1

    # Customer sends STOP
    r1 = service.handle_customer_message(cid, "STOP", db_path=temp_db)
    assert r1["status"] == "opted_out"
    assert len(r1["messages"]) == 1

    # Subsequent message produces ZERO replies!
    r2 = service.handle_customer_message(cid, "Hello?", db_path=temp_db)
    assert r2["messages"] == []

    # Health endpoint works
    tc = TestClient(main.app)
    h = tc.get("/api/health")
    assert h.status_code == 200
    assert h.json()["eval_hooks_enabled"] is True


def test_invalid_pincode_rejected_then_accepted(temp_db):
    ndr = {
        "awb": "DLV777",
        "brand": "Bewakoof",
        "reason_code": "ADDRESS_ISSUE",
        "cod_amount": 499,
        "customer": {"name": "Ravi", "phone": "9123456789", "preferred_language": "en"},
        "address": {"line1": "Old addr", "city": "Bengaluru", "pincode": "560001"},
    }
    cid = service.create_conversation_from_ndr(ndr, db_path=temp_db)["conversation_id"]

    # 5-digit bad pincode
    r1 = service.handle_customer_message(cid, "House 14, 2nd Cross, near SBI ATM, pincode 56003", db_path=temp_db)
    assert "6-digit" in r1["messages"][0]["text"]

    # Valid 6-digit fix
    r2 = service.handle_customer_message(cid, "Sorry, 560038", db_path=temp_db)
    assert "560038" in r2["messages"][0]["text"]
    assert "confirm" in r2["messages"][0]["text"].lower()

    # Confirmation
    r3 = service.handle_customer_message(cid, "Yes, correct", db_path=temp_db)
    assert r3["status"] == "resolved"
    assert r3["outcome_action"] == "address_update"
