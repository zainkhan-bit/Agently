import Link from "next/link";

import { brand } from "@/config/brand";

/** On every page: the documents everyone can read before and after signing up. */
export function SiteFooter() {
  return (
    <footer className="border-t border-line px-5 py-5 text-xs text-muted">
      <nav aria-label="Legal" className="mx-auto flex max-w-5xl flex-wrap justify-center gap-x-5 gap-y-1">
        <span>{brand.name} beta</span>
        <Link href="/privacy" className="underline">
          Privacy Policy
        </Link>
        <Link href="/terms" className="underline">
          Terms of Use
        </Link>
      </nav>
    </footer>
  );
}
