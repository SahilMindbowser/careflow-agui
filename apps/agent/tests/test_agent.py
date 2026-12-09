import httpx2
import openai
import pytest

from tests.conftest import OTHER, PID, run_input
from tests.recorded import chunk, text_turn, tool_turn


def types(events):
    return [e["type"] for e in events]


def of(events, t):
    return [e for e in events if e["type"] == t]


def custom(events, name):
    return [e["value"] for e in events if e["type"] == "CUSTOM" and e["name"] == name]


# ------------------------------------------------------------------ basic streaming
async def test_plain_answer_streams_text(agent, core):
    events, llm = await agent([text_turn("Hel", "lo ", "doctor")])
    assert types(events) == [
        "RUN_STARTED",
        "STATE_SNAPSHOT",
        "STEP_STARTED",
        "TEXT_MESSAGE_START",
        "TEXT_MESSAGE_CONTENT",
        "TEXT_MESSAGE_CONTENT",
        "TEXT_MESSAGE_CONTENT",
        "TEXT_MESSAGE_END",
        "STEP_FINISHED",
        "RUN_FINISHED",
    ]
    assert "".join(e["delta"] for e in of(events, "TEXT_MESSAGE_CONTENT")) == "Hello doctor"
    assert events[1]["snapshot"]["soapDraft"] == {
        "subjective": "",
        "objective": "",
        "assessment": "",
        "plan": "",
    }
    # sent to the model: system prompt + user message + the full tool list
    sent = llm.calls[0]
    assert sent["stream"] is True and sent["messages"][0]["role"] == "system"
    assert {t["function"]["name"] for t in sent["tools"]} >= {
        "search_clinical_knowledge",
        "propose_soap_save",
    }
    # thread persisted through the Core API
    saved = core.threads["t-1"]["messages"]
    assert saved[-1]["role"] == "assistant" and saved[-1]["content"] == "Hello doctor"


async def test_knowledge_search_streams_tool_call_and_citations(agent, core):
    q = {"query": "NSTEMI escalation"}
    events, llm = await agent(
        [tool_turn(("search_clinical_knowledge", q)), text_turn("Per the SOP, escalate in 30 min.")]
    )
    t = types(events)
    # tool card fills in live: START, several ARGS, END, then RESULT
    assert (
        t.index("TOOL_CALL_START")
        < t.index("TOOL_CALL_ARGS")
        < t.index("TOOL_CALL_END")
        < t.index("TOOL_CALL_RESULT")
    )
    assert len(of(events, "TOOL_CALL_ARGS")) >= 2
    assert (
        "".join(e["delta"] for e in of(events, "TOOL_CALL_ARGS"))
        == '{"query": "NSTEMI escalation"}'
    )
    steps = [e["stepName"] for e in of(events, "STEP_STARTED")]
    assert "Searching clinical knowledge base" in steps
    cites = custom(events, "careflow.citations")
    assert cites[0]["citations"][0]["title"] == "Hospital NSTEMI Escalation SOP"
    assert cites[0]["citations"][0]["chunk_id"] == "c-1"
    # second model call received the tool result
    msgs = llm.calls[1]["messages"]
    assert msgs[-1]["role"] == "tool" and "Escalate to cardiology" in msgs[-1]["content"]
    assert events[-1]["type"] == "RUN_FINISHED"
    # citation stored in the thread
    assert (
        core.threads["t-1"]["messages"][-1]["citations"][0]["title"]
        == "Hospital NSTEMI Escalation SOP"
    )


# ------------------------------------------------------------------ patient scoping
async def test_patient_id_comes_from_session_not_model(agent, core):
    # The model tries to widen scope by supplying another patient's ID.
    args = {"patient_id": OTHER, "patientId": OTHER}
    events, _ = await agent([tool_turn(("get_medications_and_allergies", args)), text_turn("ok")])
    paths = [p for _, p, _ in core.requests]
    assert any(f"patient_id={PID}" in p for p in paths)
    assert not any(OTHER in p for p in paths)
    audit = [a for a in core.audit if a["action"] == "agent.read.get_medications_and_allergies"]
    assert audit and audit[0]["entity_id"] == PID  # patient-linked read is audited


async def test_no_active_patient_gives_model_an_error_not_data(agent, core):
    events, llm = await agent(
        [tool_turn(("get_vitals_and_labs", {})), text_turn("Please open a chart.")],
        run_input(patient=None),
    )
    assert events[-1]["type"] == "RUN_FINISHED"
    assert "No active patient" in llm.calls[1]["messages"][-1]["content"]
    assert not any("/api/vitals" in p for _, p, _ in core.requests)


async def test_unknown_patient_is_rejected_server_side(agent, core):
    events, _ = await agent([tool_turn(("get_patient_summary", {}))], run_input(patient=OTHER))
    assert events[-1]["type"] == "RUN_ERROR" and events[-1]["code"] == "TOOL_FAILED"
    assert "404" in events[-1]["message"]


async def test_vitals_and_labs_window_filters_and_returns_minimum_fields(agent, core):
    import json

    ev, llm = await agent(
        [tool_turn(("get_vitals_and_labs", {"window": "24h"})), text_turn("done")]
    )
    day = json.loads(llm.calls[1]["messages"][-1]["content"])
    assert [v["name"] for v in day["vitals"]] == ["Heart rate"]
    assert [x["test"] for x in day["labs"]] == ["Troponin I"]
    ev, llm = await agent(
        [tool_turn(("get_vitals_and_labs", {"window": "all"})), text_turn("done")]
    )
    everything = json.loads(llm.calls[1]["messages"][-1]["content"])
    assert len(everything["vitals"]) == 2 and len(everything["labs"]) == 2
    raw = llm.calls[1]["messages"][-1]["content"]
    assert "mrn" not in raw and "first_name" not in raw  # no identifiers reach the model


# ------------------------------------------------------------------ drug safety
async def test_interaction_check_flags_warfarin_aspirin_and_penicillin_allergy(agent, core):
    events, llm = await agent(
        [
            tool_turn(("check_drug_interactions", {"medications": ["Aspirin", "Amoxicillin"]})),
            text_turn("Both unsafe."),
        ]
    )
    import json

    result = json.loads(llm.calls[1]["messages"][-1]["content"])
    pairs = {(f["type"], f["drug"], f["with"], f["severity"]) for f in result["findings"]}
    assert ("drug_interaction", "Aspirin", "Warfarin", "high") in pairs
    assert ("allergy_conflict", "Amoxicillin", "Penicillin", "high") in pairs
    assert result["high_severity"] is True


async def test_medication_order_is_always_checked_first_and_flagged(agent, core):
    order = {
        "category": "medication",
        "title": "Aspirin 324 mg",
        "priority": "stat",
        "rationale": "Chest pain",
        "medication_name": "Aspirin",
    }
    events, _ = await agent([tool_turn(("propose_clinical_order", order))])
    t = types(events)
    # the agent itself ran check_drug_interactions BEFORE the proposal card's tool call
    starts = [
        (i, e["toolCallName"]) for i, e in enumerate(events) if e["type"] == "TOOL_CALL_START"
    ]
    assert [n for _, n in starts] == ["check_drug_interactions", "propose_clinical_order"]
    warn = custom(events, "careflow.proposalWarnings")[0]
    assert warn["highSeverity"] and warn["acknowledgmentRequired"]
    assert any(f["with"] == "Warfarin" for f in warn["findings"])
    assert t.index("CUSTOM") < starts[1][0]  # warnings arrive before the proposal tool call
    # proposal ends the run awaiting the clinician; nothing was written
    done = events[-1]
    assert done["type"] == "RUN_FINISHED" and len(done["result"]["pendingToolCalls"]) == 1
    assert core.writes() == []
    assert [a["action"] for a in core.audit if a["action"].startswith("proposal.")] == [
        "proposal.clinical_order"
    ]


async def test_checked_by_model_is_not_repeated(agent, core):
    order = {
        "category": "medication",
        "title": "Aspirin",
        "priority": "urgent",
        "rationale": "r",
        "medication_name": "Aspirin",
    }
    events, _ = await agent(
        [
            tool_turn(("check_drug_interactions", {"medications": ["Aspirin"]})),
            tool_turn(("propose_clinical_order", order)),
        ]
    )
    names = [e["toolCallName"] for e in of(events, "TOOL_CALL_START")]
    assert names == [
        "check_drug_interactions",
        "propose_clinical_order",
    ]  # no duplicate synthetic check
    assert custom(events, "careflow.proposalWarnings")[0]["acknowledgmentRequired"] is True


async def test_lab_order_proposal_needs_no_interaction_check(agent, core):
    order = {
        "category": "lab",
        "title": "Troponin series",
        "priority": "stat",
        "rationale": "Rule out MI",
    }
    events, _ = await agent([tool_turn(("propose_clinical_order", order))])
    assert [e["toolCallName"] for e in of(events, "TOOL_CALL_START")] == ["propose_clinical_order"]
    assert custom(events, "careflow.proposalWarnings") == []
    assert events[-1]["result"]["pendingToolCalls"]


async def test_appointment_proposal_pending_and_audited(agent, core):
    appt = {
        "department": "Cardiology",
        "scheduled_at": "2027-01-10T09:00:00Z",
        "reason": "Follow-up",
    }
    events, _ = await agent(
        [
            tool_turn(
                ("propose_appointment", appt),
                (
                    "propose_clinical_order",
                    {"category": "lab", "title": "BNP", "priority": "routine", "rationale": "r"},
                ),
            )
        ]
    )
    assert len(events[-1]["result"]["pendingToolCalls"]) == 2
    assert core.writes() == []


# ------------------------------------------------------------------ SOAP drafting via STATE_DELTA
async def test_draft_soap_section_streams_state_deltas_without_saving(agent, core):
    text = "Troponin I 0.42 ng/mL (high), heart rate 102 bpm, blood pressure 148/92 mmHg, SpO2 96 percent on room air."
    events, llm = await agent(
        [
            tool_turn(("draft_soap_section", {"section": "objective", "text": text})),
            text_turn("Drafted, not saved."),
        ]
    )
    deltas = of(events, "STATE_DELTA")
    assert len(deltas) > 3
    values = [d["delta"][0]["value"] for d in deltas]
    assert all(
        d["delta"][0]["op"] == "replace" and d["delta"][0]["path"] == "/soapDraft/objective"
        for d in deltas
    )
    assert (
        values == sorted(values, key=len) and values[-1] == text
    )  # types out, ends with the full text
    assert "drafted_not_saved" in llm.calls[1]["messages"][-1]["content"]
    assert core.writes() == []


async def test_propose_soap_save_requires_a_draft(agent, core):
    events, llm = await agent(
        [tool_turn(("propose_soap_save", {})), text_turn("Let me draft first.")]
    )
    assert events[-1]["type"] == "RUN_FINISHED" and not events[-1].get("result")  # not pending
    assert "no SOAP draft" in llm.calls[1]["messages"][-1]["content"]


async def test_propose_soap_save_with_draft_is_pending(agent, core):
    inp = run_input(
        state={
            "soapDraft": {
                "subjective": "",
                "objective": "Edited by clinician",
                "assessment": "",
                "plan": "",
            }
        }
    )
    events, _ = await agent([tool_turn(("propose_soap_save", {}))], inp)
    assert len(events[-1]["result"]["pendingToolCalls"]) == 1
    assert core.writes() == []


# ------------------------------------------------------------------ continuation after approval
async def test_approved_proposal_result_emits_data_changed_and_run_continues(agent, core):
    msgs = [
        {"id": "u1", "role": "user", "content": "order troponin"},
        {
            "id": "a1",
            "role": "assistant",
            "toolCalls": [
                {
                    "id": "c9",
                    "type": "function",
                    "function": {"name": "propose_clinical_order", "arguments": "{}"},
                }
            ],
        },
        {
            "id": "t1",
            "role": "tool",
            "toolCallId": "c9",
            "content": '{"status":"approved","entity":"order","id":"o-7"}',
        },
    ]
    events, llm = await agent([text_turn("Order placed.")], run_input(msgs))
    dc = custom(events, "careflow.dataChanged")
    assert dc == [{"tool": "propose_clinical_order", "entity": "order", "id": "o-7"}]
    assert events[-1]["type"] == "RUN_FINISHED"
    assert llm.calls[0]["messages"][-1] == {
        "role": "tool",
        "tool_call_id": "c9",
        "content": '{"status":"approved","entity":"order","id":"o-7"}',
    }


async def test_rejected_proposal_does_not_emit_data_changed(agent, core):
    msgs = [
        {"id": "u1", "role": "user", "content": "x"},
        {
            "id": "a1",
            "role": "assistant",
            "toolCalls": [
                {
                    "id": "c9",
                    "type": "function",
                    "function": {"name": "propose_appointment", "arguments": "{}"},
                }
            ],
        },
        {
            "id": "t1",
            "role": "tool",
            "toolCallId": "c9",
            "content": '{"status":"rejected","note":"No capacity"}',
        },
    ]
    events, _ = await agent([text_turn("Understood.")], run_input(msgs))
    assert custom(events, "careflow.dataChanged") == []


async def test_ignored_pending_proposal_does_not_break_next_turn(agent, core):
    msgs = [
        {"id": "u1", "role": "user", "content": "order x"},
        {
            "id": "a1",
            "role": "assistant",
            "toolCalls": [
                {
                    "id": "c1",
                    "type": "function",
                    "function": {"name": "propose_clinical_order", "arguments": "{}"},
                }
            ],
        },
        {"id": "u2", "role": "user", "content": "never mind, what is the INR?"},
    ]
    events, llm = await agent([text_turn("INR 2.6.")], run_input(msgs))
    sent = llm.calls[0]["messages"]
    assert [m["role"] for m in sent] == ["system", "user", "assistant", "tool", "user"]
    assert "no_result" in sent[3]["content"]
    assert events[-1]["type"] == "RUN_FINISHED"


# ------------------------------------------------------------------ resilience to sloppy tool calls
async def test_truncated_tool_arguments_are_repaired(agent, core):
    events, llm = await agent(
        [tool_turn(("search_clinical_knowledge", '{"query": "NSTEMI escalation')), text_turn("ok")]
    )
    assert any(p == "/api/knowledge/search" for _, p, _ in core.requests)
    assert [r[2]["query"] for r in core.requests if r[1] == "/api/knowledge/search"] == [
        "NSTEMI escalation"
    ]


async def test_unrecoverable_arguments_go_back_to_the_model(agent, core):
    events, llm = await agent(
        [tool_turn(("search_clinical_knowledge", "not json at all {{{")), text_turn("Sorry.")]
    )
    assert events[-1]["type"] == "RUN_FINISHED"
    assert "Invalid arguments" in llm.calls[1]["messages"][-1]["content"]


async def test_unknown_tool_goes_back_to_the_model(agent, core):
    events, llm = await agent([tool_turn(("delete_patient", {})), text_turn("I can't do that.")])
    assert "Unknown tool" in llm.calls[1]["messages"][-1]["content"]
    assert core.writes() == []


async def test_provider_reusing_tool_call_ids_is_made_unique(agent, core):
    # Some providers always return id "call_0". History already contains one → must not collide.
    msgs = [
        {"id": "u1", "role": "user", "content": "a"},
        {
            "id": "a1",
            "role": "assistant",
            "toolCalls": [
                {
                    "id": "call_0",
                    "type": "function",
                    "function": {"name": "get_patient_summary", "arguments": "{}"},
                }
            ],
        },
        {"id": "t1", "role": "tool", "toolCallId": "call_0", "content": "{}"},
        {"id": "u2", "role": "user", "content": "b"},
    ]
    reuse = [
        chunk({"role": "assistant", "content": ""}),
        chunk(
            {
                "tool_calls": [
                    {
                        "index": 0,
                        "id": "call_0",
                        "type": "function",
                        "function": {"name": "get_medications_and_allergies", "arguments": "{}"},
                    }
                ]
            }
        ),
        chunk({}, "tool_calls"),
    ]
    events, _ = await agent([reuse, text_turn("done")], run_input(msgs))
    ids = [e["toolCallId"] for e in of(events, "TOOL_CALL_START")]
    assert ids and ids[0] != "call_0"


# ------------------------------------------------------------------ error codes
async def test_error_no_key(agent):
    events, _ = await agent([], llm=False)
    assert (
        types(events) == ["RUN_STARTED", "RUN_ERROR"] and events[-1]["code"] == "LLM_NOT_CONFIGURED"
    )


async def test_error_model_without_tool_support_from_startup_check(agent):
    events, _ = await agent([], model_tools=False)
    assert events[-1]["code"] == "MODEL_NO_TOOL_SUPPORT"


_REQ = httpx2.Request("POST", "http://openrouter")


@pytest.mark.parametrize(
    "exc, code",
    [
        (openai.APITimeoutError(request=_REQ), "LLM_TIMEOUT"),
        (openai.APIConnectionError(request=_REQ), "LLM_UNAVAILABLE"),
        (
            openai.RateLimitError(
                "slow down", response=httpx2.Response(429, request=_REQ), body=None
            ),
            "LLM_UNAVAILABLE",
        ),
        (
            openai.InternalServerError(
                "oops", response=httpx2.Response(503, request=_REQ), body=None
            ),
            "LLM_UNAVAILABLE",
        ),
        (
            openai.AuthenticationError(
                "bad key", response=httpx2.Response(401, request=_REQ), body=None
            ),
            "LLM_UNAVAILABLE",
        ),
        (
            openai.NotFoundError(
                "No endpoints found that support tool use",
                response=httpx2.Response(404, request=_REQ),
                body=None,
            ),
            "MODEL_NO_TOOL_SUPPORT",
        ),
    ],
)
async def test_error_codes_from_llm_failures(agent, exc, code):
    events, _ = await agent([], error=exc)
    assert events[-1]["type"] == "RUN_ERROR" and events[-1]["code"] == code
    assert types(events).count("RUN_FINISHED") == 0  # RUN_ERROR is terminal


async def test_error_tool_failed_when_core_api_errors(agent, core):
    core.fail_paths = {"/api/medications"}
    events, _ = await agent([tool_turn(("get_medications_and_allergies", {}))])
    assert events[-1]["type"] == "RUN_ERROR" and events[-1]["code"] == "TOOL_FAILED"
    assert "get_medications_and_allergies" in events[-1]["message"]
    assert events[-1] == events[-1] and types(events)[-1] == "RUN_ERROR"  # run ends cleanly


async def test_error_tool_loop_is_capped(agent, core):
    loop = [tool_turn(("get_patient_summary", {})) for _ in range(10)]
    events, _ = await agent(loop)
    assert events[-1]["code"] == "TOOL_FAILED" and "too many" in events[-1]["message"]


@pytest.mark.parametrize(
    "body", [b"not json", b'{"threadId": "t"}', b'{"threadId":"t","runId":"r","messages":"x"}']
)
async def test_error_invalid_input(agent, body):
    events, _ = await agent([], raw_body=body)
    assert events[-1]["type"] == "RUN_ERROR" and events[-1]["code"] == "INVALID_INPUT"
