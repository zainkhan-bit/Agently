import Link from "next/link";
import type { ReactNode } from "react";

import { legal } from "@/config/legal";

/** The frame of a legal document: a readable column, its title and the date it last changed. */
export function LegalPage({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="mx-auto flex w-full max-w-[42.5rem] flex-1 flex-col gap-4 px-5 py-14 [&_a]:underline [&_a]:underline-offset-2 [&_h2]:mt-6 [&_h2]:text-lg [&_h2]:font-semibold [&_li]:ml-5 [&_li]:list-disc [&_li]:pl-1 [&_ul]:flex [&_ul]:flex-col [&_ul]:gap-2">
      <p>
        <Link href="/" className="text-sm text-muted hover:text-fg">
          ← Home
        </Link>
      </p>
      <h1 className="text-3xl font-semibold tracking-tight">{title}</h1>
      <p className="text-sm text-muted">Last updated {legal.updated}.</p>
      {children}
    </main>
  );
}
