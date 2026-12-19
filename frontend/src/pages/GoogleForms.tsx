import { useRef, useState } from "react";
import { usePersisted } from "../persist";
import { api, Field, message, Planned } from "../api";
import { useApp } from "../context";
import { AgentPage } from "../components/PageHeader";
import { isEmpty, Value } from "../components/FieldEditor";
import FillReport, { bannerText, flat, Row, rowsFor } from "../components/FillReport";
import ResumeCard from "../components/ResumeCard";
import { remember } from "../memory";
import { extension } from "../extension";

type Question = Field & { section_index: number; manual: boolean; declaration: boolean };
type ReadValue = { id: string; value: Value };
type Report = { sections: number; rows: Row[]; stopped: string };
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
  const [report, setReport] = usePersisted<Report | null>("forms:report", null);
  const [saved, setSaved] = usePersisted("forms:saved", 0);
  const started = useRef(Date.now());
  const log = (step: string) => setActivity(old => [...old, `${step} · ${Math.round((Date.now() - started.current) / 1000)}s`]);
  const attachment = useRef<unknown>(null);
  /* The résumé file is only fetched when a section has a file-upload question. */
  const attachmentFor = async (questions: Question[]) => {
    if (!questions.some(q => q.type === "file") || !resume?.has_resume) return null;
    attachment.current ||= await api("/v1/resume/file-base64");
    return attachment.current;
  };
  const withAccount = (value: string) => (config?.mode === "google" && user?.email ? accountUrl(value, user.email) : value);
  const changed = (e: unknown) => /section changed/i.test(message(e));
  const mark = (rows: Row[], text: string) => extension("mark", { items: rows.filter(r => r.note).map(r => ({ id: r.id, note: r.note || "" })), text });

  /* The agent loop: for each section, plan answers, fill the real form, then click Next. It marks what needs you on the page
     and stops at the last section. It never submits: the person checks the form and clicks Submit. */
  async function autopilot(first: Scanned) {
    const rows: Row[] = [];
    let section = first, stopped = "", sections = 0;
    for (; sections < 50;) {
      sections++;
      log(`Section ${section.section_index + 1}: ${section.questions.length} questions`);
      const fields = section.questions.map(({ id, question, type, options, required }) => ({ id, question, type, options, required }));
      const plan = fields.length ? await api<{ answers: Planned[]; ai_error: string }>("/v1/autofill/plan", { method: "POST", json: { fields } }) : { answers: [], ai_error: "" };
      if (plan.ai_error) log(plan.ai_error);
      let byId = new Map(plan.answers.map(a => [a.id, a]));
      // Declarations ("I agree…") are never ticked for you, and manual questions stay in the tab.
      const answersFor = (sec: Scanned, planned: Map<string, Planned>) => sec.questions.filter(q => !q.manual && !q.declaration && !isEmpty(planned.get(q.id)?.value)).map(q => ({ id: q.id, value: planned.get(q.id)?.value }));
      let done;
      try {
        done = await extension("fill", { scan_token: section.scan_token, answers: answersFor(section, byId), attachment: await attachmentFor(section.questions) });
      } catch (e) {
        if (!changed(e)) throw e;
        // The form moved on while the AI was working (a late-loading option list, say). Read it again and match the answers by question text.
        log("The form changed while the AI was working; reading the section again");
        section = await extension("scan");
        const byQuestion = new Map(plan.answers.map(a => [a.question, a]));
        byId = new Map(section.questions.flatMap(q => (byQuestion.has(q.question) ? [[q.id, { ...byQuestion.get(q.question)!, id: q.id }] as [string, Planned]] : [])));
        done = await extension("fill", { scan_token: section.scan_token, answers: answersFor(section, byId), attachment: await attachmentFor(section.questions) });
      }
      if (done.problems?.length) log("Could not attach automatically: " + done.problems.join("; "));
      const shown = new Map((done.read_back as ReadValue[]).map(r => [r.id, flat(r.value)]));
      const here = rowsFor(section.questions, byId, shown);

      let next;
      try { next = await extension("advance"); }
      catch (e) {
        if (!changed(e)) throw e;
        log("The form changed before Next; reading the section again");
        section = await extension("scan");
        next = await extension("advance");
      }
      if (next.status === "needs_input") {
        const names: string[] = next.missing || [];
        for (const name of names) {   // questions Google itself says need an answer
          const q = section.questions.find(x => x.question === name);
          if (!q) continue;
          const row = here.find(r => r.id === q.id);
          if (row) { if (!row.left) Object.assign(row, { left: true, note: "Google needs this answer" }); }
          else here.push({ id: q.id, question: q.question, type: q.type, value: "", status: "needs_you", left: true, note: "Google needs this answer" });
        }
        rows.push(...here);
        await mark(here, "Google will not move on until the marked items are answered. Fill them, click Next, then use Continue from this page in ApplyPilot.");
        stopped = `Section ${section.section_index + 1} needs you${names.length ? `: ${names.join("; ")}` : ""}. Fill the marked items in the tab, click Next, then use Continue from this page.`;
        log("Stopped: the form needs answers only you can give");
        break;
      }
      rows.push(...here);
      if (next.status === "final") {
        await mark(here, bannerText(rows, "Check every section (Back shows the earlier ones), then click Submit yourself."));
        log(`Reached the last section. ${rows.filter(r => !r.left).length} filled, ${rows.filter(r => r.left).length} need you. Check the form tab and click Submit yourself.`);
        break;
      }
      section = next.section;
    }
    if (sections >= 50) stopped = "Stopped after 50 sections. Finish the form in the tab.";
    setReport({ sections, rows, stopped });
  }

  async function run(task: () => Promise<void>) {
    setBusy(true); setError(""); setNote("");
    try { await task(); } catch (e) { setError(message(e)); } finally { setBusy(false); }
  }
  const start = () => run(async () => {
    started.current = Date.now(); setActivity([]); setReport(null); setSaved(0);
    const ping = await extension("ping");
    if ((ping.protocol || 0) < 13) throw Error(`Your ApplyPilot extension is outdated (version ${ping.version || "unknown"}, needs 1.5.1). In chrome://extensions click the reload icon on ApplyPilot, then refresh this page.`);
    const opened = await extension("open", { url: withAccount(url.trim()) });
    log("Opened the form in your signed-in browser");
    if (opened.needs_sign_in) { setNote("Sign in to Google in the form tab, return to the form, then select Continue from this page."); return; }
    await autopilot(await extension("scan"));
  });
  const resumeFromPage = () => run(async () => { started.current = Date.now(); setReport(null); setSaved(0); await autopilot(await extension("scan")); });
  const keepAnswers = () => run(async () => {
    if (!report) return;
    setSaved(await remember(report.rows.filter(r => ["paragraph", "text"].includes(r.type) && r.status === "ai" && r.value)
      .map(r => ({ question: r.question, answer: r.value, context: "Google Form", source: "forms" as const }))));
  });

  return <AgentPage id="forms" description="Paste a Google Form link. The agent opens it in your own browser session, fills every section from your résumé, marks anything that needs you, and stops at the last section. You check the form in the tab and click Submit yourself.">
    <section>
      <ResumeCard compact />
      <label htmlFor="form-url">Google Form link</label>
      <input id="form-url" type="url" value={url} onChange={e => setUrl(e.target.value)} placeholder="https://forms.gle/… or https://docs.google.com/forms/d/e/…/viewform" />
      {url.trim() && !isFormUrl(url) && <p className="notice">Paste the full responder link (it ends in /viewform, or starts with forms.gle).</p>}
      <p className="hint">Keep the form tab in front while the agent works. It never clicks Submit.</p>
      <p><button disabled={busy || !isFormUrl(url) || !resume?.has_resume} onClick={() => void start()}>{busy ? "Working…" : "Start agent"}</button>
        {" "}<button className="secondary" disabled={busy} onClick={() => void resumeFromPage()}>Continue from this page</button></p>
      {activity.length > 0 && <div className="agent-activity"><h3>Agent activity</h3><ol>{activity.map((a, i) => <li key={i}>{a}</li>)}</ol></div>}
      {note && <p className="notice" role="status">{note}</p>}
      {error && <p className="error" role="alert">{error}</p>}
    </section>
    {report && <FillReport title="Filled in the form tab" rows={report.rows} pages={report.sections} pageWord="section" stopped={report.stopped} busy={busy} saved={saved} onRemember={() => void keepAnswers()} />}
  </AgentPage>;
}
