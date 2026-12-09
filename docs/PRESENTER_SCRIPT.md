# CareFlow demo: presenter script (~15 min)

**Setup before you start:** services running, DB seeded, an NSTEMI protocol uploaded on the Knowledge page, browser at http://localhost:3000, copilot closed. Patient: **Elena Vance (CF-1001)**, on Warfarin/Metoprolol/Atorvastatin, severe Penicillin allergy, open ED encounter.

| # | Time | Act | Do | Say |
|---|---|---|---|---|
| 1 | 0:00–1:30 | Frame | Dashboard | "CareFlow is a normal clinical app first. The copilot is an add-on. Synthetic data only, and a human approves every write." |
| 2 | 1:30–3:30 | The app | Open Elena's chart: overview, vitals/labs, meds, allergies, encounter | "Everything here works without AI. The copilot reads the same Core API." |
| 3 | 3:30–6:00 | Grounded answer | Open copilot. Ask: *"Review this patient's chart and tell me what our hospital NSTEMI protocol recommends."* | Point at tool steps, then citations: protocol chunks (title/version/heading) and chart facts. "Retrieval is hybrid: vector plus keyword, fused." |
| 4 | 6:00–8:00 | Drafting | Ask: *"Draft the Objective, Assessment and Plan sections of the SOAP note."* Open the Encounter → SOAP tab | Draft appears live via state deltas. "It's a draft in the UI. Saving is still yours." Edit and save. |
| 5 | 8:00–11:00 | Safe actions | Ask: *"Check if Aspirin or Amoxicillin is safe, then propose STAT lab orders and a cardiology follow-up."* | Interaction check runs first, enforced by the server. Amoxicillin raises a severe allergy warning needing acknowledgment. Approve labs, reject one item with a note, approve the appointment. Show new rows in the chart. |
| 6 | 11:00–13:30 | Inspector | `[DEV]` or Ctrl/Cmd+Shift+E. Walk Events → Timeline → State & Retrieval → Run | "Every AG-UI event, timing, retrieved chunks with ranks, proposal warnings." Export a trace. |
| 7 | 13:30–15:00 | Replay + wrap | Run tab → import trace → Replay tab | "Same run, no model call, deterministic. Useful for demos and debugging." Close: audit trail (`proposal.*`, `approval.*`), human in the loop, next steps. |

## Fallbacks
- No network or key: `make replay`, point `NEXT_PUBLIC_AGENT_URL` at `http://localhost:8010/ag-ui`, or use the Replay tab with a saved trace.
- Model errors: show the error card and Inspector Run tab. Say the app keeps working without the copilot.

## Likely questions
- *Can it write without approval?* No. Agent only emits proposals; the browser performs the write after approval.
- *Can the model pick another patient?* No. Patient ID is injected from the session.
- *Is the data real?* Synthetic only.
