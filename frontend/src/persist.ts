import { useEffect, useState } from "react";

/* Keeps a page's working state in sessionStorage, so a reload or a restored tab does not wipe a run in progress. */
const PREFIX = "applypilot-state:";

export function usePersisted<T>(key: string, initial: T) {
  const [value, setValue] = useState<T>(() => {
    try { const saved = sessionStorage.getItem(PREFIX + key); return saved ? (JSON.parse(saved) as T) : initial; }
    catch { return initial; }
  });
  useEffect(() => {
    try { sessionStorage.setItem(PREFIX + key, JSON.stringify(value)); } catch { /* storage full or unavailable */ }
  }, [key, value]);
  return [value, setValue] as const;
}

export const clearPersisted = () => {
  for (const key of Object.keys(sessionStorage)) if (key.startsWith(PREFIX)) sessionStorage.removeItem(key);
};

/* Lets one page pre-fill another page's persisted fields before navigating to it. */
export const setPersisted = (key: string, value: unknown) => {
  try { sessionStorage.setItem(PREFIX + key, JSON.stringify(value)); } catch { /* storage unavailable */ }
};
