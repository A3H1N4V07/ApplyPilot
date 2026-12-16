import { useEffect, useState } from "react";
import { api, message, Template, User } from "../api";
import { useApp } from "../App";
import ResumeCard from "../components/ResumeCard";
import { waitForExtension } from "../extension";

type TemplateList = { roles: Record<string, string>; placeholders: string[]; templates: Template[] };
const EMPTY: Template = { id: "", role: "other", name: "", subject: "", body: "" };

function Account() {
  const { user, setUser } = useApp();
  const [form, setForm] = useState({ name: user.name, email: user.email });
  const [note, setNote] = useState("");
  useEffect(() => setForm({ name: user.name, email: user.email }), [user]);
  async function save(e: React.FormEvent) {
    e.preventDefault(); setNote("");
    try { setUser(await api<User>("/v1/auth/me", { method: "PUT", json: form })); setNote("Saved."); }
    catch (err) { setNote(message(err)); }
  }
  return <section>
    <h2>Your details</h2>
    <p>Used in templates and form fields. Uploading a résumé fills these in if they are empty.</p>
    <form onSubmit={save}>
      <label htmlFor="name">Full name</label>
      <input id="name" value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} required />
      <label htmlFor="email">Email</label>
      <input id="email" type="email" value={form.email} disabled={!user.editable_email} onChange={e => setForm({ ...form, email: e.target.value })} />
      {!user.editable_email && <p className="hint">Your email comes from your Google account.</p>}
      <p><button type="submit">Save details</button> <span role="status">{note}</span></p>
    </form>
  </section>;
}

function Templates() {
  const [data, setData] = useState<TemplateList | null>(null);
  const [editing, setEditing] = useState<Template | null>(null);
  const [note, setNote] = useState("");
  const load = async () => setData(await api<TemplateList>("/v1/templates"));
  useEffect(() => { load().catch(e => setNote(message(e))); }, []);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!editing) return;
    setNote("");
    try {
      const body = { role: editing.role, name: editing.name, subject: editing.subject, body: editing.body };
      await api(editing.id ? `/v1/templates/${editing.id}` : "/v1/templates", { method: editing.id ? "PUT" : "POST", json: body });
      setEditing(null); await load(); setNote("Template saved.");
    } catch (err) { setNote(message(err)); }
  }
  async function remove(template: Template) {
    if (!window.confirm(`Delete “${template.name}”?`)) return;
    try { await api(`/v1/templates/${template.id}`, { method: "DELETE" }); await load(); }
    catch (err) { setNote(message(err)); }
  }
  if (!data) return <section><h2>Email templates</h2><p role="status">{note || "Loading…"}</p></section>;
  return <section>
    <h2>Email templates</h2>
    <p>One template per role. The email agent picks the matching role automatically. Placeholders: {data.placeholders.map(p => <code key={p}>{`{{${p}}}`} </code>)}</p>
    <div className="template-list">
      {data.templates.map(t => <article key={t.id}>
        <strong>{t.name}</strong>{data.roles[t.role] !== t.name && <span className="chip">{data.roles[t.role] || t.role}</span>}
        <p className="hint">{t.subject}</p>
        <button className="secondary" onClick={() => setEditing(t)}>Edit</button> <button className="secondary" onClick={() => void remove(t)}>Delete</button>
      </article>)}
    </div>
    {!editing && <p><button onClick={() => setEditing(EMPTY)}>New template</button></p>}
    {editing && <form onSubmit={save} className="editor">
      <h3>{editing.id ? "Edit template" : "New template"}</h3>
      <label htmlFor="t-role">Role</label>
      <select id="t-role" value={editing.role} onChange={e => setEditing({ ...editing, role: e.target.value })}>
        {Object.entries(data.roles).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select>
      <label htmlFor="t-name">Template name</label>
      <input id="t-name" value={editing.name} onChange={e => setEditing({ ...editing, name: e.target.value })} required />
      <label htmlFor="t-subject">Subject</label>
      <input id="t-subject" value={editing.subject} onChange={e => setEditing({ ...editing, subject: e.target.value })} required />
      <label htmlFor="t-body">Body</label>
      <textarea id="t-body" rows={12} value={editing.body} onChange={e => setEditing({ ...editing, body: e.target.value })} required />
      <p><button type="submit">Save template</button> <button type="button" className="secondary" onClick={() => setEditing(null)}>Cancel</button></p>
    </form>}
    {note && <p role="status">{note}</p>}
  </section>;
}

function Setup() {
  const { config } = useApp();
  const [extensionFound, setExtensionFound] = useState<boolean | null>(null);
  useEffect(() => { waitForExtension(2000).then(id => setExtensionFound(Boolean(id))); }, []);
  return <section>
    <h2>Setup checklist</h2>
    <ul className="checklist">
      <li className={config.llm_configured ? "ok" : "todo"}>AI provider {config.llm_configured ? "configured" : "not configured: set LLM_API_KEY and LLM_MODEL on the backend"}</li>
      <li className={config.gmail_configured ? "ok" : "todo"}>Gmail {config.gmail_configured ? "available: connect it on the Email page" : "not configured: set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET on the backend"}</li>
      <li className={extensionFound ? "ok" : "todo"}>Browser extension {extensionFound === null ? "checking…" : extensionFound ? "installed" : "not found: open chrome://extensions, turn on Developer mode, Load unpacked → the extension folder, then reload this page"}
        {!extensionFound && config.mode === "google" && <> (<a href="/applypilot-extension.zip" download>download the extension</a>, unzip it, then Load unpacked)</>}</li>
    </ul>
  </section>;
}

export default function Profile() {
  return <>
    <div className="intro"><span className="eyebrow">PROFILE</span><h1>Profile & templates</h1></div>
    <Setup />
    <ResumeCard />
    <Account />
    <Templates />
  </>;
}
