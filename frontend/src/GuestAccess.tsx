import { useEffect, useRef, useState } from "react";
import { startGuest, type GuestSession } from "./api";

declare global {
  interface Window {
    turnstile?: {
      render: (node: HTMLElement, options: {
        sitekey: string;
        size: "flexible";
        callback: (token: string) => void;
        "error-callback": () => void;
        "expired-callback": () => void;
      }) => string;
      remove: (id: string) => void;
    };
  }
}

export function GuestAccess({ onReady }: { onReady: (session: GuestSession) => void }) {
  const container = useRef<HTMLDivElement>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let stopped = false;
    let submitted = false;
    let widget: string | undefined;
    const fail = () => {
      if (!stopped && !submitted) setError("Verification failed. Please retry.");
    };
    const render = () => {
      if (stopped || !container.current || !window.turnstile) return;
      widget = window.turnstile.render(container.current, {
        sitekey: import.meta.env.VITE_TURNSTILE_SITE_KEY,
        size: "flexible",
        "error-callback": fail,
        "expired-callback": fail,
        callback: (token) => {
          if (stopped || submitted) return;
          submitted = true;
          setError("");
          setBusy(true);
          startGuest(token).then(
            (session) => { if (!stopped) onReady(session); },
            (cause: unknown) => {
              if (!stopped) setError(cause instanceof Error ? cause.message : "Sign-in failed.");
            },
          );
        },
      });
    };
    let script = document.querySelector<HTMLScriptElement>("script[data-guest-check]");
    if (window.turnstile) render();
    else {
      if (!script) {
        script = document.createElement("script");
        script.dataset.guestCheck = "true";
        script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
        document.head.appendChild(script);
      }
      script.addEventListener("load", render);
      script.addEventListener("error", fail);
    }
    const timer = window.setTimeout(fail, 45000);
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      script?.removeEventListener("load", render);
      script?.removeEventListener("error", fail);
      if (widget !== undefined) window.turnstile?.remove(widget);
    };
  }, [onReady]);

  return (
    <main className="candidate-shell">
      <section className="panel interview-panel walkthrough">
        <p className="eyebrow">LIVE DEMO</p>
        <h1 className="question-heading">Your private workspace</h1>
        <p className="muted">Keep this tab open to return to your roles and reports. Access expires after 24 hours.</p>
        <div ref={container} />
        <div role="status">
          {error || (busy ? "Opening your workspace..." : "Checking your browser...")}
        </div>
        {error && <button className="button primary" onClick={() => location.reload()}>Retry</button>}
        <a href="#/">Back to the sample interview</a>
      </section>
    </main>
  );
}
