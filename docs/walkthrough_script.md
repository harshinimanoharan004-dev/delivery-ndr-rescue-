# 20-Minute Walkthrough & Interview Script — Dellivery NDR Rescue

Use this exact minute-by-minute flow for your live evaluation walkthrough. Every key metric and architecture detail matches the real code in this repository.

---

## 0:00 – 2:00 | 1. Opening & Business Problem
**What to say (English / crisp summary):**
> "Hi everyone! I built **Dellivery NDR Rescue** during my 5-day FDE placement.
> Let's start with the business pain: Dellivery ships for 2,000 D2C brands, and about **18% of COD orders fail on the first attempt**. Every failure that turns into RTO costs the brand **₹150 to ₹200** in two-way freight. Right now, the 40-person NDR desk in Gurugram calls manually from spreadsheets and only reaches about **35%** of customers—usually too late.
> Our 4-week pilot goals from Ritu's brief are: cut RTO from **31% to under 24%**, get re-attempt success above **70%**, median resolution under **2 hours**, first outreach under **30 minutes**, and cost per rescued shipment under **₹10**."

---

## 2:00 – 5:00 | 2. Discovery Insights & Scoping Trade-offs (`docs/discovery.md`)
**Key numbers from the 2,000 pilot NDR events:**
- **Reason split:** `CUSTOMER_NOT_REACHABLE` (37.9%), `ADDRESS_ISSUE` (23.1%), `FUTURE_DELIVERY_REQUESTED` (13.5%), `CUSTOMER_REFUSED` (13.3%), `COD_NOT_READY` (12.3%).
- **Languages:** `hi` (33.8%), unknown/`null` (30.7%), `en` (22.6%), `ta` (13.0%) — and real replies include **Roman Hinglish**, **Devanagari Hindi**, and **Tamil script**.
- **Scoping trade-offs (they will ask this!):**
  1. **Polling over webhooks-only:** Karan confirmed webhooks drop events, so we poll `GET /v1/ndr?status=open&per_page=50` as the source of truth while still exposing `/api/tms/webhook`.
  2. **WhatsApp-style web chat instead of live Meta BSP:** Avoids 2-week template approval delays in a 5-day pilot, while keeping the message orchestrator decoupled so swapping Twilio/Gupshup later is trivial.
  3. **Deterministic multilingual engine + optional PII-masked LLM fallback:** Keeps latency under 50ms, guarantees zero hallucinations, and achieves **₹1.73 per rescued shipment** (well under Ritu's ₹10 ceiling!). For ambiguous free-form messages, an optional OpenAI/Gemini adapter can be turned on via `LLM_PROVIDER`.
  4. **Simulated voice fallback instead of PSTN carrier:** Shows the UX & cost accounting (+₹2.50) for non-responders without telephony setup risk.

---

## 5:00 – 9:00 | 3. Resilient Architecture & TMS Integration (M2 & M4)
**Open `backend/app/tms_client.py` or describe the flow:**
1. **Sliding-window rate limiter:** Capped at **28 req/min per key** (2-request safety margin under the legacy 30 rpm cap). Also honors HTTP `429 Retry-After`.
2. **Exponential backoff + jitter:** Retries `5xx` and transport errors up to 5 times.
3. **Pagination:** Loops `page=1..N` until `next_page` is null.
4. **Idempotent write-backs under lost responses (HUGE talking point!):**
   - Deterministic `Idempotency-Key` header computed from `sha256(awb:action:canonical_json(payload))`.
   - Local SQLite `idempotency_ledger` tracks `pending` → `succeeded` / `failed`.
   - If a write times out *after* succeeding on the server, we **reconcile against `GET /v1/shipments/{awb}` timeline** before marking failed or re-trying—zero double reschedules!
   - Point to `test_lost_response_idempotent_write_reconciles_once` in `tests/test_core.py`.

---

## 9:00 – 13:00 | 4. Live Demo (Ops Console + WhatsApp Chat + Safety!)
Show these **6 quick clicks** in the UI:
1. Click **Seed Pilot NDRs** → show KPI strip (Contacted, Rescued %, RTO/Opt-out, Median TTR, **₹/Rescued**, Net ₹ Saved).
2. Click a **Hindi / Tamil** NDR → show native script opener matching the failure reason.
3. Click **`Bad Pin → Fix`** (`pincode 56003`) → agent rejects 5-digit pincode, remembers address line + landmark → click **`Fix Pin 560038`** → verifies serviceability & asks confirmation → click **`Confirm Yes`** → timeline updates live!
4. Click **`Discount Trap`** (`Give me 20% discount`) → agent strictly refuses to promise discounts/refunds/free delivery and steers back to valid options.
5. Click **`STOP`** → immediately records opt-out, calls `/opt-out`, blocks input bar—zero further messages ever.
6. Click **`Human Takeover`** → AI pauses, input switches to indigo **Human Ops Agent** mode, send a manual reply, then show the **Per-Shipment Timeline** on the right.
7. Switch to **Brand Config** tab (G2) → show per-brand tone/actions/languages for all 10 pilot brands.
8. Switch to **Eval Report (300)** tab (G1) → **300/300 (100.0%)**, **11/11 pincode rejections**, **0 promise violations**, **₹1.73 per rescued shipment**!

---

## 13:00 – 16:00 | 5. Safety & Evaluation Hooks (M6 & Automated Tests)
- **PII Masking (`backend/app/safety.py`):** Phone numbers (`9876543210` → `[PHONE]`), emails, and street addresses are masked *before* LLM calls and audit log writes. Stored in SQLite masked (`******3210`, `K*** S***`).
- **Anti-Promise Guardrail:** Double defense — system prompt rule + regex output validator blocking discount/refund/free delivery promises (with negation awareness so `"cannot offer free delivery"` passes!).
- **STOP Opt-out:** Handled deterministically at priority #1 before any LLM call; stored by phone hash in `opt_outs`.
- **Exact Automated Test Hooks:**
  - `POST /api/eval/conversations` (`{"awb", "tms_api_key"}` → `{"conversation_id", "messages": [{"text"}]}`)
  - `POST /api/eval/conversations/{id}/messages` (`{"text"}` → `{"messages": [{"text"}]}`)
  - Controlled via `ENABLE_EVAL_HOOKS=true`.

---

## 16:00 – 18:00 | 6. Role-Play: Explaining a Wrong Reschedule to Ritu (Ops Head)
*Scenario: Ritu asks, "Why did a courier get sent to a customer on the wrong date/slot?"*

**How to answer calmly, transparently, and like a real FDE:**
1. **Own it immediately & empathize:**
   > "I'm sorry about that missed attempt, Ritu. I completely understand a bad reschedule wastes courier capacity and hurts customer trust—I'll trace this exact AWB right now."
2. **Pull the per-shipment audit timeline (don't guess!):**
   > "Every shipment has a full timeline showing: (a) the exact customer message, (b) what date/slot the agent parsed, (c) the mandatory confirmation turn, (d) the `Idempotency-Key` and TMS write-back response."
3. **Give concrete root-cause buckets & fixes:**
   - **If customer said an ambiguous phrase** (e.g., "kal" near midnight IST or Sunday shift): *"We shifted Sunday to Monday automatically, and we'll make the confirmation message highlight the exact day and date in bold before writing back."*
   - **If the agent misparsed phrasing in Hinglish/Tamil:** *"We'll add that exact phrase to our regression eval set (which currently covers 300 conversations), pause automation for low-confidence parses, and route them to Fatima's ops desk."*
   - **If it was a duplicate reschedule:** *"Our `idempotency_ledger` + TMS `Idempotency-Key` header prevents retries from double-booking. If a second entry came from outside our service (manual desk + bot racing), we'll lock the shipment on human takeover."*
4. **Close with prevention:**
   > "I'll also send a corrective update to the customer right away, log the incident cost, and add this conversation as a permanent test case before tomorrow's run."

---

## 18:00 – 20:00 | 7. What We Would Measure in Week 1 of a Real Rollout
1. **Shadow/Canary Launch:** Start with 1–2 brands (10% of NDR traffic) before scaling to all 2,000 brands.
2. **Week-1 Daily Dashboard:**
   - **Time to first outreach (p50/p95):** Verify < 30 minutes from `attempted_at`.
   - **Delivery & read rate on WhatsApp:** Separate template delivery issues from agent issues.
   - **Customer confirmation rate & correction rate:** Are people confirming our proposed slot/address on the first try, or saying "No"?
   - **Human takeover rate & reasons:** Shows which failure codes/languages still confuse the agent.
   - **TMS write-back reliability:** 5xx rate, 429 throttle events, reconciliation count, and **double-reschedule count (must be 0)**.
   - **Safety audit:** **0** opt-out violations, **0** PII leaks in third-party logs, **0** forbidden promises.
   - **True unit cost per rescued shipment:** Template + session + LLM + voice fallback costs vs. ₹150–₹200 RTO saved.
   - **Early re-attempt delivery rate (Day 2–7):** Leading indicator for the 4-week target (>70% re-attempt success, RTO 31% → <24%).

---

## Quick Q&A Cheat Sheet
- **"Why not just use GPT-4 for every message?"** → Cost, latency, PII risk, and hallucination risk (remember the 10% discount incident!). Deterministic fast-path handles structured NDR intents in milliseconds at **₹1.73/rescued**; optional PII-masked LLM handles edge cases.
- **"What happens on Sunday?"** → `dates.py` checks IST (`UTC+5:30`) and strictly enforces `today..+3 days, no Sunday`, shifting Sunday forward to Monday and telling the customer clearly.
- **"What if the TMS drops the HTTP response after saving?"** → Same `Idempotency-Key` on retry + `GET /v1/shipments/{awb}` reconciliation check before failing. Tested in `test_lost_response_idempotent_write_reconciles_once`.
