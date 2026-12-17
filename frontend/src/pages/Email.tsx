import { useEffect, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { api, message } from "../api";
import { useApp } from "../context";
import { AgentPage } from "../components/PageHeader";
import ResumeCard from "../components/ResumeCard";

type Gmail = { configured: boolean; connected: boolean; email: string };
type Preview = { recipient: string; subject: string; body: string; matched: boolean; template: { role: string; name: string }; resume: { filename: string } | null; sender: string };
type Sent = { to: string; subject: string; status: string; at: string };
const GMAIL_RESULTS: Record<string, string> = {
  connected: "Gmail connected.",
  cancelled: "Gmail connection was cancelled.",
  expired: "The Gmail connection link expired. Try again.",
  missing_permission: "Allow the “Send email on your behalf” permission to use this feature.",
  failed: "Gmail connection failed. Try again.",
};

export default function Email() {
  const { resume } = useApp();
  const [params, setParams] = useSearchParams();
  const [gmail, setGmail] = useState<Gmail | null>(null);
  const [roles, setRoles] = useState<Record<string, string>>({});
  const handoff = (useLocation().state as { prefill?: { recipient?: string; company?: string; role?: string } } | null)?.prefill;
  const [form, setForm] = useState({ recipient: handoff?.recipient || "", company: handoff?.company || "", role: handoff?.role || "", template_role: "" });
  const [preview, setPreview] = useState<Preview | null>(null);
  const [attachment, setAttachment] = useState<"saved" | "upload" | "none">("saved");
  const [file, setFile] = useState<File | null>(null);
  const [history, setHistory] = useState<Sent[]>([]);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [error, setError] = useState("");

  const load = async () => {
    const [status, list, sent] = await Promise.all([
      api<Gmail>("/v1/email/gmail"), api<{ roles: Record<string, string> }>("/v1/templates"), api<Sent[]>("/v1/email/history"),
    ]);
    setGmail(status); setRoles(list.roles); setHistory(sent);
  };
  useEffect(() => {
    load().catch(e => setError(message(e)));
    const result = params.get("gmail");
    if (result) { setNote(GMAIL_RESULTS[result] || ""); setParams({}, { replace: true }); }
  }, []);
  useEffect(() => { if (!resume?.has_resume && attachment === "saved") setAttachment("none"); }, [resume]);

  async function connect() {
    setError("");
    try { window.location.href = (await api<{ authorization_url: string }>("/v1/email/gmail/connect", { method: "POST" })).authorization_url; }
    catch (e) { setError(message(e)); }
  }
  async function disconnect() {
    try { await api("/v1/email/gmail", { method: "DELETE" }); await load(); } catch (e) { setError(message(e)); }
  }
  async function prepare(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError(""); setNote(""); setPreview(null);
    try { setPreview(await api<Preview>("/v1/email/preview", { method: "POST", json: form })); }
    catch (err) { setError(message(err)); }
    finally { setBusy(false); }
  }
  async function send() {
    if (!preview) return;
    setBusy(true); setError(""); setNote("");
    try {
      const data = new FormData();
      data.append("recipient", preview.recipient);
      data.append("subject", preview.subject);
      data.append("body", preview.body);
      data.append("attachment", attachment);
      if (attachment === "upload" && file) data.append("file", file);
      const result = await api<{ from: string; to: string }>("/v1/email/send", { method: "POST", body: data });
      setNote(`Sent from ${result.from} to ${result.to}.`);
      setPreview(null); setForm({ ...form, recipient: "" });
      setHistory(await api<Sent[]>("/v1/email/history"));
    } catch (err) { setError(message(err)); }
    finally { setBusy(false); }
  }

  return <AgentPage id="email" description="Enter the recruiter, company and role. The agent picks your saved template for that role, fills it in and attaches your résumé. Review, then send with one click.">

    <section>
      <h2>Gmail</h2>
      {!gmail ? <p role="status">Checking…</p>
        : !gmail.configured ? <p className="notice">Gmail is not configured on the backend (GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET).</p>
        : gmail.connected ? <p>Sending from <strong>{gmail.email}</strong>. <button className="secondary" onClick={() => void disconnect()}>Disconnect</button></p>
        : <p><button onClick={() => void connect()}>Connect Gmail</button> You will be asked to allow ApplyPilot to send email on your behalf.</p>}
    </section>

    <section>
      <h2>New email</h2>
      <form onSubmit={prepare}>
        <label htmlFor="recipient">Recipient email</label>
        <input id="recipient" type="email" value={form.recipient} onChange={e => setForm({ ...form, recipient: e.target.value })} required placeholder="recruiter@company.com" />
        <label htmlFor="company">Company</label>
        <input id="company" value={form.company} onChange={e => setForm({ ...form, company: e.target.value })} required />
        <label htmlFor="role">Role you are applying for</label>
        <input id="role" value={form.role} onChange={e => setForm({ ...form, role: e.target.value })} required placeholder="e.g. Machine Learning Engineer" />
        <label htmlFor="template">Role template</label>
        <select id="template" value={form.template_role} onChange={e => setForm({ ...form, template_role: e.target.value })}>
          <option value="">Pick automatically from the role</option>
          {Object.entries(roles).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
        <p className="hint">Templates are saved per role in <Link to="/account/templates">Account → Templates</Link>. Company and role above are filled in automatically.</p>
        <label>Attachment</label>
        <ResumeCard compact />
        <div className="choices">
          <label><input type="radio" checked={attachment === "saved"} disabled={!resume?.has_resume} onChange={() => setAttachment("saved")} /> Saved résumé</label>
          <label><input type="radio" checked={attachment === "upload"} onChange={() => setAttachment("upload")} /> A different file</label>
          <label><input type="radio" checked={attachment === "none"} onChange={() => setAttachment("none")} /> No attachment</label>
        </div>
        {attachment === "upload" && <input type="file" accept=".pdf,.docx" onChange={e => setFile(e.target.files?.[0] || null)} />}
        <p><button type="submit" disabled={busy}>{busy && !preview ? "Preparing…" : "Prepare email"}</button></p>
      </form>
    </section>

    {preview && <section className="review">
      <h2>Review and send</h2>
      <p>Template: <strong>{preview.template.name}</strong>{!preview.matched && <span className="chip"> no role match, used this default</span>} · To: <strong>{preview.recipient}</strong>{gmail?.email ? <> · From: <strong>{gmail.email}</strong></> : null}</p>
      <label htmlFor="subject">Subject</label>
      <input id="subject" value={preview.subject} onChange={e => setPreview({ ...preview, subject: e.target.value })} />
      <label htmlFor="body">Message</label>
      <textarea id="body" rows={14} value={preview.body} onChange={e => setPreview({ ...preview, body: e.target.value })} />
      <p>Attachment: {attachment === "saved" ? resume?.filename : attachment === "upload" ? file?.name || "choose a file above" : "none"}</p>
      <p><button onClick={() => void send()} disabled={busy || !gmail?.connected || (attachment === "upload" && !file)}>{busy ? "Sending…" : "Send email"}</button>
        {" "}<button className="secondary" onClick={() => setPreview(null)}>Cancel</button></p>
      {!gmail?.connected && <p className="notice">Connect Gmail above to send.</p>}
    </section>}

    {note && <p className="notice" role="status">{note}</p>}
    {error && <p className="error" role="alert">{error}</p>}

    {history.length > 0 && <section>
      <h2>Recently sent</h2>
      <ul>{history.map((h, i) => <li key={i}>{new Date(h.at).toLocaleString()} · {h.to} · {h.subject} · <strong>{h.status}</strong></li>)}</ul>
    </section>}
  </AgentPage>;
}
