"""The Slice 5.4 real-provider check of approvals, through a running server. Made-up text only.

Start a temporary server with Gemini for that process only, then run this against it:

    backend> set MODEL_PROVIDER=gemini & .venv\\Scripts\\python -m uvicorn app.main:app --port 8020
    backend> .venv\\Scripts\\python -m scripts.approvals_check --base http://127.0.0.1:8020 --send

One agent with save_memory_note. One message asks it to remember two things as two notes: the
model should ask for two notes in one reply, so the answer pauses (1 call). The note about metric
units is approved and the other denied, then the answer continues with no tools (1 call). At most
2 model calls: a paused answer ends its first call, and the continuation offers no tools. Nothing
more is sent once 2 calls have been made. Registers one throwaway account and deletes it at the
end. Without ``--send`` it only lists the steps. Exit code 0 means every check passed.
"""

import argparse
import sys
import time
import uuid

import httpx

from app.core.config import get_settings
from app.core.database import get_session_factory
from scripts.delete_check_accounts import delete_accounts
from scripts.knowledge_check import ORIGIN, calls_made, events

MAX_CALLS = 2
INSTRUCTIONS = "You help the staff of a made-up bakery called Petal & Pine with their preferences."
ASK = (
    "Please remember two separate things about me, as two separate notes: I prefer metric units, "
    "and my favourite bread is rye."
)
STEPS = [
    "create an agent with save_memory_note enabled (no call)",
    f"ask {ASK!r}: expects the answer to pause with two requests (1 call)",
    "approve the metric note, deny the rye note (no call)",
    "continue the answer: expects only the metric note saved (1 call)",
]

results: list[tuple[str, bool]] = []


def check(name: str, ok: bool) -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {name}", flush=True)
    results.append((name, ok))


def split(approvals: list[dict]) -> tuple[dict | None, list[dict]]:
    """The request about metric units, and the others."""
    metric = next((a for a in approvals if "metric" in (a.get("summary") or "").lower()), None)
    return metric, [a for a in approvals if a is not metric]


def stream(client: httpx.Client, url: str, body: dict | None, budget: dict):
    if calls_made() - budget["start"] >= budget["max"]:
        print(f"      not sent: {budget['max']} calls already made")
        return None
    with client.stream("POST", url, json=body, timeout=90) as response:
        if response.status_code != 200:
            response.read()
            print("      refused:", response.status_code, response.json()["error"]["code"])
            return None
        return list(events(response))


def run(base: str, max_calls: int = MAX_CALLS) -> None:
    email = f"browser-check-approvals-real-{int(time.time())}@example.com"
    client = httpx.Client(base_url=base, headers={"Origin": ORIGIN}, timeout=30)
    try:
        password = f"check {uuid.uuid4()}"
        registered = client.post(
            "/api/auth/register",
            json={
                "email": email,
                "password": password,
                "captcha_token": "XXXX.DUMMY.TOKEN.XXXX",
                "accept_terms": True,
            },
        )
        check("a throwaway account is registered", registered.status_code == 201)
        workspace = client.get("/api/workspaces").json()[0]["id"]
        builder = client.get(f"/api/workspaces/{workspace}/agent-builder").json()
        check("the server uses Gemini", builder.get("disclosure", "none") != "none")
        disclosure = builder["disclosure"]
        agents = f"/api/workspaces/{workspace}/agents"
        agent = client.post(
            agents,
            json={"name": "Keeper", "instructions": INSTRUCTIONS, "tools": ["save_memory_note"]},
        ).json()
        check(
            "an agent with save_memory_note is created", agent.get("tools") == ["save_memory_note"]
        )
        chats = f"{agents}/{agent['id']}/conversations"
        chat = f"{chats}/{client.post(chats).json()['id']}"
        memory = f"{agents}/{agent['id']}/memory"
        budget = {"start": calls_made(), "max": max_calls}

        body = {"request_id": str(uuid.uuid4()), "content": ASK}
        found = stream(client, f"{chat}/messages/stream?disclosure={disclosure}", body, budget)
        paused = next((data for name, data in found or [] if name == "approval"), None)
        check("the answer pauses for approval", paused is not None)
        if paused is not None:
            approvals = paused["approvals"]
            for approval in approvals:
                print(f"      request: {approval['tool_name']}: {approval['summary']!r}")
            metric, others = split(approvals)
            check("one request is the metric note", metric is not None)
            check("and another one asks for a second note", len(others) >= 1)
            check("nothing is saved before approval", client.get(memory).json()["notes"] == [])
            for approval, approve in [(metric, True)] + [(other, False) for other in others]:
                if approval is not None:
                    decided = client.post(
                        f"{chat}/approvals/{approval['id']}/decision", json={"approve": approve}
                    )
                    check(
                        f"{'approved' if approve else 'denied'}: {approval['summary']!r}",
                        decided.status_code == 200,
                    )
            rest = stream(
                client, f"{chat}/approvals/continue?disclosure={disclosure}", None, budget
            )
            done = next((data for name, data in rest or [] if name == "done"), None)
            check("the answer goes on and is stored", done is not None)
            if done is not None:
                print(f"      answer: {done['answer']['content']!r}")
            saved = [note["text"] for note in client.get(memory).json()["notes"]]
            print(f"      notes: {saved}")
            check(
                "only the approved note is saved", len(saved) == 1 and "metric" in saved[0].lower()
            )
            check("the denied one is not", not any("rye" in text.lower() for text in saved))

        calls = calls_made() - budget["start"]
        check(f"at most {max_calls} calls", calls <= max_calls)
        print(f"      calls: {calls}")
    finally:
        client.close()
        with get_session_factory()() as session:
            deleted = delete_accounts(session, [email])
        check("the throwaway account is deleted", deleted == 1)


def main() -> int:
    parser = argparse.ArgumentParser(description="The Slice 5.4 real-provider check of approvals.")
    parser.add_argument("--base", default="http://127.0.0.1:8020")
    parser.add_argument("--send", action="store_true", help="really run it against the server")
    parser.add_argument(
        "--max-calls",
        type=int,
        default=MAX_CALLS,
        choices=range(MAX_CALLS + 1),
        help=f"what is left of the owner's allowance of {MAX_CALLS} calls",
    )
    arguments = parser.parse_args()
    if not arguments.send:
        print("Steps:", *STEPS, sep="\n  ")
        print("Nothing was sent. Add --send to run it against", arguments.base)
        return 0
    get_settings()
    run(arguments.base, arguments.max_calls)
    return 0 if results and all(ok for _, ok in results) else 1


if __name__ == "__main__":
    sys.exit(main())
