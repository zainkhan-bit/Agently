import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import PrivacyPage from "@/app/privacy/page";
import TermsPage from "@/app/terms/page";

import { unfilledPlaceholders } from "@/config/legal";

import { SiteFooter } from "./SiteFooter";

afterEach(cleanup);

describe("legal pages", () => {
  it("lists the placeholders a production deploy must fill in", () => {
    expect(unfilledPlaceholders({ operator: "[OPERATOR NAME]", email: "hi@example.com" })).toEqual([
      "operator",
    ]);
    expect(unfilledPlaceholders({ operator: "Jane Doe", note: "a [bracket] inside" })).toEqual([]);
  });

  it("links both documents from the footer", () => {
    render(<SiteFooter />);
    const nav = screen.getByRole("navigation", { name: "Legal" });
    expect(nav).toContainElement(screen.getByRole("link", { name: "Privacy Policy" }));
    expect(screen.getByRole("link", { name: "Privacy Policy" })).toHaveAttribute("href", "/privacy");
    expect(screen.getByRole("link", { name: "Terms of Use" })).toHaveAttribute("href", "/terms");
  });

  it("states the beta's limits and Gemini's role in the privacy policy", () => {
    render(<PrivacyPage />);
    expect(screen.getByRole("heading", { level: 1, name: "Privacy Policy" })).toBeInTheDocument();
    const text = document.body.textContent ?? "";
    expect(text).toContain("18 or older");
    expect(text).toContain("European Economic Area, the United Kingdom or Switzerland");
    expect(text).toContain("Google (Gemini API)");
    expect(text).toContain("free tier of Google's Gemini API");
    expect(text).toContain("people at Google may read them");
    expect(text).toContain("Do not enter personal or confidential information");
    expect(text).toContain("Cloudflare (Turnstile)");
    expect(text).toContain("Database backups: about 1 day,");
    expect(text).toContain("Server logs: about 7 days.");
  });

  it("states the age and region limits in the terms", () => {
    render(<TermsPage />);
    const text = document.body.textContent ?? "";
    expect(screen.getByRole("heading", { level: 1, name: "Terms of Use" })).toBeInTheDocument();
    expect(text).toContain("18 or older");
    expect(text).toContain("United Kingdom or Switzerland");
    expect(text).toContain("Google may review them");
    expect(text).toContain("Do not enter personal or confidential information");
  });
});
