"use client";
import { useState } from "react";
import { FormDialog, compact } from "@/components/FormDialog";
import { Async, Badge, Button, Card, Table, Td } from "@/components/ui";
import { post } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Encounter } from "@/lib/types";

export function Encounters({ patientId }: { patientId: string }) {
  const encounters = useApi<Encounter[]>(`/api/encounters?patient_id=${patientId}`);
  const [open, setOpen] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const hasOpen = encounters.data?.some((e) => e.status === "open");

  async function discharge(e: Encounter) {
    if (!confirm("Discharge and close this encounter?")) return;
    try { await post(`/api/encounters/${e.id}/close`); setErr(null); } catch (x) { setErr((x as Error).message); }
  }

  return (
    <Card title="Encounters" action={<Button disabled={hasOpen} title={hasOpen ? "Discharge the open encounter first" : ""} onClick={() => setOpen(true)}>Admit / new encounter</Button>}>
      {err && <p role="alert" className="mb-2 text-sm text-red-600">{err}</p>}
      <Async state={encounters} empty="No encounters yet.">
        {(rows) => (
          <Table head={["Started", "Type", "Complaint", "Room", "Triage", "Status", ""]}>
            {rows.map((e) => (
              <tr key={e.id}>
                <Td>{fmtDateTime(e.started_at)}</Td><Td>{e.encounter_type}</Td><Td>{e.chief_complaint ?? "–"}</Td>
                <Td>{e.room ?? "–"}</Td><Td>{e.triage_level ?? "–"}</Td>
                <Td><Badge tone={e.status === "open" ? "blue" : "slate"}>{e.status}</Badge>{e.closed_at && <span className="ml-2 text-xs text-slate-500">{fmtDateTime(e.closed_at)}</span>}</Td>
                <Td>{e.status === "open" && <Button variant="secondary" onClick={() => discharge(e)}>Discharge</Button>}</Td>
              </tr>
            ))}
          </Table>
        )}
      </Async>
      <FormDialog
        title="Admit / new encounter" open={open} onClose={() => setOpen(false)} submitLabel="Admit"
        fields={[
          { name: "encounter_type", label: "Type", type: "select", required: true,
            options: ["Emergency", "Outpatient", "Inpatient"].map((v) => ({ value: v, label: v })) },
          { name: "chief_complaint", label: "Chief complaint", type: "textarea", required: true },
          { name: "room", label: "Room", maxLength: 20 },
          { name: "triage_level", label: "Triage level (1 = most urgent)", type: "number", min: 1, max: 5 },
        ]}
        onSubmit={(v) => post("/api/encounters", { patient_id: patientId, ...compact(v, ["triage_level"]) })}
      />
    </Card>
  );
}
