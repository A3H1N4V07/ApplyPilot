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
function validForm(value) {
  try { const url = new URL(value); return url.protocol === "https:" && url.hostname === "docs.google.com" && FORM.test(url.pathname); }
  catch { return false; }
}
async function tabReady(id) {
  const tab = await chrome.tabs.get(id);
  if (tab.status === "complete") return tab;
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => { chrome.tabs.onUpdated.removeListener(listener); reject(Error("Form tab is still loading. Wait and scan again.")); }, 20000);
    const listener = (tabId, change, updated) => {
      if (tabId !== id || change.status !== "complete") return;
      clearTimeout(timer); chrome.tabs.onUpdated.removeListener(listener); resolve(updated);
    };
    chrome.tabs.onUpdated.addListener(listener);
  });
}
async function formMessage(tabId, action, data = {}) {
  const tab = await chrome.tabs.get(tabId);
  if (!validForm(tab.url)) throw Error("The selected tab is not on a Google Form. Finish sign-in and return to the form.");
  const result = await chrome.tabs.sendMessage(tabId, { action, ...data });
  if (!result || result.error) throw Error(result?.error || "Reload the form tab and try again.");
  return result;
}
async function receipt(tabId) {
  for (let attempt = 0; attempt < 20; attempt++) {
    await new Promise(resolve => setTimeout(resolve, 250));
    const tab = await chrome.tabs.get(tabId);
    try {
      const url = new URL(tab.url);
      if (url.protocol === "https:" && url.hostname === "docs.google.com" && /\/formResponse\/?$/.test(url.pathname))
        return { status: "submitted", message: "Google opened the response page. Check the tab for confirmation." };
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
  if (action === "ping") return { status: "ready", protocol: 2, version: chrome.runtime.getManifest().version };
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
  if (action === "scan") {
    const index = session.sections.length;
    const section = await formMessage(session.tabId, "scan", { section_index: index });
    const scanToken = token();
    await save({ ...session, formUrl: session.formUrl || section.form_url, current: { ...section, scanToken }, approval: null });
    return { ...section, scan_token: scanToken };
  }
  if (action === "fill") {
    if (!session.current || message.scan_token !== session.current.scanToken || !Array.isArray(message.answers)) throw Error("Scan the current section before filling.");
    const result = await formMessage(session.tabId, "fill", {
      snapshot: session.current, answers: message.answers, confirm_declarations: message.confirm_declarations === true
    });
    await save({ ...session, current: { ...session.current, read_back: result.read_back, declarations_confirmed: message.confirm_declarations === true }, approval: null });
    return { status: "filled", count: message.answers.length, read_back: result.read_back, has_next: result.has_next, has_submit: result.has_submit };
  }
  if (action === "advance") {
    if (!session.current) throw Error("Scan the section first.");
    const result = await formMessage(session.tabId, "advance", { snapshot: session.current });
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
      const next = await formMessage(session.tabId, "advance", { snapshot: current });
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
