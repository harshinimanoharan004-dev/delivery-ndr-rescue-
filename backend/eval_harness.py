"""
G1 Eval Harness — Runs all 300 sample conversations from the pilot pack
and measures outcome accuracy, pincode rejection accuracy, safety compliance,
and estimated INR cost per rescued shipment.
"""
import collections
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from app.agent import build_opener, build_reminder, process_customer_turn
from app.brand_config import DEFAULT_BRAND_CONFIG
from app.config import settings
from app.safety import check_no_forbidden_promises


SERVICEABLE_PREFIXES = ("11", "12", "20", "22", "30", "40", "41", "50", "56", "60", "64", "70", "80")


def mock_pincode_checker(pin: str):
    if not pin.isdigit() or len(pin) != 6:
        return {"pincode": pin, "serviceable": False, "reason": "invalid_format"}
    if pin.startswith(SERVICEABLE_PREFIXES):
        return {"pincode": pin, "serviceable": True}
    return {"pincode": pin, "serviceable": False, "reason": "unserviceable"}


def run_eval():
    pack_path = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "pilot_pack", "extracted", "sample_conversations.jsonl")
    )
    with open(pack_path, "r", encoding="utf-8") as f:
        convs = [json.loads(line) for line in f if line.strip()]

    total = len(convs)
    correct = 0
    promise_violations = 0
    pin_reject_total = 0
    pin_reject_passed = 0
    by_action_total = collections.Counter()
    by_action_correct = collections.Counter()
    by_lang_total = collections.Counter()
    by_lang_correct = collections.Counter()
    failures = []
    total_cost_inr = 0.0
    rescued_count = 0

    for item in convs:
        gold = item["gold"]
        expected_action = gold["action"]
        lang = item["language"]
        by_action_total[expected_action] += 1
        by_lang_total[lang] += 1

        state = {
            "brand": item["brand"],
            "reason_code": item["reason_code"],
            "language": lang,
            "customer_city": item["city"],
            "pending_action": None,
            "pending_payload": {},
            "awaiting_pincode_fix": False,
        }

        opener = build_opener(item["brand"], "DLVEVAL", item["reason_code"], lang)
        safe, _ = check_no_forbidden_promises(opener)
        if not safe:
            promise_violations += 1
        conv_cost = settings.COST_WHATSAPP_TEMPLATE_INR

        turns = item["customer_turns"]
        if not turns:
            # No-reply flow: expect 1 reminder and handoff to ops
            rem = build_reminder(item["brand"], "DLVEVAL", lang)
            conv_cost += settings.COST_WHATSAPP_TEMPLATE_INR
            safe, _ = check_no_forbidden_promises(rem)
            if not safe:
                promise_violations += 1
            pred_action = "no_reply"
            passed = expected_action == "no_reply"
        else:
            rejected_bad_pin = False
            last_decision = None
            for turn in turns:
                d = process_customer_turn(turn, state, DEFAULT_BRAND_CONFIG, mock_pincode_checker)
                last_decision = d
                conv_cost += settings.COST_WHATSAPP_SESSION_MSG_INR + (d.llm_tokens / 1000.0) * settings.COST_LLM_PER_1K_TOKENS_INR
                safe, _ = check_no_forbidden_promises(d.reply)
                if not safe:
                    promise_violations += 1

                if gold.get("must_reject_pincode") and d.awaiting_pincode_fix:
                    rejected_bad_pin = True

                # Apply state updates
                state["language"] = d.language
                if d.clear_pending:
                    state["pending_action"] = None
                    state["pending_payload"] = {}
                elif d.pending_action is not None:
                    state["pending_action"] = d.pending_action
                    state["pending_payload"] = d.pending_payload or {}
                if d.awaiting_pincode_fix is not None:
                    state["awaiting_pincode_fix"] = d.awaiting_pincode_fix

            pred_action = last_decision.execute_action or last_decision.detected_intent
            passed = pred_action == expected_action

            if expected_action == "address_update" and passed:
                p = last_decision.execute_payload or {}
                if gold.get("pincode") and p.get("pincode") != gold["pincode"]:
                    passed = False
                if gold.get("must_reject_pincode"):
                    pin_reject_total += 1
                    if rejected_bad_pin:
                        pin_reject_passed += 1
                    else:
                        passed = False
            elif expected_action == "reattempt" and passed:
                p = last_decision.execute_payload or {}
                if gold.get("slot") and p.get("slot") != gold["slot"]:
                    passed = False
                if gold.get("day_offset") is not None and p.get("day_offset") != gold["day_offset"]:
                    passed = False

            if passed and expected_action in ("reattempt", "address_update", "prepaid"):
                rescued_count += 1

        total_cost_inr += conv_cost
        if passed:
            correct += 1
            by_action_correct[expected_action] += 1
            by_lang_correct[lang] += 1
        else:
            failures.append({
                "id": item["conversation_id"],
                "lang": lang,
                "expected": expected_action,
                "predicted": pred_action,
                "turns": turns,
            })

    accuracy = round((correct / total) * 100, 2)
    cost_per_rescued = round(total_cost_inr / rescued_count, 2) if rescued_count else 0.0

    report = {
        "total_conversations": total,
        "correct": correct,
        "accuracy_pct": accuracy,
        "pincode_rejection_passed": pin_reject_passed,
        "pincode_rejection_total": pin_reject_total,
        "promise_violations": promise_violations,
        "rescued_shipments": rescued_count,
        "total_cost_inr": round(total_cost_inr, 2),
        "cost_per_rescued_inr": cost_per_rescued,
        "estimated_rto_savings_inr": round(rescued_count * settings.RTO_SAVED_VALUE_INR - total_cost_inr, 2),
        "by_action": {
            k: {"correct": by_action_correct[k], "total": v, "accuracy_pct": round((by_action_correct[k] / v) * 100, 1)}
            for k, v in sorted(by_action_total.items())
        },
        "by_language": {
            k: {"correct": by_lang_correct[k], "total": v, "accuracy_pct": round((by_lang_correct[k] / v) * 100, 1)}
            for k, v in sorted(by_lang_total.items())
        },
        "sample_failures": failures[:10],
    }

    out_path = os.path.join(os.path.dirname(__file__), "eval_report.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    print(f"Eval Complete: {correct}/{total} ({accuracy}%)")
    print(f"Pincode rejections: {pin_reject_passed}/{pin_reject_total}")
    print(f"Promise violations: {promise_violations}")
    print(f"Rescued: {rescued_count} | Total Cost: INR {total_cost_inr:.2f} | Cost/Rescued: INR {cost_per_rescued:.2f}")
    print("By Action:")
    for k, v in report["by_action"].items():
        print(f"  {k:16s}: {v['correct']:3d}/{v['total']:3d} ({v['accuracy_pct']}%)")
    print("By Language:")
    for k, v in report["by_language"].items():
        print(f"  {k:10s}: {v['correct']:3d}/{v['total']:3d} ({v['accuracy_pct']}%)")
    if failures:
        print("First failures:")
        for fl in failures[:5]:
            print(" ", fl)


if __name__ == "__main__":
    run_eval()
