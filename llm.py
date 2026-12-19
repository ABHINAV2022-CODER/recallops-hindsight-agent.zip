"""
OpenAI-compatible LLM wrapper for RecallOps.

Supports Groq (`openai/gpt-oss-120b` or `qwen/qwen3-32b`), OpenAI, or any
compatible endpoint via LLM_BASE_URL / LLM_API_KEY / LLM_MODEL.
Falls back cleanly to a structured demo synthesizer if LLM_API_KEY is unset.
"""

from __future__ import annotations

import os
from typing import Any

import httpx


class TriageLLM:
    """Generates stateless vs. memory-augmented incident triage plans."""

    def __init__(self) -> None:
        self.base_url = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
        self.api_key = os.getenv("LLM_API_KEY", "").strip()
        self.model = os.getenv("LLM_MODEL", "openai/gpt-oss-120b").strip()

    @property
    def is_live(self) -> bool:
        return bool(self.api_key)

    def get_status(self) -> dict[str, Any]:
        return {
            "mode": "llm-live" if self.is_live else "demo-synthesizer",
            "model": self.model if self.is_live else "deterministic-offline",
            "base_url": self.base_url,
        }

    async def generate_triage(
        self,
        alert: str,
        service: str,
        region: str,
        memories: list[dict[str, Any]],
        use_memory: bool,
    ) -> dict[str, Any]:
        if self.is_live:
            try:
                return await self._call_llm(alert, service, region, memories, use_memory)
            except Exception as exc:
                fallback = self._synthesize_offline(alert, service, region, memories, use_memory)
                fallback["note"] = f"LLM API unavailable ({exc}); used offline synthesizer."
                return fallback
        return self._synthesize_offline(alert, service, region, memories, use_memory)

    async def _call_llm(
        self,
        alert: str,
        service: str,
        region: str,
        memories: list[dict[str, Any]],
        use_memory: bool,
    ) -> dict[str, Any]:
        if use_memory and memories:
            mem_block = "\n\n".join(
                f"--- Past Memory {i + 1} ---\n{m.get('text', m.get('root_cause', ''))}"
                for i, m in enumerate(memories)
            )
            system_prompt = (
                "You are RecallOps, a senior SRE incident commander WITH persistent team memory "
                "from Hindsight. Use the recalled post-mortems strictly. Cite exact incident IDs, "
                "state the likely root cause, give the exact winning fix command, explicitly warn "
                "against any FAILED fix tried in the past, and name the on-call owner to page. "
                "Be concise and direct."
            )
            user_prompt = (
                f"INCOMING ALERT ({service} / {region}):\n{alert}\n\n"
                f"RECALLED HINDSIGHT MEMORIES:\n{mem_block}\n\n"
                "Respond in JSON with keys: headline, root_cause, immediate_action, "
                "avoid_warning, owner_to_page, confidence, estimated_mttr_min."
            )
        else:
            system_prompt = (
                "You are a generic stateless SRE assistant with NO access to past incidents, "
                "post-mortems, team owners, or feature flags. Give standard textbook advice only."
            )
            user_prompt = (
                f"INCOMING ALERT ({service} / {region}):\n{alert}\n\n"
                "Respond in JSON with keys: headline, root_cause, immediate_action, "
                "avoid_warning, owner_to_page, confidence, estimated_mttr_min."
            )

        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": 0.2,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            raw = data["choices"][0]["message"]["content"]

        # Parse JSON safely if the model returned fenced JSON
        import json
        import re

        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if match:
            parsed = json.loads(match.group(0))
            parsed["engine"] = f"live:{self.model}"
            return parsed

        return {
            "headline": "Triage generated",
            "root_cause": raw[:400],
            "immediate_action": "Review model output above.",
            "avoid_warning": "None specified.",
            "owner_to_page": "Unassigned" if not use_memory else "See recalled post-mortem",
            "confidence": "Medium",
            "estimated_mttr_min": 45 if not use_memory else 8,
            "engine": f"live:{self.model}",
        }

    def _synthesize_offline(
        self,
        alert: str,
        service: str,
        region: str,
        memories: list[dict[str, Any]],
        use_memory: bool,
    ) -> dict[str, Any]:
        """Deterministic fallback so every demo scenario works out-of-the-box."""
        if not use_memory:
            return {
                "headline": f"Generic checklist for {service} ({region})",
                "root_cause": (
                    "Unknown — could be increased traffic, recent code regression, "
                    "network latency, or downstream dependency failure."
                ),
                "immediate_action": (
                    "1. Check recent deployment logs and dashboards.\n"
                    "2. Inspect CPU/memory utilization and restart unhealthy pods.\n"
                    "3. Consider scaling horizontally if load looks elevated.\n"
                    "4. Escalate to the primary on-call rotation if error rate persists."
                ),
                "avoid_warning": "No historical failure warnings available (stateless agent).",
                "owner_to_page": "Check PagerDuty schedule (no service owner memory)",
                "confidence": "Low (generic)",
                "estimated_mttr_min": 48,
                "engine": "demo-synthesizer",
            }

        if not memories:
            return {
                "headline": f"No matching post-mortem yet for {service}",
                "root_cause": (
                    "Hindsight searched past incidents and found zero matches for this signature. "
                    "This looks like a brand-new failure mode."
                ),
                "immediate_action": (
                    "Investigate manually, then save the resolution in 'Resolve & Learn' below. "
                    "The next time this alert fires, RecallOps will recall your exact fix."
                ),
                "avoid_warning": "No prior failed mitigations recorded for this service yet.",
                "owner_to_page": "Primary on-call",
                "confidence": "Low (first occurrence)",
                "estimated_mttr_min": 35,
                "engine": "demo-synthesizer",
            }

        top = memories[0]
        all_ids = ", ".join(m.get("incident_id", "MEM") for m in memories)
        return {
            "headline": f"Match found: {top.get('incident_id', 'Past Incident')} ({top.get('title', service)})",
            "root_cause": top.get("root_cause", top.get("text", "")),
            "immediate_action": top.get("winning_fix", "Apply runbook from recalled incident."),
            "avoid_warning": top.get("failed_fix", "No failed mitigations recorded."),
            "owner_to_page": top.get("owner", "See recalled post-mortem"),
            "confidence": f"High (matched {all_ids})",
            "estimated_mttr_min": top.get("mttr_minutes", 6),
            "engine": "demo-synthesizer",
            "matched_ids": [m.get("incident_id") for m in memories],
        }
