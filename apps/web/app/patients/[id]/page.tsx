"use client";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Appointments } from "@/components/chart/Appointments";
import { Encounters } from "@/components/chart/Encounters";
import { Medications } from "@/components/chart/Medications";
import { Orders } from "@/components/chart/Orders";
import { Overview } from "@/components/chart/Overview";
import { Soap } from "@/components/chart/Soap";
import { VitalsLabs } from "@/components/chart/VitalsLabs";
import { usePublishScreen } from "@/components/copilot/CopilotProvider";
import { Badge, ErrorBox, Loading } from "@/components/ui";
import { age, fmtDate, fullName } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Allergy, Encounter, Patient } from "@/lib/types";

const TABS = [
  "Overview", "Vitals & Labs", "Medications & Allergies", "Encounters", "SOAP Note", "Orders", "Appointments",
] as const;
type Tab = (typeof TABS)[number];

export default function Chart() {
  const { id } = useParams<{ id: string }>();
  const [tab, setTab] = useState<Tab>("Overview");
  const patient = useApi<Patient>(`/api/patients/${id}`);
  const allergies = useApi<Allergy[]>(`/api/allergies?patient_id=${id}`);
  const encounters = useApi<Encounter[]>(`/api/encounters?patient_id=${id}`);

  const active = encounters.data?.find((e) => e.status === "open") ?? null;
  usePublishScreen({
    patientId: id, encounterId: active?.id ?? null, tab,
    patientName: patient.data ? fullName(patient.data) : null,
  });

  if (patient.error) return <ErrorBox message={patient.error} />;
  if (patient.loading || !patient.data) return <Loading label="Loading chart…" />;
  const p = patient.data;

  return (
    <div className="space-y-4" data-patient-id={p.id} data-encounter-id={active?.id ?? ""}>
      <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
          <h1 className="text-2xl font-semibold">{fullName(p)}</h1>
          <span className="text-sm text-slate-500">
            {p.mrn} · {age(p.dob)} · <span className="capitalize">{p.sex}</span> · DOB {fmtDate(p.dob)} · Blood {p.blood_type ?? "–"}
          </span>
          {active && <Badge tone="blue">Open encounter · {active.room ?? active.encounter_type}</Badge>}
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-2 text-sm">
          <span className="font-medium text-slate-600">Allergies:</span>
          {allergies.data?.length ? allergies.data.map((a) => (
            <Badge key={a.id} tone={a.severity === "severe" ? "red" : "amber"}>{a.substance}{a.reaction ? ` (${a.reaction})` : ""}</Badge>
          )) : <span className="text-slate-500">None documented</span>}
        </div>
      </div>

      <div role="tablist" aria-label="Chart sections" className="flex flex-wrap gap-1 border-b border-slate-200">
        {TABS.map((t) => (
          <button
            key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
            className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium ${tab === t ? "border-blue-600 text-blue-700" : "border-transparent text-slate-600 hover:text-slate-900"}`}
          >
            {t}
          </button>
        ))}
      </div>

      <div role="tabpanel">
        {tab === "Overview" && <Overview patient={p} active={active} />}
        {tab === "Vitals & Labs" && <VitalsLabs patientId={p.id} active={active} />}
        {tab === "Medications & Allergies" && <Medications patientId={p.id} />}
        {tab === "Encounters" && <Encounters patientId={p.id} />}
        {tab === "SOAP Note" && <Soap patientId={p.id} active={active} />}
        {tab === "Orders" && <Orders patientId={p.id} active={active} />}
        {tab === "Appointments" && <Appointments patientId={p.id} />}
      </div>
    </div>
  );
}
