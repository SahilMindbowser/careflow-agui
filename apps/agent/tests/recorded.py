"""Recorded model turns in OpenAI `chat.completion.chunk` streaming format.

Hand-authored from the documented wire format; replace/augment with real traces exported from the
DEV Inspector once available. They are replayed through the real SDK -> event mapping."""

import json
from typing import Any


def chunk(delta: dict[str, Any], finish: str | None = None) -> dict[str, Any]:
    return {
        "id": "gen-test",
        "object": "chat.completion.chunk",
        "created": 0,
        "model": "test-model",
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
    }


def text_turn(*pieces: str) -> list[dict[str, Any]]:
    return [
        chunk({"role": "assistant", "content": ""}),
        *[chunk({"content": p}) for p in pieces],
        chunk({}, "stop"),
    ]


def tool_turn(
    *calls: tuple[str, dict[str, Any] | str], text: str | None = None, split: int = 3
) -> list[dict[str, Any]]:
    """One assistant turn that calls tools. Arguments are streamed in `split` fragments."""
    out = [chunk({"role": "assistant", "content": text or ""})]
    for i, (name, args) in enumerate(calls):
        raw = args if isinstance(args, str) else json.dumps(args)
        size = max(1, len(raw) // split)
        frags = [raw[k : k + size] for k in range(0, len(raw), size)]
        out.append(
            chunk(
                {
                    "tool_calls": [
                        {
                            "index": i,
                            "id": f"call_{name}_{i}",
                            "type": "function",
                            "function": {"name": name, "arguments": ""},
                        }
                    ]
                }
            )
        )
        for f in frags:
            out.append(chunk({"tool_calls": [{"index": i, "function": {"arguments": f}}]}))
    out.append(chunk({}, "tool_calls"))
    return out
