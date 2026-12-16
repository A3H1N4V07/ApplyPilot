import { useEffect, useRef } from "react";

/* Google's own sign-in button (Google Identity Services). */
export default function GoogleButton({ clientId, onCredential }: { clientId: string; onCredential: (credential: string) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const callback = useRef(onCredential);
  callback.current = onCredential;

  useEffect(() => {
    let cancelled = false;
    const render = () => {
      const google = (window as any).google?.accounts?.id;
      if (cancelled || !google || !box.current) return;
      google.initialize({ client_id: clientId, callback: (response: { credential: string }) => callback.current(response.credential) });
      google.renderButton(box.current, { theme: "filled_black", size: "large", shape: "pill", text: "continue_with", logo_alignment: "left", width: 300 });
    };
    const existing = document.getElementById("google-gsi") as HTMLScriptElement | null;
    if (existing) {
      if ((window as any).google?.accounts?.id) render(); else existing.addEventListener("load", render);
    } else {
      const script = document.createElement("script");
      script.id = "google-gsi";
      script.src = "https://accounts.google.com/gsi/client";
      script.async = true;
      script.addEventListener("load", render);
      document.head.append(script);
    }
    return () => { cancelled = true; };
  }, [clientId]);

  return <div ref={box} className="google-slot" />;
}
