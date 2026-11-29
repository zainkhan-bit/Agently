/** The same paths in the app and, under /api, on the server, except describe. */
export const agentsPath = (workspaceId: string) =>
  `/workspaces/${encodeURIComponent(workspaceId)}/agents`;

export const agentPath = (workspaceId: string, agentId: string) =>
  `${agentsPath(workspaceId)}/${encodeURIComponent(agentId)}`;

export const versionsPath = (workspaceId: string, agentId: string) =>
  `${agentPath(workspaceId, agentId)}/versions`;

export const versionPath = (
  workspaceId: string,
  agentId: string,
  versionId: string,
) => `${versionsPath(workspaceId, agentId)}/${encodeURIComponent(versionId)}`;

export const chatsPath = (workspaceId: string, agentId: string) =>
  `${agentPath(workspaceId, agentId)}/conversations`;

export const chatPath = (
  workspaceId: string,
  agentId: string,
  conversationId: string,
) => `${chatsPath(workspaceId, agentId)}/${encodeURIComponent(conversationId)}`;

export const knowledgePath = (workspaceId: string, agentId: string) =>
  `${agentPath(workspaceId, agentId)}/knowledge`;

export const memoryPath = (workspaceId: string, agentId: string) =>
  `${agentPath(workspaceId, agentId)}/memory`;

/** On the server only: the agent's documents. */
export const sourcesPath = (workspaceId: string, agentId: string) =>
  `${agentPath(workspaceId, agentId)}/sources`;

export const describePath = (workspaceId: string) =>
  `${agentsPath(workspaceId)}/new/describe`;

/** On the server only. */
export const builderPath = (workspaceId: string) =>
  `/workspaces/${encodeURIComponent(workspaceId)}/agent-builder`;
