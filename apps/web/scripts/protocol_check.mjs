// Drives the REAL agent service with the REAL @ag-ui/client (same class the browser uses).
// Start the agent first:  cd apps/agent && PYTHONPATH=. uv run python scripts/replay_server.py
import { HttpAgent } from "@ag-ui/client";

const URL = "http://localhost:8010/ag-ui";
const PID = "11111111-1111-1111-1111-111111111111";
let failed = 0;
const check = (name, ok, extra = "") => { console.log(`${ok ? "PASS" : "FAIL"}  ${name}${ok ? "" : "  " + extra}`); if (!ok) failed++; };

function makeAgent(thread) {
  const log = { custom: [], states: 0, steps: [], errors: [], types: [] };
  const agent = new HttpAgent({ url: URL, threadId: thread });
  agent.subscribe({
    onEvent: ({ event }) => log.types.push(event.type),
    onCustomEvent: ({ event }) => log.custom.push(event),
    onStateChanged: () => log.states++,
    onStepStartedEvent: ({ event }) => log.steps.push(event.stepName),
    onRunErrorEvent: ({ event }) => log.errors.push(event),
  });
  return { agent, log };
}
async function run(agent, scenario, state = {}) {
  agent.setState({ screen: { route: "/patients/x", patientId: PID, encounterId: "e1" }, soapDraft: { subjective: "", objective: "", assessment: "", plan: "" }, ...state });
  try { await agent.runAgent({ forwardedProps: { scenario, clinicianId: "dr-1", patientId: PID } }); return null; }
  catch (e) { return e; }
}
const user = (agent, text) => agent.addMessage({ id: crypto.randomUUID(), role: "user", content: text });
const assistants = (a) => a.messages.filter((m) => m.role === "assistant");
const toolMsgs = (a) => a.messages.filter((m) => m.role === "tool");

// 1. plain streaming text
{
  const { agent, log } = makeAgent("t-text"); user(agent, "hi");
  const err = await run(agent, "text");
  check("text: run completes without error", !err && log.errors.length === 0, String(err));
  check("text: assistant message accumulated token by token", assistants(agent).at(-1)?.content === "Hello doctor", JSON.stringify(agent.messages));
}
// 2. knowledge search: live tool call, result, citations custom event
{
  const { agent, log } = makeAgent("t-know"); user(agent, "protocol?");
  const err = await run(agent, "knowledge");
  const a = assistants(agent)[0];
  check("knowledge: no protocol error", !err && log.errors.length === 0, String(err) + JSON.stringify(log.errors));
  check("knowledge: assistant message holds the tool call with full args", a?.toolCalls?.[0]?.function?.name === "search_clinical_knowledge" && JSON.parse(a.toolCalls[0].function.arguments).query === "NSTEMI escalation", JSON.stringify(a));
  check("knowledge: tool result message attached", toolMsgs(agent).length === 1 && toolMsgs(agent)[0].toolCallId === a.toolCalls[0].id);
  const cit = log.custom.find((e) => e.name === "careflow.citations");
  check("knowledge: citations custom event delivered", cit?.value?.citations?.[0]?.title === "Hospital NSTEMI Escalation SOP");
  check("knowledge: step banner events", log.steps.includes("Searching clinical knowledge base"), JSON.stringify(log.steps));
  check("knowledge: final answer streamed after the tool", assistants(agent).at(-1)?.content?.includes("escalate within 30 minutes"));
}
// 3. SOAP drafting through STATE_DELTA updates agent.state
{
  const { agent, log } = makeAgent("t-soap"); user(agent, "draft objective");
  const err = await run(agent, "soap");
  check("soap: no protocol error", !err && log.errors.length === 0, String(err) + JSON.stringify(log.errors));
  check("soap: STATE_DELTA applied to client state (RFC 6902)", agent.state?.soapDraft?.objective?.startsWith("Troponin I 0.42") && agent.state.soapDraft.objective.endsWith("on room air."), JSON.stringify(agent.state));
  check("soap: state changed progressively (typing effect)", log.states >= 5, String(log.states));
  check("soap: untouched sections preserved", agent.state.soapDraft.plan === "");
}
// 4. medication proposal: auto interaction check + approval card data, then continue after decision
{
  const { agent, log } = makeAgent("t-med"); user(agent, "give aspirin");
  const err = await run(agent, "medication");
  const a = assistants(agent)[0];
  const names = a?.toolCalls?.map((c) => c.function.name);
  check("medication: no protocol error", !err && log.errors.length === 0, String(err) + JSON.stringify(log.errors));
  check("medication: interaction check ran before the proposal, same assistant message", JSON.stringify(names) === JSON.stringify(["check_drug_interactions", "propose_clinical_order"]), JSON.stringify(names));
  const w = log.custom.find((e) => e.name === "careflow.proposalWarnings")?.value;
  check("medication: warnings flag high severity + acknowledgment", w?.highSeverity === true && w?.acknowledgmentRequired === true && w.toolCallId === a.toolCalls[1].id);
  const answered = new Set(toolMsgs(agent).map((m) => m.toolCallId));
  check("medication: proposal is pending (no tool result yet), check has a result", !answered.has(a.toolCalls[1].id) && answered.has(a.toolCalls[0].id));
  // The web app approves, writes, then replies with a tool message and the run continues.
  agent.addMessage({ id: crypto.randomUUID(), role: "tool", toolCallId: a.toolCalls[1].id, content: JSON.stringify({ status: "approved", entity: "order", id: "o-1" }) });
  const err2 = await run(agent, "after_decision");
  check("medication: run continues after approval", !err2 && assistants(agent).at(-1)?.content === "Understood. Done.", String(err2));
  const dc = log.custom.find((e) => e.name === "careflow.dataChanged");
  check("medication: dataChanged emitted for approved write", dc?.value?.entity === "order" && dc.value.id === "o-1");
}
// 5. two proposals in one turn: both pending, both answered, then continue
{
  const { agent, log } = makeAgent("t-two"); user(agent, "order + appointment");
  const err = await run(agent, "two_proposals");
  const calls = assistants(agent)[0]?.toolCalls ?? [];
  check("two proposals: both tool calls present and pending", !err && calls.length === 2 && toolMsgs(agent).length === 0, String(err) + JSON.stringify(log.errors));
  for (const [i, c] of calls.entries()) agent.addMessage({ id: crypto.randomUUID(), role: "tool", toolCallId: c.id, content: JSON.stringify(i === 0 ? { status: "approved", entity: "order", id: "o" } : { status: "rejected", note: "No capacity" }) });
  const err2 = await run(agent, "after_decision");
  check("two proposals: continues once both answered", !err2 && assistants(agent).at(-1)?.content === "Understood. Done.", String(err2));
}
// 6. errors surface as RUN_ERROR events
{
  const { agent, log } = makeAgent("t-err"); user(agent, "hi");
  const err = await run(agent, "timeout");
  check("error: RUN_ERROR LLM_TIMEOUT reaches the client", log.errors[0]?.code === "LLM_TIMEOUT", JSON.stringify(log.errors) + String(err));
  check("error: runAgent settles (does not hang)", true);
}
console.log(failed ? `\n${failed} check(s) FAILED` : "\nAll protocol checks passed");
process.exit(failed ? 1 : 0);
