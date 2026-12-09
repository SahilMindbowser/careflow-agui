"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { ClinicianProvider, useClinician } from "./ClinicianContext";
import { CopilotProvider } from "./copilot/CopilotProvider";
import { FloatingCopilot } from "./copilot/FloatingCopilot";

function Header() {
  const path = usePathname();
  const { clinicians, current, select } = useClinician();
  const link = (href: string, label: string, active: boolean) => (
    <Link href={href} className={`rounded-md px-3 py-1.5 text-sm font-medium ${active ? "bg-blue-50 text-blue-700" : "text-slate-600 hover:bg-slate-100"}`}>
      {label}
    </Link>
  );
  return (
    <header className="border-b border-slate-200 bg-white">
      <div className="mx-auto flex max-w-6xl items-center gap-4 px-4 py-3">
        <Link href="/" className="text-lg font-semibold text-blue-700">CareFlow</Link>
        <nav className="flex gap-1" aria-label="Main">
          {link("/", "Dashboard", path === "/")}
          {link("/patients", "Patients", path.startsWith("/patients"))}
          {link("/knowledge", "Knowledge", path.startsWith("/knowledge"))}
        </nav>
        <div className="ml-auto flex items-center gap-2 text-sm">
          <label htmlFor="clinician" className="text-slate-500">Signed in as</label>
          <select
            id="clinician" value={current?.id ?? ""} onChange={(e) => select(e.target.value)}
            className="rounded-md border border-slate-300 bg-white px-2 py-1"
          >
            {clinicians.length === 0 && <option value="">(API offline)</option>}
            {clinicians.map((c) => <option key={c.id} value={c.id}>{c.name} · {c.role}</option>)}
          </select>
        </div>
      </div>
    </header>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <ClinicianProvider>
      <CopilotProvider>
        <Header />
        <main className="mx-auto max-w-6xl px-4 py-6">{children}</main>
        <FloatingCopilot />
      </CopilotProvider>
    </ClinicianProvider>
  );
}
