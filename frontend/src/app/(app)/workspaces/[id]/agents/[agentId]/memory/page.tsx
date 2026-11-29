import type { Metadata } from "next";

import { MemoryView } from "@/features/memory/MemoryView";

export const metadata: Metadata = { title: "Memory" };

type Props = { params: Promise<{ id: string; agentId: string }> };

export default async function MemoryPage({ params }: Props) {
  const { id, agentId } = await params;
  return (
    <MemoryView key={`${id} ${agentId}`} workspaceId={id} agentId={agentId} />
  );
}
