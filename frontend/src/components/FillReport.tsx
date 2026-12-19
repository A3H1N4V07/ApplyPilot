import { Field, Planned } from "../api";
import { CONFIDENCE, STATUS } from "./FieldEditor";

/* The short report both browser agents show after filling a real page. They never submit: the person reviews the page and does that. */
export type Row = { id: string; question: string; type: string; value: string; status: string; confidence?: string; note?: string; left: boolean };

export const flat = (value: string | string[] | undefined) => (Array.isArray(value) ? value.join(", ") : String(value ?? "")).trim();

/* One row per question that matters: filled answers, and everything that still needs the person (flagged with a note). */
export function rowsFor(fields: Pick<Field, "id" | "question" | "type" | "required">[], planned: Map<string, Planned>, shown: Map<string, string>, fixed = new Set<string>()): Row[] {
  const rows: Row[] = [];
  for (const field of fields) {
    const plain = planned.get(field.id);
    const status = plain?.status || "needs_you";
    const hasValue = !!shown.get(field.id) || fixed.has(field.id);
    const row: Row = { id: field.id, question: field.question, type: field.type, value: plain?.value === "__resume__" ? "Your saved résumé" : flat(plain?.value), status, confidence: plain?.confidence, left: false };
    if (field.type === "manual") Object.assign(row, { left: true, note: "Do this one in the tab" });
    else if (field.type === "declaration") Object.assign(row, { left: true, note: "Read it and tick it yourself" });
    else if (!hasValue && flat(plain?.value)) Object.assign(row, { left: true, note: "Could not fill this one" });
    else if (!hasValue && field.required) Object.assign(row, { left: true, note: status === "needs_you" ? "Needs your answer" : "Could not fill this one" });
    else if (!hasValue && plain?.sensitive) Object.assign(row, { left: true, note: "Personal question: left for you" });
    else if (!hasValue) continue;   // an optional field with nothing to say
    else if (status === "ai" && plain?.confidence === "low") row.note = "Check this AI answer";
    rows.push(row);
  }
  return rows;
}

export function bannerText(rows: Row[], closing: string) {
  const need = rows.filter(r => r.left).length, done = rows.length - need;
  return `Filled ${done} field${done === 1 ? "" : "s"}.${need ? ` ${need} marked in amber need you.` : ""} ${closing}`;
}

export default function FillReport({ title, rows, pages, pageWord, stopped, busy, saved, onRemember }: {
  title: string; rows: Row[]; pages: number; pageWord: string; stopped: string; busy: boolean; saved: number; onRemember: () => void;
}) {
  const left = rows.filter(r => r.left), filled = rows.filter(r => !r.left);
  const writable = rows.filter(r => ["paragraph", "text"].includes(r.type) && r.status === "ai" && r.value).length;
  return <section className="review">
    <h2>{title}</h2>
    <p className={stopped ? "notice" : "success"} role="status">{filled.length} field{filled.length === 1 ? "" : "s"} filled{pages > 1 ? ` over ${pages} ${pageWord}s` : ""}{stopped ? " so far." : ". Check the form in the tab, then click Submit yourself."}</p>
    {stopped && <p className="notice">{stopped}</p>}
    {left.length > 0 && <>
      <h3>Needs you (marked in amber on the page)</h3>
      <ul>{left.map((r, i) => <li key={i}>{r.question} <span className="chip needs_you">{r.note}</span></li>)}</ul>
    </>}
    <details><summary>What was filled ({filled.length})</summary>
      <ul>{filled.map((r, i) => <li key={i}><strong>{r.question}</strong>: {r.value.length > 140 ? r.value.slice(0, 140) + "…" : r.value}{" "}
        <span className={"chip " + r.status}>{STATUS[r.status] || r.status}</span>
        {r.status === "ai" && r.confidence && <span className={"chip conf-" + r.confidence}>{CONFIDENCE[r.confidence] || r.confidence}</span>}
        {r.note && <span className="chip needs_you">{r.note}</span>}</li>)}</ul>
    </details>
    {writable > 0 && <p className="hint">After you have submitted, you can save your written answers so similar questions start from them next time. Only do this once you are happy with them.{" "}
      <button className="secondary" disabled={busy || saved > 0} onClick={onRemember}>{saved ? `Saved ${saved}` : "Remember my written answers"}</button></p>}
  </section>;
}
