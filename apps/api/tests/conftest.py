"""Integration tests run against the real Postgres in DATABASE_URL, but inside a throwaway
`careflow_test` schema (created up front, dropped at the end). Real data is never touched."""

from collections.abc import AsyncIterator

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from app.config import settings
from app.db import get_session, get_sessionmaker
from app.embeddings import get_embedder
from app.main import app
from app.models import Base
from tests.fake_embed import fake_embed

SCHEMA = "careflow_test"


@pytest_asyncio.fixture(scope="session")
async def test_engine() -> AsyncIterator[AsyncEngine]:
    eng = create_async_engine(
        settings.database_url,
        pool_size=5,
        pool_pre_ping=True,
        connect_args={"ssl": "require", "statement_cache_size": 0},
    )

    @event.listens_for(eng.sync_engine, "connect")
    def _set_path(dbapi_conn, _rec):  # type: ignore[no-untyped-def]
        cur = dbapi_conn.cursor()
        cur.execute(f"SET search_path TO {SCHEMA}, public, extensions")
        cur.close()

    async with eng.begin() as conn:
        await conn.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
        await conn.execute(text(f"CREATE SCHEMA {SCHEMA}"))
    async with eng.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, checkfirst=False))
    yield eng
    async with eng.begin() as conn:
        await conn.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
    await eng.dispose()


@pytest_asyncio.fixture
async def clean(test_engine: AsyncEngine) -> AsyncIterator[None]:
    yield
    names = ", ".join(t.name for t in Base.metadata.sorted_tables)
    async with test_engine.begin() as conn:
        # Safety: never truncate anything outside the throwaway schema.
        schema = (await conn.execute(text("SELECT current_schema()"))).scalar()
        has = (
            await conn.execute(
                text("SELECT count(*) FROM pg_tables WHERE schemaname=current_schema() AND tablename='patients'")
            )
        ).scalar()
        assert schema == SCHEMA and has == 1, f"refusing to truncate schema {schema}"
        await conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))


@pytest_asyncio.fixture
async def client(test_engine: AsyncEngine, clean: None) -> AsyncIterator[httpx.AsyncClient]:
    maker = async_sessionmaker(test_engine, expire_on_commit=False)

    async def override() -> AsyncIterator:  # type: ignore[type-arg]
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    app.dependency_overrides[get_sessionmaker] = lambda: maker
    app.dependency_overrides[get_embedder] = lambda: fake_embed
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def mk(client: httpx.AsyncClient):  # type: ignore[no-untyped-def]
    """Factory helpers that create prerequisite rows through the API."""

    async def clinician(name: str = "Dr. Test") -> dict:  # type: ignore[type-arg]
        r = await client.post(
            "/api/clinicians", json={"name": name, "role": "attending", "department": "Cardiology"}
        )
        assert r.status_code == 201, r.text
        return r.json()

    async def patient(mrn: str = "T-1", **kw) -> dict:  # type: ignore[no-untyped-def,type-arg]
        body = {
            "mrn": mrn,
            "first_name": "Test",
            "last_name": "Patient",
            "dob": "1980-01-01",
            "sex": "female",
            **kw,
        }
        r = await client.post("/api/patients", json=body)
        assert r.status_code == 201, r.text
        return r.json()

    async def encounter(patient_id: str, **kw) -> dict:  # type: ignore[no-untyped-def,type-arg]
        body = {
            "patient_id": patient_id,
            "encounter_type": "Emergency",
            "chief_complaint": "Chest pain",
            **kw,
        }
        r = await client.post("/api/encounters", json=body)
        assert r.status_code == 201, r.text
        return r.json()

    class Mk:
        pass

    o = Mk()
    o.clinician, o.patient, o.encounter = clinician, patient, encounter  # type: ignore[attr-defined]
    return o
