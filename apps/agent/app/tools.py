"""Server-side tool execution. Every patient read uses the patient ID injected from the session."""

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel

from app import interactions
from app.core_client import CoreClient, ToolError

SOAP_KEYS = ("subjective", "objective", "assessment", "plan")


class NoPatientError(Exception):
    """Model asked for patient data but no patient chart is open."""


@dataclass
class ToolContext:
    core: CoreClient
    patient_id: str | None
    state: dict[str, Any]
    checked: set[str] = field(default_factory=set)  # drugs run through check_drug_interactions
    findings: dict[str, list[dict[str, Any]]] = field(default_factory=dict)  # per checked drug
    _verified: bool = False

    async def patient(self) -> str:
        """Active patient ID, verified once against the Core API (server-side access check)."""
        if not self.patient_id:
            raise NoPatientError("No active patient. Ask the clinician to open a patient chart.")
        if not self._verified:
            await self.core.get(f"/api/patients/{self.patient_id}")  # 404 -> ToolError
            self._verified = True
        return self.patient_id


@dataclass
class ToolOutput:
    content: str  # JSON string returned to the model
    citations: list[dict[str, Any]] = field(default_factory=list)
    deltas: list[list[dict[str, Any]]] = field(
        default_factory=list
    )  # STATE_DELTA patches, in order


def _json(obj: Any) -> str:
    return json.dumps(obj, default=str, ensure_ascii=False)


def _trim(text: str, n: int = 1200) -> str:
    return text if len(text) <= n else text[:n] + "…"


async def run_tool(name: str, args: BaseModel, ctx: ToolContext) -> ToolOutput:
    handler = _HANDLERS[name]
    return await handler(args, ctx)


# ---------------------------------------------------------------- knowledge
async def _search_knowledge(args: Any, ctx: ToolContext) -> ToolOutput:
    hits = await ctx.core.post(
        "/api/knowledge/search",
        {"query": args.query, "category": args.category, "limit": 5, "versions": "latest"},
    )
    cites = [
        {
            "kind": "knowledge",
            "chunk_id": h["chunk_id"],
            "document_id": h["document_id"],
            "title": h["document_title"],
            "category": h["category"],
            "version": h["version"],
            "heading": h["heading"],
            "score": h["score"],
            "semantic_rank": h.get("semantic_rank"),
            "keyword_rank": h.get("keyword_rank"),
            "excerpt": h["excerpt"],
        }
        for h in hits
    ]
    results = [
        {
            "n": i,
            "source": f"{h['document_title']} v{h['version']}",
            "section": h["heading"],
            "chunk_id": h["chunk_id"],
            "text": _trim(h["content"]),
        }
        for i, h in enumerate(hits, start=1)
    ]
    return ToolOutput(_json({"results": results or "No matching passages found."}), citations=cites)


async def _search_notes(args: Any, ctx: ToolContext) -> ToolOutput:
    pid = await ctx.patient()
    hits = await ctx.core.post(
        f"/api/patients/{pid}/notes/search", {"query": args.query, "limit": 5}
    )
    cites = [
        {
            "kind": "patient_note",
            "chunk_id": h["chunk_id"],
            "title": f"Patient note ({h['source_type']})",
            "score": h["score"],
            "excerpt": h["excerpt"],
        }
        for h in hits
    ]
    results = [
        {"n": i, "source_type": h["source_type"], "text": _trim(h["content"])}
        for i, h in enumerate(hits, start=1)
    ]
    return ToolOutput(
        _json({"results": results or "No matching notes for this patient."}), citations=cites
    )


# ---------------------------------------------------------------- patient reads (audited)
async def _summary(_: Any, ctx: ToolContext) -> ToolOutput:
    pid = await ctx.patient()
    patient = await ctx.core.get(f"/api/patients/{pid}")
    encounters = await ctx.core.get("/api/encounters", patient_id=pid, limit=20)
    meds = await ctx.core.get("/api/medications", patient_id=pid, status="active")
    open_enc = next((e for e in encounters if e["status"] == "open"), None)
    dob = datetime.fromisoformat(patient["dob"])
    years = (datetime.now() - dob).days // 365
    out = {
        "demographics": {
            "age_years": years,
            "sex": patient["sex"],
            "blood_type": patient["blood_type"],
        },
        "current_encounter": open_enc
        and {
            "type": open_enc["encounter_type"],
            "chief_complaint": open_enc["chief_complaint"],
            "room": open_enc["room"],
            "triage_level": open_enc["triage_level"],
            "started_at": open_enc["started_at"],
        },
        "prior_encounter_count": len([e for e in encounters if e["status"] == "closed"]),
        "active_problems_inferred_from_medication_indications": sorted(
            {m["indication"] for m in meds if m.get("indication")}
        ),
    }
    await ctx.core.audit("agent.read.get_patient_summary", "patient", pid, {})
    return ToolOutput(_json(out))


def _window_cutoff(window: str) -> datetime | None:
    hours = {"24h": 24, "7d": 24 * 7, "30d": 24 * 30}.get(window)
    return datetime.now(UTC) - timedelta(hours=hours) if hours else None


async def _vitals_labs(args: Any, ctx: ToolContext) -> ToolOutput:
    pid = await ctx.patient()
    vitals = await ctx.core.get("/api/vitals", patient_id=pid, limit=200)
    labs = await ctx.core.get("/api/labs", patient_id=pid, limit=200)
    cutoff = _window_cutoff(args.window)

    def recent(ts: str) -> bool:
        return cutoff is None or datetime.fromisoformat(ts) >= cutoff

    out = {
        "window": args.window,
        "vitals": [
            {
                "name": v["code"],
                "value": v["value"],
                "unit": v["unit"],
                "status": v["status"],
                "reference_range": v["reference_range"],
                "recorded_at": v["recorded_at"],
            }
            for v in vitals
            if recent(v["recorded_at"])
        ][:40],
        "labs": [
            {
                "test": x["test_name"],
                "value": x["value"],
                "unit": x["unit"],
                "flag": x["flag"],
                "reference_range": x["reference_range"],
                "collected_at": x["collected_at"],
            }
            for x in labs
            if recent(x["collected_at"])
        ][:40],
    }
    await ctx.core.audit("agent.read.get_vitals_and_labs", "patient", pid, {"window": args.window})
    return ToolOutput(_json(out))


async def _meds_allergies(_: Any, ctx: ToolContext) -> ToolOutput:
    pid = await ctx.patient()
    meds = await ctx.core.get("/api/medications", patient_id=pid, status="active")
    allergies = await ctx.core.get("/api/allergies", patient_id=pid)
    out = {
        "active_medications": [
            {
                "name": m["name"],
                "dose": m["dose"],
                "frequency": m["frequency"],
                "route": m["route"],
                "indication": m["indication"],
            }
            for m in meds
        ],
        "allergies": [
            {"substance": a["substance"], "reaction": a["reaction"], "severity": a["severity"]}
            for a in allergies
        ],
    }
    await ctx.core.audit("agent.read.get_medications_and_allergies", "patient", pid, {})
    return ToolOutput(_json(out))


async def _check_interactions(args: Any, ctx: ToolContext) -> ToolOutput:
    pid = await ctx.patient()
    meds = await ctx.core.get("/api/medications", patient_id=pid, status="active")
    allergies = await ctx.core.get("/api/allergies", patient_id=pid)
    table = await ctx.core.get("/api/drug-interactions")
    result = interactions.check(args.medications, [m["name"] for m in meds], allergies, table)
    for med in args.medications:
        key = interactions.norm(med)
        ctx.checked.add(key)
        ctx.findings[key] = [f for f in result["findings"] if interactions.same(f["drug"], med)]
    await ctx.core.audit(
        "agent.read.check_drug_interactions",
        "patient",
        pid,
        {"candidates": args.medications, "high_severity": result["high_severity"]},
    )
    return ToolOutput(_json(result))


# ---------------------------------------------------------------- SOAP drafting
def _steps(text: str, n: int = 12) -> list[str]:
    """Cumulative prefixes of `text` on word boundaries, so the editor types out progressively."""
    words = text.split(" ")
    if len(words) <= 1:
        return [text]
    step = max(1, len(words) // n)
    cuts = list(range(step, len(words), step)) + [len(words)]
    return [" ".join(words[:c]) for c in cuts]


async def _draft_soap(args: Any, ctx: ToolContext) -> ToolOutput:
    draft = ctx.state.setdefault("soapDraft", {k: "" for k in SOAP_KEYS})
    deltas = [
        [{"op": "replace", "path": f"/soapDraft/{args.section}", "value": prefix}]
        for prefix in _steps(args.text)
    ]
    draft[args.section] = args.text
    return ToolOutput(
        _json(
            {
                "status": "drafted_not_saved",
                "section": args.section,
                "chars": len(args.text),
                "note": "Shown in the editor only. Use propose_soap_save for the clinician to save.",
            }
        ),
        deltas=deltas,
    )


_HANDLERS = {
    "search_clinical_knowledge": _search_knowledge,
    "search_patient_notes": _search_notes,
    "get_patient_summary": _summary,
    "get_vitals_and_labs": _vitals_labs,
    "get_medications_and_allergies": _meds_allergies,
    "check_drug_interactions": _check_interactions,
    "draft_soap_section": _draft_soap,
}

__all__ = ["NoPatientError", "ToolContext", "ToolError", "ToolOutput", "run_tool"]
