import { useEffect, useRef, useState } from "react";
import { api, message, Template } from "../api";
import { AccountPage } from "../components/PageHeader";

type Data = { roles: Record<string, string>; placeholders: string[]; defaults: Record<string, { subject: string; body: string }>; templates: Template[] };

/* One email template per role. The email agent fills {{company}} and {{role}} from the send form. */
export default function Templates() {
  const [data, setData] = useState<Data | null>(null);
  const [active, setActive] = useState("ai_ml");
  const [drafts, setDrafts] = useState<Record<string, { subject: string; body: string }>>({});
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const bodyRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    api<Data>("/v1/templates").then(loaded => {
      setData(loaded);
      setDrafts(Object.fromEntries(loaded.templates.map(t => [t.role, { subject: t.subject, body: t.body }])));
    }).catch(e => setError(message(e)));
  }, []);

  if (!data) return <AccountPage title="Email templates" description="One template for each role you apply for."><p role="status">{error || "Loading…"}</p></AccountPage>;

  const saved = (role: string) => data.templates.find(t => t.role === role)!;
  const draft = drafts[active] ?? { subject: "", body: "" };
  const dirty = (role: string) => drafts[role]?.subject !== saved(role).subject || drafts[role]?.body !== saved(role).body;
  const set = (patch: Partial<{ subject: string; body: string }>) => setDrafts({ ...drafts, [active]: { ...draft, ...patch } });

  function insert(name: string) {
    const area = bodyRef.current;
    const token = `{{${name}}}`;
    if (!area) return set({ body: draft.body + token });
    const { selectionStart: start, selectionEnd: end } = area;
    set({ body: draft.body.slice(0, start) + token + draft.body.slice(end) });
    requestAnimationFrame(() => { area.focus(); area.setSelectionRange(start + token.length, start + token.length); });
  }

  async function update(request: Promise<Template>, done: string) {
    setBusy(true); setNote(""); setError("");
    try {
      const template = await request;
      setData(old => old && { ...old, templates: old.templates.map(t => (t.role === template.role ? template : t)) });
      setDrafts(old => ({ ...old, [template.role]: { subject: template.subject, body: template.body } }));
      setNote(done);
    } catch (e) { setError(message(e)); }
    finally { setBusy(false); }
  }
  const save = (e: React.FormEvent) => { e.preventDefault(); void update(api<Template>(`/v1/templates/${active}`, { method: "PUT", json: draft }), `${data.roles[active]} template saved.`); };
  const reset = () => { if (window.confirm(`Reset the ${data.roles[active]} template to the default text?`)) void update(api<Template>(`/v1/templates/${active}/reset`, { method: "POST" }), "Template reset to the default."); };

  return <AccountPage title="Email templates" description="Write one template for each role. The email agent picks the matching one and fills in the company and role you type when sending.">
    <section>
      <div className="role-tabs" role="tablist" aria-label="Roles">
        {Object.entries(data.roles).map(([key, label]) => (
          <button key={key} type="button" role="tab" aria-selected={active === key} className={"role-tab" + (active === key ? " active" : "")}
            onClick={() => { setActive(key); setNote(""); setError(""); }}>
            {label}<small>{dirty(key) ? "Unsaved changes" : "Saved"}</small>
          </button>
        ))}
      </div>
      <form onSubmit={save}>
        <label htmlFor="t-subject">Subject</label>
        <input id="t-subject" value={draft.subject} onChange={e => set({ subject: e.target.value })} required maxLength={200} />
        <label htmlFor="t-body">Message</label>
        <div className="placeholder-bar" aria-label="Insert a placeholder">
          <span className="hint">Insert:</span>
          {data.placeholders.map(name => <button key={name} type="button" onClick={() => insert(name)}>{`{{${name}}}`}</button>)}
        </div>
        <textarea id="t-body" ref={bodyRef} rows={16} value={draft.body} onChange={e => set({ body: e.target.value })} required maxLength={10000} />
        <p className="hint">Lines whose placeholders are empty (for example a missing phone number) are dropped automatically.</p>
        <p>
          <button type="submit" disabled={busy || !dirty(active)}>{busy ? "Saving…" : "Save template"}</button>{" "}
          <button type="button" className="secondary" disabled={busy} onClick={reset}>Reset to default</button>
        </p>
        {note && <p className="notice" role="status">{note}</p>}
        {error && <p className="error" role="alert">{error}</p>}
      </form>
    </section>
  </AccountPage>;
}
