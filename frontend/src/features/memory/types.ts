/** A note one person keeps for one agent. `text` was written by that person: render it as text. */
export type Note = {
  id: string;
  text: string;
  /** The conversation and message it was saved from; both null when typed or that conversation is gone. */
  from_conversation: string | null;
  from_sequence: number | null;
  created_at: string;
  updated_at: string;
};

/** The caller's own memory for one agent. Nobody else's notes are ever in it. */
export type Memory = {
  enabled: boolean;
  max_notes: number;
  max_chars: number;
  notes: Note[];
};
