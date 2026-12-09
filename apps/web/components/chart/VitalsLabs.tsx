"use client";
import { useState } from "react";
import { FormDialog, compact } from "@/components/FormDialog";
import { Async, Badge, Button, Card, Table, Td, flagTone } from "@/components/ui";
import { post } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Encounter, Lab, Vital } from "@/lib/types";

export function VitalsLabs({ patientId, active }: { patientId: string; active: Encounter | null }) {
  const vitals = useApi<Vital[]>(`/api/vitals?patient_id=${patientId}&limit=200`);
  const labs = useApi<Lab[]>(`/api/labs?patient_id=${patientId}&limit=200`);
  const [dlg, setDlg] = useState<"vital" | "lab" | null>(null);
  const enc = active ? { encounter_id: active.id } : {};

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card title="Vitals" action={<Button onClick={() => setDlg("vital")}>Add vital</Button>}>
        <Async state={vitals} empty="No vitals recorded.">
          {(rows) => (
            <Table head={["Vital", "Value", "Range", "Recorded"]}>
              {rows.map((v) => (
                <tr key={v.id}>
                  <Td>{v.code}</Td>
                  <Td><b>{v.value}</b> {v.unit} {v.status && v.status !== "normal" && <Badge tone={flagTone(v.status)}>{v.status}</Badge>}</Td>
                  <Td className="text-slate-500">{v.reference_range ?? "–"}</Td>
                  <Td className="text-slate-500">{fmtDateTime(v.recorded_at)}</Td>
                </tr>
              ))}
            </Table>
          )}
        </Async>
      </Card>
      <Card title="Lab results" action={<Button onClick={() => setDlg("lab")}>Add lab</Button>}>
        <Async state={labs} empty="No lab results.">
          {(rows) => (
            <Table head={["Test", "Result", "Range", "Collected"]}>
              {rows.map((l) => (
                <tr key={l.id}>
                  <Td>{l.test_name}</Td>
                  <Td><b>{l.value}</b> {l.unit} {l.flag && l.flag !== "normal" && <Badge tone={flagTone(l.flag)}>{l.flag}</Badge>}</Td>
                  <Td className="text-slate-500">{l.reference_range ?? "–"}</Td>
                  <Td className="text-slate-500">{fmtDateTime(l.collected_at)}</Td>
                </tr>
              ))}
            </Table>
          )}
        </Async>
      </Card>
      <FormDialog
        title="Add vital" open={dlg === "vital"} onClose={() => setDlg(null)}
        fields={[
          { name: "code", label: "Vital", required: true, placeholder: "Heart rate", maxLength: 50 },
          { name: "value", label: "Value", required: true, placeholder: "72", maxLength: 50 },
          { name: "unit", label: "Unit", placeholder: "bpm", maxLength: 20 },
          { name: "status", label: "Status", type: "select", options: ["normal", "low", "high", "critical"].map((v) => ({ value: v, label: v })) },
          { name: "reference_range", label: "Reference range", placeholder: "60-100", maxLength: 50 },
        ]}
        onSubmit={(v) => post("/api/vitals", { patient_id: patientId, ...enc, ...compact(v) })}
      />
      <FormDialog
        title="Add lab result" open={dlg === "lab"} onClose={() => setDlg(null)}
        fields={[
          { name: "test_name", label: "Test", required: true, placeholder: "Troponin I", maxLength: 100 },
          { name: "value", label: "Result", required: true, maxLength: 50 },
          { name: "unit", label: "Unit", maxLength: 20 },
          { name: "reference_range", label: "Reference range", maxLength: 50 },
          { name: "flag", label: "Flag", type: "select", options: ["normal", "low", "high", "critical"].map((v) => ({ value: v, label: v })) },
        ]}
        onSubmit={(v) => post("/api/labs", { patient_id: patientId, ...enc, ...compact(v) })}
      />
    </div>
  );
}
