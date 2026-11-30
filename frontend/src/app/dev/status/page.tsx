import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { ServiceStatus } from "@/features/system/ServiceStatus";

export const metadata: Metadata = { title: "Service status" };

/** For developers only: whether the backend and database answer. Not in production builds. */
export default function DevStatusPage() {
  if (process.env.NODE_ENV === "production") notFound();
  return (
    <main className="mx-auto flex w-full max-w-2xl flex-1 flex-col gap-6 px-5 py-16">
      <h1 className="text-2xl font-semibold tracking-tight">Service status</h1>
      <ServiceStatus />
    </main>
  );
}
