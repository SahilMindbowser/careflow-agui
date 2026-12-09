from typing import Any

from fastapi import Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog


async def current_actor(x_clinician_id: str | None = Header(default=None)) -> str:
    """Phase 1: dev-only clinician selector. Phase 2 replaces this with real sign-in."""
    return x_clinician_id or "system"


async def write_audit(
    session: AsyncSession,
    *,
    actor: str,
    action: str,
    entity_type: str,
    entity_id: object | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Adds an audit row in the caller's transaction (commits or rolls back with the change)."""
    session.add(
        AuditLog(
            actor_id=actor,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            details_json=details or {},
        )
    )
