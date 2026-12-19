"""FastAPI backend for RecallOps — Incident Response Agent powered by Hindsight."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.llm import TriageLLM
from app.memory import HindsightMemoryStore
from app.seed_data import DEMO_SCENARIOS

# Load .env before initializing clients
load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(title="RecallOps — Hindsight Incident Response Agent", version="1.0.0")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

memory = HindsightMemoryStore()
llm = TriageLLM()

# Auto-seed once if the store is empty so the first demo works immediately
if not memory.list_memories():
    memory.seed_defaults()


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------
class TriageRequest(BaseModel):
    alert: str = Field(..., min_length=5)
    service: str = "payments-api"
    region: str = "ap-south-1"
    severity: str = "SEV-1"


class RetainRequest(BaseModel):
    incident_id: str | None = None
    title: str = Field(..., min_length=3)
    service: str = Field(..., min_length=2)
    region: str = "ap-south-1"
    severity: str = "SEV-2"
    owner: str = "On-Call SRE"
    mttr_minutes: int = 8
    root_cause: str = Field(..., min_length=5)
    winning_fix: str = Field(..., min_length=5)
    failed_fix: str = ""
    tags: list[str] = Field(default_factory=list)


class ReflectRequest(BaseModel):
    query: str = "What are our recurring incident patterns and failed mitigations to avoid?"


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/status")
async def get_status() -> dict[str, Any]:
    return {
        "hindsight": memory.get_status(),
        "llm": llm.get_status(),
    }


@app.get("/api/scenarios")
async def get_scenarios() -> dict[str, Any]:
    return {"scenarios": DEMO_SCENARIOS}


@app.get("/api/memories")
async def get_memories() -> dict[str, Any]:
    return {"memories": memory.list_memories(), "trace": memory.trace[:15]}


@app.post("/api/seed")
async def seed_memories() -> dict[str, Any]:
    result = memory.seed_defaults()
    result["trace"] = memory.trace[:15]
    return result


@app.post("/api/reset")
async def reset_memories() -> dict[str, Any]:
    return memory.reset_local()


@app.post("/api/triage/compare")
async def compare_triage(req: TriageRequest) -> dict[str, Any]:
    """Run Stateless (no memory) vs. Hindsight-powered triage side-by-side."""
    # 1. Stateless baseline — zero prior outage context
    stateless = await llm.generate_triage(
        alert=req.alert,
        service=req.service,
        region=req.region,
        memories=[],
        use_memory=False,
    )

    # 2. Hindsight-augmented — recall matching post-mortems & failed fixes first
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

    return {
        "stateless": stateless,
        "with_memory": with_memory,
        "recalled_memories": recalled,
        "trace": memory.trace[:12],
        "memory_count": len(memory.list_memories()),
    }


@app.post("/api/retain")
async def retain_postmortem(req: RetainRequest) -> dict[str, Any]:
    """Persist a resolved incident post-mortem into Hindsight memory."""
    inc_id = req.incident_id or f"INC-{int(datetime.now(timezone.utc).timestamp()) % 10000:04d}"
    record = {
        "incident_id": inc_id,
        "title": req.title,
        "service": req.service.strip(),
        "region": req.region.strip(),
        "severity": req.severity.strip(),
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "owner": req.owner.strip(),
        "mttr_minutes": req.mttr_minutes,
        "root_cause": req.root_cause.strip(),
        "winning_fix": req.winning_fix.strip(),
        "failed_fix": req.failed_fix.strip(),
        "tags": req.tags,
    }
    stored = memory.retain(record)
    return {
        "status": "retained",
        "memory": stored,
        "memory_count": len(memory.list_memories()),
        "trace": memory.trace[:12],
    }


@app.post("/api/reflect")
async def reflect_patterns(req: ReflectRequest) -> dict[str, Any]:
    """Ask Hindsight to synthesize cross-incident patterns and failure warnings."""
    result = memory.reflect(req.query)
    result["trace"] = memory.trace[:12]
    return result
