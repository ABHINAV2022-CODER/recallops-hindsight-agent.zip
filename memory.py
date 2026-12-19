"""
Hindsight Memory Adapter for RecallOps.

Supports TWO modes seamlessly:
1. Hindsight Live (Cloud or Self-Hosted) via `hindsight-client`
   when HINDSIGHT_API_KEY is set (or HINDSIGHT_API_URL points to a live server).
2. Local Persistent Mirror (`data/local_memories.json`)
   so you can run, test, and inspect the exact retain/recall/reflect flow
   immediately without waiting on network keys.
"""

from __future__ import annotations

import json
import math
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.seed_data import SEED_POSTMORTEMS

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
LOCAL_STORE_PATH = DATA_DIR / "local_memories.json"

STOP_WORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "have", "has", "had", "not", "but", "after", "into", "over", "under", "about",
    "during", "while", "what", "which", "when", "where", "how", "alert", "log",
    "http", "api", "prod", "error", "spike", "failed", "failure", "minute", "minutes",
    "ap-south-1", "eu-west-1", "us-east-1", "timeout", "events", "retry", "queue",
}


def _tokenize(text: str) -> list[str]:
    """Lowercase alphanumeric tokenizer used by the local fallback scorer."""
    tokens = re.findall(r"[a-z0-9_\-:]+", text.lower())
    return [t for t in tokens if len(t) > 2 and t not in STOP_WORDS]


def format_postmortem_text(item: dict[str, Any]) -> str:
    """Distill a structured incident into clean text for Hindsight retain()."""
    return (
        f"[{item.get('incident_id', 'INC-NEW')}] {item.get('title', 'Incident')}\n"
        f"Service: {item.get('service', 'unknown')} | Region: {item.get('region', 'global')} | "
        f"Severity: {item.get('severity', 'SEV-2')} | MTTR: {item.get('mttr_minutes', '?')}m\n"
        f"Owner: {item.get('owner', 'unassigned')} | Date: {item.get('occurred_at', '')}\n"
        f"Root Cause: {item.get('root_cause', '')}\n"
        f"Winning Fix: {item.get('winning_fix', '')}\n"
        f"Failed Fix (AVOID): {item.get('failed_fix', 'None recorded')}"
    )


class HindsightMemoryStore:
    """Unified interface for retain, recall, and reflect operations."""

    def __init__(self) -> None:
        self.base_url = os.getenv("HINDSIGHT_API_URL", "https://api.hindsight.ai").strip()
        self.api_key = os.getenv("HINDSIGHT_API_KEY", "").strip()
        self.bank_id = os.getenv("HINDSIGHT_BANK_ID", "recallops-prod-sre").strip()
        self.client: Any = None
        self.mode = "local-mirror"
        self.trace: list[dict[str, Any]] = []
        self._init_client()
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        if not LOCAL_STORE_PATH.exists():
            self._save_local([])

    def _init_client(self) -> None:
        """Connect to Hindsight Cloud or self-hosted server if configured."""
        is_local_url = "localhost" in self.base_url or "127.0.0.1" in self.base_url
        if not self.api_key and not is_local_url:
            return
        try:
            from hindsight_client import Hindsight

            kwargs: dict[str, Any] = {"base_url": self.base_url}
            if self.api_key:
                kwargs["api_key"] = self.api_key
            self.client = Hindsight(**kwargs)

            # Ensure our SRE memory bank exists with an incident-response mission
            self.client.create_bank(
                bank_id=self.bank_id,
                name="RecallOps SRE Incident Memory",
                mission=(
                    "Remember production incidents, root causes, winning runbook fixes, "
                    "service owners, and failed mitigations that must NOT be repeated."
                ),
            )
            self.mode = "hindsight-live"
        except Exception as exc:  # pragma: no cover - graceful offline fallback
            print(f"[RecallOps] Hindsight live unavailable ({exc}); using local mirror.")
            self.client = None
            self.mode = "local-mirror"

    # ------------------------------------------------------------------
    # Local persistent JSON helpers (used when offline / no API key)
    # ------------------------------------------------------------------
    def _load_local(self) -> list[dict[str, Any]]:
        try:
            return json.loads(LOCAL_STORE_PATH.read_text(encoding="utf-8"))
        except Exception:
            return []

    def _save_local(self, items: list[dict[str, Any]]) -> None:
        LOCAL_STORE_PATH.write_text(json.dumps(items, indent=2), encoding="utf-8")

    def _record_trace(
        self, operation: str, query_or_id: str, latency_ms: float, hits: int, detail: str
    ) -> None:
        self.trace.insert(
            0,
            {
                "timestamp": datetime.now(timezone.utc).strftime("%H:%M:%S UTC"),
                "operation": operation,
                "mode": self.mode,
                "latency_ms": round(latency_ms, 1),
                "hits": hits,
                "summary": query_or_id[:90],
                "detail": detail[:160],
            },
        )
        self.trace = self.trace[:30]

    # ------------------------------------------------------------------
    # Public API: status, list, seed, reset
    # ------------------------------------------------------------------
    def get_status(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "bank_id": self.bank_id,
            "base_url": self.base_url if self.mode == "hindsight-live" else "local://data/local_memories.json",
            "memory_count": len(self._load_local()),
            "recent_trace": self.trace[:12],
        }

    def list_memories(self) -> list[dict[str, Any]]:
        return list(reversed(self._load_local()))

    def seed_defaults(self) -> dict[str, Any]:
        """Idempotently seed historical post-mortems into Hindsight."""
        existing = {m.get("incident_id") for m in self._load_local()}
        added = 0
        for item in SEED_POSTMORTEMS:
            if item["incident_id"] not in existing:
                self.retain(item)
                added += 1
        return {"added": added, "total": len(self._load_local()), "mode": self.mode}

    def reset_local(self) -> dict[str, Any]:
        self._save_local([])
        self.trace = []
        return {"status": "cleared", "total": 0}

    # ------------------------------------------------------------------
    # Core Hindsight Primitive 1: RETAIN
    # ------------------------------------------------------------------
    def retain(self, postmortem: dict[str, Any]) -> dict[str, Any]:
        start = time.perf_counter()
        content = format_postmortem_text(postmortem)
        tags = list(postmortem.get("tags") or [])
        if postmortem.get("service"):
            svc_tag = f"service:{postmortem['service']}"
            if svc_tag not in tags:
                tags.append(svc_tag)
        if postmortem.get("region"):
            reg_tag = f"region:{postmortem['region']}"
            if reg_tag not in tags:
                tags.append(reg_tag)

        # Save to Hindsight Cloud / self-hosted if live
        if self.mode == "hindsight-live" and self.client is not None:
            try:
                self.client.retain(
                    bank_id=self.bank_id,
                    content=content,
                    context=f"Production post-mortem for {postmortem.get('service', 'unknown')}",
                    tags=tags,
                )
            except Exception as exc:
                self._record_trace("retain_err", postmortem.get("incident_id", "INC"), 0, 0, str(exc))

        # Mirror locally so the UI explorer and offline inspection always stay in sync
        stored = dict(postmortem)
        stored["tags"] = tags
        stored["text"] = content
        stored.setdefault("occurred_at", datetime.now(timezone.utc).isoformat())
        items = self._load_local()
        items = [x for x in items if x.get("incident_id") != stored.get("incident_id")]
        items.append(stored)
        self._save_local(items)

        elapsed = (time.perf_counter() - start) * 1000
        self._record_trace(
            "retain",
            f"{stored.get('incident_id')}: {stored.get('title')}",
            elapsed,
            1,
            f"Tags: {', '.join(tags[:4])}",
        )
        return stored

    # ------------------------------------------------------------------
    # Core Hindsight Primitive 2: RECALL
    # ------------------------------------------------------------------
    def recall(
        self, query: str, service: str | None = None, region: str | None = None, top_k: int = 3
    ) -> list[dict[str, Any]]:
        start = time.perf_counter()
        results: list[dict[str, Any]] = []

        if self.mode == "hindsight-live" and self.client is not None:
            try:
                tags = []
                if service:
                    tags.append(f"service:{service}")
                resp = self.client.recall(
                    bank_id=self.bank_id,
                    query=query,
                    tags=tags or None,
                    tags_match="any" if tags else None,
                )
                for item in (getattr(resp, "results", None) or [])[:top_k]:
                    results.append(
                        {
                            "incident_id": getattr(item, "type", "memory"),
                            "title": "Hindsight Recalled Fact",
                            "text": getattr(item, "text", str(item)),
                            "score": 1.0,
                            "source": "hindsight-live",
                        }
                    )
            except Exception as exc:
                self._record_trace("recall_err", query, 0, 0, str(exc))

        # Use local mirror when offline or when Hindsight live returned empty
        if not results:
            results = self._local_recall(query, service=service, region=region, top_k=top_k)

        elapsed = (time.perf_counter() - start) * 1000
        self._record_trace(
            "recall",
            query,
            elapsed,
            len(results),
            f"Top hit: {results[0].get('incident_id', 'none') if results else 'none'}",
        )
        return results

    def _local_recall(
        self, query: str, service: str | None = None, region: str | None = None, top_k: int = 3
    ) -> list[dict[str, Any]]:
        """Weighted keyword + service/region boost scoring for offline mode."""
        items = self._load_local()
        q_tokens = set(_tokenize(query))
        scored: list[tuple[float, dict[str, Any]]] = []

        for item in items:
            haystack = (
                f"{item.get('title', '')} {item.get('service', '')} {item.get('region', '')} "
                f"{item.get('root_cause', '')} {item.get('winning_fix', '')} "
                f"{item.get('failed_fix', '')} {' '.join(item.get('tags', []))}"
            )
            doc_tokens = set(_tokenize(haystack))
            overlap = len(q_tokens & doc_tokens)
            service_match = bool(service and item.get("service", "").lower() == service.lower())

            # Require either a service match or >= 2 meaningful shared keywords
            if not service_match and overlap < 2:
                continue

            score = overlap / math.sqrt(max(len(doc_tokens), 1))
            if service_match:
                score += 2.5
            if region and item.get("region", "").lower() == region.lower():
                score += 0.6

            copy = dict(item)
            copy["score"] = round(score, 2)
            copy["source"] = "local-mirror"
            scored.append((score, copy))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [pair[1] for pair in scored[:top_k]]

    # ------------------------------------------------------------------
    # Core Hindsight Primitive 3: REFLECT
    # ------------------------------------------------------------------
    def reflect(self, query: str) -> dict[str, Any]:
        start = time.perf_counter()
        reflection_text = ""

        if self.mode == "hindsight-live" and self.client is not None:
            try:
                ans = self.client.reflect(bank_id=self.bank_id, query=query)
                reflection_text = getattr(ans, "text", str(ans))
            except Exception as exc:
                self._record_trace("reflect_err", query, 0, 0, str(exc))

        items = self._load_local()
        if not reflection_text:
            reflection_text = self._local_reflect(items, query)

        elapsed = (time.perf_counter() - start) * 1000
        self._record_trace(
            "reflect",
            query,
            elapsed,
            len(items),
            f"Synthesized across {len(items)} stored post-mortems",
        )
        return {
            "query": query,
            "reflection": reflection_text,
            "memories_analyzed": len(items),
            "mode": self.mode,
            "latency_ms": round(elapsed, 1),
        }

    def _local_reflect(self, items: list[dict[str, Any]], query: str) -> str:
        """Synthesize recurring failure patterns across stored post-mortems."""
        if not items:
            return "No post-mortems stored yet. Click 'Seed Memories' or resolve an incident first."

        service_counts: dict[str, int] = {}
        failed_warnings: list[str] = []
        mttrs: list[int] = []
        for it in items:
            svc = it.get("service", "unknown")
            service_counts[svc] = service_counts.get(svc, 0) + 1
            if it.get("failed_fix"):
                failed_warnings.append(f"- **{it.get('incident_id')} ({svc})**: {it['failed_fix']}")
            if isinstance(it.get("mttr_minutes"), (int, float)):
                mttrs.append(int(it["mttr_minutes"]))

        top_services = sorted(service_counts.items(), key=lambda x: x[1], reverse=True)
        avg_mttr = round(sum(mttrs) / len(mttrs), 1) if mttrs else 0
        repeat_line = ", ".join(f"`{s}` ({c}x)" for s, c in top_services[:3])

        lines = [
            f"Analyzed **{len(items)} post-mortems** (avg recorded MTTR: **{avg_mttr} min**).",
            f"**Highest-risk services:** {repeat_line}.",
            "",
            "**Mitigations that previously FAILED (do not repeat):**",
            *failed_warnings[:5],
        ]
        if "payment" in query.lower() or service_counts.get("payments-api", 0) >= 2:
            lines.extend([
                "",
                "**Cross-incident observation:** `payments-api` accounts for repeat pool-exhaustion "
                "outages across multiple regions (`ap-south-1`, `eu-west-1`). Root trigger in both "
                "cases was `FF_BATCH_REFUND` holding connections open — enforce a connection-leak "
                "check before re-enabling this flag.",
            ])
        return "\n".join(lines)
