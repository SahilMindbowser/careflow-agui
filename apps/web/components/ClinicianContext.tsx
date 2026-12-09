"use client";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { get, setActor } from "@/lib/api";
import type { Clinician } from "@/lib/types";

type Ctx = { clinicians: Clinician[]; current: Clinician | null; select: (id: string) => void };
const C = createContext<Ctx>({ clinicians: [], current: null, select: () => {} });
export const useClinician = () => useContext(C);

/** Phase 1 dev-only clinician selector (no passwords). Sent as X-Clinician-Id on every request. */
export function ClinicianProvider({ children }: { children: ReactNode }) {
  const [clinicians, setClinicians] = useState<Clinician[]>([]);
  const [id, setId] = useState<string | null>(null);

  useEffect(() => {
    get<Clinician[]>("/api/clinicians").then((list) => {
      setClinicians(list);
      const saved = localStorage.getItem("careflow.clinician");
      const pick = list.find((c) => c.id === saved) ?? list.find((c) => c.role === "attending") ?? list[0];
      if (pick) {
        setActor(pick.id);
        setId(pick.id);
      }
    }).catch(() => {});
  }, []);

  const select = (next: string) => {
    localStorage.setItem("careflow.clinician", next);
    setActor(next);
    setId(next);
  };
  return <C.Provider value={{ clinicians, current: clinicians.find((c) => c.id === id) ?? null, select }}>{children}</C.Provider>;
}
