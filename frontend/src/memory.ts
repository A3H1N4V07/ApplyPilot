import { api } from "./api";

export type Remembered = { question: string; answer: string; context?: string; source: "answers" | "jobs" | "forms" };

/* Prose, not a contact detail: several words, and not a link or an email address. */
export const isProse = (text: string) => text.trim().split(/\s+/).length >= 5 && !/:\/\/|@/.test(text);

/* Saves answers the candidate has just reviewed. Only text answers long enough to be reusable are sent; failures are silent
   because memory is a helper and must never block an application. */
export async function remember(items: Remembered[]): Promise<number> {
  const worth = items.filter(i => i.question.trim() && i.answer.trim().length >= 25 && isProse(i.answer)).slice(0, 30);
  if (!worth.length) return 0;
  try { return (await api<{ saved: number }>("/v1/memory", { method: "POST", json: { items: worth } })).saved; }
  catch { return 0; }
}
