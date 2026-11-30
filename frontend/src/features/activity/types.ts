export type Status =
  | "running"
  | "succeeded"
  | "failed"
  | "cancelled"
  | "timed_out"
  | "waiting_approval";

export type Run = {
  id: string;
  agent_id: string;
  agent_name: string;
  agent_version: number;
  status: Status;
  error_code: string | null;
  started_at: string;
  finished_at: string | null;
  duration_ms: number | null;
  tools_used: string[];
  model_calls: number;
  /** An estimate in nano-dollars; null when a call's cost is unknown. */
  cost_nano_usd: number | null;
};

export type RunPage = { items: Run[]; next_before: string | null };

export type Counts = {
  month: string;
  runs: number;
  by_status: Record<Status, number>;
  people: number;
  agents: number;
};
