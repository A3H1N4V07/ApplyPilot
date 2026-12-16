import { Field } from "../api";

export type Value = string | string[];
const STATUS: Record<string, string> = {
  profile: "From your profile", ai: "AI draft: check it", resume: "Your résumé file",
  needs_you: "Needs your answer", manual: "Do this in the form tab", confirm: "Confirm yourself",
};

export const isEmpty = (value: Value | undefined) => value === undefined || (Array.isArray(value) ? !value.length : !String(value).trim());

/* One editable row on the review screen. */
export default function FieldEditor({ field, value, status, onChange, hasResume }: {
  field: Field; value: Value | undefined; status?: string; onChange: (value: Value) => void; hasResume: boolean;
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
    <label htmlFor={id}>{field.question}{field.required ? " *" : ""} {status && <span className={"chip " + status}>{STATUS[status] || status}</span>}</label>
    {input}
  </div>;
}
