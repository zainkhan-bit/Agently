/** A document an answer cites. Both null when the document was deleted since. */
export type Source = { name: string | null; page: number | null };

/** Message text was written by a person or a model: render it as text only, never as HTML. */
export type ChatMessage = {
  id: string;
  sequence: number;
  role: "user" | "assistant";
  content: string;
  agent_version: number | null;
  /** Set for what the person sent: repeating it can never store it twice. */
  request_id: string | null;
  created_at: string;
  /** Answers only: the documents it cites, checked by the server, first cited first. */
  sources: Source[];
  /** Answers only: tools that gave a result, once each, in order. Absent from older servers. */
  tools_used?: string[];
};

export type MessagePage = { items: ChatMessage[]; next_before: number | null };

export type Conversation = {
  id: string;
  agent_id: string;
  message_count: number;
  created_at: string;
  updated_at: string;
};

export type ConversationPage = { items: Conversation[]; total: number };

export type Answer = { message: ChatMessage; answer: ChatMessage };

/**
 * A sensitive tool call waiting for, or decided by, the person. The summary was written from the
 * model's arguments: render it as text only, never as HTML. It is set only while pending.
 */
export type Approval = {
  id: string;
  tool_name: string;
  status: "pending" | "approved" | "denied" | "expired";
  summary: string | null;
  expires_at: string;
  decided_at: string | null;
  created_at: string;
  /** The person's message whose answer asked for it, and that answer once stored. */
  message_sequence: number;
  answer_sequence: number | null;
  /** That answer waits now: decide, then continue or discard it. */
  waiting: boolean;
};
