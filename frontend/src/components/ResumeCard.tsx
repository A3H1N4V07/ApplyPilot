import { useState } from "react";
import { api, message } from "../api";
import { useApp } from "../context";

/* Shows the saved résumé and lets the user upload or replace it from any page. */
export default function ResumeCard({ compact = false }: { compact?: boolean }) {
  const { resume, refreshResume, setUser } = useApp();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function upload(file: File | undefined) {
    if (!file) return;
    setBusy(true); setError("");
    try {
      const form = new FormData();
      form.append("file", file);
      await api("/v1/resume", { method: "POST", body: form });
      await refreshResume();
      setUser(await api("/v1/auth/me"));
    } catch (e) { setError(message(e)); }
    finally { setBusy(false); }
  }

  const picker = <label className="file-button">
    <input type="file" accept=".pdf,.docx" disabled={busy} onChange={e => { void upload(e.target.files?.[0]); e.target.value = ""; }} />
    <span className="secondary button-like">{busy ? "Reading résumé…" : resume?.has_resume ? "Replace résumé" : "Upload résumé (PDF or DOCX)"}</span>
  </label>;

  if (compact) return <div className="resume-line">
    {resume?.has_resume ? <span>Résumé: <strong>{resume.filename}</strong></span> : <span className="notice">No résumé yet.</span>}
    {picker}
    {error && <p className="error" role="alert">{error}</p>}
  </div>;

  const profile = resume?.profile || {};
  const facts = ["name", "email", "phone", "location", "linkedin", "github", "portfolio", "gpa", "graduation_year"].filter(key => profile[key]);
  return <section>
    <h2>Résumé</h2>
    <p>Upload once; every agent uses it. The original file is attached to applications and emails.</p>
    {picker}
    {error && <p className="error" role="alert">{error}</p>}
    {resume?.has_resume && <>
      <p>Saved: <strong>{resume.filename}</strong> · {new Date(resume.uploaded_at || "").toLocaleString()}</p>
      {facts.length > 0 && <dl className="facts">{facts.map(key => <div key={key}><dt>{key.replace("_", " ")}</dt><dd>{String(profile[key])}</dd></div>)}</dl>}
      {Array.isArray(profile.skills) && profile.skills.length > 0 && <p><strong>Skills:</strong> {profile.skills.join(", ")}</p>}
      <details><summary>Extracted text</summary><pre className="resume-text">{resume.text}</pre></details>
    </>}
  </section>;
}
