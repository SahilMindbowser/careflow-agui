"""Endpoints with behaviour beyond plain CRUD."""

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.audit import current_actor, write_audit
from app.db import get_session, get_sessionmaker
from app.embeddings import Embedder, get_embedder
from app.knowledge import index_soap_note
from app.models import AgentThread, AuditLog, ClinicalOrder, DrugInteraction, Encounter, SoapNote
from app.schemas import (
    AgentThreadRead,
    AgentThreadWrite,
    AuditEventCreate,
    AuditRead,
    EncounterRead,
    InteractionRead,
    OrderDecision,
    OrderRead,
    SoapNoteRead,
    SoapNoteWrite,
)

router = APIRouter()
log = logging.getLogger("careflow.clinical")


async def _index_note(
    maker: async_sessionmaker[AsyncSession], embed: Embedder, encounter_id: uuid.UUID
) -> None:
    """Best-effort: saving never depends on AI. Failures are logged; /reindex-notes backfills."""
    try:
        async with maker() as s:
            await index_soap_note(s, embed, encounter_id)
    except Exception as exc:  # noqa: BLE001
        log.warning("SOAP note indexing skipped for %s: %s", encounter_id, exc)


# ---- Encounters
@router.post("/encounters/{encounter_id}/close", response_model=EncounterRead, tags=["encounter"])
async def close_encounter(
    encounter_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    actor: str = Depends(current_actor),
) -> Any:
    enc = await session.get(Encounter, encounter_id)
    if enc is None:
        raise HTTPException(404, "encounter not found")
    if enc.status == "closed":
        raise HTTPException(409, "encounter already closed")
    enc.status = "closed"
    enc.closed_at = datetime.now(UTC)
    await write_audit(
        session,
        actor=actor,
        action="encounter.close",
        entity_type="encounter",
        entity_id=encounter_id,
    )
    await session.commit()
    return enc


# ---- SOAP notes (one per encounter, versioned)
@router.get("/encounters/{encounter_id}/soap-note", response_model=SoapNoteRead, tags=["soap"])
async def get_soap(encounter_id: uuid.UUID, session: AsyncSession = Depends(get_session)) -> Any:
    note = (
        await session.execute(select(SoapNote).where(SoapNote.encounter_id == encounter_id))
    ).scalar_one_or_none()
    if note is None:
        raise HTTPException(404, "no SOAP note for this encounter")
    return note


@router.put("/encounters/{encounter_id}/soap-note", response_model=SoapNoteRead, tags=["soap"])
async def save_soap(
    encounter_id: uuid.UUID,
    body: SoapNoteWrite,
    background: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    actor: str = Depends(current_actor),
    maker: async_sessionmaker[AsyncSession] = Depends(get_sessionmaker),
    embed: Embedder = Depends(get_embedder),
) -> Any:
    if await session.get(Encounter, encounter_id) is None:
        raise HTTPException(404, "encounter not found")
    note = (
        await session.execute(select(SoapNote).where(SoapNote.encounter_id == encounter_id))
    ).scalar_one_or_none()
    fields = body.model_dump(exclude={"expected_version"})
    updater = uuid.UUID(actor) if _is_uuid(actor) else None
    if note is None:
        note = SoapNote(encounter_id=encounter_id, updated_by=updater, version=1, **fields)
        session.add(note)
        action = "soap_note.create"
    else:
        if body.expected_version is not None and body.expected_version != note.version:
            raise HTTPException(409, f"version conflict: stored version is {note.version}")
        for k, v in fields.items():
            setattr(note, k, v)
        note.version += 1
        note.updated_by = updater
        note.updated_at = datetime.now(UTC)
        action = "soap_note.update"
    await session.flush()
    await write_audit(
        session,
        actor=actor,
        action=action,
        entity_type="soap_note",
        entity_id=note.id,
        details={"encounter_id": str(encounter_id), "version": note.version},
    )
    await session.commit()
    background.add_task(_index_note, maker, embed, encounter_id)
    return note


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True


# ---- Orders: decision workflow
@router.post("/orders/{order_id}/decision", response_model=OrderRead, tags=["order"])
async def decide_order(
    order_id: uuid.UUID,
    body: OrderDecision,
    session: AsyncSession = Depends(get_session),
    actor: str = Depends(current_actor),
) -> Any:
    order = await session.get(ClinicalOrder, order_id)
    if order is None:
        raise HTTPException(404, "order not found")
    allowed = {"pending": {"approved", "rejected"}, "approved": {"placed"}}
    if body.decision not in allowed.get(order.status, set()):
        raise HTTPException(409, f"cannot move order from '{order.status}' to '{body.decision}'")
    before = order.status
    order.status = body.decision
    order.decision_note = body.note
    if _is_uuid(actor):
        order.decided_by = uuid.UUID(actor)
    await write_audit(
        session,
        actor=actor,
        action=f"order.{body.decision}",
        entity_type="order",
        entity_id=order_id,
        details={"from": before, "note": body.note},
    )
    await session.commit()
    return order


# ---- Drug interactions (read-only curated reference)
@router.get("/drug-interactions", response_model=list[InteractionRead], tags=["reference"])
async def list_interactions(
    drug: str | None = None, session: AsyncSession = Depends(get_session)
) -> Any:
    stmt = select(DrugInteraction).order_by(DrugInteraction.drug_a, DrugInteraction.drug_b)
    if drug:
        like = f"%{drug}%"
        stmt = stmt.where(DrugInteraction.drug_a.ilike(like) | DrugInteraction.drug_b.ilike(like))
    return (await session.execute(stmt)).scalars().all()


# ---- Audit
@router.get("/audit-logs", response_model=list[AuditRead], tags=["audit"])
async def list_audit(
    entity_type: str | None = None,
    entity_id: str | None = None,
    action: str | None = None,
    limit: int = 100,
    session: AsyncSession = Depends(get_session),
) -> Any:
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(min(limit, 500))
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    return (await session.execute(stmt)).scalars().all()


@router.post("/audit-events", response_model=AuditRead, status_code=201, tags=["audit"])
async def record_audit_event(
    body: AuditEventCreate,
    session: AsyncSession = Depends(get_session),
    actor: str = Depends(current_actor),
) -> Any:
    """Lets the web app record copilot proposals and approve/reject decisions (e.g. a rejected
    appointment, which creates no appointment row). Only `proposal.*` / `approval.*` allowed."""
    row = AuditLog(
        actor_id=actor,
        action=body.action,
        entity_type=body.entity_type,
        entity_id=body.entity_id,
        details_json=jsonable_encoder(body.details),
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


# ---- Agent threads (owned by the Core API so one service owns the schema)
@router.put("/agent-threads/{thread_id}", response_model=AgentThreadRead, tags=["agent"])
async def save_thread(
    thread_id: str,
    body: AgentThreadWrite,
    session: AsyncSession = Depends(get_session),
    actor: str = Depends(current_actor),
) -> Any:
    thread = await session.get(AgentThread, thread_id)
    clinician = uuid.UUID(actor) if _is_uuid(actor) else None
    if thread is None:
        thread = AgentThread(
            thread_id=thread_id, patient_id=body.patient_id, clinician_id=clinician
        )
        session.add(thread)
    thread.messages_json = body.messages
    if body.patient_id:
        thread.patient_id = body.patient_id
    await session.commit()
    await session.refresh(thread)
    return thread


@router.get("/agent-threads/{thread_id}", response_model=AgentThreadRead, tags=["agent"])
async def get_thread(thread_id: str, session: AsyncSession = Depends(get_session)) -> Any:
    thread = await session.get(AgentThread, thread_id)
    if thread is None:
        raise HTTPException(404, "thread not found")
    return thread
