/* Browser session state lives only in MV3 session storage. */
const FORM = /^\/forms\/(?:u\/\d+\/)?d\/(?:e\/)?[A-Za-z0-9_-]+\/viewform\/?$/;
const ORIGINS = new Set(chrome.runtime.getManifest().externally_connectable.matches.map(pattern => new URL(pattern.replace(/\/\*$/, "")).origin));
const token = () => Array.from(crypto.getRandomValues(new Uint8Array(24)), n => n.toString(16).padStart(2, "0")).join("");
const state = async () => (await chrome.storage.session.get("formSession")).formSession || null;
const save = async value => chrome.storage.session.set({ formSession: value });
function validInput(value) {
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password && !url.port &&
      ((url.hostname === "docs.google.com" && FORM.test(url.pathname)) ||
       (url.hostname === "forms.gle" && /^\/[A-Za-z0-9_-]+\/?$/.test(url.pathname)));
  } catch { return false; }
}
/* Forms that need sign-in (file uploads, collected emails) move between sections through /formResponse. */
const RESPONSE = /^\/forms\/(?:u\/\d+\/)?d\/(?:e\/)?[A-Za-z0-9_-]+\/formResponse\/?$/;
function validForm(value) {
  try { const url = new URL(value); return url.protocol === "https:" && url.hostname === "docs.google.com" && (FORM.test(url.pathname) || RESPONSE.test(url.pathname)); }
  catch { return false; }
}
/* Resolves when the tab has finished loading. Listen first and check the status afterwards: checking first misses a tab that
   completes in between, and the call would then wait out the full timeout. */
function tabReady(id) {
  return new Promise((resolve, reject) => {
    let finished = false;
    const done = (fn, value) => { if (finished) return; finished = true; clearTimeout(timer); chrome.tabs.onUpdated.removeListener(listener); fn(value); };
    const timer = setTimeout(() => done(reject, Error("Form tab is still loading. Wait and scan again.")), 20000);
    const listener = (tabId, change, updated) => { if (tabId === id && change.status === "complete") done(resolve, updated); };
    chrome.tabs.onUpdated.addListener(listener);
    chrome.tabs.get(id).then(tab => { if (tab.status === "complete") done(resolve, tab); }, error => done(reject, error));
  });
}
/* Where a tab is, for error messages: host and path only, with long ids shortened and no query string. */
function where(value) {
  try { const url = new URL(value); return url.hostname + url.pathname.replace(/[A-Za-z0-9_-]{20,}/g, "…"); }
  catch { return "an unknown page"; }
}
async function formMessage(tabId, action, data = {}) {
  const tab = await chrome.tabs.get(tabId);
  if (!validForm(tab.url)) throw Error(`The selected tab is not on a Google Form (it is on ${where(tab.url)}). Finish sign-in and return to the form.`);
  const result = await chrome.tabs.sendMessage(tabId, { action, ...data });
  if (!result || result.error) throw Error(result?.error || "Reload the form tab and try again.");
  return result;
}
const PAGE_GONE = /message channel closed|receiving end does not exist|could not establish connection|frame with id|no tab with id/i;
/* Some forms reload the page on Next, which closes the message channel. Wait for the new page and scan it. */
async function advanceOrFollow(tabId, current) {
  try { return await formMessage(tabId, "advance", { snapshot: current }); }
  catch (error) {
    if (!PAGE_GONE.test(error.message || "")) throw error;
    let section, lastError = null;
    for (let attempt = 0; attempt < 40 && !section; attempt++) {
      await new Promise(resolve => setTimeout(resolve, 500));   // sign-in redirects and slow loads
      try { section = await formMessage(tabId, "scan", { section_index: current.section_index + 1 }); }
      catch (failure) { lastError = failure; }
    }
    if (!section) throw Error("The form page reloaded and could not be read: " + (lastError?.message || "no response") + " Select Continue scan.");
    const titles = items => items.map(q => q.question).join("|");
    if (titles(section.questions) === titles(current.questions)) return { status: "needs_input", missing: ["The form did not move to the next section. Check the form tab."] };
    return { status: "advanced", read_back: current.read_back || [], section };
  }
}
async function receipt(tabId) {
  for (let attempt = 0; attempt < 60; attempt++) {
    await new Promise(resolve => setTimeout(resolve, 250));
    const tab = await chrome.tabs.get(tabId);
    try {
      const url = new URL(tab.url);
      if (url.protocol === "https:" && url.hostname === "docs.google.com" && RESPONSE.test(url.pathname)) {
        // /formResponse is also used for ordinary sections of sign-in forms, so check the page has no questions left.
        const page = await chrome.tabs.sendMessage(tabId, { action: "state" }).catch(() => null);
        if (page && !page.questions && !page.next && !page.submit)
          return { status: "submitted", message: "Google opened the response page. Check the tab for confirmation." };
      }
    } catch { /* navigation in progress */ }
  }
  return { status: "uncertain", message: "Submission status is uncertain. Check the form tab before trying again." };
}
function canonical(session) {
  return JSON.stringify({
    form_url: session.formUrl,
    sections: session.sections.map(section => ({
      section_index: section.section_index,
      answers: section.read_back.map(item => ({ id: item.id, value: item.value }))
    }))
  });
}
async function digest(value) {
  const bytes = new TextEncoder().encode(value);
  const output = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(output), byte => byte.toString(16).padStart(2, "0")).join("");
}
function unresolved(sections, manualConfirmed = false) {
  const problems = [];
  for (const section of sections) for (const item of section.read_back) {
    const empty = Array.isArray(item.value) ? !item.value.length : !String(item.value || "").trim();
    if (item.required && empty && !(item.manual && manualConfirmed)) problems.push({ section_index: section.section_index, question: item.question, manual: item.manual, declaration: item.declaration });
  }
  return problems;
}
function sameRead(a, b) {
  return Array.isArray(a) && Array.isArray(b) && a.length === b.length &&
    a.every((item, index) => item.id === b[index].id && JSON.stringify(item.value) === JSON.stringify(b[index].value));
}
function sameQuestions(a, b) {
  return Array.isArray(a) && Array.isArray(b) && a.length === b.length &&
    a.every((q, index) => q.id === b[index].id && q.question === b[index].question && q.type === b[index].type);
}
async function handle(message) {
  const action = message?.action;
  if (action === "ping") return { status: "ready", protocol: 13, features: ["google_forms", "jobs"], version: chrome.runtime.getManifest().version };
  if (typeof action === "string" && action.startsWith("job_")) return handleJob(action, message);
  if (action === "open") {
    if (typeof message.url !== "string" || !validInput(message.url)) throw Error("Enter a direct Google Forms responder link.");
    const tabs = await chrome.tabs.query({ url: "https://docs.google.com/forms/*" });
    const existing = tabs.find(tab => tab.url === message.url);
    const tab = existing || await chrome.tabs.create({ url: message.url, active: true });
    if (existing) await chrome.tabs.update(existing.id, { active: true });
    await save({ tabId: tab.id, formUrl: null, sections: [], current: null });
    const loaded = await tabReady(tab.id);
    return { status: "opened", needs_sign_in: !validForm(loaded.url), form_url: validForm(loaded.url) ? loaded.url : null };
  }
  const session = await state();
  if (!session?.tabId) throw Error("Open a Google Form through ApplyPilot first.");
  if (action === "mark") {
    if (!Array.isArray(message.items) || message.items.length > 60) throw Error("Invalid marks.");
    const items = message.items.filter(item => item && typeof item.id === "string" && /^\d{1,3}:\d{1,3}$/.test(item.id) && typeof item.note === "string").map(item => ({ id: item.id, note: item.note.slice(0, 160) }));
    const tab = await chrome.tabs.get(session.tabId);
    await bringForward(tab);
    return formMessage(session.tabId, "mark", { items, text: typeof message.text === "string" ? message.text.slice(0, 400) : "" });
  }
  if (action === "scan") {
    const index = session.sections.length;
    const section = await formMessage(session.tabId, "scan", { section_index: index });
    const scanToken = token();
    await save({ ...session, formUrl: session.formUrl || section.form_url, current: { ...section, scanToken }, approval: null });
    return { ...section, scan_token: scanToken };
  }
  if (action === "fill") {
    if (!session.current || message.scan_token !== session.current.scanToken || !Array.isArray(message.answers)) throw Error("Scan the current section before filling.");
    const attachment = message.attachment;
    if (attachment && (typeof attachment.base64 !== "string" || attachment.base64.length > 2_800_000 || typeof attachment.name !== "string")) throw Error("Invalid résumé attachment.");
    const result = await formMessage(session.tabId, "fill", {
      snapshot: session.current, answers: message.answers, confirm_declarations: message.confirm_declarations === true, attachment
    });
    await save({ ...session, current: { ...session.current, read_back: result.read_back, declarations_confirmed: message.confirm_declarations === true }, approval: null });
    return { status: "filled", count: message.answers.length, read_back: result.read_back, has_next: result.has_next, has_submit: result.has_submit, problems: result.problems || [] };
  }
  if (action === "advance") {
    if (!session.current) throw Error("Scan the section first.");
    const result = await advanceOrFollow(session.tabId, session.current);
    if (result.status === "needs_input") return result;
    const completed = { section_index: session.current.section_index, questions: session.current.questions, read_back: result.read_back || session.current.read_back || [] };
    if (result.status === "final") {
      const sections = [...session.sections, completed];
      await save({ ...session, sections, current: null, final: true, approval: null });
      return { status: "final", sections, unresolved: unresolved(sections) };
    }
    const sections = [...session.sections, completed];
    const next = { ...result.section, scanToken: token() };
    await save({ ...session, sections, current: next, approval: null });
    return { status: "advanced", section: { ...next, scan_token: next.scanToken }, path: sections.map(s => s.section_index) };
  }
  if (action === "review") {
    if (!session.final || !session.sections.length) throw Error("Walk through every section before reviewing.");
    return { sections: session.sections, unresolved: unresolved(session.sections, session.manualConfirmed), form_url: session.formUrl };
  }
  if (action === "apply_review") {
    if (!session.final || !Array.isArray(message.answers)) throw Error("Finish the form walk before editing its review.");
    const expected = session.sections;
    let current = null;
    for (let index = expected.length - 2; index >= 0; index--) {
      const back = await formMessage(session.tabId, "back", { section_index: index });
      current = back.section;
      if (!sameQuestions(current.questions, expected[index].questions)) throw Error("A section changed. Start a fresh scan.");
    }
    if (!current) current = await formMessage(session.tabId, "scan", { section_index: 0 });
    const revised = [];
    for (let index = 0; index < expected.length; index++) {
      if (!sameQuestions(current.questions, expected[index].questions)) throw Error("The form branch changed. Start a fresh scan.");
      const answers = message.answers.filter(item => current.questions.some(q => q.id === item.id));
      const filled = await formMessage(session.tabId, "fill", { snapshot: current, answers, confirm_declarations: message.confirm_declarations === true });
      const next = await advanceOrFollow(session.tabId, current);
      if (next.status === "needs_input") {
        await save({ ...session, sections: revised, current: { ...current, read_back: filled.read_back, scanToken: token() }, final: false, approval: null });
        return { status: "needs_input", missing: next.missing, section: current };
      }
      revised.push({ section_index: index, questions: current.questions, read_back: next.read_back || filled.read_back });
      if (next.status === "final") break;
      current = next.section;
      if (index + 1 >= expected.length || !sameQuestions(current.questions, expected[index + 1].questions)) {
        await save({ ...session, sections: revised, current: { ...current, scanToken: token() }, final: false, approval: null });
        return { status: "branch_changed", section: current, path: revised.map(s => s.section_index) };
      }
    }
    const manualConfirmed = message.manual_confirmed === true;
    await save({ ...session, sections: revised, current: null, final: true, manualConfirmed, approval: null });
    return { status: "reviewed", sections: revised, unresolved: unresolved(revised, manualConfirmed) };
  }
  if (action === "prepare_submit") {
    if (!session.final || !session.sections.length) throw Error("Reach the final section before submitting.");
    if (unresolved(session.sections, session.manualConfirmed).length) throw Error("Resolve all required questions before submitting.");
    const last = session.sections[session.sections.length - 1];
    const current = await formMessage(session.tabId, "read", { snapshot: { questions: last.questions } });
    if (!sameRead(current.read_back, last.read_back)) throw Error("The form changed after review. Refresh the review before submitting.");
    const nonce = token(), expires = Date.now() + 10 * 60 * 1000;
    const hash = await digest(JSON.stringify({ canonical: canonical(session), nonce, expires }));
    await save({ ...session, approval: { hash, nonce, expires } });
    return { approval_hash: hash, expires };
  }
  if (action === "submit") {
    const approval = session.approval;
    if (!approval || message.approval_hash !== approval.hash || approval.expires < Date.now()) throw Error("Approval expired or changed. Review the form again.");
    const expected = await digest(JSON.stringify({ canonical: canonical(session), nonce: approval.nonce, expires: approval.expires }));
    if (expected !== approval.hash) throw Error("Reviewed answers changed. Review the form again.");
    const last = session.sections[session.sections.length - 1];
    const read = await formMessage(session.tabId, "read", { snapshot: { questions: last.questions } });
    if (!sameRead(read.read_back, last.read_back)) throw Error("Final answers changed. Review the form again.");
    await save({ ...session, approval: null }); // consumed before the click; never retry automatically
    await formMessage(session.tabId, "submit");
    return receipt(session.tabId);
  }
  if (action === "close") {
    await chrome.storage.session.remove("formSession");
    return { status: "closed", message: "Session cleared. The form tab remains open." };
  }
  throw Error("Unknown ApplyPilot extension action.");
}
let queue = Promise.resolve();
chrome.runtime.onMessageExternal.addListener((message, sender, respond) => {
  let origin;
  try { origin = new URL(sender.url).origin; } catch { origin = ""; }
  if (!ORIGINS.has(origin)) { respond({ error: "This website is not allowed to use ApplyPilot." }); return; }
  const task = queue.then(() => handle(message));
  queue = task.catch(() => {});
  task.then(respond, error => respond({ error: error.message || "Extension action failed." }));
  return true;
});

/* ---------- Job application pages (any HTTPS site, only the tab ApplyPilot opened) ---------- */
const jobState = async () => (await chrome.storage.session.get("jobSession")).jobSession || null;
const saveJob = async value => chrome.storage.session.set({ jobSession: value });
function validJobUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password && url.hostname.includes(".");
  } catch { return false; }
}
async function jobTab() {
  const session = await jobState();
  if (!session?.tabId) throw Error("Open the application through ApplyPilot first.");
  let tab;
  try { tab = await chrome.tabs.get(session.tabId); } catch { throw Error("The application tab was closed. Start again."); }
  if (!validJobUrl(tab.url)) throw Error("The application tab left the HTTPS site. Return to the form and scan again.");
  return { session, tab };
}
async function jobMessage(tabId, data) {
  await chrome.scripting.executeScript({ target: { tabId }, files: ["jobs.js"] });
  const result = await chrome.tabs.sendMessage(tabId, data);
  if (!result || result.error) throw Error(result?.error || "Reload the application tab and try again.");
  return result;
}
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
async function settle(tabId, seconds = 10) {
  for (let i = 0; i < seconds * 2; i++) {
    await wait(500);
    const tab = await chrome.tabs.get(tabId).catch(() => null);
    if (!tab) return null;
    if (tab.status === "complete" && i >= 2) return tab;
  }
  return chrome.tabs.get(tabId).catch(() => null);
}
/* Hidden tabs have throttled timers and paused animation, which can stop a page's menus from responding. */
async function bringForward(tab) {
  if (tab.active) { const win = await chrome.windows.get(tab.windowId).catch(() => null); if (!win || win.focused) return; }
  await chrome.tabs.update(tab.id, { active: true }).catch(() => {});
  await chrome.windows.update(tab.windowId, { focused: true }).catch(() => {});
  await wait(300);
}
async function handleJob(action, message) {
  if (action === "job_open") {
    if (typeof message.url !== "string" || !validJobUrl(message.url)) throw Error("Paste the full https:// application link.");
    const tab = await chrome.tabs.create({ url: message.url, active: true });
    await saveJob({ tabId: tab.id, url: message.url });
    const loaded = await tabReady(tab.id).catch(() => null);
    return { status: "opened", url: loaded?.url || message.url };
  }
  if (action === "job_close") {
    await chrome.storage.session.remove("jobSession");
    return { status: "closed" };
  }
  const { session, tab } = await jobTab();
  if (action === "job_scan") { await bringForward(tab); return jobMessage(tab.id, { jobs: "scan" }); }
  if (action === "job_fill") {
    await bringForward(tab);
    if (typeof message.scan_id !== "string" || !Array.isArray(message.answers)) throw Error("Scan the page before filling.");
    const attachment = message.attachment;
    if (attachment && (typeof attachment.base64 !== "string" || attachment.base64.length > 2_800_000 || typeof attachment.name !== "string")) throw Error("Invalid résumé attachment.");
    return jobMessage(tab.id, { jobs: "fill", scan_id: message.scan_id, answers: message.answers, attachment });
  }
  if (action === "job_snapshot") return jobMessage(tab.id, { jobs: "snapshot", target: typeof message.target === "string" ? message.target.slice(0, 20) : "" });
  if (action === "job_act") {
    if (!["click", "type", "press"].includes(message.kind) || typeof message.ref !== "string" || !/^e\d{1,3}$/.test(message.ref)) throw Error("Invalid page action.");
    return jobMessage(tab.id, { jobs: "act", kind: message.kind, ref: message.ref, text: typeof message.text === "string" ? message.text.slice(0, 200) : "", target: typeof message.target === "string" ? message.target.slice(0, 20) : "" });
  }
  if (action === "job_check") {
    if (typeof message.id !== "string" || typeof message.expected !== "string") throw Error("Invalid check.");
    return jobMessage(tab.id, { jobs: "check", id: message.id.slice(0, 20), expected: message.expected.slice(0, 500) });
  }
  if (action === "job_read") return jobMessage(tab.id, { jobs: "read" });
  if (action === "job_mark") {
    if (!Array.isArray(message.items) || message.items.length > 60) throw Error("Invalid marks.");
    const items = message.items.filter(item => item && typeof item.id === "string" && typeof item.note === "string").map(item => ({ id: item.id.slice(0, 20), note: item.note.slice(0, 160) }));
    await bringForward(tab);
    return jobMessage(tab.id, { jobs: "mark", items, text: typeof message.text === "string" ? message.text.slice(0, 400) : "" });
  }
  if (action === "job_next") {
    await jobMessage(tab.id, { jobs: "next" });
    await settle(tab.id, 6);
    return { status: "advanced" };
  }
  if (action === "job_submit") {
    const started = Date.now();
    const clicked = await jobMessage(tab.id, { jobs: "submit" });
    if (clicked.status !== "clicked") return clicked;
    const before = tab.url;
    for (let i = 0; i < 20; i++) {
      await wait(750);
      const now = await chrome.tabs.get(tab.id).catch(() => null);
      if (!now) return { status: "uncertain", message: "The tab closed after submitting. Check your email for a confirmation." };
      if (now.status !== "complete") continue;
      let status;
      try { status = await jobMessage(tab.id, { jobs: "status" }); } catch { continue; }
      if (status.done) return { status: "submitted", message: "The site confirmed your application.", url: status.url };
      if (status.captcha) return { status: "captcha", message: "The site is showing a CAPTCHA. Complete it in the tab, then click Submit there yourself." };
      if (status.invalid) return { status: "needs_input", message: "The site flagged fields it did not accept. Fix them in the tab and submit there." };
      if (now.url !== before && Date.now() - started > 3000) return { status: "submitted_unconfirmed", message: "The page changed after submitting. Check the tab for a confirmation.", url: now.url };
    }
    await saveJob({ ...session, submitted: true });
    return { status: "uncertain", message: "No confirmation appeared. Check the application tab before trying again." };
  }
  throw Error("Unknown job action.");
}
