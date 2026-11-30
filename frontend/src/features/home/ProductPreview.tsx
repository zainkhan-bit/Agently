import { MessageItem } from "@/features/chat/MessageItem";
import type { ChatMessage } from "@/features/chat/types";

// A static example, drawn with the chat's own message component: no request, no image.
const QUESTION: ChatMessage = {
  id: "example-question",
  sequence: 1,
  role: "user",
  content: "When do you open on Saturdays?",
  agent_version: null,
  request_id: null,
  created_at: "2026-11-28T09:00:00Z",
  sources: [],
};

const ANSWER: ChatMessage = {
  id: "example-answer",
  sequence: 2,
  role: "assistant",
  content: "On Saturdays we open at ten and close at four.",
  agent_version: 1,
  request_id: null,
  created_at: "2026-11-28T09:00:02Z",
  sources: [{ name: "opening-hours.txt", page: null }],
};

/** What an answer looks like: a question, the agent's reply and the document it came from. */
export function ProductPreview() {
  return (
    <figure aria-labelledby="preview-caption" className="rounded-xl border border-line bg-surface p-5">
      <figcaption id="preview-caption" className="mb-4 text-sm text-muted">
        An example: an agent answering from a shop&apos;s own document.
      </figcaption>
      <ol aria-label="Example conversation" className="flex flex-col gap-5">
        <MessageItem message={QUESTION} agentName="Shop helper" showTime={false} />
        <MessageItem message={ANSWER} agentName="Shop helper" showTime={false} />
      </ol>
    </figure>
  );
}
