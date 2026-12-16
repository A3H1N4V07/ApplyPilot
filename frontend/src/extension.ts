/* Talks to the ApplyPilot browser extension. Its bridge script announces the ID on this page. */
import { useEffect, useState } from "react";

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

/** true / false once checked, null while checking. */
export function useExtensionInstalled(): boolean | null {
  const [found, setFound] = useState<boolean | null>(null);
  useEffect(() => { waitForExtension(2000).then(id => setFound(Boolean(id))); }, []);
  return found;
}

export async function extension<T = any>(action: string, payload: Record<string, unknown> = {}): Promise<T> {
  const id = await waitForExtension();
  const runtime = (globalThis as unknown as { chrome?: { runtime?: Runtime } }).chrome?.runtime;
  if (!id || !runtime?.sendMessage) {
    throw Error("The ApplyPilot extension was not found. Install it (see Profile → Setup) and reload this page.");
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
