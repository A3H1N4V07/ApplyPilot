import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, message, User } from "../api";

type AiStatus = {
  configured: boolean; model: string; fast_model: string; embed_model?: string; rpm: number; cache_seconds: number;
  usage: { calls: number; embed_calls?: number; cache_hits: number; retries: number; rate_limited: number; errors: number; prompt_tokens: number; completion_tokens: number; queued_seconds: number; last_error: string };
};
import { AccountPage } from "../components/PageHeader";
import { useSignedIn } from "../context";
import { useExtensionInstalled } from "../extension";
import McpConnect from "../components/McpConnect";

export default function Profile() {
  const { user, setUser, config, resume } = useSignedIn();
  const extensionFound = useExtensionInstalled();
  const [form, setForm] = useState({ name: user.name, email: user.email });
  const [note, setNote] = useState("");
  useEffect(() => { setForm({ name: user.name, email: user.email }); }, [user]);
  const [ai, setAi] = useState<AiStatus | null>(null);
  const loadAi = useCallback(() => { api<AiStatus>("/v1/auth/ai-status").then(setAi).catch(() => setAi(null)); }, []);
  useEffect(() => { loadAi(); }, [loadAi]);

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
    {ai?.configured && <section>
      <h2>AI usage</h2>
      <p className="hint">Model <strong>{ai.model}</strong>{ai.fast_model !== ai.model && <> (simple steps: <strong>{ai.fast_model}</strong>)</>}.{" "}
        {ai.embed_model ? <>Answer memory searches by meaning with <strong>{ai.embed_model}</strong>.</> : <>Answer memory uses keyword search (set EMBED_MODEL to add search by meaning).</>} Calls are spaced to {ai.rpm || "no"} per minute and repeated prompts are cached for {Math.round(ai.cache_seconds / 60)} minutes, so the free tier stretches further. Counts since the backend started.</p>
      <div className="readiness">
        {item(true, `${ai.usage.calls} AI calls`, `${ai.usage.prompt_tokens + ai.usage.completion_tokens} tokens · ${ai.usage.cache_hits} answered from cache`)}
        {item(ai.usage.rate_limited === 0, `${ai.usage.rate_limited} rate-limit hits`, ai.usage.rate_limited ? "The provider said slow down. Lower LLM_RPM or use a model with more free quota." : `${ai.usage.retries} retries · ${ai.usage.queued_seconds}s spent waiting for a free slot`)}
      </div>
      <p><button type="button" className="secondary" onClick={loadAi}>Refresh</button></p>
    </section>}
    <McpConnect />
  </AccountPage>;
}
