import Link from "next/link";

import { brand } from "@/config/brand";

/** On every page: the documents everyone can read before and after signing up. */
export function SiteFooter() {
  return (
    <footer className="border-t border-current/20 px-4 py-4 text-sm">
      <nav aria-label="Legal" className="mx-auto flex max-w-5xl flex-wrap gap-x-4 gap-y-1">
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
