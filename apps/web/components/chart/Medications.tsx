"use client";
import { useState } from "react";
import { FormDialog, compact } from "@/components/FormDialog";
import { Async, Badge, Button, Card, Table, Td } from "@/components/ui";
import { del, patch, post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { Allergy, Medication } from "@/lib/types";

const STATUS_TONE = { active: "green", held: "amber", stopped: "slate" } as const;

export function Medications({ patientId }: { patientId: string }) {
  const meds = useApi<Medication[]>(`/api/medications?patient_id=${patientId}`);
  const allergies = useApi<Allergy[]>(`/api/allergies?patient_id=${patientId}`);
  const [dlg, setDlg] = useState<"med" | "allergy" | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const run = (p: Promise<unknown>) => p.then(() => setErr(null)).catch((e: Error) => setErr(e.message));

  return (
    <div className="space-y-4">
      {err && <p role="alert" className="text-sm text-red-600">{err}</p>}
      <Card title="Medications" action={<Button onClick={() => setDlg("med")}>Add medication</Button>}>
        <Async state={meds} empty="No medications on file.">
          {(rows) => (
            <Table head={["Medication", "Dose", "Frequency", "Indication", "Status", ""]}>
              {rows.map((m) => (
                <tr key={m.id}>
                  <Td className="font-medium">{m.name}</Td><Td>{m.dose ?? "–"}</Td>
                  <Td>{m.frequency ?? "–"}{m.route ? ` · ${m.route}` : ""}</Td><Td>{m.indication ?? "–"}</Td>
                  <Td><Badge tone={STATUS_TONE[m.status]}>{m.status}</Badge></Td>
                  <Td className="space-x-1 whitespace-nowrap">
                    {m.status !== "active" && <Button variant="ghost" onClick={() => run(patch(`/api/medications/${m.id}`, { status: "active" }))}>Resume</Button>}
                    {m.status === "active" && <Button variant="ghost" onClick={() => run(patch(`/api/medications/${m.id}`, { status: "held" }))}>Hold</Button>}
                    {m.status !== "stopped" && <Button variant="ghost" onClick={() => run(patch(`/api/medications/${m.id}`, { status: "stopped" }))}>Stop</Button>}
                  </Td>
                </tr>
              ))}
            </Table>
          )}
        </Async>
      </Card>
      <Card title="Allergies" action={<Button onClick={() => setDlg("allergy")}>Add allergy</Button>}>
        <Async state={allergies} empty="No known allergies documented.">
          {(rows) => (
            <Table head={["Substance", "Reaction", "Severity", ""]}>
              {rows.map((a) => (
                <tr key={a.id}>
                  <Td className="font-medium">{a.substance}</Td><Td>{a.reaction ?? "–"}</Td>
                  <Td>{a.severity ? <Badge tone={a.severity === "severe" ? "red" : "amber"}>{a.severity}</Badge> : "–"}</Td>
                  <Td><Button variant="ghost" onClick={() => confirm(`Remove allergy "${a.substance}"?`) && run(del(`/api/allergies/${a.id}`))}>Remove</Button></Td>
                </tr>
              ))}
            </Table>
          )}
        </Async>
      </Card>
      <FormDialog
        title="Add medication" open={dlg === "med"} onClose={() => setDlg(null)}
        fields={[
          { name: "name", label: "Medication", required: true, maxLength: 200 },
          { name: "dose", label: "Dose", placeholder: "5 mg" }, { name: "frequency", label: "Frequency", placeholder: "daily" },
          { name: "route", label: "Route", placeholder: "oral" }, { name: "indication", label: "Indication" },
        ]}
        onSubmit={(v) => post("/api/medications", { patient_id: patientId, ...compact(v) })}
      />
      <FormDialog
        title="Add allergy" open={dlg === "allergy"} onClose={() => setDlg(null)}
        fields={[
          { name: "substance", label: "Substance", required: true, maxLength: 200 },
          { name: "reaction", label: "Reaction" },
          { name: "severity", label: "Severity", type: "select", options: ["mild", "moderate", "severe"].map((v) => ({ value: v, label: v })) },
        ]}
        onSubmit={(v) => post("/api/allergies", { patient_id: patientId, ...compact(v) })}
      />
    </div>
  );
}
