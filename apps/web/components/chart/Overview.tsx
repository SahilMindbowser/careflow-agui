"use client";
import { useState } from "react";
import { Badge, Button, Card, flagTone } from "@/components/ui";
import { post } from "@/lib/api";
import { fmtDateTime, since } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Appointment, Encounter, Lab, Medication, Order, Patient, Vital } from "@/lib/types";

export function Overview({ patient, active }: { patient: Patient; active: Encounter | null }) {
  const id = patient.id;
  const vitals = useApi<Vital[]>(`/api/vitals?patient_id=${id}&limit=6`);
  const labs = useApi<Lab[]>(`/api/labs?patient_id=${id}&limit=6`);
  const meds = useApi<Medication[]>(`/api/medications?patient_id=${id}&status=active`);
  const appts = useApi<Appointment[]>(`/api/appointments?patient_id=${id}&status=scheduled`);
  const orders = useApi<Order[]>(`/api/orders?patient_id=${id}&limit=5`);
  const [err, setErr] = useState<string | null>(null);

  async function discharge() {
    if (!active || !confirm("Discharge this patient and close the encounter?")) return;
    try { await post(`/api/encounters/${active.id}/close`); } catch (e) { setErr((e as Error).message); }
  }

  return (
    <div className="grid gap-4 md:grid-cols-2">
      <Card title="Current encounter" className="md:col-span-2" action={active && <Button variant="secondary" onClick={discharge}>Discharge</Button>}>
        {err && <p className="mb-2 text-sm text-red-600" role="alert">{err}</p>}
        {active ? (
          <p className="text-sm">
            <span className="font-medium">{active.chief_complaint ?? "No chief complaint"}</span>
            <span className="text-slate-500"> · {active.encounter_type} · Room {active.room ?? "–"} · Triage {active.triage_level ?? "–"} · started {since(active.started_at)} ago</span>
          </p>
        ) : <p className="text-sm text-slate-500">No open encounter. Admit the patient from the Encounters tab.</p>}
      </Card>
      <Card title="Latest vitals">
        {vitals.data?.length ? (
          <ul className="space-y-1 text-sm">
            {vitals.data.map((v) => (
              <li key={v.id} className="flex justify-between">
                <span>{v.code}</span>
                <span><b>{v.value}</b> {v.unit} {v.status && v.status !== "normal" && <Badge tone={flagTone(v.status)}>{v.status}</Badge>}</span>
              </li>
            ))}
          </ul>
        ) : <p className="text-sm text-slate-500">No vitals recorded.</p>}
      </Card>
      <Card title="Latest labs">
        {labs.data?.length ? (
          <ul className="space-y-1 text-sm">
            {labs.data.map((l) => (
              <li key={l.id} className="flex justify-between">
                <span>{l.test_name}</span>
                <span><b>{l.value}</b> {l.unit} {l.flag && l.flag !== "normal" && <Badge tone={flagTone(l.flag)}>{l.flag}</Badge>}</span>
              </li>
            ))}
          </ul>
        ) : <p className="text-sm text-slate-500">No lab results.</p>}
      </Card>
      <Card title="Active medications">
        {meds.data?.length ? (
          <ul className="space-y-1 text-sm">{meds.data.map((m) => <li key={m.id}><b>{m.name}</b> {m.dose} {m.frequency}</li>)}</ul>
        ) : <p className="text-sm text-slate-500">No active medications.</p>}
      </Card>
      <Card title="Upcoming appointments & recent orders">
        <ul className="space-y-1 text-sm">
          {appts.data?.map((a) => <li key={a.id}>{fmtDateTime(a.scheduled_at)} · {a.department}</li>)}
          {orders.data?.map((o) => <li key={o.id}>{o.title} <Badge tone={o.status === "rejected" ? "red" : "blue"}>{o.status}</Badge></li>)}
          {!appts.data?.length && !orders.data?.length && <li className="text-slate-500">Nothing scheduled or ordered.</li>}
        </ul>
      </Card>
    </div>
  );
}
