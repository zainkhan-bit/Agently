/** A document an agent was given. `name` was written by a person: render it as text only. */
export type KnowledgeSource = {
  id: string;
  agent_id: string;
  name: string;
  kind: "pdf" | "docx" | "txt" | "md";
  size_bytes: number;
  status: "pending" | "processing" | "ready" | "failed";
  error_code: string | null;
  /** Why processing failed, in fixed words from the server. */
  error_message: string | null;
  created_at: string;
  updated_at: string;
};

export type SourcePage = { items: KnowledgeSource[]; total: number };

/** An agent has at most this many documents, so one page holds them all. */
export const SOURCES_PAGE = 100;

export const STATUS_LABEL: Record<KnowledgeSource["status"], string> = {
  pending: "Waiting to be processed",
  processing: "Processing…",
  ready: "Ready",
  failed: "Failed",
};
