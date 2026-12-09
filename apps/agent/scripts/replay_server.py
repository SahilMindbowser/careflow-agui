"""Dev/test server: the REAL agent service with a recorded-response model and a mocked Core API.
No OpenRouter, no database. Used to check protocol compatibility with the real @ag-ui/client.

Run (from apps/agent):  PYTHONPATH=. uv run python scripts/replay_server.py   # port 8010
The scenario is chosen per request via forwardedProps.scenario.
"""

import httpx
import uvicorn

from app.config import settings

settings.model_check_on_startup = False  # never contact OpenRouter from this dev server

from fastapi import Request

from app.core_client import CoreClient
from app.llm import OpenRouterLLM
from app.main import app, get_deps
from app.runner import Deps
from tests.conftest import FakeCore, ReplayClient
from tests.recorded import text_turn, tool_turn

core = FakeCore()
ORDER = {"category": "medication", "title": "Aspirin 324 mg", "priority": "stat",
         "rationale": "Chest pain", "medication_name": "Aspirin"}
OBJECTIVE = "Troponin I 0.42 ng/mL (high), heart rate 102 bpm, blood pressure 148/92 mmHg, SpO2 96 percent on room air."

SCENARIOS = {
    "text": [text_turn("Hel", "lo ", "doctor")],
    "knowledge": [tool_turn(("search_clinical_knowledge", {"query": "NSTEMI escalation"})), text_turn("Per the SOP, escalate within 30 minutes.")],
    "soap": [tool_turn(("draft_soap_section", {"section": "objective", "text": OBJECTIVE})), text_turn("Drafted the objective. It is not saved.")],
    "medication": [tool_turn(("propose_clinical_order", ORDER))],
    "two_proposals": [tool_turn(
        ("propose_clinical_order", {"category": "lab", "title": "Troponin series", "priority": "stat", "rationale": "Rule out MI"}),
        ("propose_appointment", {"department": "Cardiology", "scheduled_at": "2099-01-10T09:00:00Z", "reason": "Follow-up"}))],
    "after_decision": [text_turn("Understood. Done.")],
    "timeout": None,
}


async def deps(request: Request) -> Deps:
    body = await request.json()
    scenario = (body.get("forwardedProps") or {}).get("scenario", "text")
    turns = SCENARIOS[scenario]
    if turns is None:
        import httpx2
        import openai
        client = ReplayClient([], error=openai.APITimeoutError(request=httpx2.Request("POST", "http://x")))
    else:
        client = ReplayClient([list(t) for t in turns])
    return Deps(
        llm=OpenRouterLLM(client=client),  # type: ignore[arg-type]
        core_factory=lambda actor: CoreClient("http://core", actor, httpx.MockTransport(core.handler)),
        model_tools=lambda: True,
    )


app.dependency_overrides[get_deps] = deps
if __name__ == "__main__":
    uvicorn.run(app, port=8010, log_level="warning")
