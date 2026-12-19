# RecallOps — Content Submission Pack

> **Reminder before publishing:** Never mention the word "hackathon" in your article title, body, hashtags, or social post. Replace `[YOUR_NAME]` and `[YOUR_GITHUB_REPO_URL]` before posting.

---

## 1. Technical Article Draft (Medium / Dev.to / Hashnode / LinkedIn Article)

# My Incident Agent Stopped Suggesting the Fix That Took Down Postgres Using Hindsight

The worst advice an AI can give during a 2 AM outage is textbook advice. When `payments-api` throws a 28% HTTP 502 spike after a deploy and your connection pool hits zero idle connections, a generic LLM almost always tells you to restart pods and scale horizontally. On our stack, scaling `payments-api` horizontally is the exact move that exhausted Postgres `max_connections` in 90 seconds two weeks earlier.

I built **RecallOps**, an incident-response agent backed by persistent [agent memory](https://vectorize.io/what-is-agent-memory), so every resolved post-mortem changes how the next alert gets triaged — including explicit warnings about mitigations that failed in the past.

## What the System Does

RecallOps is a lightweight FastAPI service paired with a side-by-side SRE dashboard. When an alert lands, it runs two triage passes against the exact same payload:

1. **Stateless baseline:** The LLM sees only the incoming alert log. No outage history, no feature-flag context, no on-call owner.
2. **Hindsight-augmented triage:** Before calling the LLM, RecallOps queries [Hindsight](https://github.com/vectorize-io/hindsight) for matching post-mortems, root causes, winning runbooks, and failed fixes.

After the incident closes, the on-call engineer submits a structured post-mortem (root cause, winning fix, failed fix, owner) and stores it directly back into Hindsight so the team never pays twice for the same outage.

## Why Naive RAG Wasn't Enough

Standard vector search treats every log dump as a flat chunk of text. During an incident, you don't want a wall of Slack transcripts — you want structured operational memory organized around three primitives:

- **`retain()`** to extract and store distilled facts, entities, and outcomes from post-mortems.
- **`recall()`** to pull relevant incidents using semantic, keyword, graph, and temporal signals.
- **`reflect()`** to synthesize cross-incident patterns like *"which feature flag keeps causing outages across regions?"*

I followed the [Hindsight documentation](https://hindsight.vectorize.io/) to isolate all incident memory inside a dedicated bank (`recallops-prod-sre`) with a focused mission statement so extraction prioritizes root causes, owners, and failed mitigations over noise.

## How Hindsight Fits Into the Code

In `app/memory.py`, the adapter initializes the bank once and routes every post-mortem through `retain()`:

```python
self.client.create_bank(
    bank_id=self.bank_id,
    name="RecallOps SRE Incident Memory",
    mission=(
        "Remember production incidents, root causes, winning runbook fixes, "
        "service owners, and failed mitigations that must NOT be repeated."
    ),
)

self.client.retain(
    bank_id=self.bank_id,
    content=format_postmortem_text(postmortem),
    context=f"Production post-mortem for {postmortem.get('service', 'unknown')}",
    tags=tags,
)
```

Before triage, `POST /api/triage/compare` in `app/main.py` runs both paths against the same alert so engineers can audit why the agent made its recommendation:

```python
stateless = await llm.generate_triage(
    alert=req.alert,
    service=req.service,
    region=req.region,
    memories=[],
    use_memory=False,
)

recalled = memory.recall(
    query=f"{req.service} {req.region} {req.alert}",
    service=req.service,
    region=req.region,
    top_k=3,
)
with_memory = await llm.generate_triage(
    alert=req.alert,
    service=req.service,
    region=req.region,
    memories=recalled,
    use_memory=True,
)
```

## Before vs. After on a Real Failure Pattern

Take a recurring alert: `payments-api` spiking to 28.4% HTTP 502s in `ap-south-1`, with `HikariPool-1` reporting `Active=50, Idle=0, Waiting=184` right after deploy `v2.14.2`.

- **Without memory:** Check logs, inspect CPU/memory, consider scaling pods horizontally, and check PagerDuty for whoever is on call. Estimated MTTR: ~48 minutes.
- **With Hindsight:** Matches `INC-2411` and `INC-2449`. Points straight to feature flag `FF_BATCH_REFUND` holding Postgres connections open during Stripe webhook retries. Surfaces the exact toggle + `pg_terminate_backend` command, pages `Priya Nair (#payments-oncall)`, and flashes a red warning: **DO NOT scale pods horizontally first.** Estimated MTTR: ~4 minutes.

Better yet, when an unseen alert arrives — a `shipping-webhooks` TLS handshake timeout against `carrier-x.in` — the agent honestly reports zero matches instead of hallucinating a runbook. Once you save the post-mortem via **Resolve & Learn**, re-running the exact same alert immediately recalls the `WEBHOOK_TLS_POLICY=TLSv1.3` fix and warns against bumping HTTP timeouts to 30 seconds.

`[INSERT SCREENSHOT 1: Side-by-side Stateless vs. Hindsight triage card]`
`[INSERT SCREENSHOT 2: Live Hindsight trace log showing retain / recall / reflect]`

## Lessons Learned

1. **Store failed fixes as loudly as winning fixes.** On-call teams rarely repeat a root cause on purpose — they repeat a tempting *mitigation* that looks safe under pressure. Modeling `failed_fix` as a first-class field in every `retain()` call changed the practical value of the agent more than any prompt tweak.
2. **Distill before calling `retain()`.** Raw alert dumps bury the actual cause under timestamps and JSON noise. Formatting each post-mortem into a crisp 6-line summary kept recall sharp and predictable.
3. **Tag by service and region early.** Passing `service:<name>` tags during both `retain()` and `recall()` prevents a Redis issue in one stack from polluting a Postgres outage in another.
4. **Always build an honest zero-match path.** An incident agent that admits *"I've never seen this signature before"* earns far more trust than one that stretches an unrelated runbook to fit.

If you're building operational AI agents, stop relying on longer system prompts and give your agent real memory. Check out RecallOps on GitHub and explore [Hindsight](https://github.com/vectorize-io/hindsight) to wire `retain`, `recall`, and `reflect` into your own workflows.

---

**Reddit Share Checklist:** Post the published URL as a Link post to one of:
- `https://reddit.com/r/llmdevs`
- `https://reddit.com/r/sideproject`
- `https://reddit.com/r/aiagents`
- `https://reddit.com/r/aimemory`

---

## 2. LinkedIn Post (Under 800 Characters, Karpathy-Style)

Most AI incident agents fail at 2 AM for a simple reason: they have amnesia.

I built RecallOps to fix that. Every resolved outage gets stored with Hindsight agent memory so the next alert gets real team context instead of textbook fluff.

3 lessons from wiring retain / recall / reflect into SRE triage:

1. Before memory: alert hits -> LLM says "scale pods horizontally."
2. After Hindsight: recalls INC-2411 -> warns DO NOT scale pods (saturated Postgres in 90s), prints the exact flag rollback, pages the right owner.
3. Save failed fixes as loudly as winning fixes. Most repeat outages come from tempting bad mitigations.

Code: [YOUR_GITHUB_REPO_URL]
Built with @Code.in and Hindsight.

#AIAgents #AI #Hindsight #AgentMemory #AIMemory #LLM

### First Comment to Add Immediately After Posting
> Here's the full technical write-up: [YOUR_PUBLISHED_ARTICLE_URL]
>
> And here's Hindsight if you want to try it: https://github.com/vectorize-io/hindsight

---

## 3. 3-Minute YouTube Demo Script

**0:00 – 0:30 | Quick Intro**
- *Screen:* RecallOps dashboard (`http://localhost:8000`) open on **Payments 502 (Repeat)**.
- *Narration:* "Hi, I'm [YOUR_NAME], and I built RecallOps — an incident-response agent that actually learns from past outages using Hindsight. Instead of giving generic checklists when production breaks, it remembers root causes, owners, and even fixes that failed before."

**0:30 – 1:00 | The Problem (Without Memory)**
- *Screen:* Click **Compare: Stateless vs. Hindsight Memory** and point to the **left card (Before)**.
- *Narration:* "Here's a realistic `payments-api` 502 spike with HikariCP pool exhaustion. A stateless agent has no team history, so it gives textbook advice: check logs, restart pods, maybe scale horizontally. Sounds reasonable — except scaling pods actually made this exact outage worse last time."

**1:00 – 2:30 | Live Demo (Recall → Retain → Reflect)**
- *Screen:* Point to the **right card (After — RecallOps)** and the **Live Trace** panel on the bottom right.
- *Narration:* "On the right, RecallOps runs Hindsight `recall()` before triage. It pulls `INC-2411` and `INC-2449`, flags `FF_BATCH_REFUND`, prints the exact rollback and Postgres command, pages Priya Nair, and flashes a red warning: do NOT scale pods first."
- *Screen:* Click **Shipping Timeout (Unseen)** → **Compare**.
- *Narration:* "Now let's test live learning with an unseen alert on `shipping-webhooks`. Right now, Hindsight honestly reports zero matches."
- *Screen:* Click **Save Post-Mortem to Hindsight Memory** (`retain`), wait for the green toast, then click **Compare** again.
- *Narration:* "I just saved the TLS 1.3 fix and the failed 30-second timeout warning with `retain()`. Re-running the exact same alert immediately recalls our new fix — no redeploy, no prompt editing."
- *Screen:* Click **Reflect Patterns** in the header.
- *Narration:* "And `reflect()` synthesizes recurring failure patterns and MTTR across the entire memory bank."

**2:30 – 3:00 | One Key Takeaway**
- *Screen:* Briefly show `app/memory.py` (`retain` / `recall` / `reflect`).
- *Narration:* "My biggest surprise was how valuable it is to remember *failed* fixes alongside winning ones. Under pressure, teams repeat bad mitigations more often than bad bugs. Giving an agent Hindsight turns every post-mortem into real institutional memory."

---

## 4. 5 YouTube Title Options
1. Why My Incident Agent Warns Me NOT to Scale Pods (Hindsight Demo)
2. I Gave an SRE Agent Persistent Memory — Watch It Learn Live
3. Stateless AI vs. Hindsight Memory on a 2 AM Production Outage
4. How I Built RecallOps: An AI Agent That Learns From Every Outage
5. Stop Building Amnesiac AI Agents (Real `retain`/`recall`/`reflect` Demo)

## 5. 16:9 YouTube Thumbnail Prompt (for Nano Banana)
> Create a bold, high-contrast 16:9 YouTube thumbnail for a developer tech video. Dark midnight navy background with subtle glowing terminal grid. On the left, a red warning badge reading "DON'T SCALE PODS" with a downward spike chart. On the right, a crisp glowing cyan/green card reading "4 MIN FIX" with a brain/memory circuit icon connecting incident cards. Bold clean sans-serif headline across the top: "AI THAT REMEMBERS". High clarity, dramatic tech lighting, no clutter.
