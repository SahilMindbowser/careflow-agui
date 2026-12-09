"use client";
import { useState } from "react";
import { FormDialog, compact } from "@/components/FormDialog";
import { Async, Badge, Button, Card, Table, Td } from "@/components/ui";
import { patch, post } from "@/lib/api";
import { fmtDateTime, toIso } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Appointment, Clinician } from "@/lib/types";

const TONE: Record<string, "blue" | "green" | "slate" | "red"> = { scheduled: "blue", completed: "green", cancelled: "slate", no_show: "red" };

export function Appointments({ patientId }: { patientId: string }) {
  const appts = useApi<Appointment[]>(`/api/appointments?patient_id=${patientId}`);
  const clinicians = useApi<Clinician[]>("/api/clinicians");
  const [open, setOpen] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const setStatus = (a: Appointment, status: string) =>
    patch(`/api/appointments/${a.id}`, { status }).then(() => setErr(null)).catch((e: Error) => setErr(e.message));
  const name = (id: string | null) => clinicians.data?.find((c) => c.id === id)?.name ?? "–";

  return (
    <Card title="Appointments" action={<Button onClick={() => setOpen(true)}>Schedule appointment</Button>}>
      {err && <p role="alert" className="mb-2 text-sm text-red-600">{err}</p>}
      <Async state={appts} empty="No appointments.">
        {(rows) => (
          <Table head={["When", "Department", "Clinician", "Reason", "Status", ""]}>
            {rows.map((a) => (
              <tr key={a.id}>
                <Td>{fmtDateTime(a.scheduled_at)}</Td><Td>{a.department}</Td><Td>{name(a.clinician_id)}</Td><Td>{a.reason ?? "–"}</Td>
                <Td><Badge tone={TONE[a.status] ?? "slate"}>{a.status.replace("_", " ")}</Badge></Td>
                <Td className="space-x-1 whitespace-nowrap">
                  {a.status === "scheduled" && <>
                    <Button variant="ghost" onClick={() => setStatus(a, "completed")}>Complete</Button>
                    <Button variant="ghost" onClick={() => confirm("Cancel this appointment?") && setStatus(a, "cancelled")}>Cancel</Button>
                  </>}
                </Td>
              </tr>
            ))}
          </Table>
        )}
      </Async>
      <FormDialog
        title="Schedule appointment" open={open} onClose={() => setOpen(false)} submitLabel="Schedule"
        fields={[
          { name: "department", label: "Department", required: true, maxLength: 100, placeholder: "Cardiology" },
          { name: "clinician_id", label: "Clinician", type: "select", options: (clinicians.data ?? []).map((c) => ({ value: c.id, label: `${c.name} (${c.department})` })) },
          { name: "scheduled_at", label: "Date & time", type: "datetime-local", required: true },
          { name: "reason", label: "Reason", type: "textarea" },
        ]}
        onSubmit={async (v) => {
          if (new Date(v.scheduled_at) < new Date()) throw new Error("Appointment must be in the future");
          await post("/api/appointments", { patient_id: patientId, ...compact({ ...v, scheduled_at: toIso(v.scheduled_at) }) });
        }}
      />
    </Card>
  );
}
