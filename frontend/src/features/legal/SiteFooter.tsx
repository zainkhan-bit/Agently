import Link from "next/link";

import { brand } from "@/config/brand";

/** On every page: the documents everyone can read before and after signing up. `root` marks the
 * one in the root layout, which hides on app pages that show their own in the page column. */
export function SiteFooter({ root = false }: { root?: boolean }) {
  return (
    <footer
      className={`border-t border-line px-5 py-5 text-xs text-muted ${root ? "site-footer-root" : ""}`}
    >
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
