import { Field } from "../api";

export type Value = string | string[];
export const STATUS: Record<string, string> = {
  profile: "From your profile", ai: "AI draft: check it", resume: "Your résumé file",
  needs_you: "Needs your answer", manual: "Do this in the form tab", confirm: "Confirm yourself",
};

export type Meta = { confidence?: string; source?: string; memory?: { question: string; context: string; how: string } };
export const CONFIDENCE: Record<string, string> = { high: "Backed by your résumé", medium: "Partly backed", low: "Check this one" };

/* One line above the review list: how many answers deserve a careful look before you submit. */
export function ReviewSummary({ statuses, metas }: { statuses: Record<string, string>; metas: Record<string, Meta> }) {
  const ai = Object.keys(statuses).filter(id => statuses[id] === "ai");
  const low = ai.filter(id => metas[id]?.confidence === "low").length;
  if (!ai.length) return null;
  return <p className={low ? "notice" : "hint"} role="status">
    {ai.length} AI answer{ai.length === 1 ? "" : "s"}: {ai.length - low} backed by a quote from your résumé{low ? `, ${low} without one (marked “Check this one”)` : ""}. Facts from your profile are not listed here.
  </p>;
}

export const isEmpty = (value: Value | undefined) => value === undefined || (Array.isArray(value) ? !value.length : !String(value).trim());

/* One editable row on the review screen. */
export default function FieldEditor({ field, value, status, meta, onChange, hasResume }: {
  field: Field; value: Value | undefined; status?: string; meta?: Meta; onChange: (value: Value) => void; hasResume: boolean;
}) {
  const id = "field-" + field.id;
  const text = typeof value === "string" ? value : "";
  const list = Array.isArray(value) ? value : [];
  let input;
  if (field.type === "manual") input = <p className="hint">Not supported automatically. Complete it in the form tab.</p>;
  else if (field.type === "file") input = <label className="inline"><input type="checkbox" checked={value === "__resume__"} disabled={!hasResume} onChange={e => onChange(e.target.checked ? "__resume__" : "")} /> Attach my saved résumé</label>;
  else if (field.type === "declaration") input = <label className="inline"><input type="checkbox" checked={list.length > 0} onChange={e => onChange(e.target.checked ? field.options : [])} /> I confirm: {field.options[0]}</label>;
  else if (field.type === "checkbox") input = <div className="choices">{field.options.map(option => <label key={option} className="inline"><input type="checkbox" checked={list.includes(option)} onChange={e => onChange(e.target.checked ? [...list, option] : list.filter(x => x !== option))} /> {option}</label>)}</div>;
  else if (["dropdown", "radio", "scale"].includes(field.type)) input = <select id={id} value={text} onChange={e => onChange(e.target.value)}><option value="">Choose…</option>{field.options.map(option => <option key={option}>{option}</option>)}</select>;
  else if (field.type === "paragraph") input = <textarea id={id} rows={4} value={text} onChange={e => onChange(e.target.value)} />;
  else input = <input id={id} type={["date", "time", "email", "tel", "url", "number"].includes(field.type) ? field.type : "text"} value={text} onChange={e => onChange(e.target.value)} />;
  const missing = field.required && isEmpty(value) && field.type !== "manual";
  return <div className={"field-row" + (missing ? " missing" : "")}>
    <label htmlFor={id}>{field.question}{field.required ? " *" : ""} {status && <span className={"chip " + status}>{STATUS[status] || status}</span>}
      {status === "ai" && meta?.confidence && <span className={"chip conf-" + meta.confidence}>{CONFIDENCE[meta.confidence] || meta.confidence}</span>}</label>
    {input}
    {meta?.memory && <p className="hint">Offered your earlier answer to “{meta.memory.question}”{meta.memory.context ? ` (${meta.memory.context})` : ""} as a starting point.</p>}
    {meta?.source && <details className="source"><summary>Why this answer</summary><p>{status === "ai" ? "From your résumé: " : "Source: "}<q>{meta.source}</q></p></details>}
  </div>;
}
