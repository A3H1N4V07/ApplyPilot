import { useRef, useState } from "react";
import { usePersisted } from "../persist";
import { api, Field, message, Planned } from "../api";
import { useApp } from "../context";
import { AgentPage } from "../components/PageHeader";
import FieldEditor, { isEmpty, Meta, ReviewSummary, Value } from "../components/FieldEditor";
import ResumeCard from "../components/ResumeCard";
import { extension } from "../extension";
import { LOOP_FIELDS, runPageLoop } from "../pageLoop";
import { remember } from "../memory";

type Scan = { scan_id: string; url: string; title: string; fields: Field[]; page_text: string; has_submit: boolean; has_next: boolean; captcha: boolean; unopened?: string[]; diag?: { tab: string; focused: boolean; page: string; tried: number; opened: number; seconds: number } };
type Result = { status: string; message?: string; missing?: string[] };

export default function JobApply() {
  const { resume } = useApp();
  const [url, setUrl] = usePersisted("jobs:url", "");
  const [scan, setScan] = usePersisted<Scan | null>("jobs:scan", null);
  const [values, setValues] = usePersisted<Record<string, Value>>("jobs:values", {});
  const [statuses, setStatuses] = usePersisted<Record<string, string>>("jobs:statuses", {});
  const [metas, setMetas] = usePersisted<Record<string, Meta>>("jobs:metas", {});
  const [stopBeforeSubmit, setStopBeforeSubmit] = usePersisted("jobs:stop", false);
  const [keep, setKeep] = usePersisted("jobs:remember", true);
  const [activity, setActivity] = usePersisted<string[]>("jobs:activity", []);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = usePersisted<Result | null>("jobs:result", null);
  const [aiError, setAiError] = usePersisted("jobs:aierror", "");
  const started = useRef(Date.now());
  const log = (step: string) => setActivity(old => [...old, `${step} · ${Math.round((Date.now() - started.current) / 1000)}s`]);

  async function readPage() {
    const scanned = await extension<Scan>("job_scan");
    log(`Found ${scanned.fields.length} fields on “${scanned.title || scanned.url}”`);
    if (!scanned.fields.length) throw Error("No form fields found. If the site shows an “Apply” button first, click it in the tab, then select Rescan page.");
    const plan = await api<{ answers: Planned[]; ai_error: string }>("/v1/autofill/plan", { method: "POST", json: { fields: scanned.fields, page_text: scanned.page_text } });
    if (plan.ai_error) { log(plan.ai_error); setAiError(plan.ai_error); } else setAiError("");
    if (scanned.unopened?.length) log(`Could not read the choices for ${scanned.unopened.length} dropdown(s): ${scanned.unopened.join("; ")}. They are shown as text boxes.${scanned.diag ? ` (Job tab ${scanned.diag.tab === "visible" ? "in front" : "in the background"}, page ${scanned.diag.page}, ${scanned.diag.opened} of ${scanned.diag.tried} menus opened, ${scanned.diag.seconds}s.)` : ""}`);
    log(`Prepared answers: ${plan.answers.filter(a => a.status === "profile").length} from your profile, ${plan.answers.filter(a => a.status === "ai").length} AI drafts, ${plan.answers.filter(a => a.status === "needs_you").length} need you`);
    setValues(Object.fromEntries(plan.answers.map(a => [a.id, a.value])));
    setStatuses(Object.fromEntries(plan.answers.map(a => [a.id, a.status])));
    setMetas(Object.fromEntries(plan.answers.map(a => [a.id, { confidence: a.confidence, source: a.source, memory: a.memory }])));
    setScan(scanned);
    if (scanned.captcha) log("This page shows a CAPTCHA. You will need to complete it in the tab.");
  }
  async function run(task: () => Promise<void>) {
    setBusy(true); setError("");
    try { await task(); } catch (e) { setError(message(e)); } finally { setBusy(false); }
  }
  const start = () => run(async () => {
    started.current = Date.now(); setActivity([]); setScan(null); setResult(null);
    if (!resume?.has_resume) throw Error("Upload your résumé first.");
    const ping = await extension("ping");
    if ((ping.protocol || 0) < 9) throw Error(`Your ApplyPilot extension is outdated (version ${ping.version || "unknown"}, needs 1.3.2). In chrome://extensions click the reload icon on ApplyPilot, then refresh this page.`);
    await extension("job_open", { url: url.trim() });
    log("Opened the application in a new tab");
    await readPage();
  });
  const rescan = () => run(readPage);
  /* Re-runs only the AI step on the page already scanned, keeping anything you have typed. */
  const askAgain = () => run(async () => {
    if (!scan) return;
    const plan = await api<{ answers: Planned[]; ai_error: string }>("/v1/autofill/plan", { method: "POST", json: { fields: scan.fields, page_text: scan.page_text } });
    setAiError(plan.ai_error);
    log(plan.ai_error || "Asked the AI again");
    setValues(old => ({ ...old, ...Object.fromEntries(plan.answers.filter(a => isEmpty(old[a.id]) && !isEmpty(a.value)).map(a => [a.id, a.value])) }));
    setStatuses(old => ({ ...old, ...Object.fromEntries(plan.answers.filter(a => !isEmpty(a.value)).map(a => [a.id, a.status])) }));
    setMetas(old => ({ ...old, ...Object.fromEntries(plan.answers.filter(a => !isEmpty(a.value)).map(a => [a.id, { confidence: a.confidence, source: a.source, memory: a.memory }])) }));
  });

  const missing = scan ? scan.fields.filter(f => f.required && f.type !== "manual" && isEmpty(values[f.id])) : [];
  const fillAndContinue = () => run(async () => {
    if (!scan) return;
    const answers = scan.fields.filter(f => !isEmpty(values[f.id])).map(f => ({ id: f.id, value: values[f.id] }));
    const attachment = answers.some(a => a.value === "__resume__") ? await api("/v1/resume/file-base64") : null;
    const filled = await extension<{ problems: string[]; failed: string[] }>("job_fill", { scan_id: scan.scan_id, answers, attachment });
    if (keep) {   // the answers you just reviewed become reusable wording
      const saved = await remember(scan.fields.filter(f => ["paragraph", "text"].includes(f.type) && typeof values[f.id] === "string")
        .map(f => ({ question: f.question, answer: String(values[f.id]), context: scan.title.slice(0, 120), source: "jobs" as const })));
      if (saved) log(`Remembered ${saved} written answer(s) for next time`);
    }
    log(`Filled ${answers.length} fields` + (filled.problems.length ? `; could not fill: ${filled.problems.join(", ")}` : ""));
    /* Fields the quick fill could not confirm go to the page loop, which looks at the page and works the control step by step. */
    const stubborn = (filled.failed || []).filter(id => !isEmpty(values[id]));
    for (const id of stubborn.slice(0, LOOP_FIELDS)) {
      const field = scan.fields.find(f => f.id === id);
      if (!field) continue;
      const outcome = await runPageLoop(id, field.question, String(values[id]));
      log(outcome.fixed ? `Set “${field.question}” in ${outcome.moves} step(s)` : `Could not set “${field.question}” (${outcome.note}). Please choose it in the tab.`);
    }
    if (stubborn.length > LOOP_FIELDS) log(`${stubborn.length - LOOP_FIELDS} more field(s) need a manual check in the tab.`);
    if (scan.has_submit && !stopBeforeSubmit) {
      const submitted = await extension<Result>("job_submit");
      log(submitted.message || submitted.status);
      setResult(submitted);
      if (["submitted", "submitted_unconfirmed"].includes(submitted.status)) setScan(null);
    } else if (scan.has_next) {
      await extension("job_next");
      log("Moved to the next page");
      await readPage();
    } else {
      setResult({ status: "filled", message: "Filled. Check the application tab and click its submit button yourself." });
    }
  });

  return <AgentPage id="jobs" description="Paste an application link. The agent opens it in your browser, reads every field, prepares answers from your résumé, and after your review fills and submits the form.">
    <section>
      <ResumeCard compact />
      <label htmlFor="job-url">Application link</label>
      <input id="job-url" type="url" value={url} onChange={e => setUrl(e.target.value)} placeholder="https://job-boards.greenhouse.io/company/jobs/123" />
      <p className="hint">Works best on Greenhouse, Lever, Ashby and similar single-page forms. Keep the job tab in front while the agent works. Sites that need an account or show a CAPTCHA will ask you to finish in the tab.</p>
      <p><button disabled={busy || !url.trim() || !resume?.has_resume} onClick={() => void start()}>{busy && !scan ? "Working…" : "Start agent"}</button>
        {" "}<button className="secondary" disabled={busy} onClick={() => void rescan()}>Rescan page</button></p>
      {activity.length > 0 && <div className="agent-activity"><h3>Agent activity</h3><ol>{activity.map((a, i) => <li key={i}>{a}</li>)}</ol></div>}
      {error && <p className="error" role="alert">{error}</p>}
      {result && <p className={result.status.startsWith("submitted") ? "success" : "notice"} role="status">{result.message}{result.missing?.length ? " Missing: " + result.missing.join(", ") : ""}</p>}
    </section>
    {scan && <section className="review">
      <h2>Review answers</h2>
      {aiError && <p className="notice">{aiError} <button className="secondary" disabled={busy} onClick={() => void askAgain()}>Ask the AI again</button></p>}
      <p>Check the AI drafts and fill anything marked “Needs your answer”. Nothing is entered on the site until you continue.</p>
      <ReviewSummary statuses={statuses} metas={metas} />
      {scan.fields.map(field => <FieldEditor key={field.id} field={field} value={values[field.id]} status={statuses[field.id]} meta={metas[field.id]} hasResume={!!resume?.has_resume}
        onChange={value => setValues(old => ({ ...old, [field.id]: value }))} />)}
      <label className="inline"><input type="checkbox" checked={keep} onChange={e => setKeep(e.target.checked)} /> Remember my written answers so similar questions start from them next time</label>
      {scan.has_submit && <label className="inline"><input type="checkbox" checked={stopBeforeSubmit} onChange={e => setStopBeforeSubmit(e.target.checked)} /> Fill only: I will check the tab and submit myself</label>}
      {missing.length > 0 && <p className="notice">Required fields still empty: {missing.map(f => f.question).join("; ")}</p>}
      <p><button disabled={busy || missing.length > 0} onClick={() => void fillAndContinue()}>
        {busy ? "Working…" : scan.has_submit ? (stopBeforeSubmit ? "Fill the form" : "Fill and submit") : scan.has_next ? "Fill and continue" : "Fill the form"}</button></p>
    </section>}
  </AgentPage>;
}
