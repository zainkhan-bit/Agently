import Link from "next/link";
import type { ReactNode } from "react";

import { legal } from "@/config/legal";

/** The frame of a legal document: a readable column, its title and the date it last changed. */
export function LegalPage({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="mx-auto flex max-w-2xl flex-col gap-4 px-4 py-12 [&_h2]:mt-4 [&_h2]:text-xl [&_h2]:font-semibold [&_li]:ml-6 [&_li]:list-disc [&_a]:underline">
      <p>
        <Link href="/">← Home</Link>
      </p>
      <h1 className="text-3xl font-bold">{title}</h1>
      <p className="text-sm">Last updated {legal.updated}.</p>
      {children}
    </main>
  );
}
