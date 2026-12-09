"use client";
import { useState } from "react";
import { FormDialog, compact } from "@/components/FormDialog";
import { useClinician } from "@/components/ClinicianContext";
import { Async, Badge, Button, Card, Table, Td } from "@/components/ui";
import { post } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Encounter, Order } from "@/lib/types";

const PRIORITY = { stat: "red", urgent: "amber", routine: "slate" } as const;
const STATUS = { pending: "amber", approved: "blue", rejected: "red", placed: "green" } as const;

export function Orders({ patientId, active }: { patientId: string; active: Encounter | null }) {
  const orders = useApi<Order[]>(`/api/orders?patient_id=${patientId}`);
  const { current } = useClinician();
  const [creating, setCreating] = useState(false);
  const [deciding, setDeciding] = useState<{ order: Order; decision: "approved" | "rejected" } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const place = (o: Order) => post(`/api/orders/${o.id}/decision`, { decision: "placed" }).then(() => setErr(null)).catch((e: Error) => setErr(e.message));

  return (
    <Card title="Orders" action={<Button onClick={() => setCreating(true)}>New order</Button>}>
      {err && <p role="alert" className="mb-2 text-sm text-red-600">{err}</p>}
      <Async state={orders} empty="No orders yet.">
        {(rows) => (
          <Table head={["Order", "Category", "Priority", "Status", "Created", ""]}>
            {rows.map((o) => (
              <tr key={o.id}>
                <Td>
                  <p className="font-medium">{o.title}</p>
                  {o.details && <p className="text-xs text-slate-500">{o.details}</p>}
                  {o.rationale && <p className="text-xs text-slate-500">Why: {o.rationale}</p>}
                  {o.decision_note && <p className="text-xs italic text-slate-500">Note: {o.decision_note}</p>}
                </Td>
                <Td className="capitalize">{o.category}</Td>
                <Td><Badge tone={PRIORITY[o.priority]}>{o.priority}</Badge></Td>
                <Td><Badge tone={STATUS[o.status]}>{o.status}</Badge></Td>
                <Td className="text-slate-500">{fmtDateTime(o.created_at)}{o.proposed_by && <><br />by {o.proposed_by}</>}</Td>
                <Td className="space-x-1 whitespace-nowrap">
                  {o.status === "pending" && <>
                    <Button variant="ghost" onClick={() => setDeciding({ order: o, decision: "approved" })}>Approve</Button>
                    <Button variant="ghost" onClick={() => setDeciding({ order: o, decision: "rejected" })}>Reject</Button>
                  </>}
                  {o.status === "approved" && <Button variant="ghost" onClick={() => place(o)}>Mark placed</Button>}
                </Td>
              </tr>
            ))}
          </Table>
        )}
      </Async>
      <FormDialog
        title="New order" open={creating} onClose={() => setCreating(false)} submitLabel="Place order"
        fields={[
          { name: "category", label: "Category", type: "select", required: true, options: ["lab", "medication", "imaging", "consult"].map((v) => ({ value: v, label: v })) },
          { name: "title", label: "Order", required: true, maxLength: 200, placeholder: "Troponin I series" },
          { name: "priority", label: "Priority", type: "select", required: true, defaultValue: "routine", options: ["stat", "urgent", "routine"].map((v) => ({ value: v, label: v })) },
          { name: "details", label: "Details", type: "textarea" },
          { name: "rationale", label: "Rationale", type: "textarea" },
        ]}
        onSubmit={(v) => post("/api/orders", {
          patient_id: patientId, ...(active ? { encounter_id: active.id } : {}), ...compact(v),
          status: "placed", proposed_by: current?.name ?? "clinician",
        })}
      />
      <FormDialog
        title={deciding ? `${deciding.decision === "approved" ? "Approve" : "Reject"}: ${deciding.order.title}` : ""}
        open={!!deciding} onClose={() => setDeciding(null)} danger={deciding?.decision === "rejected"}
        submitLabel={deciding?.decision === "approved" ? "Approve" : "Reject"}
        fields={[{ name: "note", label: "Note", type: "textarea", required: deciding?.decision === "rejected" }]}
        onSubmit={(v) => post(`/api/orders/${deciding!.order.id}/decision`, { decision: deciding!.decision, note: v.note || null })}
      />
    </Card>
  );
}
