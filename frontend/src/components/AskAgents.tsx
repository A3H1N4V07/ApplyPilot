import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, message } from "../api";
import { setPersisted } from "../persist";

type Step = { agent: string; summary: string };
type Answer = { question: string; answer: string; sources?: string[]; placeholders?: string[]; confidence?: string };
type Result = {
  kind: "handoff" | "email_draft" | "answers" | "error" | "unknown"; message?: string; note?: string; page?: "jobs" | "forms" | "email";
  prefill?: Record<string, string>; draft?: { recipient: string; subject: string; body: string; template: { name: string } }; answers?: Answer[];
  verification?: { verdict: "ok" | "check"; issues: string[] };
};
type Run = { route: string; trace: Step[]; result: Result };

const PAGES = { jobs: "Job applications", forms: "Google Forms", email: "Email applications" } as const;
const CONFIDENCE: Record<string, string> = { high: "Backed by your résumé", medium: "Partly backed", low: "Check this one" };

/* One box for everything: the Supervisor decides which specialist agent should take the request. */
export default function AskAgents() {
  const [text, setText] = useState("");
  const [run, setRun] = useState<Run | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const navigate = useNavigate();

  async function submit(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError(""); setRun(null);
    try { setRun(await api<Run>("/v1/agents/run", { method: "POST", json: { request: text } })); }
    catch (err) { setError(message(err)); }
    finally { setBusy(false); }
  }
  function open(result: Result) {
    const page = result.page || "email", prefill = result.prefill || {};
    if (page === "jobs") { setPersisted("jobs:url", prefill.url || ""); navigate("/jobs"); }
    else if (page === "forms") { setPersisted("forms:url", prefill.url || ""); navigate("/forms"); }
    else navigate("/email", { state: { prefill } });
  }

  const result = run?.result;
  return <section className="ask">
    <h2>Ask ApplyPilot</h2>
    <p className="hint">Paste a job link, a Google Form link, application questions, or say who to email. The Supervisor picks the right agent.</p>
    <form onSubmit={submit}>
      <label htmlFor="ask" className="sr-only">Your request</label>
      <textarea id="ask" rows={3} value={text} onChange={e => setText(e.target.value)} required
        placeholder={"https://job-boards.greenhouse.io/acme/jobs/123\nEmail hr@acme.com about the Backend Engineer role at Acme\nWhy do you want to join us?"} />
      <p><button type="submit" disabled={busy || !text.trim()}>{busy ? "Working…" : "Send to the right agent"}</button></p>
    </form>
    {error && <p className="error" role="alert">{error}</p>}
    {run && result && <div className="ask-result" aria-live="polite">
      <ol className="trace">{run.trace.map((s, i) => <li key={i}><strong>{s.agent}</strong> {s.summary}</li>)}</ol>
      {result.verification && <p className={result.verification.verdict === "ok" ? "success" : "notice"}>
        {result.verification.verdict === "ok" ? "Verifier: all checks passed." : "Verifier found things to look at:"}
        {result.verification.issues.length > 0 && <ul>{result.verification.issues.map(x => <li key={x}>{x}</li>)}</ul>}</p>}
      {(result.kind === "unknown" || result.kind === "error") && <p className="notice">{result.message}</p>}
      {result.kind === "handoff" && <p>{result.note && <span className="notice">{result.note} </span>}
        <button type="button" onClick={() => open(result)}>Open {PAGES[result.page || "email"]}</button></p>}
      {result.kind === "email_draft" && result.draft && <div>
        <p className="hint">To {result.draft.recipient} · {result.draft.template.name} template</p>
        <p><strong>{result.draft.subject}</strong></p><pre className="draft">{result.draft.body}</pre>
        <p><button type="button" onClick={() => open({ ...result, page: "email" })}>Review and send in Email applications</button> <span className="hint">Nothing has been sent.</span></p>
      </div>}
      {result.kind === "answers" && result.answers?.map((a, i) => <div key={i} className="ask-answer">
        <h3>{a.question}</h3><p className="answer">{a.answer}</p>
        <p className="hint"><span className={"chip conf-" + (a.confidence || "low")}>{CONFIDENCE[a.confidence || "low"]}</span>
          {a.placeholders?.length ? <> Fill in before sending: {a.placeholders.join(", ")}</> : null}</p>
        {!!a.sources?.length && <details className="source"><summary>Why this answer</summary><ul>{a.sources.map(q => <li key={q}><q>{q}</q></li>)}</ul></details>}
      </div>)}
    </div>}
  </section>;
}
