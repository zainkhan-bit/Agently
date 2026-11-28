import type { Metadata } from "next";

import { KnowledgeView } from "@/features/knowledge/KnowledgeView";

export const metadata: Metadata = { title: "Knowledge" };

type Props = { params: Promise<{ id: string; agentId: string }> };

export default async function KnowledgePage({ params }: Props) {
  const { id, agentId } = await params;
  return <KnowledgeView key={`${id} ${agentId}`} workspaceId={id} agentId={agentId} />;
}
