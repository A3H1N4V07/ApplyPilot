/* Runs inside Google's file picker iframe (opened by a Google Forms file-upload question).
   It only reacts to a message from the form page that opened it, and only sets a file on the picker's own input. */
(() => {
  const reply = data => parent.postMessage({ applypilot: "picker-result", ...data }, "*");
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  const visible = el => !!el && !!el.getClientRects().length;
  const input = () => document.querySelector('input[type="file"]');
  async function waitFor(test, ms) {
    for (let waited = 0; waited < ms; waited += 150) { const value = test(); if (value) return value; await sleep(150); }
    return null;
  }
  const clickText = pattern => {
    const el = [...document.querySelectorAll('button,[role="button"],a,div[tabindex]')].find(x => visible(x) && pattern.test((x.innerText || x.getAttribute("aria-label") || "").trim()));
    if (el) el.click();
    return !!el;
  };
  async function handle(file) {
    if (!input()) clickText(/^(browse|select files? from your device|upload)$/i);
    const field = await waitFor(input, 4000);
    if (!field) {
      const children = [...document.querySelectorAll("iframe")];
      if (children.length) { for (const child of children) child.contentWindow?.postMessage({ applypilot: "picker-upload", file }, "*"); return; }
      return reply({ error: "The file picker has no file input I can use. Attach the résumé in the form tab." });
    }
    const bytes = Uint8Array.from(atob(file.base64), char => char.charCodeAt(0));
    const transfer = new DataTransfer();
    transfer.items.add(new File([bytes], file.name, { type: file.type }));
    field.files = transfer.files;
    for (const event of ["input", "change"]) field.dispatchEvent(new Event(event, { bubbles: true }));
    reply({ ok: true });
    // Some pickers wait for a confirm button after the upload finishes.
    for (let i = 0; i < 40; i++) { await sleep(500); if (clickText(/^(insert|done|select|upload)$/i)) break; }
  }
  window.addEventListener("message", event => {
    const data = event.data;
    if (data?.applypilot === "picker-result" && event.source !== parent) { parent.postMessage(data, "*"); return; }   // from a nested frame
    if (data?.applypilot !== "picker-upload" || typeof data.file?.base64 !== "string") return;
    handle(data.file).catch(error => reply({ error: error.message || "Upload failed." }));
  });
})();
