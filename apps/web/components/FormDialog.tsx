"use client";
import { useEffect, useRef, useState } from "react";
import { Button, ErrorBox } from "./ui";

export type FieldDef = {
  name: string; label: string;
  type?: "text" | "textarea" | "select" | "date" | "datetime-local" | "number";
  required?: boolean; options?: { value: string; label: string }[];
  min?: number; max?: number; maxLength?: number; placeholder?: string; defaultValue?: string;
};
export type Values = Record<string, string>;

/** Config-driven form in a native <dialog>: client-side validation + server error display. */
export function FormDialog({ title, open, onClose, fields, submitLabel = "Save", onSubmit, danger }: {
  title: string; open: boolean; onClose: () => void; fields: FieldDef[];
  submitLabel?: string; onSubmit: (v: Values) => Promise<unknown>; danger?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [values, setValues] = useState<Values>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [serverError, setServerError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) {
      setValues(Object.fromEntries(fields.map((f) => [f.name, f.defaultValue ?? ""])));
      setErrors({});
      setServerError(null);
      d.showModal();
    }
    if (!open && d.open) d.close();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  function validate(): boolean {
    const e: Record<string, string> = {};
    for (const f of fields) {
      const v = (values[f.name] ?? "").trim();
      if (f.required && !v) e[f.name] = "Required";
      else if (v && f.type === "number") {
        const n = Number(v);
        if (Number.isNaN(n)) e[f.name] = "Must be a number";
        else if (f.min !== undefined && n < f.min) e[f.name] = `Minimum ${f.min}`;
        else if (f.max !== undefined && n > f.max) e[f.name] = `Maximum ${f.max}`;
      } else if (v && f.maxLength && v.length > f.maxLength) e[f.name] = `Max ${f.maxLength} characters`;
    }
    setErrors(e);
    return Object.keys(e).length === 0;
  }

  async function submit(ev: React.FormEvent) {
    ev.preventDefault();
    if (!validate()) return;
    setBusy(true);
    setServerError(null);
    try {
      await onSubmit(Object.fromEntries(Object.entries(values).map(([k, v]) => [k, v.trim()])));
      onClose();
    } catch (err) {
      setServerError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const base = "mt-1 w-full rounded-md border px-2 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500";
  return (
    <dialog
      ref={ref}
      onClose={onClose}
      aria-label={title}
      className="m-auto w-full max-w-md rounded-lg p-0 shadow-xl backdrop:bg-slate-900/40"
    >
      <form onSubmit={submit} noValidate className="space-y-3 p-5">
        <h2 className="text-base font-semibold text-slate-900">{title}</h2>
        {fields.map((f) => {
          const err = errors[f.name];
          const common = {
            id: `f-${f.name}`, name: f.name, value: values[f.name] ?? "", "aria-invalid": !!err,
            className: `${base} ${err ? "border-red-400" : "border-slate-300"}`,
            onChange: (e: React.ChangeEvent<HTMLInputElement & HTMLTextAreaElement & HTMLSelectElement>) =>
              setValues((s) => ({ ...s, [f.name]: e.target.value })),
          };
          return (
            <div key={f.name}>
              <label htmlFor={common.id} className="text-sm font-medium text-slate-700">
                {f.label}{f.required && <span className="text-red-600"> *</span>}
              </label>
              {f.type === "textarea" ? (
                <textarea {...common} rows={3} placeholder={f.placeholder} />
              ) : f.type === "select" ? (
                <select {...common}>
                  <option value="">{f.required ? "Select…" : "—"}</option>
                  {f.options?.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                </select>
              ) : (
                <input {...common} type={f.type ?? "text"} placeholder={f.placeholder}
                  min={f.min} max={f.max} maxLength={f.maxLength} step={f.type === "number" ? "any" : undefined} />
              )}
              {err && <p className="mt-0.5 text-xs text-red-600">{err}</p>}
            </div>
          );
        })}
        {serverError && <ErrorBox message={serverError} />}
        <div className="flex justify-end gap-2 pt-2">
          <Button type="button" variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" variant={danger ? "danger" : "primary"} disabled={busy}>
            {busy ? "Saving…" : submitLabel}
          </Button>
        </div>
      </form>
    </dialog>
  );
}

/** Drop empty strings; coerce listed keys to numbers. */
export function compact(v: Values, numeric: string[] = []): Record<string, string | number> {
  const out: Record<string, string | number> = {};
  for (const [k, val] of Object.entries(v)) {
    if (val === "") continue;
    out[k] = numeric.includes(k) ? Number(val) : val;
  }
  return out;
}
