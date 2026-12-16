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

  function scan() {
    const root = formRoot();
    const fields = new Map();
    const questions = [];
    let index = 0;
    const add = (entry, elements) => {
      const id = "f" + index++;
      fields.set(id, { ...entry, elements });
      questions.push({ id, question: entry.question.slice(0, 1000), type: entry.type, options: entry.options, required: entry.required });
    };
    const seenGroups = new Set();
    for (const el of root.querySelectorAll("input, select, textarea")) {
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
          const question = options[0] || groupQuestion(inputs);
          add({ question: stripMark(question), type: DECLARATION.test(question) ? "declaration" : "checkbox", options: [stripMark(options[0] || "Yes")], required: groupRequired }, inputs);
        } else {
          const question = groupQuestion(inputs);
          add({ question: stripMark(question), type, options: options.map(stripMark), required: groupRequired || /\*\s*$/.test(question) }, inputs);
        }
        continue;
      }
      const question = stripMark(labelFor(el));
      if (!question) continue;
      if (el.tagName === "SELECT") {
        const options = [...el.options].filter(option => option.value !== "" && !/^(select|choose|please select|--)/i.test(clean(option.text))).map(option => clean(option.text));
        add({ question, type: "dropdown", options, required }, [el]);
      } else if (el.tagName === "TEXTAREA") {
        add({ question, type: "paragraph", options: [], required }, [el]);
      } else if (type === "file") {
        add({ question, type: "file", options: [], required }, [el]);
      } else if (el.getAttribute("role") === "combobox") {
        add({ question, type: "text", options: [], required, combobox: true }, [el]);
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
      has_submit: submit, has_next: !submit && buttons(root, NEXT).length > 0, captcha: captcha()
    };
  }

  function setNative(el, value) {
    const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : el instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, value);
    for (const name of ["input", "change"]) el.dispatchEvent(new Event(name, { bubbles: true }));
    el.dispatchEvent(new Event("blur", { bubbles: true }));
  }
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
  function fileFrom(attachment) {
    const bytes = Uint8Array.from(atob(attachment.base64), char => char.charCodeAt(0));
    return new File([bytes], attachment.name, { type: attachment.type });
  }

  async function fill(scanId, answers, attachment) {
    if (scanId !== current.scanId) throw Error("The page changed since it was scanned. Scan again.");
    const problems = [];
    for (const { id, value } of answers) {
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
        } else if (field.type === "dropdown") {
          const option = [...el.options].find(o => clean(o.text).toLowerCase() === String(value).toLowerCase());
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
          setNative(el, String(value));
          await pause(500);
          const option = [...document.querySelectorAll('[role="option"]')].filter(visible)
            .find(o => clean(o.innerText).toLowerCase().includes(String(value).toLowerCase()));
          if (option) option.click();
          else el.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
        } else {
          setNative(el, String(value));
        }
      } catch {
        problems.push(field.question);
      }
    }
    return { read_back: readBack(), problems };
  }

  function valueOf(field) {
    const [el] = field.elements;
    if (field.type === "file") return el.files?.length ? [...el.files].map(f => f.name).join(", ") : "";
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

  chrome.runtime.onMessage.addListener((message, _sender, respond) => {
    (async () => {
      if (message.jobs === "scan") return scan();
      if (message.jobs === "fill") return fill(message.scan_id, message.answers || [], message.attachment || null);
      if (message.jobs === "read") return { read_back: readBack(), missing: missing(), captcha: captcha() };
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
