"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { apiFetch } from "@/lib/api";
import { buttonClass, primaryButtonClass } from "@/components/buttonClass";

/** Home page links. Anything but a confirmed session shows the signed-out links. */
export function HomeNav() {
  const [signedIn, setSignedIn] = useState(false);

  useEffect(() => {
    let active = true;
    apiFetch("/auth/me", { cache: "no-store" }).then(
      () => active && setSignedIn(true),
      () => undefined,
    );
    return () => {
      active = false;
    };
  }, []);

  return (
    <nav aria-label="Main" className="flex flex-wrap gap-3">
      {signedIn ? (
        <Link href="/dashboard" className={primaryButtonClass}>
          Go to dashboard
        </Link>
      ) : (
        <>
          <Link href="/register" className={primaryButtonClass}>
            Create account
          </Link>
          <Link href="/login" className={buttonClass}>
            Sign in
          </Link>
        </>
      )}
    </nav>
  );
}
