import { api } from "./api";
import { extension } from "./extension";

/* The page loop: look at the page, ask the AI for one move, make it, then check what the page really shows.
   It only touches the one field it was given, never submits, and stops after a few moves. */
export const LOOP_FIELDS = 3;   // fields per run, to stay inside the AI's rate limit
export const LOOP_STEPS = 5;    // moves per field

type Snapshot = { elements: { ref: string; role: string; name: string; value?: string; expanded?: boolean; checked?: boolean; disabled?: boolean; popup?: boolean; target?: boolean }[] };
type Action = { kind: "click" | "type" | "press"; ref: string; text: string };
type Attempt = Action & { error: string };

export type LoopResult = { fixed: boolean; moves: number; note: string };

export async function runPageLoop(fieldId: string, question: string, value: string): Promise<LoopResult> {
  const history: Attempt[] = [];
  let snapshot = await extension<Snapshot>("job_snapshot", { target: fieldId });
  for (let moves = 0; ; moves++) {
    const verdict = await extension<{ ok: boolean }>("job_check", { id: fieldId, expected: value });
    if (verdict.ok) return { fixed: true, moves, note: "" };
    if (moves >= LOOP_STEPS) return { fixed: false, moves, note: "gave up after " + LOOP_STEPS + " moves" };
    let step: { action: Action | null };
    try {
      step = await api<{ action: Action | null }>("/v1/autofill/act", { method: "POST", json: { goal: { question, value }, elements: snapshot.elements, history } });
    } catch (e) {
      return { fixed: false, moves, note: e instanceof Error ? e.message : "the AI step failed" };
    }
    if (!step.action) return { fixed: false, moves, note: "no sensible move left" };
    const result = await extension<Snapshot & { error?: string }>("job_act", { ...step.action, target: fieldId });
    history.push({ ...step.action, error: result.error || "" });
    if (!result.error) snapshot = result;
  }
}
