"""HTTP client for the Core API. The agent never touches clinical tables directly."""

from typing import Any

import httpx


class ToolError(Exception):
    """A tool could not complete (Core API down, 4xx/5xx...). Becomes RUN_ERROR TOOL_FAILED."""


class CoreClient:
    def __init__(
        self,
        base_url: str,
        actor: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        headers = {"X-Clinician-Id": actor} if actor else {}
        self._http = httpx.AsyncClient(
            base_url=base_url, headers=headers, timeout=30, transport=transport
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def request(
        self, method: str, path: str, *, json: Any = None, params: dict[str, Any] | None = None
    ) -> Any:
        try:
            r = await self._http.request(method, path, json=json, params=params)
        except httpx.HTTPError as exc:
            raise ToolError(f"Core API unreachable ({type(exc).__name__})") from exc
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail", r.text)
            except ValueError:
                detail = r.text
            raise ToolError(f"Core API {r.status_code}: {str(detail)[:200]}")
        return r.json()

    async def get(self, path: str, **params: Any) -> Any:
        return await self.request(
            "GET", path, params={k: v for k, v in params.items() if v is not None}
        )

    async def post(self, path: str, body: Any) -> Any:
        return await self.request("POST", path, json=body)

    async def audit(
        self, action: str, entity_type: str, entity_id: str | None, details: dict[str, Any]
    ) -> None:
        """Fail closed: a patient-linked read or proposal without an audit row is an error."""
        await self.post(
            "/api/audit-events",
            {
                "action": action,
                "entity_type": entity_type,
                "entity_id": entity_id,
                "details": details,
            },
        )

    async def save_thread(
        self, thread_id: str, patient_id: str | None, messages: list[Any]
    ) -> None:
        await self.request(
            "PUT",
            f"/api/agent-threads/{thread_id}",
            json={"patient_id": patient_id, "messages": messages},
        )
