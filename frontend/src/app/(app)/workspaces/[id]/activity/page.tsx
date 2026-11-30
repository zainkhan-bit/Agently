import type { Metadata } from "next";

import { ActivityView } from "@/features/activity/ActivityView";

export const metadata: Metadata = { title: "Activity" };

export default async function ActivityPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <ActivityView key={id} id={id} />;
}
