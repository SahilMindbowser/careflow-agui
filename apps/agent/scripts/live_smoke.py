"""Manual live smoke test against the REAL model. Needs OPENROUTER_API_KEY and costs tokens.

Prereqs: Core API on :8001 (seeded), agent on :8000.
Run:     uv run python scripts/live_smoke.py [patient-mrn]   (default CF-1001, Elena Vance)
Prints every AG-UI event and checks the happy path produced streamed text, tool calls, citations.
"""

import json
import sys
import uuid

import httpx

CORE, AGENT = "http://localhost:8001", "http://localhost:8000/ag-ui"
mrn = sys.argv[1] if len(sys.argv) > 1 else "CF-1001"
patient = httpx.get(f"{CORE}/api/patients", params={"q": mrn}, timeout=30).json()[0]
body = {
    "threadId": f"smoke-{uuid.uuid4().hex[:6]}", "runId": uuid.uuid4().hex, "tools": [], "context": [],
    "state": {"screen": {"route": f"/patients/{patient['id']}", "patientId": patient["id"]}},
    "forwardedProps": {},
    "messages": [{"id": "u1", "role": "user",
                  "content": "Review this patient's chart and summarize anything abnormal. "
                             "Then check what our knowledge base says about chest pain escalation."}],
}
seen: list[str] = []
with httpx.stream("POST", AGENT, json=body, timeout=180, headers={"accept": "text/event-stream"}) as r:
    for line in r.iter_lines():
        if not line.startswith("data: "):
            continue
        ev = json.loads(line[6:])
        seen.append(ev["type"])
        if ev["type"] == "TEXT_MESSAGE_CONTENT":
            print(ev["delta"], end="", flush=True)
        elif ev["type"] != "TOOL_CALL_ARGS":
            print(f"\n[{ev['type']}] {json.dumps({k: v for k, v in ev.items() if k not in ('type', 'delta', 'content', 'snapshot')})[:160]}")
print("\n")
checks = {
    "run finished (no RUN_ERROR)": seen[-1] == "RUN_FINISHED",
    "streamed text": "TEXT_MESSAGE_CONTENT" in seen,
    "tool call + result": "TOOL_CALL_START" in seen and "TOOL_CALL_RESULT" in seen,
    "citations event": "CUSTOM" in seen,
}
for name, ok in checks.items():
    print(("PASS" if ok else "FAIL"), name)
sys.exit(0 if all(checks.values()) else 1)
