"use client";

import { useEffect, useRef, useState } from "react";

import { TURNSTILE_SCRIPT, turnstileSiteKey } from "@/config/turnstile";

type RenderOptions = {
  sitekey: string;
  action?: string;
  theme?: "auto" | "light" | "dark";
  callback: (token: string) => void;
  "expired-callback": () => void;
  "error-callback": () => void;
};

declare global {
  interface Window {
    turnstile?: {
      render: (container: HTMLElement, options: RenderOptions) => string;
      remove: (widgetId: string) => void;
    };
  }
}

let loading: Promise<void> | null = null;

function loadScript(): Promise<void> {
  if (window.turnstile) return Promise.resolve();
  loading ??= new Promise<void>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = TURNSTILE_SCRIPT;
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => {
      loading = null; // let a later render try again
      script.remove();
      reject(new Error("turnstile script failed to load"));
    };
    document.head.appendChild(script);
  });
  return loading;
}

/**
 * Cloudflare's human check. Calls onToken with a token once it passes, and with null when the
 * token expires or the check fails. A token is good for one request: change `resetKey` after
 * each attempt to get a fresh widget.
 */
export function Turnstile({
  action,
  resetKey,
  onToken,
}: {
  action: "signup" | "login";
  resetKey: number;
  onToken: (token: string | null) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const report = useRef(onToken);
  report.current = onToken;
  const [unavailable, setUnavailable] = useState(false);
  // The widget failed (wrong domain for the key, blocked frame, network): offer a fresh one.
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);
  const siteKey = turnstileSiteKey();

  useEffect(() => {
    if (!siteKey) return;
    let widgetId: string | undefined;
    let gone = false;
    report.current(null);
    setFailed(false);
    loadScript().then(
      () => {
        if (gone || !box.current || !window.turnstile) return;
        setUnavailable(false);
        widgetId = window.turnstile.render(box.current, {
          sitekey: siteKey,
          action,
          theme: "auto",
          callback: (token) => report.current(token),
          "expired-callback": () => report.current(null),
          "error-callback": () => {
            report.current(null);
            setFailed(true);
          },
        });
      },
      () => {
        if (!gone) setUnavailable(true);
      },
    );
    return () => {
      gone = true;
      if (widgetId && window.turnstile) window.turnstile.remove(widgetId);
    };
  }, [siteKey, action, resetKey, retry]);

  if (!siteKey) {
    return <p role="alert">The human check is not set up on this server, so this form cannot be sent.</p>;
  }
  return (
    <div className="flex flex-col gap-1">
      <div ref={box} data-testid="turnstile" />
      {failed && (
        <p role="alert">
          The human check did not work.{" "}
          <button type="button" className="underline" onClick={() => setRetry((count) => count + 1)}>
            Try it again
          </button>
        </p>
      )}
      {unavailable && (
        <p role="alert">The human check could not load. Check your connection, then reload the page.</p>
      )}
    </div>
  );
}
