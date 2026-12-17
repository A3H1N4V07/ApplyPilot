import { useRef, useState } from "react";
import { usePersisted } from "../persist";
import { api, Field, message, Planned } from "../api";
import { useApp } from "../context";
import { AgentPage } from "../components/PageHeader";
import FieldEditor, { isEmpty, Meta, ReviewSummary, Value } from "../components/FieldEditor";
import ResumeCard from "../components/ResumeCard";
import { remember } from "../memory";
import { extension } from "../extension";

type Question = Field & { section_index: number; manual: boolean; declaration: boolean };
type ReadValue = { id: string; value: Value };
type Section = { section_index: number; questions: Question[]; read_back: ReadValue[] };
type Scanned = { questions: Question[]; section_index: number; scan_token: string };

function isFormUrl(value: string) {
  try {
    const url = new URL(value.trim());
    if (url.protocol !== "https:") return false;
    if (url.hostname === "forms.gle") return /^\/[A-Za-z0-9_-]+\/?$/.test(url.pathname);
    return url.hostname === "docs.google.com" && /^\/forms\/(?:u\/\d+\/)?d\/(?:e\/)?[A-Za-z0-9_-]+\/viewform\/?$/.test(url.pathname);
  } catch { return false; }
}

/* Opens the form as the signed-in Google account (docs.google.com links only; forms.gle links cannot carry it). */
function accountUrl(value: string, email: string) {
  try {
    const url = new URL(value);
    if (url.hostname === "docs.google.com" && email) url.searchParams.set("authuser", email);
    return url.toString();
  } catch { return value; }
}

export default function GoogleForms() {
  const { resume, config, user } = useApp();
  const [url, setUrl] = usePersisted("forms:url", "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = usePersisted("forms:note", "");
  const [activity, setActivity] = usePersisted<string[]>("forms:activity", []);
  const [stuck, setStuck] = usePersisted<{ section: Scanned; missing: string[] } | null>("forms:stuck", null);
  const [sections, setSections] = usePersisted<Section[]>("forms:sections", []);
  const [values, setValues] = usePersisted<Record<string, Value>>("forms:values", {});
  const [statuses, setStatuses] = usePersisted<Record<string, string>>("forms:statuses", {});
  const [metas, setMetas] = usePersisted<Record<string, Meta>>("forms:metas", {});
  const [keep, setKeep] = usePersisted("forms:remember", true);
  const [manualDone, setManualDone] = usePersisted("forms:manual", false);
  const started = useRef(Date.now());
  const log = (step: string) => setActivity(old => [...old, `${step} · ${Math.round((Date.now() - started.current) / 1000)}s`]);
  const attachment = useRef<unknown>(null);
  /* The résumé file is only fetched when a section has a file-upload question. */
  const attachmentFor = async (questions: Question[]) => {
    if (!questions.some(q => q.type === "file") || !resume?.has_resume) return null;
    attachment.current ||= await api("/v1/resume/file-base64");
    return attachment.current;
  };
  const filled = (result: { problems?: string[] }) => { if (result.problems?.length) log("Could not attach automatically: " + result.problems.join("; ")); };
  const withAccount = (value: string) => (config?.mode === "google" && user?.email ? accountUrl(value, user.email) : value);

  const answersFor = (questions: Question[], from: Record<string, Value>) => questions.flatMap(q =>
    q.manual || isEmpty(from[q.id]) ? [] : [{ id: q.id, value: from[q.id] }]);

  async function walk(first: Scanned) {
    let section = first;
    for (let count = 0; count < 50; count++) {
      log(`Section ${section.section_index + 1}: ${section.questions.length} questions`);
      const fields = section.questions.map(({ id, question, type, options, required }) => ({ id, question, type, options, required }));
      const plan = fields.length ? await api<{ answers: Planned[]; ai_error: string }>("/v1/autofill/plan", { method: "POST", json: { fields } }) : { answers: [], ai_error: "" };
      if (plan.ai_error) log(plan.ai_error);
      const planned = Object.fromEntries(plan.answers.map(a => [a.id, a.value]));
      setValues(old => ({ ...old, ...planned }));
      setStatuses(old => ({ ...old, ...Object.fromEntries(plan.answers.map(a => [a.id, a.status])) }));
      setMetas(old => ({ ...old, ...Object.fromEntries(plan.answers.map(a => [a.id, { confidence: a.confidence, source: a.source, memory: a.memory }])) }));
      const done = await extension("fill", { scan_token: section.scan_token, answers: answersFor(section.questions, planned).filter(a => !section.questions.find(q => q.id === a.id)?.declaration), attachment: await attachmentFor(section.questions) });
      filled(done);
      const next = await extension("advance");
      if (next.status === "needs_input") { setStuck({ section, missing: next.missing || [] }); return; }
      if (next.status === "final") {
        setSections(next.sections);
        setValues(old => ({ ...old, ...Object.fromEntries(next.sections.flatMap((s: Section) => s.read_back.map(r => [r.id, r.value]))) }));
        log("Reached the last section. Review and submit.");
        return;
      }
      section = next.section;
    }
    throw Error("Stopped after 50 sections. Finish the form in the tab.");
  }
  async function run(task: () => Promise<void>) {
    setBusy(true); setError(""); setNote("");
    try { await task(); } catch (e) { setError(message(e)); } finally { setBusy(false); }
  }
  const start = () => run(async () => {
    started.current = Date.now(); setActivity([]); setSections([]); setStuck(null); setValues({}); setStatuses({}); setMetas({});
    const ping = await extension("ping");
    if ((ping.protocol || 0) < 6) throw Error(`Your ApplyPilot extension is outdated (version ${ping.version || "unknown"}, needs 1.2.0). In chrome://extensions click the reload icon on ApplyPilot, then refresh this page.`);
    const opened = await extension("open", { url: withAccount(url.trim()) });
    log("Opened the form in your signed-in browser");
    if (opened.needs_sign_in) { setNote("Sign in to Google in the form tab, return to the form, then select Continue scan."); return; }
    await walk(await extension("scan"));
  });
  const rescan = () => run(async () => { setStuck(null); await walk(await extension("scan")); });
  const continueStuck = () => run(async () => {
    if (!stuck) return;
    const { section } = stuck;
    filled(await extension("fill", { scan_token: section.scan_token, answers: answersFor(section.questions, values), confirm_declarations: true, attachment: await attachmentFor(section.questions) }));
    const next = await extension("advance");
    if (next.status === "needs_input") { setStuck({ section, missing: next.missing || [] }); setNote("Google did not move on. Complete the required items."); return; }
    setStuck(null);
    if (next.status === "final") { setSections(next.sections); return; }
    await walk(next.section);
  });

  const all = sections.flatMap(s => s.questions);
  const unresolved = all.filter(q => q.required && isEmpty(values[q.id]) && !(q.manual && manualDone));
  const submit = () => run(async () => {
    const reviewed = await extension("apply_review", { answers: answersFor(all, values), confirm_declarations: true, manual_confirmed: manualDone });
    if (reviewed.status === "branch_changed") { setSections([]); log("Your edit changed which sections the form shows. Reading again…"); await walk(await extension("scan")); return; }
    if (reviewed.status === "needs_input" || reviewed.unresolved?.length) { setSections(reviewed.sections || sections); throw Error("Some required answers are still missing. Check the form tab."); }
    const approval = await extension("prepare_submit");
    const submitted = await extension("submit", { approval_hash: approval.approval_hash });
    log(submitted.status === "submitted" ? "Google confirmed the response." : "Submission status is uncertain.");
    setNote(submitted.message);
    if (submitted.status === "submitted") {
      if (keep) await remember(all.filter(q => ["paragraph", "text"].includes(q.type) && typeof values[q.id] === "string")
        .map(q => ({ question: q.question, answer: String(values[q.id]), context: "Google Form", source: "forms" as const })));
      setSections([]);
    }
  });

  const editor = (q: Question) => <FieldEditor key={q.id} field={q} value={values[q.id]} status={statuses[q.id]} meta={metas[q.id]} hasResume={!!resume?.has_resume}
    onChange={value => setValues(old => ({ ...old, [q.id]: value }))} />;

  return <AgentPage id="forms" description="Paste a Google Form link. The agent walks every section in your own browser session, fills answers from your résumé, and submits after one review.">
    <section>
      <ResumeCard compact />
      <label htmlFor="form-url">Google Form link</label>
      <input id="form-url" type="url" value={url} onChange={e => setUrl(e.target.value)} placeholder="https://forms.gle/… or https://docs.google.com/forms/d/e/…/viewform" />
      {url.trim() && !isFormUrl(url) && <p className="notice">Paste the full responder link (it ends in /viewform, or starts with forms.gle).</p>}
      <p><button disabled={busy || !isFormUrl(url) || !resume?.has_resume} onClick={() => void start()}>{busy ? "Working…" : "Start agent"}</button>
        {" "}<button className="secondary" disabled={busy} onClick={() => void rescan()}>Continue scan</button></p>
      {activity.length > 0 && <div className="agent-activity"><h3>Agent activity</h3><ol>{activity.map((a, i) => <li key={i}>{a}</li>)}</ol></div>}
      {note && <p className="notice" role="status">{note}</p>}
      {error && <p className="error" role="alert">{error}</p>}
    </section>

    {stuck && <section className="review">
      <h2>Section {stuck.section.section_index + 1} needs you</h2>
      {stuck.missing.length > 0 && <p className="notice">Google requires: {stuck.missing.join("; ")}</p>}
      {stuck.section.questions.map(editor)}
      <p><button disabled={busy} onClick={() => void continueStuck()}>Fill and continue</button></p>
    </section>}

    {sections.length > 0 && <section className="review">
      <h2>Review and submit</h2>
      <p>These are the values now in the form. Edit anything, then submit once.</p>
      <ReviewSummary statuses={statuses} metas={metas} />
      {sections.map(s => <div key={s.section_index}><h3>Section {s.section_index + 1}</h3>{s.questions.map(editor)}</div>)}
      {all.some(q => q.manual && q.required) && <label className="inline"><input type="checkbox" checked={manualDone} onChange={e => setManualDone(e.target.checked)} /> I completed the manual fields in the form tab</label>}
      <label className="inline"><input type="checkbox" checked={keep} onChange={e => setKeep(e.target.checked)} /> Remember my written answers so similar questions start from them next time</label>
      {unresolved.length > 0 && <p className="notice">Still required: {unresolved.map(q => q.question).join("; ")}</p>}
      <p><button disabled={busy || unresolved.length > 0} onClick={() => void submit()}>{busy ? "Submitting…" : "Submit form"}</button></p>
    </section>}
  </AgentPage>;
}
