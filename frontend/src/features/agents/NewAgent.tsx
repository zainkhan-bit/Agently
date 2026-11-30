"use client";

import Link from "next/link";

import { PageHeading } from "@/components/PageHeading";
import { useWorkspace } from "@/features/workspaces/useWorkspace";
import { WorkspaceMissing } from "@/features/workspaces/WorkspaceMissing";
import { ErrorRetry } from "@/components/ErrorRetry";
import { apiPost } from "@/lib/api";
import { clearUnsaved } from "@/lib/unsavedChanges";
import { usePageRouter } from "@/lib/usePageRouter";

import { AgentForm } from "./AgentForm";
import { agentPath, agentsPath, describePath } from "./paths";
import type { Agent } from "./types";
import { useBuilder } from "./useBuilder";
import { Loading } from "@/components/Skeleton";

const EMPTY = {
  name: "",
  purpose: "",
  description: "",
  instructions: "",
  general_answers: false,
  tools: [],
};

export function NewAgent({ workspaceId }: { workspaceId: string }) {
  const router = usePageRouter();
  // Nobody should fill in a form for a workspace they cannot use.
  const { state, load } = useWorkspace(workspaceId);
  const { builder } = useBuilder(workspaceId);

  if (state.kind === "loading") return <Loading label="Loading…" />;
  if (state.kind === "missing") return <WorkspaceMissing />;
  if (state.kind === "error") {
    return <ErrorRetry message={state.message} onRetry={() => void load()} />;
  }
  const path = agentsPath(workspaceId);
  return (
    <div className="flex flex-col gap-6">
      <PageHeading title="New agent">New agent</PageHeading>
      {builder === "available" && (
        <p>
          Not sure what to write?{" "}
          <Link href={describePath(workspaceId)} className="underline">
            Describe your agent and get a draft
          </Link>
        </p>
      )}
      <AgentForm
        initial={EMPTY}
        submitLabel="Create agent"
        cancelHref={path}
        checkHint="look in My Agents before trying again."
        workspaceId={workspaceId}
        onSave={async (values) => {
          const { data } = await apiPost<Agent>(path, values);
          clearUnsaved();
          document.getElementById("content")?.focus();
          router.replace(agentPath(workspaceId, data.id));
        }}
      />
    </div>
  );
}
