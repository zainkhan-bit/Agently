import Link from "next/link";
import type { ReactNode } from "react";

import { brand } from "@/config/brand";

/** The frame of the sign-in and signup pages: the wordmark above one quiet panel. */
export function AuthFrame({ children }: { children: ReactNode }) {
  return (
    <main className="flex flex-1 flex-col items-center justify-center px-5 py-16">
      <div className="flex w-full max-w-sm flex-col gap-6">
        <Link href="/" className="flex items-center gap-2 self-center font-semibold tracking-tight">
          <span aria-hidden="true" className="size-2.5 rounded-[3px] bg-accent" />
          {brand.name}
        </Link>
        <div className="rounded-xl border border-line bg-surface p-6 sm:p-8">{children}</div>
      </div>
    </main>
  );
}
