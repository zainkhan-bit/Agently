import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";

import { brand } from "@/config/brand";
import { SiteFooter } from "@/features/legal/SiteFooter";

import "./globals.css";

// Self-hosted by Next at build time: no request to Google from visitors' browsers.
const geist = Geist({ subsets: ["latin"], variable: "--font-geist", display: "swap" });
const geistMono = Geist_Mono({ subsets: ["latin"], variable: "--font-geist-mono", display: "swap" });

export const metadata: Metadata = {
  title: { default: brand.name, template: `%s | ${brand.name}` },
  description: brand.description,
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className={`${geist.variable} ${geistMono.variable}`}>
      <body className="flex min-h-screen flex-col">
        {children}
        <SiteFooter root />
      </body>
    </html>
  );
}
