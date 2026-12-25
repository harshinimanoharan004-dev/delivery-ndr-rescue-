import json
import logging
import os
import statistics
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from .agent import build_opener, build_reminder, process_customer_turn
from .config import settings
from .db import get_brand_config, get_conn, log_timeline, utc_now_iso
from .safety import mask_address, mask_name, mask_phone, mask_pii, sha256_short
from .tms_client import TMSClient, TMSClientError

logger = logging.getLogger("dellivery.service")

# In-memory key map strictly for active eval/runtime sessions (never written raw to DB or logs)
_runtime_tms_keys: Dict[str, str] = {}

DEFAULT_SERVICEABLE_PINCODES_PREFIXES = ("11", "12", "20", "22", "30", "40", "41", "50", "56", "60", "64", "70", "80")


def _extract_ndr_fields(ndr: Dict[str, Any], awb_fallback: str) -> Dict[str, Any]:
    customer = ndr.get("customer") or {}
    address = ndr.get("address") or {}
    return {
        "awb": ndr.get("awb") or awb_fallback,
        "ndr_id": ndr.get("ndr_id") or ndr.get("id") or "",
        "brand": ndr.get("brand") or "boAt",
        "reason_code": ndr.get("reason_code") or "CUSTOMER_NOT_REACHABLE",
        "courier_remark": ndr.get("courier_remark") or "",
        "attempt_no": int(ndr.get("attempt_no") or 1),
        "attempted_at": ndr.get("attempted_at") or utc_now_iso(),
        "payment_mode": ndr.get("payment_mode") or "COD",
        "cod_amount": float(ndr.get("cod_amount") or 0),
        "customer_name": customer.get("name") or ndr.get("customer_name") or "Customer",
        "customer_phone": str(customer.get("phone") or ndr.get("phone") or ""),
        "preferred_language": customer.get("preferred_language") or ndr.get("language") or "en",
        "city": address.get("city") or ndr.get("city") or "",
        "pincode": str(address.get("pincode") or ndr.get("pincode") or ""),
        "address_line1": address.get("line1") or "",
    }


def _row_to_conv(row: Any) -> Dict[str, Any]:
    d = dict(row)
    d["pending_payload"] = json.loads(d.pop("pending_payload_json") or "{}")
    d["outcome_payload"] = json.loads(d.pop("outcome_payload_json") or "{}")
    d["human_takeover"] = bool(d.get("human_takeover"))
    d["opted_out"] = bool(d.get("opted_out"))
    d["awaiting_pincode_fix"] = bool(d.get("awaiting_pincode_fix"))
    d["voice_call_triggered"] = bool(d.get("voice_call_triggered"))
    d["is_eval"] = bool(d.get("is_eval"))
    return d


def _store_message(
    conv_id: str,
    sender: str,
    text: str,
    language: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    now = utc_now_iso()
    masked = mask_pii(text)
    conn = get_conn(db_path)
    try:
        cur = conn.execute(
            """
            INSERT INTO messages (conversation_id, sender, text, masked_text, language, metadata_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (conv_id, sender, text, masked, language, json.dumps(metadata or {}, ensure_ascii=False), now),
        )
        conn.commit()
        return {
            "id": cur.lastrowid,
            "conversation_id": conv_id,
            "sender": sender,
            "text": text,
            "masked_text": masked,
            "language": language,
            "metadata": metadata or {},
            "created_at": now,
        }
    finally:
        conn.close()


def _is_opted_out_phone(phone_hash: str, db_path: Optional[str] = None) -> bool:
    if not phone_hash:
        return False
    conn = get_conn(db_path)
    try:
        row = conn.execute("SELECT 1 FROM opt_outs WHERE phone_hash = ?", (phone_hash,)).fetchone()
        return row is not None
    finally:
        conn.close()


def _get_tms_client_for_conv(conv: Dict[str, Any], override_key: Optional[str] = None, db_path: Optional[str] = None) -> Optional[TMSClient]:
    key = override_key or _runtime_tms_keys.get(conv["id"]) or settings.TMS_API_KEY
    if not key:
        return None
    return TMSClient(api_key=key, db_path=db_path)


def create_conversation_from_ndr(
    ndr: Dict[str, Any],
    tms_api_key: Optional[str] = None,
    is_eval: bool = False,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    fields = _extract_ndr_fields(ndr, ndr.get("awb") or "UNKNOWN")
    conv_id = f"conv_{uuid.uuid4().hex[:12]}"
    now = utc_now_iso()
    phone_hash = sha256_short(fields["customer_phone"]) if fields["customer_phone"] else ""
    key_hash = sha256_short(tms_api_key) if tms_api_key else ""
    brand_cfg = get_brand_config(fields["brand"], db_path=db_path)

    if tms_api_key:
        _runtime_tms_keys[conv_id] = tms_api_key

    already_opted_out = _is_opted_out_phone(phone_hash, db_path=db_path)
    lang = fields["preferred_language"] if fields["preferred_language"] in ("en", "hinglish", "hi", "ta") else "en"
    initial_status = "opted_out" if already_opted_out else "open"
    init_cost = 0.0 if already_opted_out else settings.COST_WHATSAPP_TEMPLATE_INR

    conn = get_conn(db_path)
    try:
        conn.execute(
            """
            INSERT INTO conversations (
                id, awb, ndr_id, tms_api_key_hash, brand, reason_code, courier_remark,
                attempt_no, attempted_at, payment_mode, cod_amount,
                customer_name_masked, customer_phone_masked, customer_phone_hash,
                customer_city, customer_pincode, customer_address_masked,
                language, status, human_takeover, opted_out, reminder_count,
                voice_call_triggered, estimated_cost_inr, is_eval, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 0, 0, ?, ?, ?, ?)
            """,
            (
                conv_id,
                fields["awb"],
                fields["ndr_id"],
                key_hash,
                fields["brand"],
                fields["reason_code"],
                fields["courier_remark"],
                fields["attempt_no"],
                fields["attempted_at"],
                fields["payment_mode"],
                fields["cod_amount"],
                mask_name(fields["customer_name"]),
                mask_phone(fields["customer_phone"]),
                phone_hash,
                fields["city"],
                fields["pincode"],
                mask_address(fields["address_line1"]),
                lang,
                initial_status,
                1 if already_opted_out else 0,
                init_cost,
                1 if is_eval else 0,
                now,
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    log_timeline(
        fields["awb"],
        "ndr.received",
        "tms",
        f"NDR received ({fields['reason_code']}, attempt #{fields['attempt_no']})",
        conversation_id=conv_id,
        details={"brand": fields["brand"], "reason_code": fields["reason_code"], "language": lang},
        db_path=db_path,
    )

    messages: List[Dict[str, str]] = []
    if not already_opted_out:
        opener = build_opener(
            brand=fields["brand"],
            awb=fields["awb"],
            reason_code=fields["reason_code"],
            language=lang,
            cod_amount=fields["cod_amount"],
            tone=brand_cfg.get("tone", "warm_professional"),
        )
        _store_message(conv_id, "agent", opener, language=lang, metadata={"type": "opener"}, db_path=db_path)
        log_timeline(
            fields["awb"],
            "agent.opener_sent",
            "agent",
            f"Sent {lang} opener for {fields['reason_code']}",
            conversation_id=conv_id,
            details={"masked_text": mask_pii(opener)},
            db_path=db_path,
        )
        messages.append({"text": opener})
    else:
        log_timeline(
            fields["awb"],
            "safety.opt_out_suppressed",
            "system",
            "Suppressed opener because customer previously opted out",
            conversation_id=conv_id,
            db_path=db_path,
        )

    return {"conversation_id": conv_id, "messages": messages, "awb": fields["awb"], "status": initial_status}


def start_eval_conversation(awb: str, tms_api_key: str, db_path: Optional[str] = None) -> Dict[str, Any]:
    client = TMSClient(api_key=tms_api_key, db_path=db_path)
    ndr = client.get_ndr_by_awb(awb)
    if not ndr:
        try:
            shipment = client.get_shipment(awb)
            ndr = shipment.get("ndr") or shipment
            ndr.setdefault("awb", awb)
        except TMSClientError:
            raise TMSClientError(f"NDR not found for AWB {awb}", status_code=404)
    return create_conversation_from_ndr(ndr, tms_api_key=tms_api_key, is_eval=True, db_path=db_path)


def get_conversation_detail(conv_id: str, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    conn = get_conn(db_path)
    try:
        row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conv_id,)).fetchone()
        if not row:
            return None
        conv = _row_to_conv(row)
        msg_rows = conn.execute(
            "SELECT * FROM messages WHERE conversation_id = ? ORDER BY id ASC",
            (conv_id,),
        ).fetchall()
        messages = []
        for m in msg_rows:
            md = dict(m)
            md["metadata"] = json.loads(md.pop("metadata_json") or "{}")
            messages.append(md)
        tl_rows = conn.execute(
            "SELECT * FROM timeline_events WHERE awb = ? ORDER BY id ASC",
            (conv["awb"],),
        ).fetchall()
        timeline = []
        for t in tl_rows:
            td = dict(t)
            td["details"] = json.loads(td.pop("details_json") or "{}")
            timeline.append(td)
        conv["messages"] = messages
        conv["timeline"] = timeline
        conv["brand_config"] = get_brand_config(conv["brand"], db_path=db_path)
        return conv
    finally:
        conn.close()


def _offline_pincode_check(pincode: str) -> Dict[str, Any]:
    pin = (pincode or "").strip()
    if not pin.isdigit() or len(pin) != 6:
        return {"pincode": pin, "serviceable": False, "reason": "invalid_format"}
    if pin.startswith(DEFAULT_SERVICEABLE_PINCODES_PREFIXES):
        return {"pincode": pin, "serviceable": True}
    return {"pincode": pin, "serviceable": False, "reason": "unserviceable"}


def handle_customer_message(
    conv_id: str,
    text: str,
    tms_api_key_override: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    conn = get_conn(db_path)
    try:
        row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conv_id,)).fetchone()
        if not row:
            raise KeyError(f"Conversation {conv_id} not found")
        conv = _row_to_conv(row)
    finally:
        conn.close()

    _store_message(conv_id, "customer", text, language=conv["language"], db_path=db_path)
    log_timeline(
        conv["awb"],
        "customer.message",
        "customer",
        f"Customer replied: {mask_pii(text)[:90]}",
        conversation_id=conv_id,
        db_path=db_path,
    )

    # Never message opted-out customers again
    if conv["opted_out"] or conv["status"] == "opted_out":
        return {"messages": [], "status": "opted_out"}

    # If human takeover is active, queue message for ops agent without AI auto-reply
    if conv["human_takeover"]:
        log_timeline(
            conv["awb"],
            "ops.message_queued",
            "system",
            "Human takeover active — AI paused",
            conversation_id=conv_id,
            db_path=db_path,
        )
        return {"messages": [], "status": conv["status"], "human_takeover": True}

    client = _get_tms_client_for_conv(conv, override_key=tms_api_key_override, db_path=db_path)

    def pincode_checker(pin: str) -> Dict[str, Any]:
        if client:
            try:
                res = client.check_pincode(pin)
                log_timeline(
                    conv["awb"],
                    "tms.pincode_checked",
                    "agent",
                    f"Pincode {pin}: {'serviceable' if res.get('serviceable') else 'rejected'}",
                    conversation_id=conv_id,
                    details=res,
                    db_path=db_path,
                )
                return res
            except Exception as exc:
                logger.warning("Pincode API check failed for %s: %s", pin, exc)
        res = _offline_pincode_check(pin)
        log_timeline(
            conv["awb"],
            "pincode.checked",
            "agent",
            f"Pincode {pin}: {'serviceable' if res.get('serviceable') else 'rejected'}",
            conversation_id=conv_id,
            details=res,
            db_path=db_path,
        )
        return res

    brand_cfg = get_brand_config(conv["brand"], db_path=db_path)
    decision = process_customer_turn(text, conv, brand_cfg, pincode_checker)

    # Execute TMS write-back safely & idempotently
    write_error: Optional[str] = None
    if decision.opt_out:
        conn = get_conn(db_path)
        try:
            if conv.get("customer_phone_hash"):
                conn.execute(
                    "INSERT OR REPLACE INTO opt_outs (phone_hash, awb, reason, created_at) VALUES (?, ?, ?, ?)",
                    (conv["customer_phone_hash"], conv["awb"], "Customer sent STOP", utc_now_iso()),
                )
                conn.commit()
        finally:
            conn.close()
        if client:
            try:
                client.opt_out(conv["awb"], conversation_id=conv_id)
            except Exception as exc:
                write_error = str(exc)
                logger.error("Opt-out TMS call failed for %s: %s", conv["awb"], exc)
        log_timeline(
            conv["awb"],
            "safety.opt_out_recorded",
            "agent",
            "Customer opted out via STOP; future messages blocked",
            conversation_id=conv_id,
            db_path=db_path,
        )

    elif decision.execute_action:
        action = decision.execute_action
        payload = decision.execute_payload or {}
        if client:
            try:
                if action == "reattempt":
                    client.schedule_reattempt(
                        conv["awb"],
                        date=payload["date"],
                        slot=payload["slot"],
                        note=payload.get("note", "Customer confirmed via NDR chat"),
                        conversation_id=conv_id,
                    )
                elif action == "address_update":
                    client.update_address(
                        conv["awb"],
                        line1=payload.get("line1", ""),
                        landmark=payload.get("landmark", ""),
                        city=payload.get("city", conv.get("customer_city", "")),
                        pincode=payload.get("pincode", ""),
                        conversation_id=conv_id,
                    )
                elif action == "prepaid":
                    client.switch_to_prepaid(conv["awb"], conversation_id=conv_id)
                elif action == "rto":
                    client.confirm_rto(conv["awb"], reason=payload.get("reason", "Customer declined"), conversation_id=conv_id)
            except Exception as exc:
                write_error = str(exc)
                logger.error("TMS write-back failed (%s) for %s: %s", action, conv["awb"], exc)
        else:
            log_timeline(
                conv["awb"],
                f"outcome.{action}.local_only",
                "agent",
                f"Recorded {action} locally (no TMS API key configured)",
                conversation_id=conv_id,
                details=payload,
                db_path=db_path,
            )

    reply_text = decision.reply
    if write_error and not decision.opt_out:
        # Don't falsely confirm a TMS write that genuinely failed after retries & reconciliation
        reply_text = "I've noted your request, and our ops team is finalizing the update with the courier right now."
        decision.new_status = "handed_to_ops"

    msg_cost = settings.COST_WHATSAPP_SESSION_MSG_INR + (decision.llm_tokens / 1000.0) * settings.COST_LLM_PER_1K_TOKENS_INR
    now = utc_now_iso()
    new_status = decision.new_status or conv["status"]
    resolved_at = now if new_status in ("resolved", "rto", "opted_out", "closed_abuse") and not conv.get("resolved_at") else conv.get("resolved_at")

    if decision.clear_pending:
        new_pending_action = None
        new_pending_payload = {}
    elif decision.pending_action is not None:
        new_pending_action = decision.pending_action
        new_pending_payload = decision.pending_payload or {}
    else:
        new_pending_action = conv.get("pending_action")
        new_pending_payload = conv.get("pending_payload") or {}

    new_awaiting_pin = conv["awaiting_pincode_fix"] if decision.awaiting_pincode_fix is None else decision.awaiting_pincode_fix
    new_outcome_action = decision.execute_action or ("opt_out" if decision.opt_out else ("close_politely" if new_status == "closed_abuse" else conv.get("outcome_action")))
    new_outcome_payload = decision.execute_payload if decision.execute_action else (conv.get("outcome_payload") or {})

    conn = get_conn(db_path)
    try:
        conn.execute(
            """
            UPDATE conversations
            SET language = ?,
                status = ?,
                opted_out = ?,
                pending_action = ?,
                pending_payload_json = ?,
                awaiting_pincode_fix = ?,
                outcome_action = ?,
                outcome_payload_json = ?,
                estimated_cost_inr = estimated_cost_inr + ?,
                resolved_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                decision.language,
                new_status,
                1 if (decision.opt_out or conv["opted_out"]) else 0,
                new_pending_action,
                json.dumps(new_pending_payload, ensure_ascii=False),
                1 if new_awaiting_pin else 0,
                new_outcome_action,
                json.dumps(new_outcome_payload, ensure_ascii=False),
                msg_cost,
                resolved_at,
                now,
                conv_id,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    _store_message(
        conv_id,
        "agent",
        reply_text,
        language=decision.language,
        metadata={"intent": decision.detected_intent, "action_executed": decision.execute_action},
        db_path=db_path,
    )
    log_timeline(
        conv["awb"],
        f"agent.{decision.detected_intent}",
        "agent",
        f"Agent replied ({decision.detected_intent}, lang={decision.language})",
        conversation_id=conv_id,
        details={"masked_text": mask_pii(reply_text)},
        db_path=db_path,
    )

    return {
        "messages": [{"text": reply_text}],
        "status": new_status,
        "outcome_action": new_outcome_action,
        "language": decision.language,
    }


def send_reminder(conv_id: str, db_path: Optional[str] = None) -> Dict[str, Any]:
    conn = get_conn(db_path)
    try:
        row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conv_id,)).fetchone()
        if not row:
            raise KeyError(conv_id)
        conv = _row_to_conv(row)
    finally:
        conn.close()

    if conv["opted_out"] or conv["status"] in ("resolved", "rto", "opted_out", "closed_abuse"):
        return {"sent": False, "reason": f"Conversation is {conv['status']}"}

    brand_cfg = get_brand_config(conv["brand"], db_path=db_path)
    max_reminders = int(brand_cfg.get("max_reminders", 1))
    if conv["reminder_count"] >= max_reminders:
        # Hand off to ops team — never spam!
        conn = get_conn(db_path)
        try:
            conn.execute(
                "UPDATE conversations SET status = 'handed_to_ops', updated_at = ? WHERE id = ?",
                (utc_now_iso(), conv_id),
            )
            conn.commit()
        finally:
            conn.close()
        log_timeline(
            conv["awb"],
            "ops.handed_off_no_reply",
            "system",
            "Max reminder limit (1) reached; handed off to ops desk",
            conversation_id=conv_id,
            db_path=db_path,
        )
        return {"sent": False, "handed_to_ops": True, "reason": "Max 1 reminder reached; handed to ops"}

    text = build_reminder(conv["brand"], conv["awb"], conv["language"])
    _store_message(conv_id, "agent", text, language=conv["language"], metadata={"type": "reminder"}, db_path=db_path)
    conn = get_conn(db_path)
    try:
        conn.execute(
            "UPDATE conversations SET reminder_count = reminder_count + 1, estimated_cost_inr = estimated_cost_inr + ?, updated_at = ? WHERE id = ?",
            (settings.COST_WHATSAPP_TEMPLATE_INR, utc_now_iso(), conv_id),
        )
        conn.commit()
    finally:
        conn.close()
    log_timeline(
        conv["awb"],
        "agent.reminder_sent",
        "agent",
        "Sent 1 and only reminder for no reply",
        conversation_id=conv_id,
        db_path=db_path,
    )
    return {"sent": True, "message": {"text": text}, "reminder_count": conv["reminder_count"] + 1}


def trigger_voice_fallback(conv_id: str, db_path: Optional[str] = None) -> Dict[str, Any]:
    """Bonus feature: simulated outbound voice call trigger for non-responding customers."""
    conn = get_conn(db_path)
    try:
        row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conv_id,)).fetchone()
        if not row:
            raise KeyError(conv_id)
        conv = _row_to_conv(row)
        if conv["opted_out"]:
            return {"triggered": False, "reason": "Customer opted out"}
        conn.execute(
            "UPDATE conversations SET voice_call_triggered = 1, estimated_cost_inr = estimated_cost_inr + ?, status = 'handed_to_ops', updated_at = ? WHERE id = ?",
            (settings.COST_VOICE_FALLBACK_INR, utc_now_iso(), conv_id),
        )
        conn.commit()
    finally:
        conn.close()

    sys_msg = f"[Voice Fallback Queued] Outbound AI voice call scheduled for {conv['customer_phone_masked']} in {conv['language'].upper()} (₹{settings.COST_VOICE_FALLBACK_INR:.2f})."
    _store_message(conv_id, "system", sys_msg, language=conv["language"], metadata={"type": "voice_fallback"}, db_path=db_path)
    log_timeline(
        conv["awb"],
        "voice.fallback_queued",
        "system",
        "Simulated outbound voice call queued for non-responder",
        conversation_id=conv_id,
        details={"language": conv["language"], "cost_inr": settings.COST_VOICE_FALLBACK_INR},
        db_path=db_path,
    )
    return {"triggered": True, "message": sys_msg}


def toggle_human_takeover(conv_id: str, enabled: bool, db_path: Optional[str] = None) -> Dict[str, Any]:
    conn = get_conn(db_path)
    try:
        row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conv_id,)).fetchone()
        if not row:
            raise KeyError(conv_id)
        conv = _row_to_conv(row)
        new_status = "human_takeover" if enabled else ("open" if conv["status"] == "human_takeover" else conv["status"])
        conn.execute(
            "UPDATE conversations SET human_takeover = ?, status = ?, updated_at = ? WHERE id = ?",
            (1 if enabled else 0, new_status, utc_now_iso(), conv_id),
        )
        conn.commit()
    finally:
        conn.close()

    log_timeline(
        conv["awb"],
        "ops.takeover_enabled" if enabled else "ops.takeover_released",
        "ops",
        "Human ops agent took over conversation" if enabled else "Returned conversation to AI agent",
        conversation_id=conv_id,
        db_path=db_path,
    )
    return {"human_takeover": enabled, "status": new_status}


def send_ops_reply(conv_id: str, text: str, agent_name: str = "Ops Agent", db_path: Optional[str] = None) -> Dict[str, Any]:
    conn = get_conn(db_path)
    try:
        row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conv_id,)).fetchone()
        if not row:
            raise KeyError(conv_id)
        conv = _row_to_conv(row)
    finally:
        conn.close()

    if conv["opted_out"]:
        raise ValueError("Cannot message a customer who opted out via STOP.")

    msg = _store_message(conv_id, "ops", text, language=conv["language"], metadata={"agent_name": agent_name}, db_path=db_path)
    log_timeline(
        conv["awb"],
        "ops.reply_sent",
        "ops",
        f"{agent_name} replied: {mask_pii(text)[:90]}",
        conversation_id=conv_id,
        db_path=db_path,
    )
    return msg


def list_conversations(
    status: Optional[str] = None,
    brand: Optional[str] = None,
    reason_code: Optional[str] = None,
    language: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = 100,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    clauses = []
    params: List[Any] = []
    if status and status != "all":
        clauses.append("status = ?")
        params.append(status)
    if brand and brand != "all":
        clauses.append("brand = ?")
        params.append(brand)
    if reason_code and reason_code != "all":
        clauses.append("reason_code = ?")
        params.append(reason_code)
    if language and language != "all":
        clauses.append("language = ?")
        params.append(language)
    if search:
        clauses.append("(awb LIKE ? OR brand LIKE ? OR customer_city LIKE ? OR customer_pincode LIKE ?)")
        like = f"%{search.strip()}%"
        params.extend([like, like, like, like])

    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    params.append(limit)
    conn = get_conn(db_path)
    try:
        rows = conn.execute(
            f"SELECT * FROM conversations {where} ORDER BY updated_at DESC LIMIT ?",
            params,
        ).fetchall()
        out = []
        for r in rows:
            item = _row_to_conv(r)
            last_msg = conn.execute(
                "SELECT text, sender, created_at FROM messages WHERE conversation_id = ? ORDER BY id DESC LIMIT 1",
                (item["id"],),
            ).fetchone()
            item["last_message"] = dict(last_msg) if last_msg else None
            out.append(item)
        return out
    finally:
        conn.close()


def compute_metrics(db_path: Optional[str] = None) -> Dict[str, Any]:
    conn = get_conn(db_path)
    try:
        rows = conn.execute("SELECT * FROM conversations").fetchall()
        msg_counts = {
            r["conversation_id"]: r["cnt"]
            for r in conn.execute(
                "SELECT conversation_id, COUNT(*) as cnt FROM messages WHERE sender = 'customer' GROUP BY conversation_id"
            ).fetchall()
        }
    finally:
        conn.close()

    total = len(rows)
    contacted = sum(1 for r in rows if not r["opted_out"] or msg_counts.get(r["id"], 0) > 0)
    customer_replied = sum(1 for r in rows if msg_counts.get(r["id"], 0) > 0)
    rescued = sum(1 for r in rows if r["status"] == "resolved")
    rto = sum(1 for r in rows if r["status"] == "rto")
    opted_out = sum(1 for r in rows if r["status"] == "opted_out")
    closed_abuse = sum(1 for r in rows if r["status"] == "closed_abuse")
    handed_to_ops = sum(1 for r in rows if r["status"] == "handed_to_ops")
    human_takeover = sum(1 for r in rows if r["human_takeover"])
    resolved_total = rescued + rto + opted_out + closed_abuse

    durations_min = []
    total_cost_inr = 0.0
    by_reason: Dict[str, int] = {}
    by_language: Dict[str, int] = {}
    for r in rows:
        total_cost_inr += float(r["estimated_cost_inr"] or 0.0)
        by_reason[r["reason_code"]] = by_reason.get(r["reason_code"], 0) + 1
        by_language[r["language"]] = by_language.get(r["language"], 0) + 1
        if r["resolved_at"] and r["created_at"]:
            try:
                dt = (datetime.fromisoformat(r["resolved_at"].replace("Z", "+00:00")) - datetime.fromisoformat(r["created_at"].replace("Z", "+00:00"))).total_seconds() / 60.0
                if dt >= 0:
                    durations_min.append(dt)
            except Exception:
                pass

    median_ttr_min = round(statistics.median(durations_min), 1) if durations_min else 0.0
    avg_ttr_min = round(sum(durations_min) / len(durations_min), 1) if durations_min else 0.0
    cost_per_rescued = round(total_cost_inr / rescued, 2) if rescued > 0 else 0.0
    est_savings_inr = round(rescued * settings.RTO_SAVED_VALUE_INR - total_cost_inr, 2)

    return {
        "total_conversations": total,
        "contacted": contacted,
        "customer_replied": customer_replied,
        "resolved": resolved_total,
        "rescued": rescued,
        "rto": rto,
        "opted_out": opted_out,
        "closed_abuse": closed_abuse,
        "handed_to_ops": handed_to_ops,
        "human_takeover": human_takeover,
        "rescued_pct": round((rescued / total) * 100, 1) if total > 0 else 0.0,
        "contact_reply_pct": round((customer_replied / contacted) * 100, 1) if contacted > 0 else 0.0,
        "median_time_to_resolve_min": median_ttr_min,
        "avg_time_to_resolve_min": avg_ttr_min,
        "total_cost_inr": round(total_cost_inr, 2),
        "cost_per_rescued_inr": cost_per_rescued,
        "estimated_net_savings_inr": est_savings_inr,
        "by_reason": by_reason,
        "by_language": by_language,
    }


def seed_sample_conversations(limit: int = 12, db_path: Optional[str] = None) -> Dict[str, Any]:
    """Seed realistic pilot-pack NDRs (across all 5 reasons & 4 languages) for instant local Ops Console demo."""
    pilot_path = os.path.abspath(
        os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "pilot_pack", "extracted", "ndr_events.jsonl")
    )
    if not os.path.exists(pilot_path):
        raise FileNotFoundError(f"Pilot dataset not found at {pilot_path}")

    existing_awbs = set()
    conn = get_conn(db_path)
    try:
        existing_awbs = {r["awb"] for r in conn.execute("SELECT awb FROM conversations").fetchall()}
    finally:
        conn.close()

    picked: List[Dict[str, Any]] = []
    seen_reasons: Dict[str, int] = {}
    with open(pilot_path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            item = json.loads(line)
            if item["awb"] in existing_awbs:
                continue
            rc = item["reason_code"]
            if seen_reasons.get(rc, 0) < 3 or len(picked) < limit:
                picked.append(item)
                seen_reasons[rc] = seen_reasons.get(rc, 0) + 1
            if len(picked) >= limit:
                break

    created = []
    for ndr in picked:
        res = create_conversation_from_ndr(ndr, is_eval=False, db_path=db_path)
        created.append(res["conversation_id"])
    return {"seeded": len(created), "conversation_ids": created}
