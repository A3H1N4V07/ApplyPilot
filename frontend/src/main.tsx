import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";
import { GoogleFormsWorkspace } from "./GoogleForms";

type Answer = {
  question: string;
  answer: string;
  evidence: string[];
  needs_input: boolean;
  follow_up: string;
};
const hostedApi = import.meta.env.VITE_API_URL || "http://localhost:8000";
const setupUrl = import.meta.env.VITE_SETUP_URL || "";
const localMode = import.meta.env.VITE_HOSTED_MODE === "true" ? false : localStorage.getItem("applypilot-api-mode") === "local";
const api = localMode ? "http://127.0.0.1:8000" : hostedApi;
const hostedMode = import.meta.env.VITE_HOSTED_MODE === "true" && !localMode;
// Session token is scoped to this tab and sent only to our configured backend.
async function fetch(input: string, init?: RequestInit): Promise<Response> {
  const headers = new Headers(init?.headers);
  if (new URL(input, window.location.href).origin === new URL(api).origin) {
    const token = sessionStorage.getItem("applypilot-session");
    if (token) headers.set("Authorization", `Bearer ${token}`);
    if (init?.method && init.method !== "GET") headers.set("X-ApplyPilot-Local", "1");
  }
  const response = await window.fetch(input, {...init, headers});
  if (response.status === 401 && new URL(input, window.location.href).origin === new URL(api).origin && !input.includes("/v1/account/")) {
    window.dispatchEvent(new Event("applypilot-session-expired"));
  }
  return response;
}
type Account = {name:string; email:string};
function HostedGoogleSignIn() {
  const [message,setMessage]=useState("");
  const container=useRef<HTMLDivElement|null>(null);
  useEffect(()=>{
    const clientId=import.meta.env.VITE_GOOGLE_CLIENT_ID;
    if(!clientId){setMessage("Google client ID is not configured for the hosted site.");return}
    let live=true;
    const script=document.createElement("script");
    script.src="https://accounts.google.com/gsi/client";
    script.async=true;
    script.onload=()=>{
      const googleApi=(globalThis as unknown as {google?:{accounts?:{id?:{initialize:(config:unknown)=>void;renderButton:(element:HTMLElement,options:unknown)=>void}}}}).google;
      if(!live||!container.current||!googleApi?.accounts?.id){setMessage("Google sign-in did not load.");return}
      googleApi.accounts.id.initialize({client_id:clientId,callback:async(response:{credential:string})=>{
        try{const r=await fetch(`${api}/v1/hosted/session`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({credential:response.credential})});const d=await r.json();if(!r.ok)throw Error(d.detail||"Sign-in failed.");sessionStorage.setItem("applypilot-session",d.token);window.location.hash="/forms";window.location.reload()}
        catch(error){if(live)setMessage(error instanceof Error?error.message:"Sign-in failed.")}
      }});
      googleApi.accounts.id.renderButton(container.current,{theme:"filled_black",size:"large",text:"continue_with"});
    };
    script.onerror=()=>{if(live)setMessage("Could not load Google sign-in.")};
    document.head.append(script);
    return()=>{live=false;script.remove()};
  },[]);
  return <section className="auth-panel"><h1>Welcome to ApplyPilot</h1><p>Sign in with Google, then upload your résumé and open a form in your signed-in browser.</p><div ref={container}/><p role="status">{message}</p></section>;
}
function GoogleSignIn({register}:{register:boolean}) {
  if(hostedMode)return <HostedGoogleSignIn/>;
  const [message,setMessage]=useState("");
  const [busy,setBusy]=useState(false);
  const active=useRef(true);
  const attempt=useRef(0);
  useEffect(()=>{active.current=true;return()=>{active.current=false;attempt.current++}},[]);
  async function signIn(){
    const current=++attempt.current;
    const popup=window.open("about:blank","_blank");
    if(!popup){setMessage("Allow pop-ups to sign in with Google.");return}
    // Show progress while the local backend builds the authorization URL.
    popup.document.title="Signing in to ApplyPilot";
    popup.document.body.style.cssText="background:#171e22;color:#e8f0ed;font:18px system-ui;padding:40px";
    popup.document.body.textContent="Opening Google sign-in… If this takes too long, return to ApplyPilot for details.";
    let redirected=false;
    setBusy(true);setMessage("Contacting your local app…");
    try {
      const r=await fetch(`${api}/v1/account/login`,{method:"POST",signal:AbortSignal.timeout(15000)});
      if(r.status===404)throw Error("Your backend is running an older version. Stop the local launcher with Ctrl+C, restart it in the same PowerShell window, then try again.");
      const d=await r.json();
      if(!r.ok)throw Error(typeof d.detail==="string"?d.detail:"Could not start sign-in.");
      if(!active.current||current!==attempt.current){popup.close();return}
      const destination=new URL(d.authorization_url);
      if(destination.protocol!=="https:"||!d.ticket)throw Error("The local app returned an invalid Google sign-in link.");
      popup.location.href=destination.href;
      redirected=true;
      setMessage("Complete Google authorization in the new tab. Return here when it finishes.");
      const expires=Date.now()+600000;
      while(active.current&&current===attempt.current&&Date.now()<expires){
        await new Promise(resolve=>setTimeout(resolve,1800));
        if(!active.current||current!==attempt.current)return;
        const result=await fetch(`${api}/v1/account/complete`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({ticket:d.ticket}),signal:AbortSignal.timeout(15000)});
        const completed=await result.json();
        if(!result.ok)throw Error(typeof completed.detail==="string"?completed.detail:"Sign-in failed.");
        if(!active.current||current!==attempt.current)return;
        if(!completed.pending){
          if(typeof completed.token!=="string"||!completed.token)throw Error("Sign-in returned no session. Please try again.");
          sessionStorage.setItem("applypilot-session",completed.token);
          try{popup.close()}catch{/* Google may isolate its window. */}
          window.location.hash="/answers";window.location.reload();return;
        }
        // Google can isolate its window, making popup.closed unreliable.
        // Completion is determined by the backend; the user can cancel below.
      }
      if(active.current&&current===attempt.current)setMessage("Sign-in expired. Please try again.");
    }catch(e){
      if(!redirected){popup.close();window.focus()}
      if(active.current&&current===attempt.current){
        const connectionError=e instanceof TypeError || (e instanceof DOMException && ["TimeoutError","AbortError"].includes(e.name));
        setMessage(connectionError?"Could not reach the local app. Start or restart the backend in your configured PowerShell window, then try again.":e instanceof Error?e.message:"Sign-in failed.");
      }
    }finally{if(active.current&&current===attempt.current)setBusy(false)}
  }
  return <section className="auth-panel"><span className="eyebrow">YOUR APPLYPILOT ACCOUNT</span><h1>{register?"Start your next chapter.":"Welcome back."}</h1><p>{register?"Create your local workspace with your Google account.":"Sign in to continue preparing your applications."}</p><button type="button" className="google-signin" disabled={busy} onClick={()=>void signIn()}>{busy?"Waiting for Google…":"Continue with Google"}</button>{busy&&<button type="button" className="secondary" onClick={()=>{attempt.current++;setBusy(false);setMessage("Sign-in cancelled here. Close the Google tab before trying again.")}}>Cancel sign-in</button>}<p className="auth-note">Your Google name and email become your profile. Allow Gmail sending permission during sign-in to send reviewed application emails from this same account.</p><p className="auth-note">Your local backend must be running. Google Forms and job portals may still require sign-in in their own browser.</p><p role="status">{message}</p><a href={register?"#/login":"#/register"}>{register?"Already have an account? Log in":"New here? Register"}</a></section>
}
async function loopbackPermission(): Promise<
  "granted" | "prompt" | "denied" | "unknown"
> {
  try {
    const status = await navigator.permissions.query({
      name: "loopback-network" as PermissionName,
    });
    return status.state;
  } catch {
    return "unknown";
  }
}
const pageIsLocal = ["localhost", "127.0.0.1", "::1"].includes(
  window.location.hostname,
);
function FollowUp({
  question,
  prompt,
  resume,
  jobContext,
  consent,
  onComplete,
  onRevision,
}: {
  question: string;
  prompt: string;
  resume: string;
  jobContext: string;
  consent: boolean;
  onComplete: (detail: string) => void;
  onRevision: (answer: Answer) => void;
}) {
  const [id, setId] = useState("");
  const [detail, setDetail] = useState("");
  const [message, setMessage] = useState("");
  async function revise() {
    if (!detail.trim()) {
      setMessage("Add your experience before generating a revised answer.");
      return;
    }
    try {
      const r = await fetch(`${api}/v1/answers`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          resume,
          questions: [question],
          additional_context: detail,
          job_context: jobContext,
          consent_to_cloud: consent,
        }),
      });
      const d = await r.json();
      if (!r.ok)
        throw Error(
          typeof d.detail === "string"
            ? d.detail
            : "Could not prepare revision.",
        );
      if (d.mode === "demo") {
        setMessage(
          "Demo mode cannot generate a revised answer. Configure a free AI provider, or use your detail as the answer.",
        );
        return;
      }
      onRevision(d.answers[0]);
      setMessage("Review the revised answer and its evidence before using it.");
    } catch (e) {
      setMessage(
        e instanceof Error ? e.message : "Could not prepare revision.",
      );
    }
  }
  async function start() {
    try {
      const r = await fetch(`${api}/v1/local-workflows`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, prompt }),
      });
      const d = await r.json();
      if (!r.ok) throw Error(d.detail);
      setId(d.id);
      localStorage.setItem("applypilot-workflow-id", d.id);
      setMessage(
        "Paused. Add your details below; you can restore this workflow after a restart.",
      );
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Could not start workflow");
    }
  }
  async function restore() {
    const saved = localStorage.getItem("applypilot-workflow-id");
    if (!saved) {
      setMessage("No saved workflow on this browser.");
      return;
    }
    try {
      const r = await fetch(`${api}/v1/local-workflows/${saved}`);
      const d = await r.json();
      if (!r.ok) throw Error(d.detail);
      if (d.question !== question) {
        setMessage("Saved workflow belongs to a different question.");
        return;
      }
      setId(saved);
      setDetail(d.detail);
      if (d.status === "completed") onComplete(d.detail);
      setMessage(
        d.status === "completed"
          ? "Saved workflow is complete; copy its detail into your answer."
          : "Workflow restored. Add your details below.",
      );
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Could not restore workflow");
    }
  }
  async function saveDetail() {
    try {
      const r = await fetch(`${api}/v1/local-workflows/${id}/resume`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ detail }),
      });
      const d = await r.json();
      if (!r.ok) throw Error(d.detail);
      onComplete(d.detail);
      setMessage("Saved. Your detail has been added to the editable answer.");
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Could not resume workflow");
    }
  }
  return (
    <div>
      <button type="button" className="secondary" onClick={() => void start()}>
        Start follow-up
      </button>{" "}
      <button
        type="button"
        className="secondary"
        onClick={() => void restore()}
      >
        Restore saved follow-up
      </button>
      {id && (
        <>
          <label htmlFor={`detail-${id}`}>Your experience</label>
          <textarea
            id={`detail-${id}`}
            value={detail}
            onChange={(e) => setDetail(e.target.value)}
            rows={3}
          />
          <button type="button" onClick={() => void saveDetail()}>
            Save detail
          </button>{" "}
          <button
            type="button"
            className="secondary"
            onClick={() => void revise()}
          >
            Generate revised answer
          </button>
        </>
      )}
      {message && <p role="status">{message}</p>}
    </div>
  );
}
type MockField = { name: string; label: string; type: string };
type JobField = { id: string; label: string; type: string };
type JobReview = {
  formUrl: string;
  scanToken: string;
  answers: { id: string; label: string; value: string }[];
  attachment: null | { name: string; base64: string; sha256: string };
};
function JobBrowser({
  code,
  jobUrl,
  preparedAnswers,
  resumeFile,
}: {
  code: string;
  jobUrl: string;
  preparedAnswers: Answer[];
  resumeFile: File | null;
}) {
  const [fields, setFields] = useState<JobField[]>([]),
    [values, setValues] = useState<Record<string, string>>({}),
    [token, setToken] = useState(""),
    [destination, setDestination] = useState(""),
    [file, setFile] = useState<File | null>(null),
    [review, setReview] = useState<JobReview | null>(null),
    [message, setMessage] = useState(""),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    setFile(resumeFile);
    setReview(null);
  }, [resumeFile]);
  async function call(path: string, payload: unknown) {
    const response = await fetch(`http://127.0.0.1:8765/${path}`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${code}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    if (!response.ok)
      throw Error(data.detail || data.error || "Companion request failed.");
    return data;
  }
  async function session(action: "open" | "scan" | "close") {
    setBusy(true);
    setMessage("");
    setReview(null);
    try {
      if (action === "open") {
        setToken("");
        setFields([]);
        await call("open-job", { url: jobUrl });
        setMessage(
          "Job opened in the local browser. Navigate to its application form if needed, then scan.",
        );
      } else if (action === "scan") {
        const d = await call("scan-job", {});
        if (!Array.isArray(d.fields)) throw Error("Unexpected scan response.");
        setFields(d.fields);
        setToken(d.scan_token);
        setDestination(d.form_url);
        setValues({});
        setFile(resumeFile);
        setMessage(
          d.fields.length
            ? "Fields found. Review the application in the browser."
            : "No supported fields found. Complete the application manually.",
        );
      } else {
        await call("close-job", {});
        setFields([]);
        setToken("");
        setMessage("Job browser closed.");
      }
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Could not use job browser.");
    } finally {
      setBusy(false);
    }
  }
  async function preview() {
    setBusy(true);
    setMessage("");
    try {
      const answers = fields
        .filter((f) => f.type === "text" && values[f.id]?.trim())
        .map((f) => ({ id: f.id, label: f.label, value: values[f.id] }));
      if (answers.length > 10)
        throw Error("Review up to ten text fields per scan.");
      let attachment: JobReview["attachment"] = null;
      if (file) {
        if (file.size > 2000000) throw Error("Choose a resume under 2 MB.");
        const data = await file.arrayBuffer();
        const hash = await crypto.subtle.digest("SHA-256", data);
        const sha256 = Array.from(new Uint8Array(hash))
          .map((b) => b.toString(16).padStart(2, "0"))
          .join("");
        const bytes = new Uint8Array(data);
        let binary = "";
        for (let i = 0; i < bytes.length; i += 0x8000)
          binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
        attachment = { name: file.name, base64: btoa(binary), sha256 };
      }
      if (!answers.length && !attachment)
        throw Error("Enter at least one answer or select a resume.");
      setReview({
        formUrl: destination,
        scanToken: token,
        answers,
        attachment,
      });
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Could not prepare review.");
    } finally {
      setBusy(false);
    }
  }
  async function fill() {
    if (!review) return;
    setBusy(true);
    setMessage("");
    try {
      const d = await call("fill-job", {
        scan_token: review.scanToken,
        answers: review.answers,
        attachment: review.attachment,
      });
      setMessage(
        `Filled ${d.count} text field(s)${d.attachment_added ? " and attached the resume" : ""}. Review the application and submit manually.`,
      );
    } catch (e) {
      setMessage(
        e instanceof Error ? e.message : "Could not fill. Review the browser.",
      );
    } finally {
      setToken("");
      setReview(null);
      setBusy(false);
    }
  }
  return (
    <div>
      <h3>Greenhouse application helper</h3>
      <p>
        Uses the job link above. Only direct Greenhouse job-board pages are
        supported. Sign in or navigate manually if needed. LinkedIn and other
        sites are not automated.
      </p>
      <p>
        <button
          type="button"
          disabled={!code || !jobUrl || busy}
          onClick={() => void session("open")}
        >
          Open job browser
        </button>{" "}
        <button
          type="button"
          className="secondary"
          disabled={!code || busy}
          onClick={() => void session("scan")}
        >
          Scan job form
        </button>{" "}
        <button
          type="button"
          className="secondary"
          disabled={!code || busy}
          onClick={() => void session("close")}
        >
          Close job browser
        </button>
      </p>
      {message && <p role="status">{message}</p>}
      {fields.length > 0 && (
        <>
          <p>
            Only editable text fields and the standard résumé upload are
            supported. Review all other fields directly in the browser.
          </p>
          <button
            type="button"
            className="secondary"
            onClick={() => {
              const next: Record<string, string> = {};
              for (const f of fields) {
                const a = preparedAnswers.find(
                  (x) => x.question === f.label && x.answer.trim(),
                );
                if (a) next[f.id] = a.answer;
              }
              setValues(next);
              setReview(null);
            }}
          >
            Load matching prepared answers
          </button>
          {fields
            .filter((f) => f.type === "text")
            .map((f) => (
              <div key={f.id}>
                <label htmlFor={`job-${f.id}`}>{f.label}</label>
                <textarea
                  id={`job-${f.id}`}
                  rows={2}
                  maxLength={2000}
                  value={values[f.id] || ""}
                  onChange={(e) => {
                    setValues({ ...values, [f.id]: e.target.value });
                    setReview(null);
                  }}
                />
              </div>
            ))}
          {fields.some((f) => f.type === "file") && (
            <>
              <label htmlFor="job-resume">
                Résumé attachment (PDF or DOCX, up to 2 MB)
              </label>
              <p>{file ? `Selected: ${file.name}` : "No résumé selected."}</p>
              <input
                id="job-resume"
                type="file"
                accept=".pdf,.docx"
                onChange={(e) => {
                  setFile(e.target.files?.[0] || null);
                  setReview(null);
                }}
              />
            </>
          )}
          <p>
            <button
              type="button"
              disabled={!token || busy}
              onClick={() => void preview()}
            >
              Review job application fields
            </button>
          </p>
          {review && (
            <div>
              <h3>Confirm values before filling</h3>
              <p>Destination: {review.formUrl}</p>
              <ul>
                {review.answers.map((a) => (
                  <li key={a.id}>
                    <strong>{a.label}:</strong> {a.value}
                  </li>
                ))}
              </ul>
              {review.attachment && (
                <p>
                  Attachment: {review.attachment.name}
                  <br />
                  SHA-256:{" "}
                  <code style={{ overflowWrap: "anywhere" }}>
                    {review.attachment.sha256}
                  </code>
                </p>
              )}
              <p>ApplyPilot fills these fields and leaves submission to you.</p>
              <button type="button" disabled={busy} onClick={() => void fill()}>
                Approve and fill job form
              </button>{" "}
              <button
                type="button"
                className="secondary"
                disabled={busy}
                onClick={() => setReview(null)}
              >
                Cancel
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
function Companion({
  onUse,
  preparedAnswers,
  jobUrl,
  resumeFile,
  page,
  resume,
  consent,
  onConsent,
}: {
  onUse: (text: string) => void;
  preparedAnswers: Answer[];
  jobUrl: string;
  resumeFile: File | null;
  page: string;
  resume: string;
  consent: boolean;
  onConsent: (value:boolean)=>void;
}) {
  const [code, setCode] = useState("");
  const [formBrowser, setFormBrowser] = useState<"extension" | "companion">("extension");
  const [extensionId, setExtensionId] = useState(() => localStorage.getItem("applypilot-extension-id") || "");
  const [agentActivity,setAgentActivity]=useState<string[]>([]);
  const [fields, setFields] = useState<MockField[]>([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [values, setValues] = useState<Record<string, string>>({});
  const [review, setReview] = useState(false);
  const [formUrl, setFormUrl] = useState("");
  const [formQuestions, setFormQuestions] = useState<
    { question: string; type: string; options: string[] }[]
  >([]);
  const [formValues, setFormValues] = useState<Record<string, string>>({});
  const [formChoices, setFormChoices] = useState<Record<string, string[]>>({});
  const [formReview, setFormReview] = useState(false);
  const [scanToken, setScanToken] = useState("");
  const [submitToken, setSubmitToken] = useState("");
  const [scannedUrl, setScannedUrl] = useState("");
  async function googleBrowserAction(action: "open" | "scan" | "fill" | "submit" | "close", payload: Record<string, unknown> = {}) {
    if (formBrowser === "extension") {
      if (!/^[a-p]{32}$/.test(extensionId)) throw Error("Paste the extension ID from chrome://extensions first.");
      const runtime = (globalThis as unknown as { chrome?: { runtime?: { sendMessage?: (id: string, request: unknown, callback: (response: any) => void) => void; lastError?: { message: string } } } }).chrome?.runtime;
      if (!runtime?.sendMessage) throw Error("Open ApplyPilot in Chrome or Edge with its Google Forms extension installed.");
      return new Promise<any>((resolve, reject) => {
        runtime.sendMessage!(extensionId, { action, ...payload }, (response) => {
          const error = runtime.lastError;
          if (error) reject(Error("Could not reach the extension. Check its ID and reload the ApplyPilot page."));
          else if (response?.error) reject(Error(response.error));
          else if (!response) reject(Error("The extension did not respond."));
          else resolve(response);
        });
      });
    }
    const r = await fetch(`http://127.0.0.1:8765/${action}-google`, {
      method: "POST",
      headers: { Authorization: `Bearer ${code}`, "Content-Type": "application/json" },
      body: JSON.stringify(action === "open" ? { url: payload.url } : action === "fill" ? { answers: payload.answers, scan_token: payload.scan_token } : action === "submit" ? { submit_token: payload.submit_token } : {}),
    });
    const result = await r.json();
    if (!r.ok) throw Error(result.detail || result.error || "Form browser failed.");
    return result;
  }
  async function draftGoogleAnswers() {
    if(!resume.trim()){setMessage("Upload a résumé on Profile & résumé first.");return}
    if(!scanToken){setMessage("Open the form browser and scan visible questions first.");return}
    setBusy(true);setMessage("");setSubmitToken("");
    try{
      const r=await fetch(`${api}/v1/form-agent/prepare`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({resume,questions:formQuestions,consent_to_cloud:consent})});
      const d=await r.json();if(!r.ok)throw Error(typeof d.detail==="string"?d.detail:"Could not draft answers.");
      const next:Record<string,string>={};for(const item of d.answers||[]){if(item.type==="text"&&item.answer?.trim())next[item.question]=item.answer}
      setFormValues(next);setFormReview(false);
      setMessage(`Prepared ${Object.keys(next).length} text answer(s). Review every field and complete missing or multiple-choice answers before filling.`);
    }catch(e){setMessage(e instanceof Error?e.message:"Could not draft answers.")}
    finally{setBusy(false)}
  }
  async function submitGoogle() {
    if(!submitToken)return;
    if(!window.confirm("Submit this Google Form now? Verify all answers and required fields in the visible browser first."))return;
    const token=submitToken;setSubmitToken("");setBusy(true);setMessage("Submitting the reviewed form…");
    try{
      const d=await googleBrowserAction("submit",{submit_token:token});
      setAgentActivity(old=>[...old,d.status==="submitted"?"Submission confirmed":"Submission status uncertain"]);
      setMessage(d.message||"Submission status is uncertain. Check the browser before trying again.");
    }catch(e){setMessage(e instanceof Error?e.message:"Submission status is uncertain. Check the browser before trying again.")}
    finally{setBusy(false)}
  }
  async function fillGoogle() {
    setBusy(true);
    setMessage("");
    try {
      const payload = formQuestions.flatMap<{
        question: string;
        kind: string;
        answer?: string;
        options?: string[];
      }>((q) =>
        q.type === "text" && formValues[q.question]?.trim()
          ? [
              {
                question: q.question,
                kind: "text",
                answer: formValues[q.question],
              },
            ]
          : (q.type === "radio" || q.type === "checkbox") &&
              formChoices[q.question]?.length
            ? [
                {
                  question: q.question,
                  kind: q.type,
                  options: formChoices[q.question],
                },
              ]
            : [],
      );
      const d = await googleBrowserAction("fill", { answers: payload, scan_token: scanToken });
      setSubmitToken(d.submit_token || "");
      setAgentActivity(old=>[...old,`${d.count} application fields filled`,"Awaiting submission approval"]);
      setMessage(`Filled ${d.count} field(s). Check the visible browser, then select Submit form here.`);
      setFormReview(false);
      setScanToken("");
    } catch (e) {
      setMessage(
        e instanceof Error
          ? e.message
          : "Could not fill fields; review the browser.",
      );
    } finally {
      setBusy(false);
    }
  }
  async function startGoogleAgent(){
    setBusy(true);setMessage("Opening and reading the form…");setAgentActivity(["Opening application form"]);setSubmitToken("");setFormQuestions([]);setScanToken("");
    try{
      const first=await googleBrowserAction("open",{url:formUrl});
      if(first.sign_in_blocked){
        setAgentActivity(["Form browser opened", "Google blocked sign-in in the automated browser"]);
        setMessage("This form requires Google sign-in, which Google blocked in the automated browser. ApplyPilot login cannot sign that browser into Google Forms. Use a form that accepts responses without sign-in.");
        return;
      }
      if(first.needs_sign_in){
        setAgentActivity(["Form browser opened", "Waiting for Google sign-in"]);
        setMessage("Sign in in the opened browser, return to the form tab, then use Browser controls → Scan visible questions.");
        return;
      }
      setAgentActivity(["Form opened", "Extracting visible questions"]);
      const result=await googleBrowserAction("scan");
      if(!Array.isArray(result.questions))throw Error("Unexpected form response.");
      setFormQuestions(result.questions);setFormValues({});setFormChoices({});setScanToken(result.scan_token||"");setScannedUrl(result.form_url||"");
      setAgentActivity(["Form opened", `${result.questions.length} questions extracted`, "Retrieving profile and résumé facts"]);
      if(result.questions.length&&resume.trim()&&consent&&result.scan_token){
        const drafted=await fetch(`${api}/v1/form-agent/prepare`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({resume,questions:result.questions,consent_to_cloud:true})});
        const draft=await drafted.json();if(!drafted.ok)throw Error(typeof draft.detail==="string"?draft.detail:"Could not prepare form answers.");
        const next:Record<string,string>={};for(const item of draft.answers||[]){if(item.type==="text"&&item.answer?.trim())next[item.question]=item.answer}
        setFormValues(next);
        setAgentActivity(["Form opened", `${result.questions.length} questions extracted`, "Candidate details retrieved", "Gemini answers generated and validated", "Awaiting your review"]);
        setMessage(`Read ${result.questions.length} question(s) and drafted ${Object.keys(next).length} text answer(s). Review and correct them before filling or submitting.`);
      }else setMessage(result.questions.length?"Questions scanned. Upload a résumé and enable AI consent to draft answers, or fill fields yourself.":"No questions found. If Google requires sign-in, sign in in the opened browser and click Scan visible questions.");
    }catch(e){setAgentActivity(old=>[...old,"Needs your attention"]);setMessage(e instanceof Error?e.message:"Could not start agent. Check the form browser.")}
    finally{setBusy(false)}
  }
  async function browserSession(action: "open" | "scan" | "close") {
    setBusy(true);
    setMessage("");
    if (action !== "scan") {
      setSubmitToken("");
      setScanToken("");
      setScannedUrl("");
      setFormReview(false);
    }
    try {
      const d = await googleBrowserAction(action, action === "open" ? { url: formUrl } : {});
      if (action === "scan") {
        if (!Array.isArray(d.questions))
          throw Error("Unexpected companion response.");
        setFormQuestions(d.questions);
        setSubmitToken("");
        setFormValues({});
        setFormChoices({});
        setFormReview(false);
        setScanToken(d.scan_token || "");
        setScannedUrl(d.form_url || "");
        setMessage(
          d.questions.length
            ? "Visible questions collected. Review them for completeness."
            : "No questions found. Complete sign-in and open a supported form, or paste questions manually.",
        );
      } else
        setMessage(
          action === "open"
            ? "Browser opened. Sign in there if needed, then choose Scan visible questions."
            : "Browser session closed.",
        );
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Browser session failed.");
    } finally {
      setBusy(false);
    }
  }
  async function inspectGoogle() {
    setBusy(true);
    setMessage("");
    setFormQuestions([]);
    setSubmitToken("");
    setScanToken("");
    setScannedUrl("");
    try {
      const r = await fetch("http://127.0.0.1:8765/inspect-google", {
        method: "POST",
        headers: {
          Authorization: `Bearer ${code}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ url: formUrl }),
      });
      const d = await r.json();
      if (!r.ok) throw Error(d.detail);
      if (!Array.isArray(d.questions))
        throw Error("Unexpected companion response.");
      setFormQuestions(d.questions);
      setMessage(
        d.questions.length
          ? "Review the extracted questions; some form layouts may not be fully supported."
          : "No questions were detected. The form may require sign-in or use an unsupported layout. Paste questions manually.",
      );
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Could not inspect form.");
    } finally {
      setBusy(false);
    }
  }
  async function fill() {
    setBusy(true);
    setMessage("");
    try {
      const answers = Object.fromEntries(
        Object.entries(values).filter(([, v]) => v.trim()),
      );
      const r = await fetch("http://127.0.0.1:8765/fill", {
        method: "POST",
        headers: {
          Authorization: `Bearer ${code}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ answers }),
      });
      const d = await r.json();
      if (!r.ok) throw Error(d.detail);
      setMessage(d.message);
      setReview(false);
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Could not fill mock form.");
    } finally {
      setBusy(false);
    }
  }
  async function inspect() {
    setBusy(true);
    setMessage("");
    try {
      const r = await fetch("http://127.0.0.1:8765/inspect", {
        method: "POST",
        headers: {
          Authorization: `Bearer ${code}`,
          "Content-Type": "application/json",
        },
      });
      const d = await r.json();
      if (!r.ok) throw Error(d.detail);
      if (!Array.isArray(d.fields))
        throw Error("Unexpected companion response.");
      setFields(d.fields);
      setMessage(
        "Mock form inspected. Select Use questions to copy its labels into the question box.",
      );
    } catch (e) {
      setMessage(
        e instanceof Error ? e.message : "Could not connect to companion.",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <section>
      <div hidden={page!=="connections"}>
      <h2>Browser connection</h2>
      <p>
        Run the local app and paste the companion pairing code printed in its
        terminal. The code stays in this page and expires when the bridge stops.
      </p>
      <label htmlFor="pairing">Pairing code</label>
      <input
        id="pairing"
        type="password"
        value={code}
        onChange={(e) => setCode(e.target.value)}
        autoComplete="off"
      />
      </div>
      {page!=="connections"&&page!=="forms"&&<p className="connection-note">{code?"Browser pairing code is set.":"Connect your local browser companion before filling applications."} <a href="#/connections">Manage connections →</a></p>}
      <div hidden={page!=="jobs"}><JobBrowser
        code={code}
        jobUrl={jobUrl}
        preparedAnswers={preparedAnswers}
        resumeFile={resumeFile}
      />
      </div><div hidden={page!=="forms"}>
      <h2>Google Forms</h2>
      <label htmlFor="form-browser">Form browser</label>
      <select id="form-browser" value={formBrowser} onChange={e=>{setFormBrowser(e.target.value as "extension"|"companion");setFormQuestions([]);setScanToken("");setSubmitToken("");setAgentActivity([]);setMessage("")}}>
        <option value="extension">Signed-in Chrome or Edge extension</option>
        <option value="companion">Local browser for public forms</option>
      </select>
      {formBrowser==="extension"?<p>Install the extension from this project’s extension folder using chrome://extensions → Developer mode → Load unpacked. Copy its ID here once. Use the same browser where you are signed in to Google.</p>:<p>Public forms use the local browser companion. <a href="#/connections">Manage connection →</a></p>}
      {formBrowser==="extension"&&<><label htmlFor="extension-id">Extension ID</label><input id="extension-id" value={extensionId} onChange={e=>{const id=e.target.value.trim();setExtensionId(id);localStorage.setItem("applypilot-extension-id",id)}} placeholder="32-character ID from chrome://extensions" autoComplete="off" /></>}
      <p>{resume.trim()?"Résumé is ready for drafting.":"Add a PDF or DOCX résumé on Profile & résumé before drafting."} <a href="#/profile">Manage résumé →</a></p>
      <label className="consent"><input type="checkbox" checked={consent} onChange={e=>onConsent(e.target.checked)}/> I agree to send résumé text and scanned questions to my configured AI provider to draft answers.</label>
      <p>
        Use a direct responder link for a form you own or have permission to
        inspect. Draft answers from your uploaded résumé, edit them, then review and submit.
      </p>
      <label htmlFor="form-url">Google Form URL</label>
      <input
        id="form-url"
        type="url"
        value={formUrl}
        onChange={(e) => setFormUrl(e.target.value)}
        placeholder="https://forms.gle/... or https://docs.google.com/forms/.../viewform"
      />
      <p><button type="button" disabled={!(formBrowser==="extension"?extensionId:code)||!formUrl||busy} onClick={()=>void startGoogleAgent()}>{busy?"Starting…":"Start Agent"}</button></p>
      {agentActivity.length>0&&<div className="agent-activity"><h3>Agent activity</h3><ol>{agentActivity.map((step,i)=><li key={`${i}-${step}`}>{step}</li>)}</ol></div>}
      <details><summary>Browser controls for sign-in or rescan</summary>
      <p>
        <button
          type="button"
          disabled={!(formBrowser==="extension"?extensionId:code) || !formUrl || busy}
          onClick={() => void browserSession("open")}
        >
          Open form browser
        </button>{" "}
        <button
          type="button"
          className="secondary"
          disabled={!(formBrowser==="extension"?extensionId:code) || busy}
          onClick={() => void browserSession("scan")}
        >
          Scan visible questions
        </button>{" "}
        <button
          type="button"
          className="secondary"
          disabled={!(formBrowser==="extension"?extensionId:code) || busy}
          onClick={() => void browserSession("close")}
        >
          Close browser
        </button>
      </p>
      <p>
        {formBrowser==="extension"?"Sign in in your normal browser if needed. Keep the form tab open while reviewing answers.":"The local automated browser can only handle public forms reliably."}
      </p>
      <p>
        <button
          type="button"
          className="secondary"
          disabled={formBrowser!=="companion" || !code || !formUrl || busy}
          onClick={() => void inspectGoogle()}
        >
          Try quick public-form scan
        </button>
      </p>
      </details>
      {page==="forms"&&message&&<p role="status">{message}</p>}
      {formQuestions.length > 0 && (
        <>
          <ul>
            {formQuestions.map((q, i) => (
              <li key={i}>{q.question}</li>
            ))}
          </ul>
          <button
            type="button"
            className="secondary"
            onClick={() =>
              onUse(formQuestions.map((q) => q.question).join("\n"))
            }
          >
            Use these questions
          </button>
          <h3>Prepare fields for filling</h3>
          <p>
            Only visible, unambiguous text, radio and checkbox fields are
            supported. Leave other questions blank. Checkbox selections replace
            existing selections in that question. Review the form before
            submitting.
          </p>
          <button type="button" disabled={busy||!resume.trim()||!scanToken} onClick={()=>void draftGoogleAnswers()}>Draft answers from résumé</button>
          <p>AI drafts may be incomplete. Review each answer, choose multiple-choice values, and complete unsupported fields in the browser.</p>
          <button
            type="button"
            className="secondary"
            onClick={() => {
              const next: Record<string, string> = {};
              for (const q of formQuestions) {
                const match = preparedAnswers.find(
                  (a) =>
                    q.type === "text" &&
                    a.question === q.question &&
                    a.answer.trim(),
                );
                if (match) next[q.question] = match.answer;
              }
              setFormValues(next);
              setFormReview(false);
            }}
          >
            Load matching prepared answers
          </button>
          {formQuestions.map((q, i) => (
            <div key={i}>
              <label htmlFor={`form-answer-${i}`}>{q.question}</label>
              {q.type === "text" ? (
                <textarea
                  id={`form-answer-${i}`}
                  rows={3}
                  maxLength={2000}
                  value={formValues[q.question] || ""}
                  onChange={(e) => {
                    setFormValues({
                      ...formValues,
                      [q.question]: e.target.value,
                    });
                    setFormReview(false);
                    setSubmitToken("");
                  }}
                />
              ) : q.type === "radio" ? (
                <select
                  id={`form-answer-${i}`}
                  value={formChoices[q.question]?.[0] || ""}
                  onChange={(e) => {
                    setFormChoices({
                      ...formChoices,
                      [q.question]: e.target.value ? [e.target.value] : [],
                    });
                    setFormReview(false);
                    setSubmitToken("");
                  }}
                >
                  <option value="">Leave unchanged</option>
                  {q.options.map((option) => (
                    <option key={option} value={option}>
                      {option}
                    </option>
                  ))}
                </select>
              ) : q.type === "checkbox" ? (
                <fieldset id={`form-answer-${i}`}>
                  <legend>Select options to apply</legend>
                  {q.options.map((option) => (
                    <label className="consent" key={option}>
                      <input
                        type="checkbox"
                        checked={(formChoices[q.question] || []).includes(
                          option,
                        )}
                        onChange={(e) => {
                          const old = formChoices[q.question] || [];
                          setFormChoices({
                            ...formChoices,
                            [q.question]: e.target.checked
                              ? [...old, option]
                              : old.filter((x) => x !== option),
                          });
                          setFormReview(false);
                          setSubmitToken("");
                        }}
                      />
                      {option}
                    </label>
                  ))}
                </fieldset>
              ) : (
                <p>Unsupported field — complete it in the form.</p>
              )}
            </div>
          ))}
          <p>
            <button
              type="button"
              className="secondary"
              disabled={
                busy ||
                !scanToken ||
                (!Object.values(formValues).some((v) => v.trim()) &&
                  !Object.values(formChoices).some((v) => v.length))
              }
              onClick={() => setFormReview(true)}
            >
              Review form answers
            </button>
          </p>
          {formReview && (
            <div>
              <h3>Confirm values to fill</h3>
              <p>Destination: {scannedUrl}. Review these values before filling the browser.</p>
              <ul>
                {formQuestions
                  .filter(
                    (q) =>
                      (q.type === "text" && formValues[q.question]?.trim()) ||
                      ((q.type === "radio" || q.type === "checkbox") &&
                        formChoices[q.question]?.length),
                  )
                  .map((q, i) => (
                    <li key={i}>
                      <strong>{q.question}</strong>:{" "}
                      {q.type === "text"
                        ? formValues[q.question]
                        : (formChoices[q.question] || []).join(", ")}
                    </li>
                  ))}
              </ul>
              <button
                type="button"
                disabled={busy}
                onClick={() => void fillGoogle()}
              >
                {busy ? "Filling…" : "Approve and fill"}
              </button>{" "}
              <button
                type="button"
                className="secondary"
                onClick={() => setFormReview(false)}
              >
                Cancel
              </button>
            </div>
          )}
        </>
      )}
      {submitToken&&<div className="notice"><p>The form is filled in the visible browser. Check required fields and all answers before submitting.</p><button type="button" disabled={busy} onClick={()=>void submitGoogle()}>Submit reviewed form</button></div>}
      </div><div hidden={page!=="connections"}><details><summary>Test with a sample form</summary>
      <h3>Inspect the mock form</h3>
      <p>
        <button
          type="button"
          disabled={!code || busy}
          onClick={() => void inspect()}
        >
          {busy ? "Inspecting…" : "Inspect mock form"}
        </button>
      </p>
      {message && <p role="status">{message}</p>}
      {fields.length > 0 && (
        <>
          <ul>
            {fields.map((f) => (
              <li key={f.name}>
                {f.label} <small>({f.type})</small>
              </li>
            ))}
          </ul>
          <button
            type="button"
            className="secondary"
            onClick={() => onUse(fields.map((f) => f.label).join("\n"))}
          >
            Use questions
          </button>
          <h3>Fill the mock form</h3>
          <p>
            Enter synthetic values below. You will review them before the
            browser opens.
          </p>
          {fields.map((f) => (
            <div key={f.name}>
              <label htmlFor={`mock-${f.name}`}>{f.label}</label>
              {f.name === "role" ? (
                <select
                  id={`mock-${f.name}`}
                  value={values[f.name] || ""}
                  onChange={(e) => {
                    setValues({ ...values, [f.name]: e.target.value });
                    setReview(false);
                  }}
                >
                  <option value="">Leave blank</option>
                  <option>AI Engineer</option>
                  <option>Backend Engineer</option>
                </select>
              ) : (
                <input
                  id={`mock-${f.name}`}
                  value={values[f.name] || ""}
                  maxLength={2000}
                  onChange={(e) => {
                    setValues({ ...values, [f.name]: e.target.value });
                    setReview(false);
                  }}
                />
              )}
            </div>
          ))}
          <p>
            <button
              type="button"
              className="secondary"
              disabled={busy || !Object.values(values).some((v) => v.trim())}
              onClick={() => setReview(true)}
            >
              Review values
            </button>
          </p>
          {review && (
            <div>
              <h3>Confirm mock form values</h3>
              <p>Destination: local mock portal. Review before approving.</p>
              <ul>
                {fields
                  .filter((f) => values[f.name]?.trim())
                  .map((f) => (
                    <li key={f.name}>
                      <strong>{f.label}:</strong> {values[f.name]}
                    </li>
                  ))}
              </ul>
              <button type="button" disabled={busy} onClick={() => void fill()}>
                {busy ? "Opening browser…" : "Approve and fill"}
              </button>{" "}
              <button
                type="button"
                className="secondary"
                onClick={() => setReview(false)}
              >
                Cancel
              </button>
            </div>
          )}
        </>
      )}
      </details></div>
    </section>
  );
}
type EmailDraft = { recipient: string; subject: string; body: string };
type SendReview = {
  approval_id: string; digest: string; recipient: string; subject: string; body: string;
  attachment: { name: string; sha256: string } | null; expires_in_seconds: number;
};
function ApprovedSend({ draft, resumeFile, profileEmail }: { draft: EmailDraft; resumeFile: File | null; profileEmail: string }) {
  const [file, setFile] = useState<File | null>(null),
    [review, setReview] = useState<SendReview | null>(null),
    [blockedDigest, setBlockedDigest] = useState<string | null>(null),
    [message, setMessage] = useState(""), [busy, setBusy] = useState(false);
  useEffect(() => { setReview(null); setBlockedDigest(null); }, [draft.recipient, draft.subject, draft.body, profileEmail]);
  useEffect(() => { setFile(resumeFile); setReview(null); setBlockedDigest(null); }, [resumeFile]);
  async function prepare() {
    setBusy(true); setMessage(""); setReview(null);
    try {
      let encoded: string | null = null;
      if (file) {
        if (file.size > 2000000) throw Error("Choose a PDF or DOCX under 2 MB.");
        encoded = await new Promise<string>((resolve, reject) => {
          const reader = new FileReader();
          reader.onerror = () => reject(Error("Could not read the file."));
          reader.onload = () => resolve(String(reader.result).split(",", 2)[1]);
          reader.readAsDataURL(file);
        });
      }
      const r = await fetch(`${api}/v1/gmail/prepare-send`, {
        method: "POST", headers: {"Content-Type":"application/json", "X-ApplyPilot-Local":"1"},
        body: JSON.stringify({...draft, filename: file?.name ?? null, file_base64: encoded}),
      });
      const d = await r.json();
      if (!r.ok) throw Error(typeof d.detail === "string" ? d.detail : "Check the email details and attachment.");
      setReview(d);
    } catch (e) { setMessage(e instanceof Error ? e.message : "Could not prepare approval."); }
    finally { setBusy(false); }
  }
  async function send() {
    if (!review) return;
    setBusy(true); setMessage("");
    let responseReceived = false;
    try {
      const r = await fetch(`${api}/v1/gmail/send-approved`, {
        method: "POST", headers: {"Content-Type":"application/json", "X-ApplyPilot-Local":"1"},
        body: JSON.stringify({approval_id: review.approval_id, digest: review.digest}),
      });
      const d = await r.json();
      responseReceived = true;
      if (!r.ok) {
        const detail = d.detail;
        if (detail && typeof detail === "object" && (detail.code === "duplicate_uncertain" || detail.code === "send_uncertain")) setBlockedDigest(review.digest);
        throw Error(typeof detail === "string" ? detail : detail?.message || "Could not send.");
      }
      setBlockedDigest(null);
      setMessage("Gmail accepted the message for sending.");
    } catch (e) {
      if (!responseReceived) { setBlockedDigest(review.digest); setMessage("Send status is uncertain. Check Gmail Sent and the recipient before retrying."); }
      else setMessage(e instanceof Error ? e.message : "Could not send.");
    } finally { setReview(null); setBusy(false); }
  }
  async function unlock() {
    if (!blockedDigest || !window.confirm("Have you checked Gmail Sent and confirmed with the recipient that this exact message was not sent?")) return;
    setBusy(true);
    try {
      const r = await fetch(`${api}/v1/gmail/resolve-uncertain`, {
        method: "POST", headers: {"Content-Type":"application/json", "X-ApplyPilot-Local":"1"},
        body: JSON.stringify({digest: blockedDigest, confirmed_not_sent: true}),
      });
      const d = await r.json();
      if (!r.ok) throw Error(typeof d.detail === "string" ? d.detail : "Could not unlock this message.");
      setBlockedDigest(null); setMessage("Previous uncertain attempt unlocked. Review the message again to create a new approval; no email was sent by unlocking.");
    } catch (e) { setMessage(e instanceof Error ? e.message : "Could not unlock this message."); }
    finally { setBusy(false); }
  }
  return <div>
    <h3>Send through Gmail</h3>
    <p>Sender: {profileEmail}. ApplyPilot checks that this matches the connected Gmail account before sending.</p>
    <label htmlFor="email-attachment">Résumé PDF or DOCX (optional, up to 2 MB)</label>
    <p>{file ? `Selected: ${file.name}` : "No résumé selected."}</p>
    <input id="email-attachment" type="file" accept=".pdf,.docx" onChange={(e) => { setFile(e.target.files?.[0] || null); setReview(null); setBlockedDigest(null); setMessage(""); }} />
    <p><button type="button" className="secondary" disabled={busy} onClick={() => void prepare()}>Review message</button></p>
    {review && <div>
      <h3>Confirm before sending</h3>
      <p><strong>To:</strong> {review.recipient}</p><p><strong>Subject:</strong> {review.subject}</p>
      <p><strong>Message:</strong></p><pre style={{whiteSpace:"pre-wrap", overflowWrap:"anywhere"}}>{review.body}</pre>
      <p><strong>Attachment:</strong> {review.attachment?.name || "None"}</p>
      {review.attachment && <p>Attachment SHA-256: <code style={{overflowWrap:"anywhere"}}>{review.attachment.sha256}</code></p>}
      <p>Approval expires in 10 minutes. Gmail will send this message when you approve.</p>
      <button type="button" disabled={busy} onClick={() => void send()}>{busy ? "Sending…" : "Approve and send"}</button>{" "}
      <button type="button" className="secondary" disabled={busy} onClick={() => setReview(null)}>Cancel</button>
    </div>}
    {message && <p role="status">{message}</p>}
    {blockedDigest && <div><p>Check Gmail Sent and the recipient. Unlock only if you have verified this exact message was not sent.</p>
      <button type="button" className="secondary" disabled={busy} onClick={() => void unlock()}>I verified it was not sent; unlock</button></div>}
  </div>;
}
type UserProfile = {name:string; email:string};
type EmailTemplate = {id:string; name:string; subject:string; body:string};
const localHeaders = {"Content-Type":"application/json", "X-ApplyPilot-Local":"1"};
function EmailComposer({ resumeFile, profilePage, view }: { resumeFile: File | null; profilePage:boolean; view:string }) {
 const [profile,setProfile]=useState<UserProfile>({name:"",email:""}),[savedProfile,setSavedProfile]=useState<UserProfile|null>(null);
 const [templates,setTemplates]=useState<EmailTemplate[]>([]),[selected,setSelected]=useState("");
 const [editor,setEditor]=useState<EmailTemplate>({id:"",name:"",subject:"",body:""});
 const [recipient,setRecipient]=useState(""),[title,setTitle]=useState(""),[company,setCompany]=useState("");
 const [draft,setDraft]=useState<EmailDraft|null>(null),[error,setError]=useState(""),[notice,setNotice]=useState(""),[busy,setBusy]=useState(false);
 const [loading,setLoading]=useState(true);
 async function readResponse(r:Response){const d=await r.json();if(!r.ok)throw Error(typeof d.detail==="string"?d.detail:"Check the entered values and template placeholders.");return d}
 async function loadTemplates(preferred=""){const data:EmailTemplate[]=await readResponse(await fetch(`${api}/v1/profile/templates`));setTemplates(data);const next=data.find(x=>x.id===preferred)||data[0];setSelected(next?.id||"");setEditor(next||{id:"",name:"",subject:"",body:""})}
 useEffect(()=>{let active=true;async function load(){try{const [p,t]=await Promise.all([fetch(`${api}/v1/profile`).then(readResponse),fetch(`${api}/v1/profile/templates`).then(readResponse)]);if(!active)return;setProfile(p);setSavedProfile(p.name&&p.email?p:null);setTemplates(t);setSelected(t[0]?.id||"");setEditor(t[0]||{id:"",name:"",subject:"",body:""})}catch(e){if(active)setError(e instanceof Error?e.message:"Could not load profile.")}finally{if(active)setLoading(false)}}void load();return()=>{active=false}},[]);
 const selectedTemplate=templates.find(x=>x.id===selected);
 const dirtyProfile=!savedProfile||profile.name!==savedProfile.name||profile.email!==savedProfile.email;
 const dirtyTemplate=Boolean(selectedTemplate&&editor.id===selected&&(editor.name!==selectedTemplate.name||editor.subject!==selectedTemplate.subject||editor.body!==selectedTemplate.body));
 async function saveProfile(e:React.FormEvent){e.preventDefault();setBusy(true);setError("");setNotice("");try{const data=await readResponse(await fetch(`${api}/v1/profile`,{method:"POST",headers:localHeaders,body:JSON.stringify(profile)}));setProfile(data);setSavedProfile(data);setDraft(null);setNotice("Profile saved on this computer.")}catch(e){setError(e instanceof Error?e.message:"Could not save profile.")}finally{setBusy(false)}}
 async function saveTemplate(e:React.FormEvent){e.preventDefault();setBusy(true);setError("");setNotice("");try{const path=editor.id?`/${encodeURIComponent(editor.id)}`:"";const data=await readResponse(await fetch(`${api}/v1/profile/templates${path}`,{method:"POST",headers:localHeaders,body:JSON.stringify({name:editor.name,subject:editor.subject,body:editor.body})}));await loadTemplates(data.id);setDraft(null);setNotice("Template saved. New drafts use the saved text exactly.")}catch(e){setError(e instanceof Error?e.message:"Could not save template.")}finally{setBusy(false)}}
 async function removeTemplate(){if(!editor.id||!window.confirm(`Delete the template “${editor.name}”?`))return;setBusy(true);setError("");try{await readResponse(await fetch(`${api}/v1/profile/templates/${encodeURIComponent(editor.id)}/delete`,{method:"POST",headers:localHeaders}));await loadTemplates();setDraft(null);setNotice("Template deleted.")}catch(e){setError(e instanceof Error?e.message:"Could not delete template.")}finally{setBusy(false)}}
 async function prepare(e:React.FormEvent){e.preventDefault();setBusy(true);setError("");setNotice("");setDraft(null);try{const data=await readResponse(await fetch(`${api}/v1/profile/draft`,{method:"POST",headers:localHeaders,body:JSON.stringify({recipient,template_id:selected,role:title,company})}));setDraft(data)}catch(e){setError(e instanceof Error?e.message:"Could not prepare email.")}finally{setBusy(false)}}
 if(loading)return <section><h2>{view==="templates"?"Saved role templates":profilePage?"Your profile":"Compose an email"}</h2><p>Loading local profile…</p></section>;
 return <section><h2>{view==="templates"?"Saved role templates":profilePage?"Your profile":"Compose an email"}</h2><p>Your profile and templates are stored on this computer in a local, unencrypted database.</p>
 <div hidden={view!=="profile"}><form onSubmit={saveProfile}><h3>Your profile</h3><label htmlFor="profile-name">Your name</label><input id="profile-name" required maxLength={120} value={profile.name} onChange={e=>{setProfile({...profile,name:e.target.value});setDraft(null)}}/><label htmlFor="profile-email">Your email address</label><input id="profile-email" type="email" readOnly required maxLength={254} value={profile.email} onChange={e=>{setProfile({...profile,email:e.target.value});setDraft(null)}}/><p><button type="submit" disabled={busy}>Save profile</button></p></form>
 </div>{view==="profile"&&<a href="#/templates">Manage your role templates →</a>}<p>Your signed-in Google account supplies your sender email automatically.</p>
 <div hidden={view==="profile"}><h3>Your templates</h3><p>Use these placeholders: <code>{"{{name}}, {{email}}, {{company}}, {{role}}"}</code>. Your saved text is used directly; no AI rewrites it.</p>
 <label htmlFor="email-role">Selected template</label><select id="email-role" value={selected} onChange={e=>{const item=templates.find(t=>t.id===e.target.value);setSelected(e.target.value);if(item)setEditor(item);setDraft(null)}}><option value="" disabled>Select a template</option>{templates.map(t=><option key={t.id} value={t.id}>{t.name}</option>)}</select>
 <details hidden={!profilePage} open={profilePage}><summary>Edit or create a template</summary><form onSubmit={saveTemplate}><label htmlFor="template-name">Template name</label><input id="template-name" required maxLength={120} value={editor.name} onChange={e=>{setEditor({...editor,name:e.target.value});setDraft(null)}}/><label htmlFor="template-subject">Subject template</label><input id="template-subject" required maxLength={200} value={editor.subject} onChange={e=>{setEditor({...editor,subject:e.target.value});setDraft(null)}}/><label htmlFor="template-body">Email template</label><textarea id="template-body" required maxLength={10000} rows={9} value={editor.body} onChange={e=>{setEditor({...editor,body:e.target.value});setDraft(null)}}/><p><button type="submit" disabled={busy}>Save template</button>{" "}<button type="button" className="secondary" disabled={busy} onClick={()=>{setEditor({id:"",name:"",subject:"",body:""});setDraft(null)}}>New template</button>{" "}{editor.id&&<button type="button" className="secondary" disabled={busy} onClick={()=>void removeTemplate()}>Delete template</button>}</p></form></details>
 </div><div hidden={profilePage}><a href="#/templates">Manage your templates →</a><form onSubmit={prepare}><h3>Prepare application email</h3><label htmlFor="email-recipient">Recruiter email</label><input id="email-recipient" type="email" required maxLength={254} value={recipient} onChange={e=>{setRecipient(e.target.value);setDraft(null)}}/><label htmlFor="email-title">Job title</label><input id="email-title" required maxLength={120} value={title} onChange={e=>{setTitle(e.target.value);setDraft(null)}}/><label htmlFor="email-company">Company</label><input id="email-company" required maxLength={120} value={company} onChange={e=>{setCompany(e.target.value);setDraft(null)}}/>{(dirtyProfile||dirtyTemplate)&&<p>Save the profile and any template edits before preparing a draft.</p>}<p><button type="submit" disabled={busy||dirtyProfile||dirtyTemplate||!selected}>{busy?"Preparing…":"Prepare email draft"}</button></p></form>
 </div>{error&&<p role="alert" className="error">{error}</p>}{notice&&<p role="status">{notice}</p>}<div hidden={profilePage}>
 {draft&&<div><h3>Review and edit</h3><p>Profile email: {savedProfile?.email}. Sending uses your connected Gmail account.</p><label htmlFor="draft-recipient">Recipient</label><input id="draft-recipient" type="email" value={draft.recipient} onChange={e=>setDraft({...draft,recipient:e.target.value})}/><label htmlFor="draft-subject">Subject</label><input id="draft-subject" value={draft.subject} onChange={e=>setDraft({...draft,subject:e.target.value})}/><label htmlFor="draft-body">Message</label><textarea id="draft-body" rows={10} value={draft.body} onChange={e=>setDraft({...draft,body:e.target.value})}/><p>Review all details before sending.</p><button type="button" className="secondary" onClick={()=>void navigator.clipboard.writeText(`To: ${draft.recipient}\nSubject: ${draft.subject}\n\n${draft.body}`)}>Copy draft</button><ApprovedSend draft={draft} resumeFile={resumeFile} profileEmail={savedProfile?.email||""}/></div>}
 </div></section>
}
type ImportedJob = {
  source: string;
  title: string;
  description: string;
  questions: string[];
  note: string;
};
function JobImport({
  onDescription,
  onQuestions,
  url,
  setUrl,
}: {
  onDescription: (text: string) => void;
  onQuestions: (text: string) => void;
  url: string;
  setUrl: (value: string) => void;
}) {
  const [job, setJob] = useState<ImportedJob | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const version = useRef(0);
  useEffect(() => {
    version.current++;
    setJob(null);
    setError("");
  }, [url]);
  async function load() {
    const requestVersion = version.current;
    setBusy(true);
    setError("");
    setJob(null);
    try {
      const r = await fetch(`${api}/v1/jobs/import`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url }),
      });
      const d = await r.json();
      if (!r.ok)
        throw Error(
          typeof d.detail === "string" ? d.detail : "Unable to import job.",
        );
      if (version.current === requestVersion) setJob(d);
    } catch (e) {
      if (version.current === requestVersion)
        setError(e instanceof Error ? e.message : "Unable to import job.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <section>
      <h2>Import a job link</h2>
      <p>
        Use a direct Greenhouse or Lever job link. For other sites, paste the
        job description and application questions below.
      </p>
      <label htmlFor="job-link">Job URL</label>
      <input
        id="job-link"
        type="url"
        value={url}
        onChange={(e) => setUrl(e.target.value)}
        placeholder="https://boards.greenhouse.io/company/jobs/..."
      />
      <p>
        <button
          type="button"
          disabled={!url || busy}
          onClick={() => void load()}
        >
          {busy ? "Loading…" : "Import job"}
        </button>
      </p>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {job && (
        <>
          <h3>{job.title}</h3>
          <p>
            Source: {job.source}. {job.note}
          </p>
          <button
            type="button"
            className="secondary"
            onClick={() => onDescription(job.description)}
          >
            Use job description
          </button>
          {job.questions.length > 0 && (
            <>
              <p>
                {job.questions.length} possible application fields found. Review
                them; some may not be suitable for AI drafting.
              </p>
              <button
                type="button"
                className="secondary"
                onClick={() =>
                  onQuestions(job.questions.slice(0, 10).join("\n"))
                }
              >
                Use first 10 fields
              </button>
              <ul>
                {job.questions.map((q, i) => (
                  <li key={i}>{q}</li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
    </section>
  );
}
type RequirementMatch = {
  requirement: string;
  status: "supported" | "needs_review";
  evidence: string;
  explanation: string;
};
function JobComparison({
  resume,
  jobContext,
  consent,
}: {
  resume: string;
  jobContext: string;
  consent: boolean;
}) {
  const [items, setItems] = useState<RequirementMatch[]>([]),
    [message, setMessage] = useState(""),
    [busy, setBusy] = useState(false);
  const version = useRef(0);
  useEffect(() => {
    version.current++;
    setItems([]);
    setMessage("");
  }, [resume, jobContext, consent]);
  async function compare() {
    const requestVersion = version.current;
    setBusy(true);
    setItems([]);
    setMessage("");
    try {
      const r = await fetch(`${api}/v1/jobs/match`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          resume,
          job_description: jobContext,
          consent_to_cloud: consent,
        }),
      });
      const d = await r.json();
      if (!r.ok)
        throw Error(
          typeof d.detail === "string"
            ? d.detail
            : "Add a résumé and job description of at least 20 characters each.",
        );
      if (version.current === requestVersion) {
        setItems(d.requirements);
        setMessage(d.note);
      }
    } catch (e) {
      if (version.current === requestVersion)
        setMessage(e instanceof Error ? e.message : "Could not compare.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <section>
      <h2>Compare résumé with job</h2>
      <p>
        Uses the résumé and job description above. Review each match; an excerpt
        alone does not prove a qualification.
      </p>
      <button
        type="button"
        disabled={
          busy || resume.trim().length < 20 || jobContext.trim().length < 20
        }
        onClick={() => void compare()}
      >
        {busy ? "Comparing…" : "Compare requirements"}
      </button>
      {message && <p role="status">{message}</p>}
      {items.map((item, i) => (
        <article key={i}>
          <h3>{item.requirement}</h3>
          <p>
            <strong>
              {item.status === "supported"
                ? "Possible supporting evidence"
                : "Needs your review"}
            </strong>
          </p>
          {item.evidence && <blockquote>{item.evidence}</blockquote>}
          {item.explanation && <p>{item.explanation}</p>}
        </article>
      ))}
    </section>
  );
}
const pages = [["jobs","Job applications"],["answers","Answer assistant"],["forms","Google Forms"],["email","Email applications"]];
function App() {
  const [account,setAccount]=useState<Account|null>(null),[authLoading,setAuthLoading]=useState(true),[authError,setAuthError]=useState("");
  useEffect(()=>{let active=true;async function loadAccount(){try{if(!sessionStorage.getItem("applypilot-session"))return;const r=await fetch(`${api}/v1/account/me`);if(r.ok){const user=await r.json();if(active)setAccount(user)}else if(r.status===401){sessionStorage.removeItem("applypilot-session")}else if(active)setAuthError("Could not verify your session. Check the local backend and reload.")}catch{if(active)setAuthError("Could not reach your local backend. Start it and reload.")}finally{if(active)setAuthLoading(false)}}void loadAccount();return()=>{active=false}},[]);
  useEffect(()=>{const expire=()=>{sessionStorage.removeItem("applypilot-session");setAccount(null);setAuthError("Your session ended. Please sign in again.")};window.addEventListener("applypilot-session-expired",expire);return()=>window.removeEventListener("applypilot-session-expired",expire)},[]);
  async function logout(){try{if(!hostedMode){const r=await fetch(`${api}/v1/account/logout`,{method:"POST"});if(!r.ok&&r.status!==401)throw Error()}sessionStorage.removeItem("applypilot-session");localStorage.removeItem("applypilot-workflow-id");window.location.hash="/home";window.location.reload()}catch{setAuthError("Logout could not reach the backend. Please retry.")}}

  const [page,setPage]=useState(window.location.hash.slice(2)||"home");
  useEffect(()=>{const change=()=>{setPage(window.location.hash.slice(2)||"home");document.querySelectorAll(".account-menu[open]").forEach(el=>el.removeAttribute("open"));window.scrollTo(0,0)};window.addEventListener("hashchange",change);return()=>window.removeEventListener("hashchange",change)},[]);

  const [demoMode, setDemoMode] = useState<boolean | null>(null),
    [configError, setConfigError] = useState(""),
    [linkError, setLinkError] = useState("");
  const [resumeFile, setResumeFile] = useState<File | null>(null);
  const uploadVersion = useRef(0),
    answerVersion = useRef(0);
  async function switchApi(mode: "local" | "hosted") {
    if (mode === "hosted") {
      localStorage.setItem("applypilot-api-mode", "hosted");
      window.location.reload();
      return;
    }
    try {
      setLinkError("");
      if (!window.isSecureContext && !pageIsLocal)
        throw Error(
          "A secure HTTPS site is required to connect to your local app.",
        );
      const response = await fetch("http://127.0.0.1:8000/healthz", {
        targetAddressSpace: "loopback",
      } as RequestInit);
      if (!response.ok) throw Error("Local app returned an error.");
      sessionStorage.setItem("applypilot-loopback-verified", "true");
      localStorage.setItem("applypilot-api-mode", "local");
      window.location.reload();
    } catch {
      const message =
        "Could not connect to the local app. Start it, allow loopback/local network access when prompted, or enable it in browser site settings.";
      setLinkError(message);
      setConfigError(message);
    }
  }
  const [status, setStatus] = useState("Checking connection…"),
    [resume, setResume] = useState(""),
    [jobContext, setJobContext] = useState(""),
    [jobUrl, setJobUrl] = useState(""),
    [questions, setQuestions] = useState(""),
    [consent, setConsent] = useState(false),
    [answers, setAnswers] = useState<Answer[]>([]),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [mode, setMode] = useState("");
  useEffect(() => {
    const c = new AbortController();
    async function load() {
      const isLoopback =
        api.startsWith("http://127.0.0.1:") ||
        api.startsWith("http://localhost:");
      if (!pageIsLocal && isLoopback) {
        const permission = await loopbackPermission();
        if (
          permission === "denied" ||
          permission === "prompt" ||
          (permission === "unknown" &&
            sessionStorage.getItem("applypilot-loopback-verified") !== "true")
        ) {
          if (!c.signal.aborted)
            setConfigError(
              "Click Connect local app to grant local network access. If previously blocked, change the permission in browser site settings.",
            );
          return;
        }
      }
      try {
        const r = await fetch(`${api}/v1/config`, { signal: c.signal });
        if (!r.ok) throw Error();
        const data = await r.json();
        if (c.signal.aborted) return;
        setStatus("Backend connected");
        setDemoMode(data.demo === true);
        if (data.demo) {
          setResume(data.synthetic_resume || "");
          setQuestions(
            "Describe your backend project.\nWhat are your salary expectations?",
          );
        }
      } catch {
        if (!c.signal.aborted)
          setConfigError(
            "Cannot reach the backend. Check that it is running and the site origin is allowed, then retry.",
          );
      }
    }
    void load();
    return () => c.abort();
  }, []);
  useEffect(() => {
    answerVersion.current++;
    setAnswers([]);
  }, [resume, jobContext, questions, consent]);
  async function upload(file: File) {
    const current = ++uploadVersion.current;
    setError("");
    setResumeFile(null);
    const data = new FormData();
    data.append("file", file);
    try {
      const r = await fetch(`${api}/v1/resume/extract`, {
        method: "POST",
        body: data,
      });
      const d = await r.json();
      if (!r.ok) throw Error(d.detail);
      const ingested = await fetch(`${api}/v1/candidate/ingest`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: d.text }) });
      if (!ingested.ok) { const detail = await ingested.json(); throw Error(detail.detail || "Could not index résumé facts."); }
      if (current === uploadVersion.current) {
        setResume(d.text);
        setResumeFile(file);
        if (d.truncated)
          setError(
            "Resume text was truncated to 20,000 characters; review it below.",
          );
      }
    } catch (e) {
      if (current === uploadVersion.current)
        setError(e instanceof Error ? e.message : "Upload failed");
    }
  }
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const current = answerVersion.current;
    setBusy(true);
    setError("");
    setAnswers([]);
    try {
      const r = await fetch(`${api}/v1/answers`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          resume,
          questions: questions
            .split("\n")
            .map((q) => q.trim())
            .filter(Boolean),
          job_context: jobContext,
          consent_to_cloud: consent,
        }),
      });
      const d = await r.json();
      if (!r.ok)
        throw Error(
          typeof d.detail === "string" ? d.detail : "Check your inputs.",
        );
      if (current === answerVersion.current) {
        setAnswers(d.answers);
        setMode(d.mode);
      }
    } catch (e) {
      if (current === answerVersion.current)
        setError(e instanceof Error ? e.message : "Request failed");
    } finally {
      setBusy(false);
    }
  }
  const publicPage = ["home","login","register"].includes(page);
  const activePages = hostedMode ? pages.filter(([id]) => id === "forms" || id === "answers") : pages;
  const navigation = <><header className="app-top"><a className="brand" href="#/home">Apply<span>Pilot</span></a><a className="back-home" href="#/home">← Home</a>{account?<details className="account-menu"><summary aria-label="User menu"><span className="avatar">{account.name.charAt(0).toUpperCase()}</span><span className="account-name">{account.name}</span>⌄</summary><div className="account-dropdown"><strong>{account.name}</strong><p>{account.email}</p><a href="#/profile">Profile & résumé</a>{!hostedMode&&<a href="#/templates">Templates</a>}<button type="button" onClick={()=>void logout()}>Logout</button></div></details>:<><a href="#/login">Log in</a><a className="nav-action" href="#/register">Register</a></>}</header>{!publicPage&&<nav className="app-sidebar" aria-label="Features"><span className="nav-caption">APPLICATION TOOLS</span>{activePages.map(([id,label])=><a key={id} href={`#/${id}`} aria-current={page===id?"page":undefined}>{label}</a>)}<p className="sidebar-note">Prepare with AI.<br/>Review before sending.</p></nav>}</>;
  if(publicPage)return <>{navigation}<main className="landing">{page==="home"?<><span className="eyebrow">MADE FOR YOUR NEXT CHAPTER</span><h1>Great applications.<br/><em>Less busywork.</em></h1><p className="hero-copy">Turn your experience into thoughtful answers and prepare supported forms from one focused workspace.</p><div className="hero-actions"><a className="nav-action" href={hostedMode?"#/forms":"#/answers"}>Open workspace →</a><a href="#/register">Create an account</a></div><div className="feature-grid">{activePages.map(([id,label],i)=><a className="feature-tile" href={`#/${id}`} key={id}><span className="eyebrow">0{i+1}</span><h2>{label}</h2><p>{id==="forms"?"Read, fill, and review signed-in forms.":"Draft an answer directly below every question."}</p><span>Explore →</span></a>)}</div><p>{hostedMode?"Signed-in Google Forms require the ApplyPilot browser extension.":"Personal features currently run with your local ApplyPilot backend and browser companion."}</p></>:<GoogleSignIn register={page==="register"}/>}</main></>;
  if(!account&&!demoMode)return <>{navigation}<main className="workspace">{authLoading?<p role="status">Checking your session…</p>:<><p role="alert">{authError}</p><GoogleSignIn register={false}/></>}</main></>;
  if (demoMode === null)
    return (
      <>{navigation}<main className="workspace">
        <div className="badge">APPLYPILOT</div>
        <p role="status">
          {configError ||
            "Connecting to the backend… Free hosting can take a minute to wake up."}
        </p>
        {configError && (
          <>
            <button type="button" onClick={() => window.location.reload()}>
              Retry
            </button>{" "}
            {!hostedMode&&<button
              type="button"
              className="secondary"
              onClick={() => void switchApi("local")}
            >
              Connect local app
            </button>}{" "}
            {localMode && (
              <button
                type="button"
                className="secondary"
                onClick={() => void switchApi("hosted")}
              >
                Return to hosted demo
              </button>
            )}
          </>
        )}
      </main></>
    );
  return (
    <>{navigation}<main className="workspace">
      {authError&&<p role="alert">{authError}</p>}
      <header>
        <div className="badge">APPLYPILOT</div>
        <span className="status">{status}</span>
      </header>
      {demoMode && (
        <section>
          <strong>Public synthetic demo</strong>
          <p>
            This demo uses a fixed sample résumé and prewritten example
            response; no AI provider is called. Do not enter personal
            information. Gmail, uploads, job imports and the local companion are
            disabled.
          </p>
          <button type="button" onClick={() => void switchApi("local")}>
            Connect local app
          </button>
          <p>
            Install and start the local app first, then allow loopback or local
            network access when your browser prompts you.
          </p>
          {setupUrl.startsWith("https://") && (
            <p>
              <a href={setupUrl} target="_blank" rel="noreferrer">
                Local app setup instructions
              </a>
            </p>
          )}
          {linkError && (
            <p role="alert" className="error">
              {linkError}
            </p>
          )}
        </section>
      )}
      {localMode && (
        <section>
          <strong>Connected to your local app</strong>
          <p>
            Personal processing and browser tools run through your computer. An
            AI provider is contacted only if you configure it and grant consent.
          </p>
          <button
            type="button"
            className="secondary"
            onClick={() => void switchApi("hosted")}
          >
            Return to hosted demo
          </button>
        </section>
      )}
      {<div className="page-heading"><span className="eyebrow">YOUR WORKSPACE</span><h1>{pages.find(([id])=>id===page)?.[1]||({profile:"Profile & résumé",templates:"Your templates",connections:"Browser setup"} as Record<string,string>)[page]||"Page not found"}</h1>{!pages.some(([id])=>id===page)&&!["profile","templates","connections"].includes(page)&&<a href="#/home">Return to home</a>}</div>}
      {demoMode&&page!=="answers"&&<p className="notice">This feature requires the local app. Start your local app to continue, or <a href="#/answers">try the answer demo</a>.</p>}
      {!demoMode && (
        <>
          {!hostedMode&&<div hidden={!["email","profile","templates"].includes(page)}><EmailComposer resumeFile={resumeFile} profilePage={["profile","templates"].includes(page)} view={page} /></div>}
          <div hidden={page!=="jobs"}>
          <JobImport
            url={jobUrl}
            setUrl={setJobUrl}
            onDescription={setJobContext}
            onQuestions={(text)=>{setQuestions(text);window.location.hash="/answers"}}
          />
          </div><div hidden={page!=="forms"}><GoogleFormsWorkspace api={api} apiFetch={fetch} resume={resume} consent={consent} onConsent={setConsent} /></div><div hidden={!["jobs","connections"].includes(page)}>
          <Companion
            page={page}
            resume={resume}
            consent={consent}
            onConsent={setConsent}
            onUse={(text)=>{setQuestions(text);window.location.hash="/answers"}}
            preparedAnswers={answers}
            jobUrl={jobUrl}
            resumeFile={resumeFile}
          /></div>
        </>
      )}
      <form onSubmit={submit} hidden={!["answers","profile"].includes(page)}>
        <section hidden={page!=="profile" && Boolean(resume)}>
          <h2>1. Your résumé</h2>
          <p>
            {demoMode
              ? "This sample profile is synthetic."
              : "Upload a PDF or DOCX résumé. You can review and correct the extracted text before proceeding."}
          </p>
          {!demoMode && (
            <input
              aria-label="Upload PDF or DOCX resume"
              type="file"
              accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void upload(f);
                e.currentTarget.value = "";
              }}
            />
          )}
          {!demoMode && resumeFile && (
            <p>
              Selected: {resumeFile.name}. Editing extracted text does not
              change the original file used for attachments.
            </p>
          )}
          <label htmlFor="resume">Résumé text</label>
          <textarea
            id="resume"
            readOnly={demoMode}
            required
            minLength={20}
            maxLength={20000}
            value={resume}
            onChange={(e) => setResume(e.target.value)}
            placeholder="Paste or review your résumé here…"
            rows={9}
          />
        </section>
        <section hidden={page!=="answers"}>
          <p className="resume-summary">{resumeFile?`Résumé: ${resumeFile.name}`:"Using the résumé text below"} · <a href="#/profile">Manage résumé</a></p>
          <h2>Application questions</h2>
          <label htmlFor="job-context">Job description (optional)</label>
          <textarea
            id="job-context"
            maxLength={12000}
            rows={5}
            value={jobContext}
            onChange={(e) => setJobContext(e.target.value)}
            placeholder="Paste a job description or import one above."
          />
          <p>Enter one question per line, up to 10 questions.</p>
          <label htmlFor="questions">Questions</label>
          <textarea
            id="questions"
            required
            value={questions}
            onChange={(e) => setQuestions(e.target.value)}
            placeholder="Describe a project you are proud of.
Why are you interested in this role?"
            rows={5}
          />
          {!demoMode && (
            <label className="consent">
              <input
                type="checkbox"
                checked={consent}
                onChange={(e) => setConsent(e.target.checked)}
              />{" "}
              I agree to send this résumé, job description, questions, and any
              follow-up details to the configured AI provider when AI mode is
              enabled.
            </label>
          )}
          <button disabled={busy}>
            {busy ? "Preparing…" : "Prepare answers"}
          </button>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
        </section>
      </form>
      
      <div hidden={page!=="jobs"}><JobComparison
        resume={resume}
        jobContext={jobContext}
        consent={consent}
      /></div>
      {page==="answers" && answers.length > 0 && (
        <section>
          <h2>3. Review your answers</h2>
          <p>
            {mode === "demo"
              ? "Demo mode uses a prewritten example when available and asks for more information otherwise. No AI provider is called."
              : "AI drafts may include unsupported claims or motivations. Edit them to reflect your own experience and views before using them."}
          </p>
          {answers.map((a, i) => (
            <article key={i}>
              <h3>{a.question}</h3>
              <label htmlFor={`answer-${i}`}>Your answer</label>
              <textarea
                id={`answer-${i}`}
                rows={5}
                value={a.answer}
                onChange={(e) =>
                  setAnswers((prev) =>
                    prev.map((x, j) =>
                      j === i ? { ...x, answer: e.target.value } : x,
                    ),
                  )
                }
              />
              {a.needs_input && (
                <>
                  <p className="notice">
                    More information needed: {a.follow_up}
                  </p>
                  {!demoMode && (
                    <FollowUp
                      question={a.question}
                      prompt={a.follow_up}
                      resume={resume}
                      jobContext={jobContext}
                      consent={consent}
                      onComplete={(detail) =>
                        setAnswers((prev) =>
                          prev.map((x, j) =>
                            j === i ? { ...x, answer: detail } : x,
                          ),
                        )
                      }
                      onRevision={(answer) =>
                        setAnswers((prev) =>
                          prev.map((x, j) => (j === i ? answer : x)),
                        )
                      }
                    />
                  )}
                </>
              )}
              {a.evidence.length > 0 && (
                <div>
                  <strong>Provided evidence</strong>
                  <ul>
                    {a.evidence.map((x, j) => (
                      <li key={j}>{x}</li>
                    ))}
                  </ul>
                </div>
              )}
              <button
                type="button"
                className="secondary"
                onClick={() => void navigator.clipboard.writeText(a.answer)}
              >
                Copy answer
              </button>
            </article>
          ))}
        </section>
      )}
    </main></>
  );
}
createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
