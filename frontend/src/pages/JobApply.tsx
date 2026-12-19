import { useRef, useState } from "react";
import { usePersisted } from "../persist";
import { api, Field, message, Planned } from "../api";
import { useApp } from "../context";
import { AgentPage } from "../components/PageHeader";
import FillReport, { bannerText, flat, Row, rowsFor } from "../components/FillReport";
import ResumeCard from "../components/ResumeCard";
import { extension } from "../extension";
import { LOOP_FIELDS, runPageLoop } from "../pageLoop";
import { remember } from "../memory";

type Scan = { scan_id: string; url: string; title: string; fields: Field[]; page_text: string; has_submit: boolean; has_next: boolean; captcha: boolean; unopened?: string[]; diag?: { tab: string; focused: boolean; page: string; tried: number; opened: number; seconds: number } };
type ReadBack = { id: string; value: string | string[] };
type Report = { title: string; pages: number; rows: Row[]; stopped: string };

const MAX_PAGES = 6;
const sleep = (ms: number) => new Promise(resolve => setTimeout(resolve, ms));

export default function JobApply() {
  const { resume } = useApp();
  const [url, setUrl] = usePersisted("jobs:url", "");
  const [activity, setActivity] = usePersisted<string[]>("jobs:activity", []);
  const [report, setReport] = usePersisted<Report | null>("jobs:report", null);
  const [saved, setSaved] = usePersisted("jobs:saved", 0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const started = useRef(Date.now());
  const log = (step: string) => setActivity(old => [...old, `${step} · ${Math.round((Date.now() - started.current) / 1000)}s`]);

  /* The agent loop: read the page, plan answers, fill the real page, mark what needs you, go to the next page.
     It never clicks Submit: the person reviews the real form and does that. */
  async function autopilot() {
    const rows: Row[] = [];
    let pages = 0, stopped = "", lastSignature = "", title = "";
    while (pages < MAX_PAGES) {
      const scanned = await extension<Scan>("job_scan");
      title = title || scanned.title || scanned.url;
      log(`Found ${scanned.fields.length} fields on “${scanned.title || scanned.url}”`);
      if (!scanned.fields.length) {
        if (!pages) throw Error("No form fields found. If the site shows an “Apply” button first, click it in the tab, then select Continue from this page.");
        break;
      }
      const signature = scanned.fields.map(f => f.question).join("|");
      if (signature === lastSignature) { stopped = "The site did not move to a new page. Fix the highlighted fields in the tab, then use Continue from this page."; break; }
      lastSignature = signature;
      pages++;
      if (scanned.unopened?.length) log(`Could not read the choices for ${scanned.unopened.length} dropdown(s): ${scanned.unopened.join("; ")}.${scanned.diag ? ` (Job tab ${scanned.diag.tab === "visible" ? "in front" : "in the background"}, page ${scanned.diag.page}, ${scanned.diag.opened} of ${scanned.diag.tried} menus opened, ${scanned.diag.seconds}s.)` : ""}`);
      if (scanned.captcha) log("This page shows a CAPTCHA. You will need to complete it in the tab.");

      const plan = await api<{ answers: Planned[]; ai_error: string }>("/v1/autofill/plan", { method: "POST", json: { fields: scanned.fields, page_text: scanned.page_text } });
      if (plan.ai_error) log(plan.ai_error);
      const byId = new Map(plan.answers.map(a => [a.id, a]));
      log(`Prepared answers: ${plan.answers.filter(a => a.status === "profile").length} from your profile, ${plan.answers.filter(a => a.status === "ai").length} AI drafts, ${plan.answers.filter(a => a.status === "needs_you").length} left for you`);

      const answers = plan.answers.filter(a => flat(a.value)).map(a => ({ id: a.id, value: a.value }));
      const attachment = answers.some(a => a.value === "__resume__") ? await api("/v1/resume/file-base64") : null;
      const filled = await extension<{ problems: string[]; failed: string[]; read_back: ReadBack[] }>("job_fill", { scan_id: scanned.scan_id, answers, attachment });
      log(`Filled ${answers.length} fields on the page` + (filled.problems.length ? `; could not fill: ${filled.problems.join(", ")}` : ""));

      /* Fields the quick fill could not confirm go to the page loop, which looks at the page and works the control step by step. */
      const fixed = new Set<string>();
      const stubborn = (filled.failed || []).filter(id => flat(byId.get(id)?.value));
      for (const id of stubborn.slice(0, LOOP_FIELDS)) {
        const field = scanned.fields.find(f => f.id === id);
        if (!field) continue;
        const outcome = await runPageLoop(id, field.question, String(byId.get(id)?.value));
        if (outcome.fixed) fixed.add(id);
        log(outcome.fixed ? `Set “${field.question}” in ${outcome.moves} step(s)` : `Could not set “${field.question}” (${outcome.note})`);
      }

      /* Some sites rewrite fields a moment after the résumé upload or on later changes. Read the page again and put back anything that was wiped. */
      const planned = answers.filter(a => a.value !== "__resume__");
      let latest = filled.read_back;
      for (let round = 0; round < 2; round++) {
        await sleep(2500);
        latest = (await extension<{ read_back: ReadBack[] }>("job_read")).read_back;
        const now = new Map(latest.map(item => [item.id, flat(item.value)]));
        const wiped = planned.filter(a => !now.get(a.id));
        if (!wiped.length) break;
        log(`${wiped.length} answer(s) were cleared by the page; filling them again`);
        const again = await extension<{ failed: string[]; read_back: ReadBack[] }>("job_fill", { scan_id: scanned.scan_id, answers: wiped, attachment: null });
        latest = again.read_back;
        for (const id of (again.failed || []).slice(0, LOOP_FIELDS)) {
          const field = scanned.fields.find(f => f.id === id);
          if (field && (await runPageLoop(id, field.question, String(byId.get(id)?.value))).fixed) fixed.add(id);
        }
      }
      latest = (await extension<{ read_back: ReadBack[] }>("job_read")).read_back;
      const shown = new Map(latest.map(item => [item.id, flat(item.value)]));
      const pageRows = rowsFor(scanned.fields, byId, shown, fixed);
      rows.push(...pageRows);

      const needYou = pageRows.filter(r => r.left);
      await extension("job_mark", { items: pageRows.filter(r => r.note).map(r => ({ id: r.id, note: r.note || "" })), text: bannerText(pageRows, "Review the whole form, then click Submit yourself.") });
      log(needYou.length ? `${needYou.length} field(s) are marked in amber on the page for you` : "Everything on this page is filled");

      if (scanned.has_next && !scanned.has_submit) {
        if (needYou.some(r => r.type !== "declaration")) { stopped = "Next was not clicked because some required fields still need you. Fill the marked fields, then use Continue from this page."; break; }
        await extension("job_next");
        log("Moved to the next page");
        continue;
      }
      break;
    }
    if (pages >= MAX_PAGES && !stopped) stopped = `Stopped after ${MAX_PAGES} pages. Use Continue from this page if the form goes on.`;
    setReport({ title, pages, rows, stopped });
    const left = rows.filter(r => r.left).length;
    log(`Done. ${rows.length - left} filled, ${left} need you. Check the job tab and click Submit yourself.`);
  }

  async function run(task: () => Promise<void>) {
    setBusy(true); setError("");
    try { await task(); } catch (e) { setError(message(e)); } finally { setBusy(false); }
  }
  const start = () => run(async () => {
    started.current = Date.now(); setActivity([]); setReport(null); setSaved(0);
    if (!resume?.has_resume) throw Error("Upload your résumé first.");
    const ping = await extension("ping");
    if ((ping.protocol || 0) < 11) throw Error(`Your ApplyPilot extension is outdated (version ${ping.version || "unknown"}, needs 1.4.1). In chrome://extensions click the reload icon on ApplyPilot, then refresh this page.`);
    await extension("job_open", { url: url.trim() });
    log("Opened the application in a new tab");
    await autopilot();
  });
  const resumeFromPage = () => run(async () => { started.current = Date.now(); setReport(null); setSaved(0); await autopilot(); });
  const keepAnswers = () => run(async () => {
    if (!report) return;
    setSaved(await remember(report.rows.filter(r => ["paragraph", "text"].includes(r.type) && r.status === "ai" && r.value)
      .map(r => ({ question: r.question, answer: r.value, context: report.title.slice(0, 120), source: "jobs" as const }))));
  });

  return <AgentPage id="jobs" description="Paste an application link. The agent opens it in your browser, fills the real form from your résumé, marks anything that needs you, and stops. You check the form in the tab and click Submit yourself.">
    <section>
      <ResumeCard compact />
      <label htmlFor="job-url">Application link</label>
      <input id="job-url" type="url" value={url} onChange={e => setUrl(e.target.value)} placeholder="https://job-boards.greenhouse.io/company/jobs/123" />
      <p className="hint">Works best on Greenhouse, Lever, Ashby and similar forms. Keep the job tab in front while the agent works. It never clicks Submit. Sites that need an account or show a CAPTCHA will ask you to finish in the tab.</p>
      <p><button disabled={busy || !url.trim() || !resume?.has_resume} onClick={() => void start()}>{busy ? "Working…" : "Start agent"}</button>
        {" "}<button className="secondary" disabled={busy} onClick={() => void resumeFromPage()}>Continue from this page</button></p>
      {activity.length > 0 && <div className="agent-activity"><h3>Agent activity</h3><ol>{activity.map((a, i) => <li key={i}>{a}</li>)}</ol></div>}
      {error && <p className="error" role="alert">{error}</p>}
    </section>
    {report && <FillReport title="Filled in the job tab" rows={report.rows} pages={report.pages} pageWord="page" stopped={report.stopped} busy={busy} saved={saved} onRemember={() => void keepAnswers()} />}
  </AgentPage>;
}
