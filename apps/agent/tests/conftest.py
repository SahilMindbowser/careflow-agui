import copy
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import pytest_asyncio
from openai.types.chat import ChatCompletionChunk

from app.core_client import CoreClient
from app.llm import OpenRouterLLM
from app.main import app, get_deps
from app.runner import Deps

PID = "11111111-1111-1111-1111-111111111111"
OTHER = "22222222-2222-2222-2222-222222222222"

KNOWLEDGE_HIT = {
    "chunk_id": "c-1",
    "document_id": "d-1",
    "document_title": "Hospital NSTEMI Escalation SOP",
    "category": "hospital_sop",
    "version": 1,
    "chunk_index": 0,
    "score": 0.0328,
    "semantic_rank": 1,
    "keyword_rank": 1,
    "heading": "Escalation",
    "excerpt": "Escalate to cardiology within 30 minutes.",
    "content": "Escalate to cardiology within 30 minutes for rising troponin.",
}


class ReplayClient:
    """Stands in for AsyncOpenAI: replays recorded chunk turns and records what was sent."""

    def __init__(self, turns: list[list[dict[str, Any]]], error: Exception | None = None) -> None:
        self.turns, self.error, self.calls = list(turns), error, []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    async def _create(self, **kw: Any) -> Any:
        self.calls.append(copy.deepcopy(kw))
        if self.error:
            raise self.error
        assert self.turns, "LLM called more times than turns were recorded"
        chunks = self.turns.pop(0)

        async def gen():  # type: ignore[no-untyped-def]
            for c in chunks:
                yield ChatCompletionChunk.model_validate(c)

        return gen()


class FakeCore:
    """Mock Core API (httpx.MockTransport). Records every request so tests can assert on them."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, str, Any]] = []
        self.audit: list[dict[str, Any]] = []
        self.threads: dict[str, Any] = {}
        self.fail_paths: set[str] = set()

    def handler(self, req: httpx.Request) -> httpx.Response:
        path, method = req.url.path, req.method
        body = json.loads(req.content) if req.content else None
        self.requests.append(
            (method, path + (f"?{req.url.query.decode()}" if req.url.query else ""), body)
        )
        if any(path.startswith(p) for p in self.fail_paths):
            return httpx.Response(500, json={"detail": "boom"})
        ok = lambda data, code=200: httpx.Response(code, json=data)  # noqa: E731
        if path == f"/api/patients/{PID}":
            return ok(
                {
                    "id": PID,
                    "mrn": "CF-1001",
                    "first_name": "Elena",
                    "last_name": "Vance",
                    "dob": "1958-04-12",
                    "sex": "female",
                    "blood_type": "A+",
                }
            )
        if path.startswith("/api/patients/") and method == "GET":
            return ok({"detail": "patient not found"}, 404)
        if path == "/api/encounters":
            return ok(
                [
                    {
                        "id": "e1",
                        "status": "open",
                        "encounter_type": "Emergency",
                        "chief_complaint": "Chest pressure",
                        "room": "ED-4",
                        "triage_level": 2,
                        "started_at": "2026-12-08T10:00:00Z",
                    }
                ]
            )
        if path == "/api/medications":
            return ok(
                [
                    {
                        "name": "Warfarin",
                        "dose": "5 mg",
                        "frequency": "daily",
                        "route": "oral",
                        "indication": "Atrial fibrillation",
                    },
                    {
                        "name": "Metoprolol",
                        "dose": "50 mg",
                        "frequency": "BID",
                        "route": "oral",
                        "indication": "Hypertension",
                    },
                ]
            )
        if path == "/api/allergies":
            return ok(
                [{"substance": "Penicillin", "reaction": "Anaphylaxis", "severity": "severe"}]
            )
        recent = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
        if path == "/api/vitals":
            return ok(
                [
                    {
                        "code": "Heart rate",
                        "value": "102",
                        "unit": "bpm",
                        "status": "high",
                        "reference_range": "60-100",
                        "recorded_at": recent,
                    },
                    {
                        "code": "SpO2",
                        "value": "97",
                        "unit": "%",
                        "status": "normal",
                        "reference_range": "95-100",
                        "recorded_at": "2020-01-01T00:00:00Z",
                    },
                ]
            )
        if path == "/api/labs":
            return ok(
                [
                    {
                        "test_name": "Troponin I",
                        "value": "0.42",
                        "unit": "ng/mL",
                        "flag": "high",
                        "reference_range": "<0.04",
                        "collected_at": recent,
                    },
                    {
                        "test_name": "LDL cholesterol",
                        "value": "142",
                        "unit": "mg/dL",
                        "flag": "high",
                        "reference_range": "<100",
                        "collected_at": "2020-01-01T00:00:00Z",
                    },
                ]
            )
        if path == "/api/drug-interactions":
            return ok(
                [
                    {
                        "drug_a": "Warfarin",
                        "drug_b": "Aspirin",
                        "severity": "high",
                        "mechanism": "Additive bleeding risk",
                        "recommendation": "Avoid unless indicated",
                        "source_ref": "POC",
                    },
                    {
                        "drug_a": "Amoxicillin",
                        "drug_b": "Methotrexate",
                        "severity": "moderate",
                        "mechanism": "x",
                        "recommendation": "y",
                        "source_ref": "POC",
                    },
                ]
            )
        if path == "/api/knowledge/search":
            return ok([KNOWLEDGE_HIT])
        if path.endswith("/notes/search"):
            return ok(
                [
                    {
                        "chunk_id": "n-1",
                        "patient_id": PID,
                        "encounter_id": "e0",
                        "source_type": "soap_note",
                        "score": 0.03,
                        "excerpt": "Palpitations x3 days",
                        "content": "Palpitations x3 days, AF.",
                    }
                ]
            )
        if path == "/api/audit-events":
            self.audit.append(body)
            return ok({"id": "a"}, 201)
        if path.startswith("/api/agent-threads/") and method == "PUT":
            self.threads[path.rsplit("/", 1)[1]] = body
            return ok({})
        return ok({"detail": f"unmocked {method} {path}"}, 404)

    def writes(self) -> list[tuple[str, str]]:
        """Clinical writes attempted (anything but audit/thread persistence and search POSTs)."""
        skip = ("/api/audit-events", "/api/agent-threads/", "/search")
        return [
            (m, p)
            for m, p, _ in self.requests
            if m in ("POST", "PUT", "PATCH", "DELETE") and not any(s in p for s in skip)
        ]


def parse_sse(text: str) -> list[dict[str, Any]]:
    return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]


def run_input(
    messages: list[dict[str, Any]] | None = None,
    patient: str | None = PID,
    state: dict[str, Any] | None = None,
    thread: str = "t-1",
) -> dict[str, Any]:
    st = {
        "screen": {
            "route": "/patients/x",
            "patientId": patient,
            "encounterId": "e1" if patient else None,
        },
        **(state or {}),
    }
    return {
        "threadId": thread,
        "runId": "r-1",
        "state": st,
        "tools": [],
        "context": [],
        "forwardedProps": {"clinicianId": "dr-1"},
        "messages": messages or [{"id": "u1", "role": "user", "content": "hello"}],
    }


@pytest.fixture
def core() -> FakeCore:
    return FakeCore()


@pytest_asyncio.fixture
async def agent(core: FakeCore):  # type: ignore[no-untyped-def]
    """call(turns, input, error=None, model_tools=None) -> (events, ReplayClient)"""

    async def call(turns, inp=None, *, error=None, llm=True, model_tools=None, raw_body=None):  # type: ignore[no-untyped-def]
        client = ReplayClient(turns, error)
        deps = Deps(
            llm=OpenRouterLLM(client=client) if llm else None,  # type: ignore[arg-type]
            core_factory=lambda actor: CoreClient(
                "http://core", actor, httpx.MockTransport(core.handler)
            ),
            model_tools=lambda: model_tools,
        )
        app.dependency_overrides[get_deps] = lambda: deps
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://agent"
        ) as c:
            r = (
                await c.post("/ag-ui", json=inp or run_input())
                if raw_body is None
                else await c.post(
                    "/ag-ui", content=raw_body, headers={"content-type": "application/json"}
                )
            )
        app.dependency_overrides.clear()
        assert r.status_code == 200
        return parse_sse(r.text), client

    return call
