SOP = """# Hospital NSTEMI Escalation SOP

Patients with chest pain and elevated troponin must receive aspirin 324 mg unless allergic.

## Escalation

Escalate to cardiology within 30 minutes for rising troponin or ongoing ischemic pain.
Heparin infusion is started per the anticoagulation protocol.
"""


async def upload(client, title="NSTEMI SOP", content=SOP, category="hospital_sop"):
    r = await client.post(
        "/api/knowledge/documents", json={"title": title, "category": category, "content": content}
    )
    assert r.status_code == 201, r.text
    return r.json()


async def search(client, query, **kw):
    r = await client.post("/api/knowledge/search", json={"query": query, **kw})
    assert r.status_code == 200, r.text
    return r.json()


async def test_upload_search_and_hybrid_fields(client):
    doc = await upload(client)
    assert doc["version"] == 1 and doc["chunk_count"] >= 1
    hits = await search(client, "aspirin troponin chest pain")
    assert hits and hits[0]["document_title"] == "NSTEMI SOP"
    top = hits[0]
    assert top["semantic_rank"] == 1 and top["keyword_rank"] == 1  # found by both retrievers
    assert {"chunk_id", "category", "version", "score", "excerpt"} <= top.keys()


async def test_category_filter(client):
    await upload(client)
    await upload(
        client,
        title="Warfarin monograph",
        category="drug_monograph",
        content="Warfarin interacts with aspirin and raises bleeding risk.",
    )
    assert {h["category"] for h in await search(client, "aspirin", category="drug_monograph")} == {
        "drug_monograph"
    }


async def test_reupload_creates_new_version_and_search_uses_latest(client):
    v1 = await upload(client, content="Old protocol: give morphine for chest pain.")
    v2 = await upload(client, content="New protocol: give aspirin for chest pain.")
    assert (v1["version"], v2["version"]) == (1, 2)
    docs = (await client.get("/api/knowledge/documents")).json()
    assert {(d["version"], d["is_latest"]) for d in docs} == {(1, False), (2, True)}  # old kept
    assert {h["version"] for h in await search(client, "chest pain protocol")} == {2}
    assert {h["version"] for h in await search(client, "chest pain protocol", versions="all")} == {
        1,
        2,
    }


async def test_upload_validation(client):
    assert (
        await client.post(
            "/api/knowledge/documents", json={"title": "x", "category": "nope", "content": "y"}
        )
    ).status_code == 422
    assert (
        await client.post(
            "/api/knowledge/documents",
            json={"title": "x", "category": "guideline", "content": "   "},
        )
    ).status_code == 422


async def test_note_search_is_patient_scoped(client, mk):
    a, b = await mk.patient("SC-A"), await mk.patient("SC-B")
    for p, text in (
        (a, "Patient A has severe chest pain and troponin elevation."),
        (b, "Patient B also reports chest pain with elevated troponin."),
    ):
        e = await mk.encounter(p["id"])
        assert (
            await client.put(f"/api/encounters/{e['id']}/soap-note", json={"subjective": text})
        ).status_code == 200
    assert (await client.post("/api/knowledge/reindex-notes")).json()["chunks_written"] == 2

    for p, marker in ((a, "Patient A"), (b, "Patient B")):
        r = await client.post(
            f"/api/patients/{p['id']}/notes/search", json={"query": "chest pain troponin"}
        )
        hits = r.json()
        assert len(hits) == 1 and marker in hits[0]["content"]
        assert {h["patient_id"] for h in hits} == {p["id"]}  # never another patient's notes


async def test_note_search_is_audited_and_missing_patient_404(client, mk):
    p = await mk.patient("AU-N")
    await client.post(f"/api/patients/{p['id']}/notes/search", json={"query": "anything"})
    logs = (await client.get("/api/audit-logs", params={"action": "note.search"})).json()
    assert logs and logs[0]["entity_id"] == p["id"]
    import uuid

    assert (
        await client.post(f"/api/patients/{uuid.uuid4()}/notes/search", json={"query": "x"})
    ).status_code == 404


async def test_embeddings_unavailable_is_503_and_nothing_written(client):
    from app.embeddings import EmbeddingError, get_embedder
    from app.main import app

    async def broken(_):
        raise EmbeddingError("no key")

    app.dependency_overrides[get_embedder] = lambda: broken
    r = await client.post(
        "/api/knowledge/documents",
        json={"title": "T", "category": "guideline", "content": "hello world"},
    )
    assert r.status_code == 503 and "EMBEDDING_UNAVAILABLE" in r.json()["detail"]
    app.dependency_overrides.pop(get_embedder)
    assert (await client.get("/api/knowledge/documents")).json() == []  # no partial write
