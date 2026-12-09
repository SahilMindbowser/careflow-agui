import json

from ag_ui.core import RunAgentInput

from app import interactions
from app.messages import convert, repair
from app.runner import parse_args, repair_json
from app.tools import _steps


def test_repair_json_cases():
    assert json.loads(repair_json('{"a": "b')) == {"a": "b"}
    assert json.loads(repair_json('{"a": [1, 2')) == {"a": [1, 2]}
    assert json.loads(repair_json('{"a": 1,')) == {"a": 1}
    assert parse_args("") == {}
    assert parse_args('{"q": "x\\"y"}') == {"q": 'x"y'}


def test_steps_are_cumulative_and_end_with_full_text():
    s = _steps("one two three four five six seven eight nine ten eleven twelve thirteen fourteen")
    assert s[-1].endswith("fourteen") and all(
        b.startswith(a) for a, b in zip(s, s[1:], strict=False)
    )
    assert _steps("single") == ["single"]


def test_messages_repair_inserts_missing_and_drops_orphans():
    msgs = [
        {"role": "tool", "tool_call_id": "ghost", "content": "x"},
        {"role": "user", "content": "hi"},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "f", "arguments": "{}"}}
            ],
        },
    ]
    out = repair(msgs)
    assert [m["role"] for m in out] == ["user", "assistant", "tool"] and out[-1][
        "tool_call_id"
    ] == "c1"


def test_convert_ag_ui_messages():
    inp = RunAgentInput.model_validate(
        {
            "threadId": "t",
            "runId": "r",
            "state": {},
            "tools": [],
            "context": [],
            "forwardedProps": {},
            "messages": [
                {"id": "1", "role": "user", "content": "hi"},
                {"id": "2", "role": "assistant", "content": "yo"},
            ],
        }
    )
    assert convert(inp.messages) == [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "yo"},
    ]


def test_allergy_class_cross_reactivity_and_no_false_positive():
    allergies = [{"substance": "Penicillin", "reaction": "Anaphylaxis", "severity": "severe"}]
    r = interactions.check(["Amoxicillin"], [], allergies, [])
    assert r["high_severity"] and r["findings"][0]["type"] == "allergy_conflict"
    safe = interactions.check(["Azithromycin"], ["Metoprolol"], allergies, [])
    assert safe["findings"] == [] and safe["high_severity"] is False


def test_interaction_lookup_is_order_and_case_insensitive():
    table = [
        {
            "drug_a": "Warfarin",
            "drug_b": "Aspirin",
            "severity": "high",
            "mechanism": "m",
            "recommendation": "r",
            "source_ref": "s",
        }
    ]
    for cand, active in (("aspirin 81 mg", ["WARFARIN"]), ("Warfarin", ["Aspirin"])):
        assert interactions.check([cand], active, [], table)["high_severity"]
