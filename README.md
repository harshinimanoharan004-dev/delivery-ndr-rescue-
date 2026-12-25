# Dellivery NDR Rescue — Multilingual AI Agent & Ops Console

An end-to-end **Forward Deployed Engineer (FDE)** solution that rescues failed Cash-on-Delivery (COD) shipments via a WhatsApp-style multilingual chat agent (**English, Hinglish, Hindi Devanagari, and Tamil script**), writes outcomes back to Dellivery's flaky TMS API **safely and idempotently**, and equips the ops desk with a live takeover console.

---

## Architecture

```text
Mock TMS API (30 rpm, random 5xx, paginated, lost-response writes)
        │  Polling (+ optional webhook) via token-bucket TMSClient
        ▼
FastAPI Orchestrator + SQLite Audit Ledger
  ├─ Safety Layer (PII masker, anti-promise validator, STOP opt-out)
  ├─ Per-Brand Config (tone, allowed actions, languages)
  ├─ Multilingual Agent (EN / Hinglish / HI / TA + IST date & pincode checks)
  └─ Idempotent Write-Back (Idempotency-Key + local ledger + timeline reconciliation)
        │
        ▼
React + Vite + Tailwind UI
  ├─ WhatsApp-style Customer Chat (with quick test replies)
  ├─ Live Ops Console (filters, human takeover, 1-reminder cap, voice fallback, KPIs)
  ├─ Brand Config Editor (G2)
  └─ 300-Conversation Eval Report Dashboard (G1)
```

---

## Requirements Checklist

| Req | Deliverable | Status |
|---|---|---|
| **M1** | Discovery note (`docs/discovery.md`, max 2 pages) | ✅ |
| **M2** | Resilient TMS client (28 rpm rate limiter, 5xx/429 backoff, pagination, `Idempotency-Key` + lost-response reconciliation) | ✅ |
| **M3** | Multilingual agent (reason-specific openers, EN/Hinglish/HI/TA, structured confirmation, 1 reminder max, polite abuse close) | ✅ |
| **M4** | Idempotent TMS write-back + full per-shipment timeline | ✅ |
| **M5** | Ops console (filters, chat view, human takeover, metrics: contacted, resolved, rescued %, median TTR, ₹/rescued) | ✅ |
| **M6** | Safety (PII masking in LLM prompts/logs, zero refund/discount promises, immediate `STOP` → `/opt-out`) | ✅ |
| **G1** | 300-conversation eval harness (`backend/eval_harness.py`) + ₹ cost per rescued shipment | ✅ |
| **G2** | Per-brand config (tone, allowed actions, languages) | ✅ |
| **Bonus** | Pincode serviceability check, Hindi & Tamil native script replies, simulated outbound voice fallback | ✅ |

---

## Automated Evaluation Hooks

Enabled via `ENABLE_EVAL_HOOKS=true` (default in `.env.example` and `Dockerfile`):

- **`POST /api/eval/conversations`**  
  Request: `{"awb": "...", "tms_api_key": "..."}`  
  Response: `{"conversation_id": "...", "messages": [{"text": "..."}]}`

- **`POST /api/eval/conversations/{id}/messages`**  
  Request: `{"text": "..."}`  
  Response: `{"messages": [{"text": "..."}]}` *(waits until TMS write-back completes)*

---

## Quick Start (Local)

### 1. Backend
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate  |  Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --port 8000
```

### 2. Run Tests & 300-Conversation Eval Harness
```bash
cd backend
pytest -v
python eval_harness.py
```

### 3. Frontend
```bash
cd frontend
npm install
npm run dev
# Opens at http://localhost:5173 (proxies /api -> localhost:8000)
```

Click **Seed Pilot NDRs** in the top bar to load sample shipments instantly, or **Poll Live TMS** to pull live NDRs from your sandbox key!

---

## Production Deploy (Single Container — Render / Railway / Fly)

```bash
docker build -t dellivery-ndr-rescue .
docker run -p 8000:8000 -e ENABLE_EVAL_HOOKS=true dellivery-ndr-rescue
```

FastAPI automatically serves the compiled React UI from `frontend/dist` alongside `/api/*`.

---

## Key Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `TMS_BASE_URL` | `https://d2fx6o52qv8n2b.cloudfront.net` | Mock TMS endpoint |
| `TMS_API_KEY` | `""` | Optional default key for background polling |
| `TMS_RATE_LIMIT_PER_MIN` | `28` | Token-bucket cap below TMS 30 rpm limit |
| `ENABLE_EVAL_HOOKS` | `true` | Enables `/api/eval/conversations*` |
| `LLM_PROVIDER` | `none` | `none` (fast deterministic), `openai`, or `gemini` |
| `OPENAI_API_KEY` / `GEMINI_API_KEY` | `""` | Optional PII-masked fallback classifier |
