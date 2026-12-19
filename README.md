# RecallOps

**An Incident Response Agent that learns from every production outage using [Hindsight](https://github.com/vectorize-io/hindsight).**

Stateless AI assistants give generic textbook checklists when production breaks at 2 AM. **RecallOps** connects to Hindsight's persistent agent memory (`retain`, `recall`, `reflect`) so every resolved post-mortem makes the next outage faster to diagnose — including **warnings about fixes that failed before**.

## Why Memory Is the Star

- **Before (Stateless):** Alert arrives for `payments-api` 502 spike → generic advice ("check logs, restart pods, scale horizontally").
- **After (RecallOps + Hindsight):** Recalls `INC-2411` and `INC-2449`, identifies `FF_BATCH_REFUND` as the repeat trigger, gives the exact rollback command, warns *not* to scale pods (it saturated Postgres in 90 seconds last time), and names the on-call owner.
- **Live Learning Loop:** Resolve an unseen alert (`shipping-webhooks` TLS failure) → click **Save Post-Mortem to Hindsight Memory** (`retain`) → re-run the alert immediately to watch it recall your new fix.
- **Pattern Synthesis:** Click **Reflect Patterns** (`reflect`) to summarize recurring failure modes and average MTTR across incidents.

## Quick Start (Runs in 60 Seconds)

```bash
# 1. Create a virtual environment and install dependencies
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 2. Copy environment template
cp .env.example .env

# 3. Run RecallOps
python3 run.py
```

Open **http://localhost:8000** in your browser.

RecallOps works **immediately out-of-the-box** using a local persistent JSON mirror (`data/local_memories.json`) and deterministic triage synthesizer if API keys are blank — ideal for quick dry runs.

## Connecting Live Hindsight Cloud & Groq LLM

Edit `.env`:

```env
# Hindsight Cloud (register at https://ui.hindsight.vectorize.io)
# Add promo code MEMHACK1218 in billing AFTER registering for $50 free credits
HINDSIGHT_API_URL=https://api.hindsight.ai
HINDSIGHT_API_KEY=your_hindsight_api_key
HINDSIGHT_BANK_ID=recallops-prod-sre

# Groq LLM (fast free tier at https://console.groq.com)
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_API_KEY=your_groq_api_key
LLM_MODEL=openai/gpt-oss-120b
```

Restart `python3 run.py`. The header badges will automatically flip to **Hindsight: Live** and **LLM: openai/gpt-oss-120b**.

## How Hindsight Is Used

| Primitive | Where | What It Does |
| :--- | :--- | :--- |
| `create_bank()` | `app/memory.py` | Creates an isolated SRE memory bank with an incident-response mission. |
| `retain()` | `POST /api/retain` | Stores distilled post-mortems (root cause, winning fix, *failed* fix, owner, tags). |
| `recall()` | `POST /api/triage/compare` | Retrieves matching past outages before every triage call. |
| `reflect()` | `POST /api/reflect` | Synthesizes cross-incident patterns and repeat failure warnings. |

## Project Structure

```text
recallops/
├── app/
│   ├── main.py         # FastAPI endpoints (/triage/compare, /retain, /reflect)
│   ├── memory.py       # Hindsight adapter (live client + local mirror fallback)
│   ├── llm.py          # OpenAI-compatible LLM wrapper (Groq / OpenAI / offline)
│   └── seed_data.py    # Realistic historical post-mortems & 4 demo scenarios
├── static/
│   └── index.html      # Dark-mode SRE Mission Control dashboard
├── run.py              # One-command launcher
├── requirements.txt
└── .env.example
```

## 60-Second Live Demo Flow

1. Click **Payments 502 (Repeat)** → **Compare: Stateless vs. Hindsight Memory**. Point out the left card suggesting pod scaling vs. the right card explicitly warning *DO NOT scale pods* because `INC-2411` proved it exhausts Postgres `max_connections`.
2. Click **Shipping Timeout (Unseen)** → **Compare**. Watch Hindsight honestly report zero matching post-mortems.
3. Click **Save Post-Mortem to Hindsight Memory** (`retain`).
4. Re-click **Compare** on **Shipping Timeout (Unseen)** — watch the exact TLS 1.3 fix and failed-timeout warning appear immediately.
5. Click **Reflect Patterns** (`reflect`) in the header to show cross-incident synthesis.
