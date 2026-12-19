/* Job application pages: scan visible form fields, fill reviewed values, click submit.
   Injected only into the tab ApplyPilot opened. Never reads cookies or passwords. */
(() => {
  if (window.__applyPilotJobs) return;
  window.__applyPilotJobs = true;

  const DECLARATION = /\b(i\s+(agree|confirm|declare|accept|certify|acknowledge|consent)|terms|privacy policy|consent|acknowledg)/i;
  const SUBMIT = /^(submit( your)?( application)?|apply( now)?|send( application)?|finish|complete application)$/i;
  const NEXT = /^(next|continue|save (and|&) continue|next step)$/i;
  const DONE = /thank(s| you)( for (applying|your application))?|application (has been |was )?(submitted|received)|we('ve| have) received your application|successfully (submitted|applied)/i;
  const clean = text => String(text || "").replace(/\s+/g, " ").trim();
  const visible = el => !!el && el.getClientRects().length > 0 && getComputedStyle(el).visibility !== "hidden";
  const stripMark = text => clean(text).replace(/\s*\*+\s*$/, "").replace(/\s*\(required\)\s*$/i, "");
  let current = { scanId: "", fields: new Map() };

  const norm = text => clean(text).toLowerCase();
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
  const optionNodes = () => [...document.querySelectorAll('[role="option"]')].filter(visible);
  const optionText = node => clean(node.innerText || node.textContent);
  /* Exact match first, then "starts with", then "contains". */
  function bestMatch(items, wanted, text = x => x) {
    const target = norm(wanted);
    if (!target) return null;
    return items.find(item => norm(text(item)) === target)
      || items.find(item => norm(text(item)).startsWith(target) || target.startsWith(norm(text(item))) && norm(text(item)))
      || items.find(item => norm(text(item)).includes(target)) || null;
  }
  const mouse = (el, types) => { for (const type of types) el.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, button: 0, view: window })); };
  /* Opens a custom dropdown (react-select, headless/ARIA listboxes, MUI) and returns its option elements.
     Tries a mouse click, then the keyboard, then the arrow icon, because libraries open on different events. */
  const CLICK = ["pointerdown", "mousedown", "pointerup", "mouseup", "click"];
  async function openMenu(el) {
    const before = new Set(optionNodes());
    el.scrollIntoView?.({ block: "center" });
    const control = el.closest('[class*="control"],[class*="Control"]') || el;
    const attempts = [
      () => { el.focus?.(); mouse(el, CLICK); },
      () => { el.focus?.(); for (const type of ["keydown", "keyup"]) el.dispatchEvent(new KeyboardEvent(type, { key: "ArrowDown", code: "ArrowDown", keyCode: 40, bubbles: true })); },
      () => mouse(control.querySelector('[class*="indicator"],[class*="Indicator"],svg') || control, CLICK),
    ];
    for (const attempt of attempts) {
      attempt();
      for (let wait = 0; wait < 5; wait++) {
        await pause(120);
        const found = optionNodes().filter(node => !before.has(node));
        if (found.length) return found;
      }
    }
    // A menu that stayed open from the scan, but only if it sits next to this control.
    const owner = el.parentElement?.parentElement || el.parentElement;
    return [...before].filter(node => visible(node) && owner?.contains(node));
  }
  async function closeMenu(el, nodes = []) {
    el.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    el.blur?.();
    await pause(150);
    if (nodes.some(visible)) {
      await pause(250);
      if (nodes.some(visible)) { mouse(el, CLICK); await pause(150); }   // toggles that ignore Escape
    }
  }
  async function readOptions(el) {
    try {
      const nodes = await openMenu(el);
      const texts = [...new Set(nodes.map(optionText).filter(text => text && !/^(no options?|no results?|loading|type to search)/i.test(text)))];
      await closeMenu(el, nodes);
      return texts;
    } catch { return []; }
  }
  /* The box that shows what a custom dropdown currently holds. Libraries put their "select" class on the input itself,
     which holds no text, so start above it. The control (input plus chosen value) is the tightest container that shows the
     choice without pulling in the question label. */
  function controlBox(el) {
    const from = el.parentElement || el;
    return from.closest('[class*="control"],[class*="Control"]')
      || from.closest('[class*="select"],[class*="Select"],[class*="combobox"],[class*="dropdown"],[class*="field"],[class*="question"]')
      || from.parentElement || from;
  }
  function shownText(el) {
    return norm((controlBox(el).innerText || "") + " " + (el.value || ""));
  }

  function textOf(el) {
    if (!el) return "";
    const copy = el.cloneNode(true);
    copy.querySelectorAll("input,select,textarea,button,script,style,[aria-hidden=true]").forEach(node => node.remove());
    return clean(copy.innerText || copy.textContent);
  }
  function labelFor(el) {
    if (el.id) {
      const label = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (label && textOf(label)) return textOf(label);
    }
    const wrapping = el.closest("label");
    if (wrapping && textOf(wrapping)) return textOf(wrapping);
    const by = el.getAttribute("aria-labelledby");
    if (by) {
      const text = clean(by.split(/\s+/).map(id => document.getElementById(id)?.innerText || "").join(" "));
      if (text) return text;
    }
    if (el.getAttribute("aria-label")) return clean(el.getAttribute("aria-label"));
    let node = el.parentElement;
    for (let depth = 0; node && depth < 4; depth++, node = node.parentElement) {
      const candidate = node.querySelector("label, legend, [class*=label], [class*=question], h3, h4");
      if (candidate && !candidate.contains(el) && textOf(candidate)) return textOf(candidate);
    }
    return clean(el.placeholder || el.name || el.id || "");
  }
  function groupQuestion(inputs) {
    const fieldset = inputs[0].closest("fieldset");
    if (fieldset?.querySelector("legend")) return textOf(fieldset.querySelector("legend"));
    const group = inputs[0].closest('[role="radiogroup"],[role="group"]');
    if (group?.getAttribute("aria-label")) return clean(group.getAttribute("aria-label"));
    if (group?.getAttribute("aria-labelledby")) return clean(document.getElementById(group.getAttribute("aria-labelledby"))?.innerText);
    let node = inputs[0].parentElement;
    for (let depth = 0; node && depth < 5; depth++, node = node.parentElement) {
      if (!inputs.every(input => node.contains(input))) continue;
      const candidate = [...node.querySelectorAll("label, legend, [class*=label], [class*=question], h3, h4, p")]
        .find(el => !inputs.some(input => el.contains(input) || (input.id && el.getAttribute("for") === input.id)) && textOf(el));
      if (candidate) return textOf(candidate);
    }
    return clean(inputs[0].name);
  }

  /* Upload widgets label their button "Attach"; the real question ("Resume/CV") sits in a nearby heading. */
  const GENERIC_BUTTON = /^(attach|upload|choose files?|browse|select files?|add file|dropbox|google drive|enter manually|or)$/i;
  function fileHeading(el) {
    let node = el.parentElement;
    for (let depth = 0; node && depth < 6; depth++, node = node.parentElement) {
      if (node.querySelectorAll("input, select, textarea").length > 3) break;   // too wide: would reach other fields
      const by = node.getAttribute?.("aria-labelledby");
      if (by) {
        const text = clean(by.split(/\s+/).map(id => document.getElementById(id)?.innerText || "").join(" "));
        if (text && !GENERIC_BUTTON.test(text)) return text;
      }
      for (const candidate of node.querySelectorAll('legend, h2, h3, h4, label, [class*="label"], [class*="title"], [id*="label"]')) {
        const text = textOf(candidate);
        if (text && text.length <= 80 && !GENERIC_BUTTON.test(text) && !candidate.contains(el)) return text;
      }
      /* No helpful markup or class names: use the closest visible text that comes right before the control. */
      let nearest = "";
      for (const candidate of node.querySelectorAll("*")) {
        if (candidate === el || candidate.contains(el) || !(candidate.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING)) continue;
        if (/^(script|style|button|input|select|textarea|svg|option)$/i.test(candidate.tagName)) continue;
        const own = clean([...candidate.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join(" "));
        if (own && own.length <= 80 && !GENERIC_BUTTON.test(own)) nearest = own;
      }
      if (nearest) return nearest;
    }
    return "";
  }
  /* A lone consent checkbox: show the statement around it, not just "Acknowledge/Confirm". */
  function consentContext(input, label) {
    let node = input.parentElement;
    for (let depth = 0; node && depth < 5; depth++, node = node.parentElement) {
      if (node.querySelectorAll("input, select, textarea").length > 1) break;
      const text = textOf(node);
      if (text && text.length > label.length + 15) return text.slice(0, 500);
    }
    return "";
  }
  function formRoot() {
    const forms = [...document.forms].filter(visible);
    const count = form => [...form.elements].filter(el => visible(el) && !["hidden", "submit", "button"].includes(el.type)).length;
    return forms.sort((a, b) => count(b) - count(a))[0] || document.body;
  }
  function buttons(root, pattern) {
    const all = [...root.querySelectorAll('button, input[type="submit"], [role="button"], a[role="button"]')].filter(visible);
    const scoped = all.filter(el => pattern.test(clean(el.innerText || el.value || el.getAttribute("aria-label"))));
    if (scoped.length || root === document.body) return scoped;
    return buttons(document.body, pattern);
  }
  function captcha() {
    return [...document.querySelectorAll('iframe[src*="recaptcha"],iframe[src*="hcaptcha"],iframe[src*="turnstile"],.g-recaptcha,.h-captcha,.cf-turnstile')].some(visible);
  }

  /* Menus that will not open usually mean the page's scripts are still starting. Wait and retry a few times, then stop
     trying (about 6 s at most) so a page that never responds does not cost 2 s per field. The page loop handles the rest. */
  async function comboReader(stats) {
    let alive = false, waits = 0;
    return async el => {
      if (!alive && waits >= 3) return [];
      stats.tried++;
      let options = await readOptions(el);
      while (!options.length && !alive && waits < 3) {
        await pause(1000 * ++waits);
        options = await readOptions(el);
      }
      if (options.length) { alive = true; stats.opened++; }
      return options;
    };
  }

  async function scan() {
    const root = formRoot();
    const started = Date.now();
    const stats = { tried: 0, opened: 0 };
    const readCombo = await comboReader(stats);
    const fields = new Map();
    const questions = [];
    let index = 0;
    const add = (entry, elements) => {
      const id = "f" + index++;
      fields.set(id, { ...entry, elements });
      questions.push({ id, question: entry.question.slice(0, 1000), type: entry.type, options: entry.options, required: entry.required });
    };
    const unopened = [];
    const seenGroups = new Set();
    for (const el of root.querySelectorAll('input, select, textarea, [role="combobox"], [aria-haspopup="listbox"]')) {
      if (!el.matches("input, select, textarea")) {   // a div or button that opens a custom dropdown
        const done = [...fields.values()].some(f => f.elements[0] === el || f.elements[0].contains?.(el) || el.contains(f.elements[0]));
        if (done || el.disabled || el.getAttribute("aria-disabled") === "true" || !visible(el) || el.querySelector('input[role="combobox"]')) continue;
        const question = stripMark(labelFor(el));
        if (!question || question.length > 300) continue;
        const options = await readCombo(el);
        if (options.length >= 1) add({ question, type: "dropdown", options, required: el.getAttribute("aria-required") === "true" || /\*\s*$/.test(labelFor(el)), custom: true }, [el]);
        continue;
      }
      if (el.disabled || el.readOnly || !["file"].includes(el.type) && !visible(el) && !(el.type === "radio" || el.type === "checkbox")) continue;
      const type = (el.getAttribute("type") || el.tagName).toLowerCase();
      if (["hidden", "submit", "button", "reset", "image", "password", "search"].includes(type)) continue;
      if (el.getAttribute("aria-hidden") === "true" || el.tabIndex < 0 && type !== "file" && !visible(el.closest("label"))) continue;
      const required = el.required || el.getAttribute("aria-required") === "true" || /\*\s*$/.test(labelFor(el));
      if (type === "radio" || type === "checkbox") {
        const name = el.name || el.id;
        if (seenGroups.has(type + name)) continue;
        seenGroups.add(type + name);
        const inputs = [...root.querySelectorAll(`input[type="${type}"]`)].filter(input => (input.name || input.id) === name && (visible(input) || visible(input.closest("label"))));
        if (!inputs.length) continue;
        const options = inputs.map(input => labelFor(input) || input.value);
        const groupRequired = inputs.some(input => input.required || input.getAttribute("aria-required") === "true");
        if (type === "checkbox" && inputs.length === 1) {
          const question = consentContext(inputs[0], options[0] || "") || options[0] || groupQuestion(inputs);
          add({ question: stripMark(question), type: DECLARATION.test(question) ? "declaration" : "checkbox", options: [stripMark(options[0] || "Yes")], required: groupRequired }, inputs);
        } else {
          const question = groupQuestion(inputs);
          add({ question: stripMark(question), type, options: options.map(stripMark), required: groupRequired || /\*\s*$/.test(question) }, inputs);
        }
        continue;
      }
      let question = stripMark(labelFor(el));
      if (type === "file" && (!question || GENERIC_BUTTON.test(question))) question = stripMark(fileHeading(el)) || question || "File upload";
      if (!question) continue;
      if (el.tagName === "SELECT") {
        const options = [...el.options].filter(option => option.value !== "" && !/^(select|choose|please select|--)/i.test(clean(option.text))).map(option => clean(option.text));
        add({ question, type: "dropdown", options, required }, [el]);
      } else if (el.tagName === "TEXTAREA") {
        add({ question, type: "paragraph", options: [], required }, [el]);
      } else if (type === "file") {
        add({ question, type: "file", options: [], required }, [el]);
      } else if (el.getAttribute("role") === "combobox") {
        const options = await readCombo(el);   // a short list becomes a real dropdown; long or search-as-you-type lists stay text
        if (options.length >= 1 && options.length <= 80) add({ question, type: "dropdown", options, required, custom: true }, [el]);
        else { if (!options.length) unopened.push(question.slice(0, 80)); add({ question, type: "text", options: [], required, combobox: true }, [el]); }
      } else {
        const kind = { email: "email", tel: "tel", url: "url", number: "number", date: "date", time: "time" }[type] || "text";
        add({ question, type: kind, options: [], required }, [el]);
      }
    }
    current = { scanId: crypto.randomUUID(), fields };
    const submit = buttons(root, SUBMIT).length > 0;
    return {
      scan_id: current.scanId, url: location.href, title: document.title.slice(0, 200), fields: questions,
      page_text: clean(document.body.innerText).slice(0, 15000),
      has_submit: submit, has_next: !submit && buttons(root, NEXT).length > 0, captcha: captcha(), unopened,
      diag: { tab: document.visibilityState, focused: document.hasFocus(), page: document.readyState, tried: stats.tried, opened: stats.opened, seconds: Math.round((Date.now() - started) / 100) / 10 }
    };
  }

  function setNative(el, value) {
    const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : el instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, value);
    for (const name of ["input", "change"]) el.dispatchEvent(new Event(name, { bubbles: true }));
    el.dispatchEvent(new Event("blur", { bubbles: true }));
  }
  function fileFrom(attachment) {
    const bytes = Uint8Array.from(atob(attachment.base64), char => char.charCodeAt(0));
    return new File([bytes], attachment.name, { type: attachment.type });
  }

  async function fill(scanId, answers, attachment) {
    if (scanId !== current.scanId) throw Error("The page changed since it was scanned. Scan again.");
    const problems = [];
    const failed = [];   // ids the fast path could not fill or confirm: candidates for the page loop
    // Upload first: many sites parse an uploaded résumé a moment later and rewrite the fields, which would wipe answers entered before it.
    const isFile = id => current.fields.get(id)?.type === "file";
    const ordered = [...answers.filter(a => isFile(a.id)), ...answers.filter(a => !isFile(a.id))];
    for (const { id, value } of ordered) {
      const field = current.fields.get(id);
      if (!field) continue;
      const [el] = field.elements;
      try {
        if (field.type === "file") {
          if (value !== "__resume__" || !attachment) continue;
          const transfer = new DataTransfer();
          transfer.items.add(fileFrom(attachment));
          el.files = transfer.files;
          el.dispatchEvent(new Event("input", { bubbles: true }));
          el.dispatchEvent(new Event("change", { bubbles: true }));
          await pause(3000);   // let the page finish its own résumé parsing
        } else if (field.type === "dropdown" && field.custom) {
          const nodes = await openMenu(el);
          const match = bestMatch(nodes, value, optionText);
          if (!match) { await closeMenu(el, nodes); throw Error("option not found"); }
          mouse(match, ["mousedown", "mouseup", "click"]);
          await pause(250);
          field.chosen = optionText(match);
        } else if (field.type === "dropdown") {
          const option = bestMatch([...el.options].filter(o => o.value !== ""), value, o => o.text);
          if (!option) throw Error("option not found");
          setNative(el, option.value);
        } else if (field.type === "radio") {
          const target = field.elements.find((input, i) => field.options[i].toLowerCase() === String(value).toLowerCase());
          if (!target) throw Error("option not found");
          if (!target.checked) target.click();
        } else if (field.type === "checkbox" || field.type === "declaration") {
          const wanted = (Array.isArray(value) ? value : [value]).map(v => String(v).toLowerCase());
          field.elements.forEach((input, i) => { if (input.checked !== wanted.includes(field.options[i].toLowerCase())) input.click(); });
        } else if (field.combobox) {
          el.focus();
          // Long lists (countries) are left as text at scan time. Some ignore typing, so pick from the open menu first and
          // type only when it has no match (search-as-you-type fields such as a city).
          let option = bestMatch(await openMenu(el), value, optionText);
          if (!option) {
            setNative(el, String(value));
            await pause(700);
            option = bestMatch(optionNodes(), value, optionText);
          }
          if (option) { mouse(option, ["mousedown", "mouseup", "click"]); field.chosen = optionText(option); }
          else el.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
          await pause(200);
        } else {
          setNative(el, String(value));
        }
        if ((field.custom || field.combobox) && value !== "__resume__" && !shows(el, field, norm(value))) failed.push(id);
      } catch {
        problems.push(field.question);
        failed.push(id);
      }
    }
    return { read_back: readBack(), problems, failed };
  }

  function valueOf(field) {
    const [el] = field.elements;
    if (field.type === "file") return el.files?.length ? [...el.files].map(f => f.name).join(", ") : "";
    if (field.custom || field.combobox) {
      if (field.chosen && shownText(el).includes(norm(field.chosen))) return field.chosen;
      return field.combobox ? el.value || "" : "";
    }
    if (field.type === "dropdown") return el.selectedIndex >= 0 && el.value !== "" ? clean(el.options[el.selectedIndex].text) : "";
    if (field.type === "radio") return field.options[field.elements.findIndex(input => input.checked)] || "";
    if (field.type === "checkbox" || field.type === "declaration") return field.options.filter((_, i) => field.elements[i].checked);
    return el.value || "";
  }
  function readBack() {
    return [...current.fields.entries()].map(([id, field]) => ({ id, question: field.question, type: field.type, required: field.required, value: valueOf(field) }));
  }
  function missing() {
    return readBack().filter(item => item.required && (Array.isArray(item.value) ? !item.value.length : !String(item.value).trim())).map(item => item.question);
  }

  function click(pattern) {
    const [button] = buttons(formRoot(), pattern);
    if (!button) throw Error("No button found on this page.");
    button.click();
  }

  /* ---- Generic page loop -------------------------------------------------------------------
     The fast path above handles fields it understands. For the rest, the app asks an AI what to do next
     and uses only these primitives: a compact view of the page, three safe actions, and a real check. */

  /* Marks the fields that need the person on the real page, and shows a small banner. The agent never clicks Submit. */
  const MARK_COLOUR = "#f5a524";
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
  function markBox(field) {
    const el = field.elements[0];
    if (field.type === "radio" || field.type === "checkbox" || field.type === "declaration") return el.closest("fieldset,[role=group],[role=radiogroup]") || el.closest("label") || el.parentElement;
    if (field.custom || field.combobox) return controlBox(el);
    if (!visible(el)) return el.closest("label,div") || el.parentElement;   // hidden file inputs: mark their button area
    return el;
  }
  function mark(items, text) {
    clearMarks();
    let first = null;
    for (const { id, note } of items) {
      const field = current.fields.get(id);
      const box = field && markBox(field);
      if (!box) continue;
      box.dataset.applypilotOutline = box.style.outline || "";
      box.dataset.applypilotMark = "1";
      box.style.outline = `3px solid ${MARK_COLOUR}`;
      box.style.outlineOffset = "2px";
      box.title = note;
      first = first || box;
    }
    const banner = document.createElement("div");
    banner.id = "applypilot-banner";
    banner.setAttribute("role", "status");
    banner.style.cssText = "position:fixed;top:12px;right:12px;z-index:2147483647;max-width:340px;padding:12px 14px;border-radius:10px;" +
      "background:#14201c;color:#e8f5ef;border:1px solid #4fd1a5;font:14px/1.4 system-ui,sans-serif;box-shadow:0 6px 24px rgba(0,0,0,.35)";
    const title = document.createElement("strong");
    title.textContent = "ApplyPilot";
    const body = document.createElement("div");
    body.textContent = text;
    body.style.marginTop = "4px";
    const close = document.createElement("button");
    close.type = "button";
    close.textContent = "×";
    close.setAttribute("aria-label", "Dismiss");
    close.style.cssText = "position:absolute;top:4px;right:8px;background:none;border:0;color:inherit;font-size:18px;cursor:pointer";
    close.onclick = () => banner.remove();
    banner.append(title, body, close);
    document.body.append(banner);
    first?.scrollIntoView?.({ block: "center", behavior: "smooth" });
    return { marked: items.length };
  }

  const SNAP_SELECTOR = 'input, select, textarea, button, [role="combobox"], [role="listbox"], [role="option"], [role="menuitem"], [role="menuitemradio"], [role="menuitemcheckbox"], [role="radio"], [role="checkbox"], [role="switch"], [role="button"], [aria-haspopup]';
  const POPUP = /^(option|menuitem|menuitemradio|menuitemcheckbox)$/;
  const KEYS = { Enter: "Enter", ArrowDown: "ArrowDown", ArrowUp: "ArrowUp", Escape: "Escape", Tab: "Tab", Space: " " };
  let refs = new Map();
  const short = (text, n = 80) => clean(text).slice(0, n);
  function roleOf(el) {
    const role = el.getAttribute("role");
    if (role) return role;
    const tag = el.tagName.toLowerCase();
    if (tag === "button") return "button";
    if (tag === "select") return "select";
    if (tag === "textarea") return "textbox";
    const type = (el.getAttribute("type") || "text").toLowerCase();
    return ["file", "checkbox", "radio"].includes(type) ? type : "textbox";
  }
  function snapshot(targetId) {
    const fieldOf = new Map();
    for (const [id, field] of current.fields) for (const el of field.elements) fieldOf.set(el, id);
    refs = new Map();
    const elements = [];
    for (const el of document.querySelectorAll(SNAP_SELECTOR)) {
      if (elements.length >= 120) break;
      if (!visible(el) || el.type === "hidden" || el.type === "password") continue;
      const role = roleOf(el);
      const ref = "e" + elements.length;
      const popup = POPUP.test(role);
      const isInput = el.matches("input, textarea, select");
      const entry = { ref, role, name: short(popup || role === "button" ? el.innerText || el.getAttribute("aria-label") : labelFor(el)) };
      if (isInput && el.type !== "file" && el.type !== "checkbox" && el.type !== "radio") entry.value = short(el.tagName === "SELECT" ? el.options[el.selectedIndex]?.text || "" : el.value);
      if (el.getAttribute("aria-expanded")) entry.expanded = el.getAttribute("aria-expanded") === "true";
      if (el.checked !== undefined && (el.type === "checkbox" || el.type === "radio")) entry.checked = el.checked;
      if (el.disabled || el.getAttribute("aria-disabled") === "true") entry.disabled = true;
      if (popup) entry.popup = true;
      if (fieldOf.get(el) === targetId) entry.target = true;
      refs.set(ref, el);
      elements.push(entry);
    }
    return { elements };
  }
  function boxText(el) {
    return norm(controlBox(el).innerText || "");   // what the page shows, not what was typed into the box
  }
  /* Does the control show the wanted value? A picker may show only part of the clicked option (a dial code for "India +91"). */
  function shows(el, field, wanted) {
    const shown = boxText(el);
    if (shown.includes(wanted)) return true;
    const chosen = norm(field.chosen || "");
    return !!chosen && shown.length >= 2 && !/^select|^choose|^search/.test(shown) && (chosen.includes(shown) || shown.includes(chosen));
  }
  async function act(kind, ref, text, targetId) {
    const el = refs.get(ref);
    if (!el || !el.isConnected) throw Error("That element is gone. Read the page again.");
    const label = clean(el.innerText || el.value || el.getAttribute("aria-label"));
    if (el.type === "submit" || el.closest("a[href]") || SUBMIT.test(label) || NEXT.test(label)) throw Error("The page loop never submits, moves on or follows links.");
    el.scrollIntoView?.({ block: "center" });
    if (kind === "click") { el.focus?.(); mouse(el, CLICK); }
    else if (kind === "type") {
      if (!el.matches('input:not([type="file"]):not([type="password"]):not([type="checkbox"]):not([type="radio"]), textarea')) throw Error("Text can only be typed into a text box.");
      el.focus(); setNative(el, String(text ?? "").slice(0, 200));
    } else if (kind === "press") {
      const key = KEYS[text];
      if (!key) throw Error("That key is not allowed.");
      el.focus?.();
      for (const type of ["keydown", "keyup"]) el.dispatchEvent(new KeyboardEvent(type, { key, code: key === " " ? "Space" : key, bubbles: true }));
    } else throw Error("Unknown action.");
    await pause(450);
    return snapshot(targetId);
  }
  /* The only judge of success: does the page now show the wanted value for this field? */
  function check(id, expected) {
    const field = current.fields.get(id);
    if (!field) throw Error("Scan the page again.");
    const [el] = field.elements;
    const wanted = norm(expected);
    const plain = text => norm(text).replace(/[^\p{L}\p{N}]/gu, "");   // inputs that reformat ("98765 43210", "(987) 654-3210") still match
    const have = String(valueOf(field));
    const ok = field.custom || field.combobox ? shows(el, field, wanted) : norm(have).includes(wanted) || (!!plain(wanted) && plain(have).includes(plain(wanted)));
    if (ok && (field.custom || field.combobox)) field.chosen = clean(expected);
    return { ok, shown: short(field.custom || field.combobox ? boxText(el) : String(valueOf(field)), 120) };
  }

  chrome.runtime.onMessage.addListener((message, _sender, respond) => {
    (async () => {
      if (message.jobs === "scan") return scan();
      if (message.jobs === "fill") return fill(message.scan_id, message.answers || [], message.attachment || null);
      if (message.jobs === "snapshot") return snapshot(message.target);
      if (message.jobs === "act") return act(message.kind, message.ref, message.text, message.target);
      if (message.jobs === "check") return check(message.id, message.expected);
      if (message.jobs === "read") return { read_back: readBack(), missing: missing(), captcha: captcha() };
      if (message.jobs === "mark") return mark(message.items || [], String(message.text || ""));
      if (message.jobs === "next") { click(NEXT); return { status: "clicked" }; }
      if (message.jobs === "submit") {
        const gaps = missing();
        if (gaps.length) return { status: "needs_input", missing: gaps };
        if (captcha()) return { status: "captcha" };
        click(SUBMIT);
        return { status: "clicked" };
      }
      if (message.jobs === "status") {
        const text = clean(document.body.innerText);
        return { done: DONE.test(text), captcha: captcha(), invalid: [...document.querySelectorAll('[aria-invalid="true"]')].filter(visible).length, url: location.href };
      }
      throw Error("Unknown job action.");
    })().then(respond, error => respond({ error: error.message || "Job page action failed." }));
    return true;
  });
})();
