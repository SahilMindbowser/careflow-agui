"""AG-UI messages -> OpenAI chat messages, repaired so providers never reject the history."""

from typing import Any

from ag_ui.core import Message

MAX_MESSAGES = 30
NO_RESULT = '{"status":"no_result","note":"The clinician has not acted on this proposal."}'


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(getattr(p, "text", "") or "" for p in content)
    return ""


def convert(messages: list[Message]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in messages:
        role = m.role
        if role in ("system", "developer"):
            out.append({"role": "system", "content": _text(m.content)})
        elif role == "user":
            out.append({"role": "user", "content": _text(m.content)})
        elif role == "assistant":
            msg: dict[str, Any] = {"role": "assistant", "content": _text(m.content) or None}
            calls = getattr(m, "tool_calls", None) or []
            if calls:
                msg["tool_calls"] = [
                    {
                        "id": c.id,
                        "type": "function",
                        "function": {
                            "name": c.function.name,
                            "arguments": c.function.arguments or "{}",
                        },
                    }
                    for c in calls
                ]
            out.append(msg)
        elif role == "tool":
            body = _text(m.content)
            err = getattr(m, "error", None)
            out.append(
                {
                    "role": "tool",
                    "tool_call_id": getattr(m, "tool_call_id", ""),
                    "content": f"ERROR: {err}" if err else body,
                }
            )
    return repair(out)


def repair(msgs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every assistant tool_call needs a tool reply right after it, and no tool message may be
    orphaned. A pending approval card the clinician ignored becomes an explicit 'no result'."""
    fixed: list[dict[str, Any]] = []
    i = 0
    while i < len(msgs):
        m = msgs[i]
        if m["role"] == "tool":  # orphan (its assistant call is missing)
            i += 1
            continue
        fixed.append(m)
        i += 1
        if m["role"] == "assistant" and m.get("tool_calls"):
            wanted = [c["id"] for c in m["tool_calls"]]
            replies: dict[str, dict[str, Any]] = {}
            while i < len(msgs) and msgs[i]["role"] == "tool":
                replies[msgs[i]["tool_call_id"]] = msgs[i]
                i += 1
            for cid in wanted:
                fixed.append(
                    replies.get(cid) or {"role": "tool", "tool_call_id": cid, "content": NO_RESULT}
                )
    return _clip(fixed)


def _clip(msgs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if len(msgs) <= MAX_MESSAGES:
        return msgs
    tail = msgs[-MAX_MESSAGES:]
    for k, m in enumerate(tail):  # start at a user message so tool pairs are never split
        if m["role"] == "user":
            return tail[k:]
    return tail
