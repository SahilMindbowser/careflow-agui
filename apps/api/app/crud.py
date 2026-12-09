"""Generic CRUD router factory. Every mutation writes an audit row in the same transaction."""

import uuid
from typing import Any, cast

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import current_actor, write_audit
from app.db import get_session
from app.models import Base
from app.schemas import optional

RESERVED = {"limit", "offset", "q"}


def _coerce(model: type[Base], key: str, value: str) -> Any:
    col = model.__table__.c[key]
    if col.type.__class__.__name__ == "UUID":
        try:
            return uuid.UUID(value)
        except ValueError:
            raise HTTPException(422, f"{key} must be a UUID") from None
    return value


def crud_router(
    *,
    path: str,
    model: type[Base],
    create: type[BaseModel],
    read: type[BaseModel],
    entity: str,
    filters: tuple[str, ...] = (),
    search: tuple[str, ...] = (),
    order_by: str = "id",
    descending: bool = False,
    updatable: bool = True,
    deletable: bool = False,
) -> APIRouter:
    router = APIRouter(prefix=path, tags=[entity])
    update = optional(create, f"{entity}Update")
    order_col = getattr(model, order_by)
    order_expr = order_col.desc() if descending else order_col

    async def get_or_404(session: AsyncSession, item_id: uuid.UUID) -> Any:
        obj = await session.get(model, item_id)
        if obj is None:
            raise HTTPException(404, f"{entity} not found")
        return obj

    async def _commit(session: AsyncSession) -> None:
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            raise HTTPException(409, "Constraint violation (duplicate or bad reference)") from exc

    @router.get("", response_model=list[read])  # type: ignore[valid-type]
    async def list_items(
        request: Request,
        limit: int = 100,
        offset: int = 0,
        q: str | None = None,
        session: AsyncSession = Depends(get_session),
    ) -> Any:
        stmt = select(model)
        for key, value in request.query_params.items():
            if key in RESERVED:
                continue
            if key not in filters:
                raise HTTPException(422, f"Unsupported filter '{key}'")
            stmt = stmt.where(getattr(model, key) == _coerce(model, key, value))
        if q and search:
            stmt = stmt.where(or_(*[getattr(model, f).ilike(f"%{q}%") for f in search]))
        stmt = stmt.order_by(order_expr).limit(min(limit, 500)).offset(offset)
        return (await session.execute(stmt)).scalars().all()

    @router.get("/{item_id}", response_model=read)
    async def get_item(item_id: uuid.UUID, session: AsyncSession = Depends(get_session)) -> Any:
        return await get_or_404(session, item_id)

    @router.post("", response_model=read, status_code=201)
    async def create_item(
        body: create,  # type: ignore[valid-type]
        session: AsyncSession = Depends(get_session),
        actor: str = Depends(current_actor),
    ) -> Any:
        data = cast(BaseModel, body).model_dump(exclude_none=True)
        obj: Any = model(**data)
        session.add(obj)
        try:
            await session.flush()
        except IntegrityError as exc:
            await session.rollback()
            raise HTTPException(409, "Constraint violation (duplicate or bad reference)") from exc
        await write_audit(
            session,
            actor=actor,
            action=f"{entity}.create",
            entity_type=entity,
            entity_id=obj.id,
            details={"after": jsonable_encoder(data)},
        )
        await _commit(session)
        return obj

    if updatable:

        @router.patch("/{item_id}", response_model=read)
        async def update_item(
            item_id: uuid.UUID,
            body: update,  # type: ignore[valid-type]
            session: AsyncSession = Depends(get_session),
            actor: str = Depends(current_actor),
        ) -> Any:
            obj = await get_or_404(session, item_id)
            changes = cast(BaseModel, body).model_dump(exclude_unset=True)
            before = {k: getattr(obj, k) for k in changes}
            for k, v in changes.items():
                setattr(obj, k, v)
            await write_audit(
                session,
                actor=actor,
                action=f"{entity}.update",
                entity_type=entity,
                entity_id=item_id,
                details=jsonable_encoder({"before": before, "after": changes}),
            )
            await _commit(session)
            return obj

    if deletable:

        @router.delete("/{item_id}", status_code=204)
        async def delete_item(
            item_id: uuid.UUID,
            session: AsyncSession = Depends(get_session),
            actor: str = Depends(current_actor),
        ) -> None:
            obj = await get_or_404(session, item_id)
            await write_audit(
                session,
                actor=actor,
                action=f"{entity}.delete",
                entity_type=entity,
                entity_id=item_id,
            )
            await session.delete(obj)
            await _commit(session)

    return router
