"use client";

import Link from "next/link";

import { buttonClass } from "@/components/buttonClass";
import { ErrorRetry } from "@/components/ErrorRetry";
import { PageHeading } from "@/components/PageHeading";
import { WorkspaceMissing } from "@/features/workspaces/WorkspaceMissing";
import { ApiError, apiSend } from "@/lib/api";
import { clearUnsaved, confirmLeave } from "@/lib/unsavedChanges";
import { usePageRouter } from "@/lib/usePageRouter";

import { AgentForm, type AgentFields } from "./AgentForm";
import { AgentMissing } from "./AgentMissing";
import { agentPath } from "./paths";
import { sameTools } from "./tools";
import type { Agent } from "./types";
import { useAgent } from "./useAgent";
import { Loading } from "@/components/Skeleton";

export function EditAgent({ workspaceId, agentId }: { workspaceId: string; agentId: string }) {
  const router = usePageRouter();
  const { state, load } = useAgent(workspaceId, agentId);

  if (state.kind === "loading") return <Loading label="Loading agent…" />;
  if (state.kind === "workspace missing") return <WorkspaceMissing />;
  if (state.kind === "missing") return <AgentMissing workspaceId={workspaceId} />;
  if (state.kind === "error") return <ErrorRetry message={state.message} onRetry={load} />;

  const { agent } = state;
  const path = agentPath(workspaceId, agent.id);

  async function save({ tools = [], ...values }: AgentFields) {
    // Sent only when changed: a tool that has left the server since must not block other edits.
    const changedTools = sameTools(tools, agent.tools) ? {} : { tools };
    await apiSend<Agent>("PATCH", path, { version: agent.version, ...values, ...changedTools });
    clearUnsaved();
    document.getElementById("content")?.focus();
    router.replace(path);
  }

  function loadLatest() {
    if (!confirmLeave()) return;
    clearUnsaved();
    document.getElementById("content")?.focus();
    load();
  }

  function errorHelp(error: unknown) {
    if (!(error instanceof ApiError) || error.code !== "version_conflict") return null;
    return (
      <>
        <a href={path} target="_blank" rel="noopener" className="self-start text-sm text-muted underline hover:text-fg">
          Open the latest version (new tab)
        </a>
        <button type="button" onClick={loadLatest} className={buttonClass}>
          Discard my text and load the latest
        </button>
      </>
    );
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeading
        title={`Edit agent: ${agent.name}`}
        className="break-words whitespace-pre-wrap"
      >
        Edit {agent.name}
      </PageHeading>
      {agent.status === "archived" ? (
        <>
          <p>An archived agent cannot be edited. Restore it first.</p>
          <Link href={path} className="self-start text-sm text-muted underline hover:text-fg">
            Back to the agent
          </Link>
        </>
      ) : (
        <AgentForm
          initial={{
            name: agent.name,
            purpose: agent.purpose ?? "",
            description: agent.description ?? "",
            instructions: agent.instructions,
            general_answers: agent.general_answers,
            tools: agent.tools,
          }}
          workspaceId={workspaceId}
          submitLabel="Save changes"
          cancelHref={path}
          checkHint="open the agent in a new tab to see."
          onSave={save}
          errorHelp={errorHelp}
        />
      )}
    </div>
  );
}
