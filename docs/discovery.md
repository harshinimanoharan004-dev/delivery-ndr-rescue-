# Discovery Note — Dellivery NDR Rescue Pilot

**Author:** Forward Deployed Engineer (5-Day Placement)  
**Stakeholders:** Ritu Malhotra (Head of Last-Mile Ops), Karan (TMS Engineering), Fatima (NDR Desk Lead, Gurugram)  
**Status:** Pilot Scope Locked (v1.1)

---

## 1. Problem & Business Context
Dellivery ships for **2,000 D2C brands**. Roughly **18% of COD orders** fail on their first delivery attempt (Non-Delivery Report / NDR). Every NDR that converts to Return-to-Origin (RTO) costs the brand **₹150–₹200** in two-way freight, driving brand churn.

Analysis of the **2,000 pilot NDR events** across 10 brands (`The Souled Store`, `Bombay Shaving Co`, `boAt`, `Lenskart Lite`, `Sugar Cosmetics`, `Snitch`, `Wakefit`, `Bewakoof`, `Plum`, `Mamaearth`):

| Reason Code | Count | Share | Primary Rescue Action |
|---|---:|---:|---|
| `CUSTOMER_NOT_REACHABLE` | 757 | 37.9% | Re-attempt slot (today–+3d IST, no Sunday) |
| `ADDRESS_ISSUE` | 462 | 23.1% | Collect line1 + landmark + verified pincode |
| `FUTURE_DELIVERY_REQUESTED` | 270 | 13.5% | Confirm future slot (today–+3d IST, no Sunday) |
| `CUSTOMER_REFUSED` | 266 | 13.3% | Confirm intent once; RTO if insisted (no pushback) |
| `COD_NOT_READY` | 245 | 12.3% | Switch COD → prepaid (TMS sends payment link) |

*Language profile:* `hi` (675 / 33.8%), unknown/`null` (613 / 30.7%), `en` (452 / 22.6%), `ta` (260 / 13.0%). Note that `hi` often arrives in **Roman Hinglish** (urban north) or **Devanagari** (UP/Bihar), and `ta` in **Tamil script**. Nearly half (49.3%) are `attempt_no=1` and 50.8% are `attempt_no=2` — timing is critical before auto-RTO triggers.

---

## 2. Users & Today's Process

| User | Need | Pain Today |
|---|---|---|
| **End Customer** | Quick way to reschedule, fix address, or pay online in their own language | Missed calls from unknown numbers; language mismatch; repeated pings |
| **NDR Desk Agent (40-person team, Gurugram)** | Focus only on ambiguous, angry, or non-responsive orders | Calling every NDR manually from spreadsheets; reaches only **~35%** of customers, often *after* courier marks RTO |
| **Ops Head (Ritu)** | Lower RTO, no courier penalties, clear unit economics | No real-time visibility, no rescue-rate tracking, past incidents of double-reschedules and unauthorized 10% discount promises |
| **TMS Engineer (Karan)** | Safe integration that respects legacy constraints | Rate limit **30 req/min/key**, random 5xx, dropped webhooks, duplicate writes when `Idempotency-Key` is missing |
| **Legal & Brand Partners** | Zero PII leaks, immediate STOP compliance, zero unauthorized promises | Manual calls lacked enforced audit trails and strict promise guardrails |

**Today's flow:** First attempt fails → CSV/spreadsheet pulled → 40 agents dial manually → ~35% contact rate → outcomes typed back late → double-bookings/late updates trigger courier penalties & avoidable RTOs.

---

## 3. Target Workflow & Architecture
`TMS Polling (+ optional webhook)` → `SQLite State & Audit Log` → `PII-Masked Multilingual Orchestrator (Brand Config + Guardrails)` → `WhatsApp-style Web Chat` → `Pincode Check & Idempotent TMS Write-Back` → `Ops Console (Live List, Human Takeover, Timeline, Metrics)`.

We **poll** the TMS (`GET /v1/ndr?status=open&per_page=50`) even though webhooks exist, because Karan confirmed webhooks drop events.

---

## 4. Success Metrics (4-Week Pilot Targets)

| Metric | Baseline | 4-Week Target | How Measured |
|---|---|---|---|
| **RTO Rate (pilot brands)** | 31% | **< 24%** | Closed shipments returning to origin / total shipped |
| **First Outreach SLA** | Hours (manual) | **< 30 min** | `first_message_at - attempted_at` |
| **Contact Rate** | 35% | **> 75%** | Reached NDRs with customer response / total NDRs |
| **Re-attempt Success** | Unmeasured | **> 70%** | Rescheduled NDRs delivered on next attempt |
| **Median Time to Resolve** | > 4 hrs | **< 2 hrs** | `resolved_at - first_message_at` (p50) |
| **Cost per Rescued Shipment** | High (40 FTEs) | **< ₹10** | (Messaging + LLM + fallback voice cost) / rescued orders |
| **Double-Reschedule / Opt-out Violation** | > 0 | **0** | Audit ledger + TMS timeline checks |

---

## 5. Pilot Scope vs. Non-Scope

**In Scope (5-day build):**
- Resilient TMS client: token-bucket rate limiter (≤28 req/min buffer under 30 rpm limit), exponential backoff retries on 5xx/429, pagination, pincode serviceability check, and idempotent write-backs (`Idempotency-Key` + local ledger + pre-retry reconciliation).
- Multilingual agent (`en`, `hinglish`, `hi` Devanagari, `ta` Tamil script) with reason-specific openers, explicit customer confirmation before every write-back, max 1 reminder on no-reply then handoff to ops, polite close on abuse.
- Safety guardrails: PII masking (phones, street addresses, names) in LLM prompts/logs; strict anti-promise policy (zero refunds/discounts/free delivery); immediate `STOP` → `/opt-out`.
- Ops console: live filterable queue, full per-shipment timeline, human takeover/resume, metrics dashboard, per-brand config (tone, allowed actions, languages).
- Eval hooks (`/api/eval/conversations`) + 300-conversation eval harness reporting outcome accuracy and ₹/rescued shipment.
- Bonus: Pincode validation, native Hindi/Tamil script replies, and simulated outbound voice-call fallback trigger for non-responders.

**Explicitly Out of Scope (Non-Scope for Pilot):**
- Real WhatsApp Business / Meta template approval & billing setup (web chat mimics WhatsApp UX; channel adapter keeps swap trivial).
- Real payment gateway / UPI collection (TMS owns generating and sending the prepaid payment link).
- Live PSTN/telephony carrier integration for outbound voice calls (only simulated fallback trigger/log in pilot).
- Historical ERP/WMS reconciliation, refund execution, or courier route-level dispatch changes.
- Automated handling of damaged-in-transit / fraud-claim investigations (routed directly to ops desk).

---

## 6. Key Risks & Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| **Lost HTTP response on write-back (succeeded server-side)** | Double-booking courier, penalties | Stable deterministic `Idempotency-Key` per `(awb, action, canonical_payload)` + local write ledger + `GET /v1/shipments/{awb}` timeline reconciliation before surfacing error |
| **TMS 5xx storms & 30 rpm cap** | Backlog, missed SLA | Serialized token-bucket limiter (28 rpm ceiling) + exponential backoff with jitter + `Retry-After` honoring |
| **PII leakage to third-party LLM / logs** | Legal/compliance breach | Regex + entity masker replaces phones/addresses/names with placeholders (`[PHONE]`, `[ADDRESS]`) *before* LLM calls and log writes |
| **Unauthorized discount/refund promise** | Brand bills Dellivery | System prompt ban + deterministic output validator blocking promise phrases + safe fallback response |
| **Wrong reschedule (bad date/Sunday/hallucinated slot)** | Failed attempt, angry customer | Server-side IST validator (today..+3d, no Sunday) + mandatory two-step customer confirmation before write-back |
| **Unserviceable pincode accepted** | Courier drop failure | Always call `GET /v1/pincodes/{pincode}` before `POST /address`; reject invalid/5-digit/unserviceable pincodes and re-ask |
| **Abusive customer or `STOP` ignored** | Brand harm / legal violation | `STOP` handled deterministically before LLM (opt-out API + permanent local block); abuse closes politely with zero write-back |
| **Low-trust Hinglish/Tamil misparsing** | Wrong action / wasted cost | Deterministic multilingual rule parser + optional LLM fallback + human-in-the-loop takeover on low confidence |
