import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, message, User } from "../api";
import { AccountPage } from "../components/PageHeader";
import { useSignedIn } from "../context";
import { useExtensionInstalled } from "../extension";

export default function Profile() {
  const { user, setUser, config, resume } = useSignedIn();
  const extensionFound = useExtensionInstalled();
  const [form, setForm] = useState({ name: user.name, email: user.email });
  const [note, setNote] = useState("");
  useEffect(() => { setForm({ name: user.name, email: user.email }); }, [user]);

  async function save(e: React.FormEvent) {
    e.preventDefault(); setNote("");
    try { setUser(await api<User>("/v1/auth/me", { method: "PUT", json: form })); setNote("Saved."); }
    catch (err) { setNote(message(err)); }
  }
  const item = (ok: boolean | null, title: string, detail: React.ReactNode) => (
    <div className={"ready-item" + (ok ? " ok" : "")}><span className="ready-dot" /><div><strong>{title}</strong><span>{detail}</span></div></div>
  );
  return <AccountPage title="Profile" description="Your details are used in templates and form fields. The readiness list shows what each agent needs.">
    <section>
      <h2>Your details</h2>
      <form onSubmit={save}>
        <label htmlFor="name">Full name</label>
        <input id="name" value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} required />
        <label htmlFor="email">Email</label>
        <input id="email" type="email" value={form.email} disabled={!user.editable_email} onChange={e => setForm({ ...form, email: e.target.value })} />
        {!user.editable_email && <p className="hint">Your email comes from your Google account.</p>}
        <p><button type="submit">Save details</button> <span role="status">{note}</span></p>
      </form>
    </section>
    <section>
      <h2>Readiness</h2>
      <div className="readiness">
        {item(resume?.has_resume ?? false, "Résumé", resume?.has_resume ? resume.filename : <Link to="/account/resume">Upload your résumé</Link>)}
        {item(config.llm_configured, "AI provider", config.llm_configured ? "Configured" : "Set LLM_API_KEY and LLM_MODEL on the backend")}
        {item(extensionFound, "Browser extension", extensionFound === null ? "Checking…" : extensionFound ? "Installed" : "Not found: load the extension folder, then reload this page")}
        {item(config.gmail_configured, "Gmail sending", config.gmail_configured ? "Available. Connect it on the Email page." : "Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET on the backend")}
      </div>
    </section>
  </AccountPage>;
}
