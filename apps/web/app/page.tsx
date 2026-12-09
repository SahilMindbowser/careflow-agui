"use client";
import Link from "next/link";
import { Badge, Card, ErrorBox, Loading, Table, Td } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import { fullName, since } from "@/lib/format";
import type { Encounter, Order, Patient } from "@/lib/types";

const TRIAGE_TONE = { 1: "red", 2: "red", 3: "amber", 4: "blue", 5: "green" } as const;

export default function Dashboard() {
  const enc = useApi<Encounter[]>("/api/encounters?status=open&limit=200");
  const pts = useApi<Patient[]>("/api/patients?limit=500");
  const pending = useApi<Order[]>("/api/orders?status=pending&limit=200");

  const error = enc.error ?? pts.error;
  if (error) return <ErrorBox message={error} />;
  if (enc.loading || pts.loading || !enc.data || !pts.data) return <Loading />;

  const byId = new Map(pts.data.map((p) => [p.id, p]));
  const queue = [...enc.data].sort(
    (a, b) => (a.triage_level ?? 9) - (b.triage_level ?? 9) || +new Date(a.started_at) - +new Date(b.started_at),
  );
  const urgent = queue.filter((e) => (e.triage_level ?? 9) <= 2).length;

  const stats = [
    ["Open encounters", queue.length], ["Urgent (triage 1–2)", urgent],
    ["Pending orders", pending.data?.length ?? "–"], ["Patients", pts.data.length],
  ];
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">Dashboard</h1>
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        {stats.map(([label, n]) => (
          <Card key={label as string}>
            <p className="text-3xl font-semibold">{n}</p>
            <p className="text-sm text-slate-500">{label}</p>
          </Card>
        ))}
      </div>
      <Card title="Triage queue">
        {queue.length === 0 ? (
          <p className="py-6 text-center text-sm text-slate-500">No open encounters. Admit a patient from their chart.</p>
        ) : (
          <Table head={["Triage", "Patient", "Complaint", "Room", "Type", "Waiting"]}>
            {queue.map((e) => {
              const p = byId.get(e.patient_id);
              return (
                <tr key={e.id} className="hover:bg-slate-50">
                  <Td>{e.triage_level ? <Badge tone={TRIAGE_TONE[e.triage_level as 1]}>ESI {e.triage_level}</Badge> : "–"}</Td>
                  <Td>
                    {p ? <Link className="font-medium text-blue-700 hover:underline" href={`/patients/${p.id}`}>{fullName(p)}</Link> : "Unknown"}
                    {p && <span className="ml-2 text-xs text-slate-500">{p.mrn}</span>}
                  </Td>
                  <Td>{e.chief_complaint ?? "–"}</Td>
                  <Td>{e.room ?? "–"}</Td>
                  <Td>{e.encounter_type}</Td>
                  <Td>{since(e.started_at)}</Td>
                </tr>
              );
            })}
          </Table>
        )}
      </Card>
    </div>
  );
}
