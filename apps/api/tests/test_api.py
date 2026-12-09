import uuid

import pytest


async def audit(client, **params):  # type: ignore[no-untyped-def]
    r = await client.get("/api/audit-logs", params=params)
    assert r.status_code == 200
    return r.json()


# ---------- patients ----------
async def test_patient_crud_and_search(client, mk):
    p = await mk.patient("A-1", first_name="Elena", last_name="Vance")
    await mk.patient("A-2", first_name="Marcus", last_name="Webb")

    assert (await client.get(f"/api/patients/{p['id']}")).json()["mrn"] == "A-1"
    assert [
        x["last_name"] for x in (await client.get("/api/patients", params={"q": "vanc"})).json()
    ] == ["Vance"]
    assert len((await client.get("/api/patients", params={"q": "A-"})).json()) == 2

    r = await client.patch(f"/api/patients/{p['id']}", json={"blood_type": "A+"})
    assert r.status_code == 200 and r.json()["blood_type"] == "A+"
    assert r.json()["first_name"] == "Elena"  # untouched fields preserved


async def test_patient_validation_and_duplicate_mrn(client, mk):
    await mk.patient("DUP")
    r = await client.post(
        "/api/patients",
        json={
            "mrn": "DUP",
            "first_name": "X",
            "last_name": "Y",
            "dob": "1990-01-01",
            "sex": "male",
        },
    )
    assert r.status_code == 409
    bad = await client.post(
        "/api/patients",
        json={"mrn": "Z", "first_name": "", "last_name": "Y", "dob": "nope", "sex": "robot"},
    )
    assert bad.status_code == 422


async def test_not_found_and_bad_filter(client):
    assert (await client.get(f"/api/patients/{uuid.uuid4()}")).status_code == 404
    assert (await client.get("/api/patients", params={"bogus": "1"})).status_code == 422
    assert (await client.get("/api/vitals", params={"patient_id": "not-a-uuid"})).status_code == 422


# ---------- encounters ----------
async def test_encounter_lifecycle(client, mk):
    p = await mk.patient()
    e = await mk.encounter(p["id"], triage_level=2)
    assert e["status"] == "open"
    assert (await client.get("/api/encounters", params={"status": "open"})).json()[0]["id"] == e[
        "id"
    ]

    closed = await client.post(f"/api/encounters/{e['id']}/close")
    assert (
        closed.status_code == 200
        and closed.json()["status"] == "closed"
        and closed.json()["closed_at"]
    )
    assert (await client.post(f"/api/encounters/{e['id']}/close")).status_code == 409
    assert (
        await client.post(
            "/api/encounters",
            json={"patient_id": p["id"], "encounter_type": "ED", "triage_level": 9},
        )
    ).status_code == 422


async def test_encounter_requires_real_patient(client):
    r = await client.post(
        "/api/encounters", json={"patient_id": str(uuid.uuid4()), "encounter_type": "ED"}
    )
    assert r.status_code == 409


# ---------- vitals, labs, meds, allergies ----------
async def test_vitals_labs_meds_allergies(client, mk):
    p = await mk.patient()
    pid = p["id"]
    assert (
        await client.post(
            "/api/vitals",
            json={"patient_id": pid, "code": "Heart rate", "value": "102", "unit": "bpm"},
        )
    ).status_code == 201
    assert (
        await client.post(
            "/api/labs",
            json={"patient_id": pid, "test_name": "Troponin I", "value": "0.42", "flag": "high"},
        )
    ).status_code == 201
    med = (
        await client.post(
            "/api/medications", json={"patient_id": pid, "name": "Warfarin", "dose": "5 mg"}
        )
    ).json()
    assert med["status"] == "active"
    al = (
        await client.post(
            "/api/allergies",
            json={"patient_id": pid, "substance": "Penicillin", "severity": "severe"},
        )
    ).json()

    await client.patch(f"/api/medications/{med['id']}", json={"status": "held"})
    assert (
        await client.get("/api/medications", params={"patient_id": pid, "status": "held"})
    ).json()[0]["name"] == "Warfarin"
    assert (await client.get("/api/labs", params={"patient_id": pid, "flag": "high"})).json()[0][
        "test_name"
    ] == "Troponin I"
    assert (
        await client.patch(f"/api/medications/{med['id']}", json={"status": "bogus"})
    ).status_code == 422

    assert (await client.delete(f"/api/allergies/{al['id']}")).status_code == 204
    assert (await client.get("/api/allergies", params={"patient_id": pid})).json() == []


# ---------- SOAP notes ----------
async def test_soap_upsert_versioning_and_conflict(client, mk):
    e = await mk.encounter((await mk.patient())["id"])
    url = f"/api/encounters/{e['id']}/soap-note"
    assert (await client.get(url)).status_code == 404

    first = (await client.put(url, json={"subjective": "Chest pain"})).json()
    assert first["version"] == 1
    second = await client.put(
        url, json={"subjective": "Chest pain", "plan": "ECG", "expected_version": 1}
    )
    assert second.json()["version"] == 2 and second.json()["plan"] == "ECG"
    stale = await client.put(url, json={"plan": "x", "expected_version": 1})
    assert stale.status_code == 409
    assert (await client.get(url)).json()["version"] == 2
    assert (
        await client.put(f"/api/encounters/{uuid.uuid4()}/soap-note", json={})
    ).status_code == 404


# ---------- orders ----------
async def test_order_decision_workflow(client, mk):
    p = await mk.patient()
    body = {
        "patient_id": p["id"],
        "category": "lab",
        "title": "Troponin series",
        "priority": "stat",
        "proposed_by": "copilot",
    }
    o = (await client.post("/api/orders", json=body)).json()
    assert o["status"] == "pending"

    d = await client.post(
        f"/api/orders/{o['id']}/decision", json={"decision": "approved", "note": "Agree"}
    )
    assert d.json()["status"] == "approved" and d.json()["decision_note"] == "Agree"
    assert (
        await client.post(f"/api/orders/{o['id']}/decision", json={"decision": "rejected"})
    ).status_code == 409
    assert (
        await client.post(f"/api/orders/{o['id']}/decision", json={"decision": "placed"})
    ).json()["status"] == "placed"
    assert (
        await client.post(f"/api/orders/{uuid.uuid4()}/decision", json={"decision": "approved"})
    ).status_code == 404
    assert (
        await client.patch(f"/api/orders/{o['id']}", json={"title": "x"})
    ).status_code == 405  # immutable except via decision

    logs = await audit(client, entity_type="order", entity_id=o["id"])
    assert {a["action"] for a in logs} == {"order.create", "order.approved", "order.placed"}


async def test_rejected_order_records_note_and_audit(client, mk):
    p = await mk.patient()
    o = (
        await client.post(
            "/api/orders", json={"patient_id": p["id"], "category": "imaging", "title": "CT"}
        )
    ).json()
    d = await client.post(
        f"/api/orders/{o['id']}/decision", json={"decision": "rejected", "note": "Not indicated"}
    )
    assert d.json()["status"] == "rejected"
    assert any(
        a["action"] == "order.rejected" and a["details_json"]["note"] == "Not indicated"
        for a in await audit(client)
    )


# ---------- appointments ----------
async def test_appointments(client, mk):
    p = await mk.patient()
    c = await mk.clinician()
    body = {
        "patient_id": p["id"],
        "clinician_id": c["id"],
        "department": "Cardiology",
        "scheduled_at": "2026-12-20T09:30:00Z",
        "reason": "Follow-up",
    }
    a = (await client.post("/api/appointments", json=body)).json()
    assert a["status"] == "scheduled"
    await client.patch(f"/api/appointments/{a['id']}", json={"status": "cancelled"})
    assert (await client.get("/api/appointments", params={"status": "cancelled"})).json()[0][
        "id"
    ] == a["id"]
    assert (await client.delete(f"/api/appointments/{a['id']}")).status_code == 204


# ---------- audit ----------
async def test_every_mutation_is_audited_with_actor(client, mk):
    clin = await mk.clinician()
    h = {"X-Clinician-Id": clin["id"]}
    p = (
        await client.post(
            "/api/patients",
            headers=h,
            json={
                "mrn": "AU-1",
                "first_name": "A",
                "last_name": "B",
                "dob": "1970-01-01",
                "sex": "male",
            },
        )
    ).json()
    await client.patch(f"/api/patients/{p['id']}", headers=h, json={"blood_type": "O+"})
    e = (
        await client.post(
            "/api/encounters", headers=h, json={"patient_id": p["id"], "encounter_type": "ED"}
        )
    ).json()
    await client.post(f"/api/encounters/{e['id']}/close", headers=h)
    await client.put(f"/api/encounters/{e['id']}/soap-note", headers=h, json={"plan": "x"})

    actions = {a["action"] for a in await audit(client) if a["actor_id"] == clin["id"]}
    assert {
        "patient.create",
        "patient.update",
        "encounter.create",
        "encounter.close",
        "soap_note.create",
    } <= actions

    upd = next(a for a in await audit(client, action="patient.update"))
    assert upd["details_json"]["after"] == {"blood_type": "O+"} and upd["details_json"][
        "before"
    ] == {"blood_type": None}


async def test_failed_mutation_leaves_no_audit_row(client):
    await client.post(
        "/api/encounters", json={"patient_id": str(uuid.uuid4()), "encounter_type": "ED"}
    )
    assert await audit(client, action="encounter.create") == []


async def test_audit_events_endpoint_accepts_only_proposal_and_approval(client):
    ok = await client.post(
        "/api/audit-events",
        json={
            "action": "approval.appointment.rejected",
            "entity_type": "appointment",
            "details": {"note": "No capacity"},
        },
    )
    assert ok.status_code == 201 and ok.json()["details_json"]["note"] == "No capacity"
    assert (
        await client.post(
            "/api/audit-events", json={"action": "patient.delete", "entity_type": "patient"}
        )
    ).status_code == 422


# ---------- drug interactions ----------
async def test_interactions_endpoint_reads_curated_table(client, test_engine):
    from sqlalchemy import text

    async with test_engine.begin() as c:
        await c.execute(
            text(
                "INSERT INTO drug_interactions (id, drug_a, drug_b, severity) VALUES (gen_random_uuid(), 'Warfarin', 'Aspirin', 'high')"
            )
        )
    r = await client.get("/api/drug-interactions", params={"drug": "aspirin"})
    assert r.json()[0]["severity"] == "high"
    assert (await client.get("/api/drug-interactions", params={"drug": "zzz"})).json() == []


@pytest.mark.parametrize(
    "path",
    [
        "patients",
        "encounters",
        "vitals",
        "labs",
        "medications",
        "allergies",
        "orders",
        "appointments",
        "clinicians",
    ],
)
async def test_list_endpoints_empty(client, path):
    r = await client.get(f"/api/{path}")
    assert r.status_code == 200 and r.json() == []
