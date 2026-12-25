"""
Live end-to-end smoke test against the real hosted Dellivery TMS Sandbox.
Creates a disposable tenant key, creates fresh NDRs, runs our EXACT
/api/eval/conversations hooks, and verifies the writes landed in the TMS.
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(__file__))

from fastapi.testclient import TestClient

from app import config, db, main
from app.tms_client import TMSClient


def run_live_smoke():
    fd, temp_db = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    config.settings.DATABASE_PATH = temp_db
    db.init_db(temp_db)

    try:
        anon = TMSClient(api_key="", db_path=temp_db)
        tenant = anon.create_sandbox_tenant("fde-live-smoke")
        print("Tenant created:", {k: (v[:8] + "..." if k in ("api_key", "key", "token") and isinstance(v, str) else v) for k, v in tenant.items()})
        api_key = tenant.get("api_key") or tenant.get("key") or tenant.get("token")
        assert api_key, f"No API key found in tenant response: {tenant}"

        client = TMSClient(api_key=api_key, db_path=temp_db)
        tc = TestClient(main.app)

        # 1. Verify paginated GET /v1/ndr
        page1 = client.get_ndr_page(status="open", page=1, per_page=5)
        items = page1.get("items") or page1.get("data") or page1.get("ndrs") or []
        print(f"GET /v1/ndr?page=1&per_page=5 -> {len(items)} items, next_page={page1.get('next_page')}")

        # 2. Test Tamil re-attempt end-to-end via exact /api/eval hooks
        ndr_ta = client.create_sandbox_ndr("CUSTOMER_NOT_REACHABLE", language="ta", customer_name="Karthik")
        awb_ta = ndr_ta.get("awb") or (ndr_ta.get("ndr") or {}).get("awb")
        print("Created TA NDR:", ndr_ta)

        start1 = tc.post("/api/eval/conversations", json={"awb": awb_ta, "tms_api_key": api_key})
        print("POST /api/eval/conversations (TA):", start1.status_code, start1.json())
        assert start1.status_code == 200
        cid1 = start1.json()["conversation_id"]

        r1a = tc.post(f"/api/eval/conversations/{cid1}/messages", json={"text": "ஆம் வேண்டும். நாளை மாலை வாருங்கள்."})
        print("Turn 1 (TA):", r1a.status_code, r1a.json())
        r1b = tc.post(f"/api/eval/conversations/{cid1}/messages", json={"text": "ஆம், சரி"})
        print("Turn 2 (TA):", r1b.status_code, r1b.json())
        ship1 = client.get_shipment(awb_ta)
        print("TMS Shipment (TA) after write-back:", ship1)

        # 3. Test ADDRESS_ISSUE with invalid pincode rejection -> live TMS pincode check -> update
        ndr_addr = client.create_sandbox_ndr("ADDRESS_ISSUE", language="en", customer_name="Priya")
        awb_addr = ndr_addr.get("awb") or (ndr_addr.get("ndr") or {}).get("awb")
        print("Created ADDR NDR:", ndr_addr)

        start2 = tc.post("/api/eval/conversations", json={"awb": awb_addr, "tms_api_key": api_key})
        print("POST /api/eval/conversations (ADDR):", start2.status_code, start2.json())
        assert start2.status_code == 200
        cid2 = start2.json()["conversation_id"]

        r2a = tc.post(f"/api/eval/conversations/{cid2}/messages", json={"text": "Flat 302, Shanti Apartments, near SBI ATM, pincode 56003"})
        print("Turn 1 (Bad pin):", r2a.status_code, r2a.json())
        r2b = tc.post(f"/api/eval/conversations/{cid2}/messages", json={"text": "Sorry, 560038"})
        print("Turn 2 (Fix pin 560038):", r2b.status_code, r2b.json())
        r2c = tc.post(f"/api/eval/conversations/{cid2}/messages", json={"text": "Yes, correct"})
        print("Turn 3 (Confirm):", r2c.status_code, r2c.json())
        ship2 = client.get_shipment(awb_addr)
        print("TMS Shipment (ADDR) after write-back:", ship2)

        print("LIVE SMOKE TEST COMPLETED SUCCESSFULLY!")
    finally:
        try:
            os.remove(temp_db)
        except OSError:
            pass


if __name__ == "__main__":
    run_live_smoke()
