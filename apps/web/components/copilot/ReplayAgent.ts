import { AbstractAgent, type BaseEvent, type RunAgentInput } from "@ag-ui/client";
import { Observable } from "rxjs";
import type { TraceFile } from "./trace";

type RunTrace = TraceFile["runs"][number];

/** Plays a recorded run's events back through the real AG-UI client pipeline. Makes NO network call
 *  and never touches the live conversation: messages and state are rebuilt exactly as live. */
export class ReplayAgent extends AbstractAgent {
  constructor(private trace: RunTrace, private speed: number) {
    const input = trace.input as Partial<RunAgentInput>;
    super({ threadId: trace.threadId, initialMessages: input.messages ?? [], initialState: input.state ?? {} });
  }

  run(_input: RunAgentInput): Observable<BaseEvent> {
    return new Observable<BaseEvent>((sub) => {
      let cancelled = false;
      void (async () => {
        let prev = 0;
        for (const { t, event } of this.trace.events) {
          const wait = this.speed === Infinity ? 0 : Math.min((t - prev) / this.speed, 400);
          prev = t;
          if (wait > 0) await new Promise((r) => setTimeout(r, wait));
          if (cancelled) return;
          sub.next(event as unknown as BaseEvent);
        }
        sub.complete();
      })();
      return () => { cancelled = true; };
    });
  }
}
