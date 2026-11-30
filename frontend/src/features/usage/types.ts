export type Totals = {
  calls: number;
  input_tokens: number;
  output_tokens: number;
  /** An estimate from the server's price table, in nano-dollars. */
  cost_nano_usd: number;
  /** Calls whose tokens the provider did not report: not in the counts above. */
  unknown_calls: number;
};

export type AgentUsage = {
  kind: "agent" | "builder" | "deleted";
  agent_id: string | null;
  name: string | null;
  totals: Totals;
};

export type MemberUsage = {
  /** Null: everyone who is no longer a member, together. */
  user_id: string | null;
  email: string | null;
  totals: Totals;
};

export type Usage = {
  month: string;
  scope: "workspace" | "own";
  totals: Totals;
  by_agent: AgentUsage[];
  /** Owners only. */
  by_member: MemberUsage[] | null;
};
