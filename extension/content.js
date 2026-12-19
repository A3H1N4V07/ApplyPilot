/* Google Forms responder tab, with no access to Google credentials. */
const PATH = /^\/forms\/(?:u\/\d+\/)?d\/(?:e\/)?[A-Za-z0-9_-]+\/viewform\/?$/;
const LABELS = {
  next: ["next", "अगला", "siguiente", "suivant", "weiter"],
  back: ["back", "पीछे", "atrás", "retour", "zurück"],
  submit: ["submit", "जमा करें", "enviar", "soumettre", "absenden", "einreichen"]
};
const visible = el => !!el && !!el.getClientRects().length;
const norm = text => String(text || "").normalize("NFKC").trim().toLocaleLowerCase();
const RESPONSE = /^\/forms\/(?:u\/\d+\/)?d\/(?:e\/)?[A-Za-z0-9_-]+\/formResponse\/?$/;
const formPage = () => location.hostname === "docs.google.com" && (PATH.test(location.pathname) || RESPONSE.test(location.pathname));
const rows = () => [...document.querySelectorAll('[role="listitem"]')].filter(visible);
const heading = row => row.querySelector('[role="heading"], legend, label');
const title = row => (heading(row)?.innerText || "").trim().replace(/\s*\*\s*$/, "");
const find = (root, selector) => [...root.querySelectorAll(selector)].filter(visible);
const texts = row => find(row, 'input[type="text"],input[type="email"],input[type="url"],input[type="tel"],input:not([type]),textarea').filter(el => el.getAttribute("role") !== "combobox");
const option = el => (el?.getAttribute("aria-label") || el?.innerText || "").trim();
const nav = kind => find(document, 'button,[role="button"]').filter(el => LABELS[kind].some(label => norm(label) === norm(option(el))));
const signature = () => JSON.stringify([location.pathname, rows().map(title), document.querySelector('[role="progressbar"]')?.getAttribute("aria-valuenow") || ""]);
const declaration = /\b(i\s+(agree|confirm|declare|accept)|terms|declaration|consent|acknowledge)\b|सहमत|पुष्टि|घोषणा|acepto|confirmo|declaro|j'accepte|je confirme|ich stimme|ich bestätige/i;

const uploads = new Map();   // question -> uploaded file name, for read-back
const addFileButton = row => find(row, 'button,[role="button"]').find(el => /^(add file|upload file|choose file)$/i.test((el.innerText || option(el)).trim()));
const isFileRow = row => !!row.querySelector('input[type="file"]') || !!addFileButton(row);

function kindOf(row, question) {
  if (row.querySelector('[role="grid"],[role="row"]') || /\b(captcha|one.time password|\botp\b|sign.in|log.in)\b/i.test(question)) return { type: "manual", options: [] };
  if (isFileRow(row) || /\b(file upload|upload file|upload (?:your )?(?:resume|cv|r[eé]sum[eé])|attach (?:a )?file)\b/i.test(question)) return { type: "file", options: [] };
  if (find(row, 'input[type="date"]').length === 1) return { type: "date", options: [] };
  if (find(row, 'input[type="time"]').length === 1) return { type: "time", options: [] };
  const split = texts(row).map(el => norm(el.getAttribute("aria-label") || el.getAttribute("placeholder")));
  if (split.length === 3 && ["day", "month", "year"].every(part => split.some(label => label.includes(part)))) return { type: "date", options: [] };
  if (split.length === 2 && ["hour", "minute"].every(part => split.some(label => label.includes(part)))) return { type: "time", options: [] };
  const list = find(row, '[role="listbox"]');
  if (list.length === 1) {
    list[0].click();
    const options = find(document, '[role="option"]').map(option).filter(Boolean);
    list[0].dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    return options.length ? { type: "dropdown", options } : { type: "manual", options: [] };
  }
  const radio = find(row, '[role="radio"]'), check = find(row, '[role="checkbox"]'), text = texts(row);
  if (check.length === 1 && !radio.length && !text.length && declaration.test(question)) return { type: "declaration", options: [option(check[0]) || question] };
  if (radio.length && !check.length && !text.length) {
    const options = radio.map(option);
    return { type: options.length >= 2 && options.every(x => /^\d+$/.test(x)) ? "scale" : "radio", options };
  }
  if (check.length && !radio.length && !text.length) return { type: "checkbox", options: check.map(option) };
  if (text.length === 1 && !radio.length && !check.length) return { type: text[0].tagName === "TEXTAREA" ? "paragraph" : "text", options: [] };
  return { type: "manual", options: [] };
}

function scan(sectionIndex = 0) {
  if (!formPage()) throw Error("Open a Google Form responder page in this tab.");
  const questions = rows().map((row, index) => {
    const question = title(row);
    if (!question) return null;
    const kind = kindOf(row, question);
    const options = [...new Set(kind.options.filter(x => x && x.length <= 200))];
    const type = options.length !== kind.options.length || options.length > 50 ? "manual" : kind.type;
    return {
      id: sectionIndex + ":" + index, section_index: sectionIndex, question, type, options,
      required: !!row.querySelector('[required],[aria-required="true"]') || /\*\s*$/.test(heading(row)?.innerText || ""),
      manual: type === "manual", declaration: type === "declaration"
    };
  }).filter(Boolean);
  const hasNext = nav("next").length === 1;
  return { questions, section_index: sectionIndex, form_url: location.href, has_next: hasNext, has_submit: !hasNext && nav("submit").length === 1, signature: signature() };
}

function valueOf(row, type) {
  if (!row) return "";
  if (["text", "paragraph"].includes(type)) return texts(row)[0]?.value || "";
  if (type === "date") {
    const direct = find(row, 'input[type="date"]')[0];
    if (direct) return direct.value || "";
    const parts = texts(row);
    const part = name => parts.find(el => norm(el.getAttribute("aria-label") || el.getAttribute("placeholder")).includes(name))?.value || "";
    return part("year") && part("month") && part("day") ? `${part("year")}-${part("month").padStart(2,"0")}-${part("day").padStart(2,"0")}` : "";
  }
  if (type === "time") {
    const direct = find(row, 'input[type="time"]')[0];
    if (direct) return direct.value || "";
    const parts = texts(row);
    const part = name => parts.find(el => norm(el.getAttribute("aria-label") || el.getAttribute("placeholder")).includes(name))?.value || "";
    return part("hour") && part("minute") ? `${part("hour").padStart(2,"0")}:${part("minute").padStart(2,"0")}` : "";
  }
  if (["radio", "scale"].includes(type)) return option(find(row, '[role="radio"]').find(el => el.getAttribute("aria-checked") === "true"));
  if (["checkbox", "declaration"].includes(type)) return find(row, '[role="checkbox"]').filter(el => el.getAttribute("aria-checked") === "true").map(option);
  if (type === "dropdown") return option(find(row, '[role="listbox"]')[0]);
  if (type === "file") {
    const files = find(row, 'input[type="file"]')[0]?.files;
    if (files?.length) return [...files].map(file => file.name).join(", ");
    const name = uploads.get(title(row));
    return name && norm(row.innerText).includes(norm(name.replace(/\.[^.]+$/, "").slice(0, 12))) ? name : "";
  }
  if (type === "manual") {
    const files = find(row, 'input[type="file"]')[0]?.files;
    if (files?.length) return [...files].map(file => file.name).join(", ");
    if (find(row, '[role="grid"] [aria-checked="true"]').length) return "Completed in browser";
  }
  return "";
}
function readBack(snapshot) {
  const currentRows = rows();
  return snapshot.questions.map(q => ({
    id: q.id, section_index: q.section_index, question: q.question, type: q.type,
    required: q.required, manual: q.manual, declaration: q.declaration,
    value: valueOf(currentRows[Number(q.id.split(":")[1])], q.type)
  }));
}
/* The same questions of the same kind in the same order. Option lists, required flags and the progress bar can settle a moment
   after the page loads (or while the AI is working), so they are not compared: answers are still checked against the live page. */
function sameLayout(a, b) {
  return a.length === b.length && a.every((q, i) => q.question === b[i].question && q.type === b[i].type);
}
function setNative(field, value) {
  const proto = field instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value").set.call(field, value);
  for (const event of ["input", "change", "blur"]) field.dispatchEvent(new Event(event, { bubbles: true }));
}

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
async function waitFor(test, ms, step = 150) {
  for (let waited = 0; waited < ms; waited += step) { const value = test(); if (value) return value; await sleep(step); }
  return null;
}
/* Google Forms opens a picker iframe for file questions; picker.js inside it sets the file. */
async function attachFile(row, question, attachment) {
  const stem = attachment.name.replace(/\.[^.]+$/, "").slice(0, 12);
  const done = () => norm(row.innerText).includes(norm(stem));
  const direct = find(row, 'input[type="file"]')[0];
  if (direct) {
    const bytes = Uint8Array.from(atob(attachment.base64), char => char.charCodeAt(0));
    const transfer = new DataTransfer();
    transfer.items.add(new File([bytes], attachment.name, { type: attachment.type }));
    direct.files = transfer.files;
    for (const event of ["input", "change"]) direct.dispatchEvent(new Event(event, { bubbles: true }));
  } else {
    const button = addFileButton(row);
    if (!button) throw Error("The Add file button was not found.");
    button.click();
    const frame = await waitFor(() => [...document.querySelectorAll("iframe")].find(el => /picker/i.test((el.src || "") + " " + el.className) && visible(el)), 10000);
    if (!frame) throw Error("Google's file picker did not open. Attach the résumé in the form tab.");
    const where = (frame.src || "").replace(/[?#].*$/, "").slice(0, 90) || "(no src)";
    const result = await new Promise(resolve => {
      let acked = false;
      const finish = value => { clearTimeout(ackTimer); clearTimeout(timer); removeEventListener("message", listener); resolve(value); };
      const ackTimer = setTimeout(() => { if (!acked) finish({ error: "The picker never answered (picker frame: " + where + "). Attach the résumé in the form tab." }); }, 8000);
      const timer = setTimeout(() => finish({ error: "The file picker did not finish (picker frame: " + where + "). Attach the résumé in the form tab." }), 40000);
      const listener = event => {
        if (event.data?.applypilot === "picker-ack") acked = true;
        else if (event.data?.applypilot === "picker-result") finish(event.data);
      };
      addEventListener("message", listener);
      const post = () => frame.contentWindow?.postMessage({ applypilot: "picker-upload", file: attachment }, "*");
      post(); setTimeout(post, 1500);   // the picker may still be loading
    });
    if (result.error) throw Error(result.error);
  }
  if (!(await waitFor(done, 40000, 300))) throw Error("Google did not show the uploaded file. Attach the résumé in the form tab.");
  uploads.set(question, attachment.name);
}
async function fill(snapshot, answers, confirmDeclarations = false, attachment = null) {
  const current = scan(snapshot.section_index);
  if (!sameLayout(current.questions, snapshot.questions)) throw Error("The section changed. Scan it again.");
  if (!Array.isArray(answers)) throw Error("Invalid answers.");
  const byId = new Map(snapshot.questions.map(q => [q.id, q]));
  const tasks = [];
  const pending = [];
  for (const answer of answers) {
    const q = byId.get(answer.id);
    if (!q || q.manual || (q.declaration && !confirmDeclarations)) continue;
    const row = rows()[Number(q.id.split(":")[1])];
    if (q.type === "file") {
      if (answer.value === "__resume__" && attachment && !uploads.has(q.question)) pending.push({ row, question: q.question });
      continue;
    }
    if (["text", "paragraph", "date", "time"].includes(q.type)) {
      const field = q.type === "date" ? find(row, 'input[type="date"]')[0] : q.type === "time" ? find(row, 'input[type="time"]')[0] : texts(row)[0];
      if (typeof answer.value !== "string" || answer.value.length > 2000) throw Error("Invalid answer for " + q.question);
      if ((q.type === "date" || q.type === "time") && !field) {
        const names = q.type === "date" ? ["year", "month", "day"] : ["hour", "minute"];
        const values = q.type === "date" ? /^(\d{4})-(\d{2})-(\d{2})$/.exec(answer.value) : /^(\d{2}):(\d{2})$/.exec(answer.value);
        if (!values) throw Error("Use ISO date or time for " + q.question);
        const controls = names.map(name => texts(row).find(el => norm(el.getAttribute("aria-label") || el.getAttribute("placeholder")).includes(name)));
        if (controls.some(el => !el)) throw Error("Date or time controls changed for " + q.question);
        tasks.push(() => controls.forEach((el, index) => setNative(el, values[index + 1])));
      } else {
        if (!field) throw Error("Field changed for " + q.question);
        tasks.push(() => setNative(field, answer.value));
      }
    } else if (["radio", "scale", "checkbox", "declaration"].includes(q.type)) {
      const selected = Array.isArray(answer.value) ? answer.value : [answer.value];
      if (selected.some(x => !q.options.includes(x)) || (["radio", "scale"].includes(q.type) && selected.length !== 1)) throw Error("Invalid option for " + q.question);
      const selector = ["radio", "scale"].includes(q.type) ? '[role="radio"]' : '[role="checkbox"]';
      const controls = find(row, selector);
      tasks.push(() => { for (const control of controls) if ((control.getAttribute("aria-checked") === "true") !== selected.includes(option(control))) control.click(); });
    } else if (q.type === "dropdown") {
      if (!q.options.includes(answer.value)) throw Error("Invalid option for " + q.question);
      tasks.push(() => {
        find(row, '[role="listbox"]')[0].click();
        const matches = find(document, '[role="option"]').filter(el => option(el) === answer.value);
        if (matches.length !== 1) throw Error("Dropdown changed for " + q.question);
        matches[0].click();
      });
    }
  }
  for (const task of tasks) task();
  const problems = [];
  for (const item of pending) {
    try { await attachFile(item.row, item.question, attachment); }
    catch (error) { problems.push(item.question + ": " + (error.message || "upload failed")); }
  }
  return { read_back: readBack(snapshot), has_next: current.has_next, has_submit: current.has_submit, problems };
}
function missing(snapshot) {
  const empty = readBack(snapshot).filter(q => q.required && !q.manual && (Array.isArray(q.value) ? !q.value.length : !String(q.value).trim())).map(q => q.question);
  const flagged = row => !!row.querySelector('[aria-invalid="true"]') || [...row.querySelectorAll('[role="alert"]')].some(el => visible(el) && el.innerText.trim());
  const invalid = rows().filter(flagged).map(title).filter(Boolean);
  return [...new Set([...empty, ...invalid])];
}
async function changed(before, timeoutMs = 12000) {
  return new Promise(resolve => {
    let done = false;
    let stable = null;
    const finish = value => { if (done) return; done = true; observer.disconnect(); clearTimeout(timer); clearTimeout(stable); resolve(value); };
    const check = () => {
      clearTimeout(stable);
      if (signature() === before || (!rows().length && !nav("next").length && !nav("submit").length)) return;
      const candidate = signature();
      stable = setTimeout(() => { if (signature() === candidate) finish(true); }, 200);
    };
    const observer = new MutationObserver(check);
    const timer = setTimeout(() => finish(false), timeoutMs);
    observer.observe(document.documentElement, { childList: true, subtree: true, attributes: true, attributeFilter: ["aria-valuenow", "aria-invalid", "hidden"] });
    check();
  });
}
async function advance(snapshot) {
  if (!sameLayout(scan(snapshot.section_index).questions, snapshot.questions)) throw Error("The section changed. Scan it again.");
  const next = nav("next");
  if (next.length !== 1) return { status: "final", read_back: readBack(snapshot) };
  const absent = missing(snapshot);
  if (absent.length) return { status: "needs_input", missing: absent };
  const before = signature();
  const values = readBack(snapshot);
  next[0].click();
  if (!(await changed(before))) return { status: "needs_input", missing: missing(snapshot).length ? missing(snapshot) : ["The form did not advance. Review the visible section."] };
  return { status: "advanced", read_back: values, section: scan(snapshot.section_index + 1) };
}
async function goBack(sectionIndex) {
  const back = nav("back");
  if (back.length !== 1) throw Error("Back button is missing or ambiguous.");
  const before = signature();
  back[0].click();
  if (!(await changed(before))) throw Error("The form did not return to the previous section.");
  return { section: scan(sectionIndex) };
}

/* Marks the questions that need the person, and shows a small banner. The agent never clicks Submit. */
function clearMarks() {
  document.querySelectorAll("[data-applypilot-mark]").forEach(node => {
    node.style.outline = node.dataset.applypilotOutline || "";
    node.style.outlineOffset = "";
    node.removeAttribute("title");
    delete node.dataset.applypilotMark;
    delete node.dataset.applypilotOutline;
  });
  document.getElementById("applypilot-banner")?.remove();
}
function mark(items, text) {
  clearMarks();
  const list = rows();
  let first = null, marked = 0;
  for (const { id, note } of items) {
    const row = list[Number(String(id).split(":")[1])];   // ids are "section:row"; only the visible section can be marked
    if (!row) continue;
    row.dataset.applypilotOutline = row.style.outline || "";
    row.dataset.applypilotMark = "1";
    row.style.outline = "3px solid #f5a524";
    row.style.outlineOffset = "2px";
    row.title = note;
    first = first || row;
    marked++;
  }
  const banner = document.createElement("div");
  banner.id = "applypilot-banner";
  banner.setAttribute("role", "status");
  banner.style.cssText = "position:fixed;top:12px;right:12px;z-index:2147483647;max-width:340px;padding:12px 14px;border-radius:10px;" +
    "background:#14201c;color:#e8f5ef;border:1px solid #4fd1a5;font:14px/1.4 system-ui,sans-serif;box-shadow:0 6px 24px rgba(0,0,0,.35)";
  const heading = document.createElement("strong");
  heading.textContent = "ApplyPilot";
  const body = document.createElement("div");
  body.textContent = text;
  body.style.marginTop = "4px";
  const close = document.createElement("button");
  close.type = "button";
  close.textContent = "×";
  close.setAttribute("aria-label", "Dismiss");
  close.style.cssText = "position:absolute;top:4px;right:8px;background:none;border:0;color:inherit;font-size:18px;cursor:pointer";
  close.onclick = () => banner.remove();
  banner.append(heading, body, close);
  document.body.append(banner);
  first?.scrollIntoView?.({ block: "center", behavior: "smooth" });
  return { marked };
}
function submit() {
  if (nav("next").length || nav("submit").length !== 1) throw Error("Final Submit button is missing or ambiguous.");
  const button = nav("submit")[0];
  setTimeout(() => button.click(), 0);
  return { status: "clicked" };
}
chrome.runtime.onMessage.addListener((message, _sender, respond) => {
  (async () => {
    if (message?.action === "state") return { questions: rows().length, next: nav("next").length, submit: nav("submit").length };
    if (message?.action === "scan") return scan(message.section_index || 0);
    if (message?.action === "fill") return fill(message.snapshot, message.answers, Boolean(message.confirm_declarations), message.attachment || null);
    if (message?.action === "read") return { read_back: readBack(message.snapshot) };
    if (message?.action === "advance") return advance(message.snapshot);
    if (message?.action === "back") return goBack(message.section_index);
    if (message?.action === "submit") return submit();
    if (message?.action === "mark") return mark(message.items || [], String(message.text || ""));
    throw Error("Unknown form action.");
  })().then(respond, error => respond({ error: error.message || "Form action failed." }));
  return true;
});
