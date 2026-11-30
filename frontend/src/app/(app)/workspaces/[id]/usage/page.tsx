import type { Metadata } from "next";

import { UsageView } from "@/features/usage/UsageView";

export const metadata: Metadata = { title: "Usage" };

export default async function UsagePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <UsageView key={id} id={id} />;
}
