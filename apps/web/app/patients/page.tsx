"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { FormDialog, compact } from "@/components/FormDialog";
import { Async, Button, Card, Table, Td } from "@/components/ui";
import { post } from "@/lib/api";
import { age, fmtDate, fullName } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Clinician, Patient } from "@/lib/types";

export default function Patients() {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [debounced, setDebounced] = useState("");
  const [creating, setCreating] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setDebounced(q.trim()), 250);
    return () => clearTimeout(t);
  }, [q]);

  const patients = useApi<Patient[]>(`/api/patients?limit=200${debounced ? `&q=${encodeURIComponent(debounced)}` : ""}`);
  const clinicians = useApi<Clinician[]>("/api/clinicians");

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold">Patients</h1>
        <Button onClick={() => setCreating(true)}>New patient</Button>
      </div>
      <input
        value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by name or MRN…"
        aria-label="Search patients"
        className="w-full max-w-sm rounded-md border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
      />
      <Card>
        <Async state={patients} empty={debounced ? `No patients match “${debounced}”.` : "No patients yet."}>
          {(rows) => (
            <Table head={["Name", "MRN", "DOB", "Age", "Sex", "Blood"]}>
              {rows.map((p) => (
                <tr key={p.id} className="hover:bg-slate-50">
                  <Td><Link className="font-medium text-blue-700 hover:underline" href={`/patients/${p.id}`}>{fullName(p)}</Link></Td>
                  <Td>{p.mrn}</Td><Td>{fmtDate(p.dob)}</Td><Td>{age(p.dob)}</Td>
                  <Td className="capitalize">{p.sex}</Td><Td>{p.blood_type ?? "–"}</Td>
                </tr>
              ))}
            </Table>
          )}
        </Async>
      </Card>
      <FormDialog
        title="New patient" open={creating} onClose={() => setCreating(false)} submitLabel="Create patient"
        fields={[
          { name: "first_name", label: "First name", required: true, maxLength: 100 },
          { name: "last_name", label: "Last name", required: true, maxLength: 100 },
          { name: "mrn", label: "MRN", required: true, maxLength: 30, placeholder: "CF-4001" },
          { name: "dob", label: "Date of birth", type: "date", required: true },
          { name: "sex", label: "Sex", type: "select", required: true,
            options: ["female", "male", "other", "unknown"].map((v) => ({ value: v, label: v })) },
          { name: "blood_type", label: "Blood type", maxLength: 5, placeholder: "A+" },
          { name: "primary_physician_id", label: "Primary physician", type: "select",
            options: (clinicians.data ?? []).filter((c) => c.role === "attending").map((c) => ({ value: c.id, label: c.name })) },
        ]}
        onSubmit={async (v) => {
          if (new Date(v.dob) > new Date()) throw new Error("Date of birth cannot be in the future");
          const p = await post<Patient>("/api/patients", compact(v));
          router.push(`/patients/${p.id}`);
        }}
      />
    </div>
  );
}
