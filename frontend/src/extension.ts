/* Talks to the ApplyPilot browser extension. Its bridge script announces the ID on this page. */
type Runtime = { sendMessage: (id: string, data: unknown, callback: (result: any) => void) => void; lastError?: { message: string } };

export function extensionId(): string {
  return document.documentElement.dataset.applypilotExtensionId || localStorage.getItem("applypilot-extension-id") || "";
}

export async function waitForExtension(ms = 1500): Promise<string> {
  for (let waited = 0; waited < ms; waited += 100) {
    if (extensionId()) return extensionId();
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  return extensionId();
}

export async function extension<T = any>(action: string, payload: Record<string, unknown> = {}): Promise<T> {
  const id = await waitForExtension();
  const runtime = (globalThis as unknown as { chrome?: { runtime?: Runtime } }).chrome?.runtime;
  if (!id || !runtime?.sendMessage) {
    throw Error("The ApplyPilot extension was not found. Install it (see Setup on the Profile page) and reload this page.");
  }
  return new Promise((resolve, reject) =>
    runtime.sendMessage(id, { action, ...payload }, result => {
      if (runtime.lastError) reject(Error("Cannot reach the extension. Reload it in chrome://extensions, then refresh this page."));
      else if (!result) reject(Error("The extension did not respond."));
      else if (result.error) reject(Error(result.error));
      else resolve(result as T);
    }),
  );
}
