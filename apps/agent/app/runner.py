"""The AG-UI run loop: stream the model, execute tools, enforce the safety rules in code."""

import copy
import json
import logging
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Any

from ag_ui.core import (
    BaseEvent,
    CustomEvent,
    RunAgentInput,
    RunErrorEvent,
    RunFinishedEvent,
    RunStartedEvent,
    StateDeltaEvent,
    StateSnapshotEvent,
    StepFinishedEvent,
    StepStartedEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
    TextMessageStartEvent,
    ToolCallArgsEvent,
    ToolCallEndEvent,
    ToolCallResultEvent,
    ToolCallStartEvent,
)
from pydantic import ValidationError

from app import interactions
from app.config import settings
from app.core_client import CoreClient, ToolError
from app.llm import LLM, AgentError, TextDelta, ToolDelta
from app.messages import convert
from app.prompts import system_prompt
from app.tool_defs import ARG_MODELS, PROPOSAL_TOOLS, STEP_NAMES, TOOLS, ProposeOrderArgs
from app.tools import SOAP_KEYS, NoPatientError, ToolContext, run_tool

log = logging.getLogger("careflow.agent")


@dataclass
class Deps:
    llm: LLM | None
    core_factory: Callable[[str | None], CoreClient]
    model_tools: Callable[[], bool | None] = lambda: None  # cached startup check; None = unknown


@dataclass
class Call:
    index: int
    id: str
    name: str = ""
    args: str = ""
    live: bool = False  # TOOL_CALL_START already emitted
    buffered_args: list[str] = field(default_factory=list)


def new_id(prefix: str = "") -> str:
    return f"{prefix}{uuid.uuid4().hex[:16]}"


# ---------------------------------------------------------------- argument parsing
def repair_json(raw: str) -> str:
    """Best-effort fix for truncated/sloppy tool arguments: close strings, brackets, trailing commas."""
    stack: list[str] = []
    in_str = esc = False
    for ch in raw:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append("}" if ch == "{" else "]")
        elif ch in "}]" and stack:
            stack.pop()
    out = raw + ('"' if in_str else "")
    out = out.rstrip().rstrip(",")
    return out + "".join(reversed(stack))


def parse_args(raw: str) -> dict[str, Any]:
    raw = raw.strip() or "{}"
    try:
        val = json.loads(raw)
    except json.JSONDecodeError:
        val = json.loads(repair_json(raw))
    if not isinstance(val, dict):
        raise ValueError("arguments must be a JSON object")
    return val


def validate(name: str, raw: str) -> tuple[Any, str | None]:
    """Returns (validated args, None) or (None, error text for the model)."""
    model = ARG_MODELS.get(name)
    if model is None:
        return None, f"Unknown tool '{name}'."
    try:
        return model.model_validate(parse_args(raw)), None
    except (ValueError, ValidationError) as exc:
        return (
            None,
            f"Invalid arguments for {name}: {str(exc)[:300]}. Call it again with valid JSON.",
        )


# ---------------------------------------------------------------- the run
async def run_agent(inp: RunAgentInput, deps: Deps) -> AsyncIterator[BaseEvent]:
    yield RunStartedEvent(thread_id=inp.thread_id, run_id=inp.run_id)
    if deps.llm is None:
        yield RunErrorEvent(
            code="LLM_NOT_CONFIGURED",
            message="No OpenRouter API key is configured. Set OPENROUTER_API_KEY on the agent service.",
        )
        return
    if deps.model_tools() is False:
        yield RunErrorEvent(
            code="MODEL_NO_TOOL_SUPPORT",
            message=f"Model '{settings.openrouter_model}' does not support tool calling.",
        )
        return

    forwarded = inp.forwarded_props if isinstance(inp.forwarded_props, dict) else {}
    state: dict[str, Any] = copy.deepcopy(inp.state) if isinstance(inp.state, dict) else {}
    state.setdefault("soapDraft", {})
    for k in SOAP_KEYS:
        state["soapDraft"].setdefault(k, "")
    raw_screen = state.get("screen")
    screen: dict[str, Any] = raw_screen if isinstance(raw_screen, dict) else {}
    patient_id = screen.get("patientId") or forwarded.get("patientId")
    core = deps.core_factory(forwarded.get("clinicianId"))
    ctx = ToolContext(core=core, patient_id=patient_id, state=state)

    history = convert(inp.messages)
    used_ids = {c["id"] for m in history for c in m.get("tool_calls", [])}
    new_messages: list[dict[str, Any]] = []
    citations: list[dict[str, Any]] = []
    pending: list[str] = []

    try:
        yield StateSnapshotEvent(snapshot=state)
        for ev in _data_changed_events(inp):
            yield ev

        for iteration in range(1, settings.max_iterations + 1):
            step = "Analyzing request" if iteration == 1 else "Writing response"
            yield StepStartedEvent(step_name=step)

            msg_id = new_id("msg_")
            text_open = False
            text = ""
            calls: dict[int, Call] = {}
            async for piece in deps.llm.stream(
                [{"role": "system", "content": system_prompt(state)}, *history], TOOLS
            ):
                if isinstance(piece, TextDelta):
                    if not text_open:
                        text_open = True
                        yield TextMessageStartEvent(message_id=msg_id, role="assistant")
                    text += piece.text
                    yield TextMessageContentEvent(message_id=msg_id, delta=piece.text)
                elif isinstance(piece, ToolDelta):
                    if text_open:
                        text_open = False
                        yield TextMessageEndEvent(message_id=msg_id)
                    call = calls.get(piece.index)
                    if call is None:
                        cid = piece.id if piece.id and piece.id not in used_ids else new_id("call_")
                        used_ids.add(cid)
                        call = calls[piece.index] = Call(piece.index, cid)
                    if piece.name:
                        call.name += piece.name if not call.name.endswith(piece.name) else ""
                    call.args += piece.args
                    if call.name and not call.live and call.name not in PROPOSAL_TOOLS:
                        call.live = True
                        yield ToolCallStartEvent(
                            tool_call_id=call.id, tool_call_name=call.name, parent_message_id=msg_id
                        )
                        if call.args:
                            yield ToolCallArgsEvent(tool_call_id=call.id, delta=call.args)
                    elif call.live and piece.args:
                        yield ToolCallArgsEvent(tool_call_id=call.id, delta=piece.args)
            if text_open:
                yield TextMessageEndEvent(message_id=msg_id)
            for call in calls.values():
                if call.live:
                    yield ToolCallEndEvent(tool_call_id=call.id)
            yield StepFinishedEvent(step_name=step)

            ordered = [c for _, c in sorted(calls.items()) if c.name]
            assistant: dict[str, Any] = {"id": msg_id, "role": "assistant", "content": text or None}
            hist_msg: dict[str, Any] = {"role": "assistant", "content": text or None}
            if ordered:
                assistant["toolCalls"] = [_agui_call(c) for c in ordered]
                hist_msg["tool_calls"] = [_oai_call(c) for c in ordered]
            history.append(hist_msg)
            new_messages.append(assistant)
            if not ordered:
                break

            proposals = [c for c in ordered if c.name in PROPOSAL_TOOLS]
            for call in ordered:
                if call.name in PROPOSAL_TOOLS:
                    continue
                async for ev in _server_tool(call, ctx, history, new_messages, citations):
                    yield ev

            valid_pending = False
            for call in proposals:
                async for ev in _proposal(
                    call, ctx, msg_id, history, new_messages, assistant, hist_msg, pending
                ):
                    yield ev
            valid_pending = bool(pending)
            if valid_pending:
                break
        else:
            raise AgentError(
                "TOOL_FAILED", "The assistant used too many tool steps without finishing."
            )

        if citations and new_messages and new_messages[-1]["role"] == "assistant":
            new_messages[-1]["citations"] = citations
        await _persist(core, inp, patient_id, new_messages)
        yield RunFinishedEvent(
            thread_id=inp.thread_id,
            run_id=inp.run_id,
            result={"pendingToolCalls": pending} if pending else None,
        )
    except AgentError as err:
        await _persist(core, inp, patient_id, new_messages)
        yield RunErrorEvent(code=err.code, message=err.message)
    except ToolError as err:
        await _persist(core, inp, patient_id, new_messages)
        yield RunErrorEvent(code="TOOL_FAILED", message=str(err))
    except Exception as exc:  # noqa: BLE001
        log.exception("agent run failed")
        yield RunErrorEvent(
            code="INTERNAL_ERROR", message=f"Unexpected error: {type(exc).__name__}"
        )
    finally:
        await core.aclose()


# ---------------------------------------------------------------- helpers
def _oai_call(c: Call) -> dict[str, Any]:
    return {
        "id": c.id,
        "type": "function",
        "function": {"name": c.name, "arguments": c.args or "{}"},
    }


def _agui_call(c: Call) -> dict[str, Any]:
    return _oai_call(c)


async def _emit_result(
    call_id: str, content: str, history: list[dict[str, Any]], new_messages: list[dict[str, Any]]
) -> AsyncIterator[BaseEvent]:
    mid = new_id("tool_")
    history.append({"role": "tool", "tool_call_id": call_id, "content": content})
    new_messages.append({"id": mid, "role": "tool", "toolCallId": call_id, "content": content})
    yield ToolCallResultEvent(message_id=mid, tool_call_id=call_id, content=content, role="tool")


async def _server_tool(
    call: Call,
    ctx: ToolContext,
    history: list[dict[str, Any]],
    new_messages: list[dict[str, Any]],
    citations: list[dict[str, Any]],
) -> AsyncIterator[BaseEvent]:
    step = STEP_NAMES.get(call.name, call.name)
    yield StepStartedEvent(step_name=step)
    args, err = validate(call.name, call.args)
    content: str
    if err:
        content = json.dumps({"error": err})
    else:
        try:
            out = await run_tool(call.name, args, ctx)
        except NoPatientError as exc:
            out = None
            content = json.dumps({"error": str(exc)})
        except ToolError as exc:
            raise ToolError(f"{call.name} failed: {exc}") from exc
        if out is not None:
            for patch in out.deltas:
                yield StateDeltaEvent(delta=patch)
            if out.citations:
                citations.extend(out.citations)
                yield CustomEvent(
                    name="careflow.citations",
                    value={
                        "toolCallId": call.id,
                        "query": getattr(args, "query", None),
                        "citations": out.citations,
                    },
                )
            content = out.content
    async for ev in _emit_result(call.id, content, history, new_messages):
        yield ev
    yield StepFinishedEvent(step_name=step)


async def _proposal(
    call: Call,
    ctx: ToolContext,
    msg_id: str,
    history: list[dict[str, Any]],
    new_messages: list[dict[str, Any]],
    assistant: dict[str, Any],
    hist_msg: dict[str, Any],
    pending: list[str],
) -> AsyncIterator[BaseEvent]:
    """Frontend write proposals. Nothing is written here: the web app shows an approval card and
    performs the write only after the clinician approves."""
    step = "Preparing proposal for approval"
    yield StepStartedEvent(step_name=step)
    args, err = validate(call.name, call.args)
    if err is None and not ctx.patient_id:
        err = "No active patient. Ask the clinician to open a patient chart first."
    if (
        err is None
        and call.name == "propose_soap_save"
        and not any(str(v).strip() for v in ctx.state["soapDraft"].values())
    ):
        err = "There is no SOAP draft to save. Draft the sections first with draft_soap_section."

    warnings: dict[str, Any] | None = None
    if (
        err is None
        and call.name == "propose_clinical_order"
        and isinstance(args, ProposeOrderArgs)
        and args.category == "medication"
    ):
        drug = args.medication_name or args.title
        key = interactions.norm(drug)
        if key not in ctx.checked:  # rule enforced in code: medication orders are always checked
            auto = Call(
                index=-1,
                id=new_id("call_"),
                name="check_drug_interactions",
                args=json.dumps({"medications": [drug]}),
            )
            yield ToolCallStartEvent(
                tool_call_id=auto.id, tool_call_name=auto.name, parent_message_id=msg_id
            )
            yield ToolCallArgsEvent(tool_call_id=auto.id, delta=auto.args)
            yield ToolCallEndEvent(tool_call_id=auto.id)
            assistant.setdefault("toolCalls", []).append(_agui_call(auto))
            hist_msg.setdefault("tool_calls", []).append(_oai_call(auto))
            checked, cerr = validate(auto.name, auto.args)
            try:
                out = await run_tool(auto.name, checked, ctx)
            except NoPatientError as exc:
                out, cerr = None, str(exc)
            async for ev in _emit_result(
                auto.id, out.content if out else json.dumps({"error": cerr}), history, new_messages
            ):
                yield ev
        findings = ctx.findings.get(key, [])
        high = [f for f in findings if f["severity"] == "high"]
        warnings = {
            "findings": findings,
            "highSeverity": bool(high),
            "acknowledgmentRequired": bool(high),
        }
        yield CustomEvent(
            name="careflow.proposalWarnings", value={"toolCallId": call.id, **warnings}
        )

    yield ToolCallStartEvent(
        tool_call_id=call.id, tool_call_name=call.name, parent_message_id=msg_id
    )
    yield ToolCallArgsEvent(tool_call_id=call.id, delta=call.args or "{}")
    yield ToolCallEndEvent(tool_call_id=call.id)
    if err is not None:
        async for ev in _emit_result(call.id, json.dumps({"error": err}), history, new_messages):
            yield ev
    else:
        pid = await ctx.patient()
        await ctx.core.audit(
            f"proposal.{call.name.removeprefix('propose_')}",
            "patient",
            pid,
            {
                "tool_call_id": call.id,
                "args": args.model_dump(),
                "high_severity_warnings": bool(warnings and warnings["highSeverity"]),
            },
        )
        pending.append(call.id)
    yield StepFinishedEvent(step_name=step)


def _data_changed_events(inp: RunAgentInput) -> list[BaseEvent]:
    """When the web app reports an approved write (tool message for a propose_* call), tell every
    connected view to refresh."""
    names: dict[str, str] = {}
    for m in inp.messages:
        for c in getattr(m, "tool_calls", None) or []:
            names[c.id] = c.function.name
    events: list[BaseEvent] = []
    for m in inp.messages:
        if m.role != "tool" or names.get(m.tool_call_id) not in PROPOSAL_TOOLS:
            continue
        try:
            body = json.loads(m.content) if isinstance(m.content, str) else {}
        except json.JSONDecodeError:
            continue
        if isinstance(body, dict) and body.get("status") == "approved":
            events.append(
                CustomEvent(
                    name="careflow.dataChanged",
                    value={
                        "tool": names[m.tool_call_id],
                        "entity": body.get("entity"),
                        "id": body.get("id"),
                    },
                )
            )
    return events


async def _persist(
    core: CoreClient, inp: RunAgentInput, patient_id: str | None, new_messages: list[dict[str, Any]]
) -> None:
    try:
        prior = [m.model_dump(by_alias=True, exclude_none=True, mode="json") for m in inp.messages]
        await core.save_thread(inp.thread_id, patient_id, prior + new_messages)
    except Exception as exc:  # noqa: BLE001
        log.warning("thread persistence failed: %s", exc)
