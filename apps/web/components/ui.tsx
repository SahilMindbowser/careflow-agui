"use client";
import type { ButtonHTMLAttributes, ReactNode } from "react";

export function Button({
  variant = "primary", className = "", ...p
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "danger" | "ghost" }) {
  const styles = {
    primary: "bg-blue-600 text-white hover:bg-blue-700",
    secondary: "bg-white text-slate-700 border border-slate-300 hover:bg-slate-50",
    danger: "bg-red-600 text-white hover:bg-red-700",
    ghost: "text-blue-700 hover:bg-blue-50",
  }[variant];
  return (
    <button
      {...p}
      className={`rounded-md px-3 py-1.5 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-50 ${styles} ${className}`}
    />
  );
}

export function Card({ title, action, children, className = "" }: {
  title?: string; action?: ReactNode; children: ReactNode; className?: string;
}) {
  return (
    <section className={`rounded-lg border border-slate-200 bg-white shadow-sm ${className}`}>
      {(title || action) && (
        <header className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
          <h2 className="text-sm font-semibold text-slate-800">{title}</h2>
          {action}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

const TONES = {
  red: "bg-red-100 text-red-800", amber: "bg-amber-100 text-amber-800",
  green: "bg-emerald-100 text-emerald-800", blue: "bg-blue-100 text-blue-800",
  slate: "bg-slate-100 text-slate-700",
};
export function Badge({ tone = "slate", children }: { tone?: keyof typeof TONES; children: ReactNode }) {
  return <span className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium ${TONES[tone]}`}>{children}</span>;
}

export const flagTone = (f: string | null) =>
  !f ? "slate" : /crit|high|low|abn/i.test(f) ? (/crit/i.test(f) ? "red" : "amber") : "green";

export function Loading({ label = "Loading…" }: { label?: string }) {
  return <p className="py-6 text-center text-sm text-slate-500" role="status">{label}</p>;
}
export function Empty({ children }: { children: ReactNode }) {
  return <p className="py-6 text-center text-sm text-slate-500">{children}</p>;
}
export function ErrorBox({ message }: { message: string }) {
  return (
    <div role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
      {message}
    </div>
  );
}

/** Standard async-state wrapper: loading → error → empty → content. */
export function Async<T>({ state, empty, children }: {
  state: { data: T[] | null; loading: boolean; error: string | null };
  empty: string; children: (rows: T[]) => ReactNode;
}) {
  if (state.error) return <ErrorBox message={state.error} />;
  if (state.loading || state.data === null) return <Loading />;
  if (state.data.length === 0) return <Empty>{empty}</Empty>;
  return <>{children(state.data)}</>;
}

export function Table({ head, children }: { head: string[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead>
          <tr className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
            {head.map((h) => <th key={h} className="px-2 py-2 font-medium">{h}</th>)}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">{children}</tbody>
      </table>
    </div>
  );
}
export const Td = ({ children, className = "" }: { children?: ReactNode; className?: string }) => (
  <td className={`px-2 py-2 align-top ${className}`}>{children}</td>
);
