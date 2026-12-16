import { useEffect, useState } from "react";

type Question = { id: string; section_index: number; question: string; type: string; options: string[]; required: boolean; manual: boolean; declaration: boolean };
type ReadValue = { id: string; section_index: number; question: string; type: string; required: boolean; manual: boolean; declaration: boolean; value: string | string[] };
type Section = { section_index: number; questions: Question[]; read_back: ReadValue[] };
type Scanned = { questions: Question[]; section_index: number; scan_token: string; has_next: boolean; has_submit: boolean };
type Suggestion = { id: string; question: string; value: string | string[]; status: string; confidence: number; evidence_ids: string[] };
type Props = { api: string; apiFetch: (url: string, options?: RequestInit) => Promise<Response>; resume: string; consent: boolean; onConsent: (value: boolean) => void };

function isResponderUrl(value: string) {
  try {
    const parsed = new URL(value.trim());
    if (parsed.protocol !== "https:" || parsed.username || parsed.password || parsed.port) return false;
    if (parsed.hostname === "forms.gle") return /^\/[A-Za-z0-9_-]+\/?$/.test(parsed.pathname);
    return parsed.hostname === "docs.google.com" && /^\/forms\/(?:u\/\d+\/)?d\/(?:e\/)?[A-Za-z0-9_-]+\/viewform\/?$/.test(parsed.pathname);
  } catch { return false; }
}

export function GoogleFormsWorkspace({ api, apiFetch, resume, consent, onConsent }: Props) {
  const [extensionId, setExtensionId] = useState(() => localStorage.getItem("applypilot-extension-id") || "");
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [activity, setActivity] = useState<string[]>([]);
  const [current, setCurrent] = useState<Scanned | null>(null);
  const [currentAnswers, setCurrentAnswers] = useState<Record<string, string | string[]>>({});
  const [sections, setSections] = useState<Section[]>([]);
  const [reviewValues, setReviewValues] = useState<Record<string, string | string[]>>({});
  const [metadata, setMetadata] = useState<Record<string, Suggestion>>({});
  const [missing, setMissing] = useState<string[]>([]);
  const [confirmDeclarations, setConfirmDeclarations] = useState(false);
  const [confirmManual, setConfirmManual] = useState(false);
  const [rememberEdits, setRememberEdits] = useState(false);
  const [complete, setComplete] = useState(false);
  const [savedResume, setSavedResume] = useState(false);
  const [checkingResume, setCheckingResume] = useState(true);

  useEffect(() => {
    let active = true;
    apiFetch(api + "/v1/candidate/status")
      .then(async response => {
        if (!response.ok) throw Error("Could not check your saved résumé.");
        return response.json();
      })
      .then(status => { if (active) setSavedResume(status.has_resume === true); })
      .catch(() => { if (active) setSavedResume(false); })
      .finally(() => { if (active) setCheckingResume(false); });
    return () => { active = false; };
  }, [api, apiFetch]);

  async function extension(action: string, payload: Record<string, unknown> = {}): Promise<any> {
    if (!/^[a-p]{32}$/.test(extensionId)) throw Error("Paste the 32-character extension ID from chrome://extensions.");
    const runtime = (globalThis as unknown as { chrome?: { runtime?: { sendMessage?: (id: string, data: unknown, cb: (result: any) => void) => void; lastError?: { message: string } } } }).chrome?.runtime;
    if (!runtime?.sendMessage) throw Error("Open ApplyPilot in Chrome or Edge with the extension installed.");
    return new Promise((resolve, reject) => runtime.sendMessage!(extensionId, { action, ...payload }, result => {
      if (runtime.lastError) reject(Error("Cannot reach the extension. Check its ID and reload ApplyPilot."));
      else if (result?.error) reject(Error(action === "ping" ? "The installed extension did not pass the version check. Reload ApplyPilot Google Forms in chrome://extensions, then refresh this page." : result.error));
      else if (!result) reject(Error("The extension did not respond."));
      else resolve(result);
    }));
  }
  async function backend(path: string, data: unknown): Promise<any> {
    const response = await apiFetch(api + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
    const body = await response.json();
    if (!response.ok) throw Error(typeof body.detail === "string" ? body.detail : "The backend could not resolve this section.");
    return body;
  }
  function answersFor(questions: Question[], values: Record<string, string | string[]>, declarations = false) {
    return questions.flatMap(q => {
      if (q.manual || (q.declaration && !declarations)) return [];
      const value = q.declaration ? q.options : values[q.id];
      if (value === undefined || (typeof value === "string" && !value.trim()) || (Array.isArray(value) && !value.length && q.type !== "checkbox")) return [];
      return [{ id: q.id, value }];
    });
  }
  async function processSection(first: Scanned) {
    let section = first;
    for (let count = 0; count < 50; count++) {
      if (!Number.isInteger(section.section_index) || !Array.isArray(section.questions) ||
          section.questions.some(q => !Number.isInteger(q.section_index) || typeof q.id !== "string" || !q.type)) {
        throw Error("The installed extension returned an outdated form scan. Reload ApplyPilot Google Forms in chrome://extensions, then refresh this page.");
      }
      setActivity(old => [...old, `Section ${section.section_index + 1}: ${section.questions.length} questions scanned`]);
      const resolved = section.questions.length ? await backend("/v1/form-agent/resolve", { questions: section.questions, consent_to_cloud: consent }) : { answers: [] };
      const suggestions: Suggestion[] = resolved.answers || [];
      const values = Object.fromEntries(suggestions.map(item => [item.id, item.value]));
      setMetadata(old => ({ ...old, ...Object.fromEntries(suggestions.map(item => [item.id, item])) }));
      await extension("fill", { scan_token: section.scan_token, answers: answersFor(section.questions, values) });
      const next = await extension("advance");
      if (next.status === "needs_input") {
        setCurrent(section); setCurrentAnswers(values); setMissing(next.missing || []);
        setMessage("Complete the listed required fields, then continue. Manual fields stay in the Google Form tab.");
        return;
      }
      if (next.status === "final") {
        const all: Section[] = next.sections;
        setSections(all);
        setReviewValues(Object.fromEntries(all.flatMap(s => s.read_back.map(item => [item.id, item.value]))));
        setCurrent(null); setMissing([]); setComplete(true);
        setActivity(old => [...old, "Final section reached; waiting for review"]);
        setMessage("Review the values read back from the form. Edit any incorrect or missing answer before submitting.");
        return;
      }
      if (next.status !== "advanced" || !next.section) throw Error("The form did not advance as expected.");
      section = next.section;
    }
    throw Error("Stopped after 50 sections. Review the form manually.");
  }
  async function start() {
    setBusy(true); setMessage(""); setActivity([]); setCurrent(null); setSections([]); setComplete(false);
    try {
      if (!resume.trim() && !savedResume) throw Error("Upload a PDF or DOCX résumé on Profile & résumé first.");
      if (!consent) throw Error("Confirm AI consent before drafting answers from your résumé.");
      if (!isResponderUrl(url)) throw Error("Paste the complete Google Forms responder link, beginning with https://docs.google.com/forms/ or https://forms.gle/.");
      const connection = await extension("ping");
      if (connection.protocol !== 2) throw Error("Your ApplyPilot extension is outdated. Open chrome://extensions, reload ApplyPilot Google Forms, then refresh this page.");
      if (resume.trim()) await backend("/v1/candidate/ingest", { text: resume });
      setActivity(["Opening the form in your signed-in browser"]);
      const opened = await extension("open", { url: url.trim() });
      if (opened.needs_sign_in) { setMessage("Sign in in your normal browser, return to the form tab, then select Resume scan."); return; }
      const scanned = await extension("scan");
      await processSection(scanned);
    } catch (error) { setMessage(error instanceof Error ? error.message : "Could not start the form agent."); }
    finally { setBusy(false); }
  }
  async function resumeScan() {
    setBusy(true); setMessage("");
    try { await processSection(await extension("scan")); }
    catch (error) { setMessage(error instanceof Error ? error.message : "Could not scan the form."); }
    finally { setBusy(false); }
  }
  async function continueSection() {
    if (!current) return;
    setBusy(true); setMessage("");
    try {
      await extension("fill", { scan_token: current.scan_token, answers: answersFor(current.questions, currentAnswers, confirmDeclarations), confirm_declarations: confirmDeclarations });
      const result = await extension("advance");
      if (result.status === "needs_input") { setMissing(result.missing || []); setMessage("Google did not advance. Complete the required items in this section."); }
      else if (result.status === "final") {
        const all: Section[] = result.sections; setSections(all);
        setReviewValues(Object.fromEntries(all.flatMap(s => s.read_back.map(item => [item.id, item.value]))));
        setCurrent(null); setComplete(true); setMissing([]);
        setMessage("Review the full form before submitting.");
      } else if (result.status === "advanced") { setCurrent(null); setMissing([]); await processSection(result.section); }
    } catch (error) { setMessage(error instanceof Error ? error.message : "Could not continue the form."); }
    finally { setBusy(false); }
  }
  const allQuestions = sections.flatMap(section => section.questions);
  const hasResume = Boolean(resume.trim()) || savedResume;
  const urlInvalid = Boolean(url.trim()) && !isResponderUrl(url);
  const isEmpty = (value: string | string[] | undefined) => value === undefined || (Array.isArray(value) ? !value.length : !value.trim());
  const unresolved = allQuestions.filter(q => q.required && isEmpty(q.declaration && confirmDeclarations ? q.options : reviewValues[q.id]) && !(q.manual && confirmManual));
  async function submit() {
    if (!complete || unresolved.length) return;
    setBusy(true); setMessage("Writing reviewed edits back to the form…");
    try {
      const answers = answersFor(allQuestions, reviewValues, confirmDeclarations);
      const result = await extension("apply_review", { answers, confirm_declarations: confirmDeclarations, manual_confirmed: confirmManual });
      if (result.status === "branch_changed") {
        setComplete(false); setSections([]); setMessage("Your edit changed the form path. Reading the new section…");
        await processSection(await extension("scan"));
        return;
      }
      if (result.status === "needs_input") { setComplete(false); setMessage("Google found a missing required field. Complete it in the form tab, then resume the scan."); return; }
      if (result.unresolved?.length) { setSections(result.sections); setMessage("Some required fields are still unresolved. Review them before submitting."); return; }
      setSections(result.sections);
      const approval = await extension("prepare_submit");
      setMessage("Submitting the reviewed form…");
      const submitted = await extension("submit", { approval_hash: approval.approval_hash });
      setMessage(submitted.message || "Submission status is uncertain. Check the form tab.");
      setActivity(old => [...old, submitted.status === "submitted" ? "Google response page confirmed" : "Submission status uncertain"]);
      setComplete(false);
      if (rememberEdits) {
        const edits = allQuestions.filter(q => ["text", "paragraph"].includes(q.type) && typeof reviewValues[q.id] === "string" && reviewValues[q.id] !== metadata[q.id]?.value)
          .map(q => ({ question: q.question, answer: reviewValues[q.id] as string }));
        if (edits.length) {
          try { await backend("/v1/form-agent/remember", { answers: edits, consent: true }); }
          catch { setMessage((submitted.message || "Check the form tab.") + " Your edited answers could not be saved for reuse."); }
        }
      }
    } catch (error) { setMessage(error instanceof Error ? error.message : "Submission status is uncertain. Check the form tab."); }
    finally { setBusy(false); }
  }
  function editor(q: Question, value: string | string[] | undefined, update: (value: string | string[]) => void) {
    if (q.manual) return <strong>Manual: complete in the Google Form tab</strong>;
    if (q.declaration) return <span>Declaration: checked only after your confirmation below</span>;
    if (q.type === "date" || q.type === "time") return <input type={q.type} value={typeof value === "string" ? value : ""} onChange={event => update(event.target.value)} />;
    if (["radio", "dropdown", "scale"].includes(q.type)) return <select value={typeof value === "string" ? value : ""} onChange={event => update(event.target.value)}><option value="">Choose an option</option>{q.options.map(choice => <option key={choice} value={choice}>{choice}</option>)}</select>;
    if (q.type === "checkbox") return <fieldset>{q.options.map(choice => <label key={choice}><input type="checkbox" checked={Array.isArray(value) && value.includes(choice)} onChange={event => update(event.target.checked ? [...(Array.isArray(value) ? value : []), choice] : (Array.isArray(value) ? value : []).filter(x => x !== choice))}/>{choice}</label>)}</fieldset>;
    return <textarea rows={q.type === "paragraph" ? 4 : 2} value={typeof value === "string" ? value : ""} onChange={event => update(event.target.value)} />;
  }
  return <section>
    <h2>Google Forms agent</h2>
    <p>Uses your signed-in Chrome or Edge tab. The extension reads form fields; ApplyPilot sends only résumé evidence and narrative questions to Gemini when you consent.</p>
    <p>{hasResume ? "Résumé ready." : checkingResume ? "Checking your saved résumé…" : "Upload your résumé on Profile & résumé first."} <a href="#/profile">Manage résumé →</a></p>
    <label>Extension ID</label><input value={extensionId} onChange={event => { const id = event.target.value.trim(); setExtensionId(id); localStorage.setItem("applypilot-extension-id", id); }} placeholder="Copy from chrome://extensions" />
    <p>Install from the project’s extension folder using chrome://extensions → Developer mode → Load unpacked.</p>
    <label>Google Form URL</label><input type="url" value={url} onChange={event => setUrl(event.target.value)} placeholder="https://docs.google.com/forms/.../viewform" />
    {urlInvalid && <p role="alert">Paste the full responder URL from your browser address bar. A form ID alone cannot be opened.</p>}
    <label><input type="checkbox" checked={consent} onChange={event => onConsent(event.target.checked)} /> I agree to send relevant résumé evidence and narrative questions to the configured AI provider.</label>
    <p><button type="button" disabled={busy || !extensionId || !url || urlInvalid || !hasResume} onClick={() => void start()}>{busy ? "Working…" : "Start Agent"}</button>{" "}<button type="button" className="secondary" disabled={busy || !extensionId} onClick={() => void resumeScan()}>Resume scan</button></p>
    {!hasResume && !checkingResume && <p role="status">Start Agent needs a saved résumé. Use Manage résumé above to upload a PDF or DOCX.</p>}
    {!!activity.length && <div className="agent-activity"><h3>Agent activity</h3><ol>{activity.map((step, index) => <li key={index}>{step}</li>)}</ol></div>}
    {message && <p role="status">{message}</p>}
    {current && <div><h3>Section {current.section_index + 1}: needs your input</h3>{missing.length > 0 && <p>Required: {missing.join("; ")}</p>}
      {current.questions.map(q => <div key={q.id}><label>{q.question}{q.required ? " *" : ""}</label>{editor(q, currentAnswers[q.id], value => setCurrentAnswers(old => ({ ...old, [q.id]: value })))}
        {metadata[q.id] && <small>{metadata[q.id].status} · confidence {Math.round(metadata[q.id].confidence * 100)}% · evidence {metadata[q.id].evidence_ids.join(", ") || "none"}</small>}</div>)}
      {current.questions.some(q => q.declaration) && <label><input type="checkbox" checked={confirmDeclarations} onChange={event => setConfirmDeclarations(event.target.checked)} /> I confirm these declarations</label>}
      <button type="button" disabled={busy} onClick={() => void continueSection()}>Fill and continue</button>
    </div>}
    {complete && <div><h3>Review the filled form</h3><p>These values were read back from the Google Form. Edits will be written to the form before submission.</p>
      {sections.map(section => <section key={section.section_index}><h4>Section {section.section_index + 1}</h4>{section.questions.map(q => <div key={q.id}><label>{q.question}{q.required ? " *" : ""}</label>{editor(q, reviewValues[q.id], value => setReviewValues(old => ({ ...old, [q.id]: value })))}
        {metadata[q.id] && <small>{metadata[q.id].status} · confidence {Math.round(metadata[q.id].confidence * 100)}% · evidence {metadata[q.id].evidence_ids.join(", ") || "none"}</small>}
        {isEmpty(reviewValues[q.id]) && !q.manual && !q.declaration && <small>Unknown: enter your answer</small>}</div>)}</section>)}
      {allQuestions.some(q => q.declaration) && <div><h4>Declarations</h4><ul>{allQuestions.filter(q => q.declaration).map(q => <li key={q.id}>{q.question}</li>)}</ul><label><input type="checkbox" checked={confirmDeclarations} onChange={event => setConfirmDeclarations(event.target.checked)} /> I confirm these declarations</label></div>}
      {allQuestions.some(q => q.manual && q.required) && <label><input type="checkbox" checked={confirmManual} onChange={event => setConfirmManual(event.target.checked)} /> I completed required manual fields in the Google Form tab</label>}
      <label><input type="checkbox" checked={rememberEdits} onChange={event => setRememberEdits(event.target.checked)} /> Remember my edited narrative answers for future forms</label>
      {unresolved.length > 0 && <p role="alert">Required items unresolved: {unresolved.map(q => q.question).join("; ")}</p>}
      <button type="button" disabled={busy || unresolved.length > 0} onClick={() => void submit()}>{busy ? "Working…" : "Submit reviewed form"}</button>
    </div>}
  </section>;
}
