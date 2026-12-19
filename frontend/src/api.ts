/* Backend client. The session token travels in the Authorization header. */
export const API = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/$/, "");
const TOKEN_KEY = "applypilot-token";

export const session = {
  get: () => localStorage.getItem(TOKEN_KEY) || "",
  set: (token: string) => localStorage.setItem(TOKEN_KEY, token),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

function detail(body: unknown, status: number): string {
  const value = (body as { detail?: unknown })?.detail;
  if (typeof value === "string") return value;
  if (Array.isArray(value) && value[0]?.msg) return String(value[0].msg).replace(/^Value error, /, "");
  return `Request failed (HTTP ${status}).`;
}

export async function api<T = any>(path: string, options: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers = new Headers(options.headers);
  const token = session.get();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  let body = options.body;
  if (options.json !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(options.json);
  }
  let response: Response;
  try {
    response = await fetch(API + path, { ...options, headers, body });
  } catch {
    throw new ApiError("Cannot reach the ApplyPilot backend. Is it running?", 0);
  }
  const data = response.headers.get("content-type")?.includes("application/json") ? await response.json() : null;
  if (!response.ok) {
    if (response.status === 401 && path !== "/v1/auth/local") window.dispatchEvent(new Event("applypilot-signed-out"));
    throw new ApiError(detail(data, response.status), response.status);
  }
  return data as T;
}

export const message = (error: unknown) => (error instanceof Error ? error.message : "Something went wrong.");

export type Profile = Record<string, any>;
export type ResumeInfo = { has_resume: boolean; filename?: string; uploaded_at?: string; text?: string; profile?: Profile };
export type User = { name: string; email: string; editable_email: boolean };
export type AuthConfig = { mode: "local" | "google"; google_client_id: string; llm_configured: boolean; gmail_configured: boolean };
export type Template = { id: string; role: string; name: string; subject: string; body: string };
export type Field = { id: string; question: string; type: string; options: string[]; required: boolean };
export type Planned = { sensitive?: boolean; id: string; question: string; type: string; value: string | string[]; status: string; confidence?: string; source?: string; memory?: { question: string; context: string; how: string } };
