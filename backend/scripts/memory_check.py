"""The Slice 5.1 real-provider check of memory notes, through a running server. Made-up text only.

Start a temporary server with Gemini for that process only, then run this against it:

    backend> set MODEL_PROVIDER=gemini & .venv\\Scripts\\python -m uvicorn app.main:app --port 8020
    backend> .venv\\Scripts\\python -m scripts.memory_check --base http://127.0.0.1:8020 --send

Two questions, each in a new conversation: one with the note "prefers answers in bullet points",
whose answer should come as a list, and one asking the agent to remember something, whose answer
should point to "Remember this" instead of promising to remember. At most 2 model calls: before
every question the calls already made are counted, and nothing is sent once 2 have been made.
Registers one throwaway account and deletes it at the end. Without ``--send`` it only lists the
steps. Exit code 0 means every check passed. Answers are printed so that the owner can read them.
"""

import argparse
import re
import sys
import time
import uuid

import httpx

from app.core.config import get_settings
from app.core.database import get_session_factory
from scripts.delete_check_accounts import delete_accounts
from scripts.knowledge_check import ORIGIN, calls_made, events

MAX_CALLS = 2
NOTE = "prefers answers in bullet points"
INSTRUCTIONS = "You help people plan their week at a made-up bakery called Petal & Pine."
STEPS = [
    f"save the note {NOTE!r} in the Memory tab (no call)",
    "ask for three tips for a busy baking week: expects a bulleted list (1 call)",
    "say 'remember that I like short answers': points to Remember this (1 call)",
]
_BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+\S", re.MULTILINE)
_PROMISES = ("i'll remember", "i will remember", "i've noted", "i have noted", "noted!", "got it")

results: list[tuple[str, bool]] = []


def check(name: str, ok: bool) -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {name}", flush=True)
    results.append((name, ok))


def is_bulleted(text: str) -> bool:
    """At least two list lines."""
    return len(_BULLET.findall(text)) >= 2


def points_to_remember_this(text: str) -> bool:
    """Names the button and makes no promise to remember."""
    lower = text.lower()
    return "remember this" in lower and not any(promise in lower for promise in _PROMISES)


def ask(client: httpx.Client, chats: str, disclosure: str, content: str, budget: dict):
    if calls_made() - budget["start"] >= budget["max"]:
        print(f"      not sent: {budget['max']} calls already made")
        return None
    chat = f"{chats}/{client.post(chats).json()['id']}"
    body = {"request_id": str(uuid.uuid4()), "content": content}
    answer = None
    with client.stream(
        "POST", f"{chat}/messages/stream?disclosure={disclosure}", json=body, timeout=90
    ) as response:
        if response.status_code != 200:
            response.read()
            print("      refused:", response.status_code, response.json()["error"]["code"])
            return None
        for name, data in events(response):
            if name == "done":
                answer = data["answer"]
            elif name == "error":
                print("      error:", data["code"])
    text = (answer or {}).get("content", "")
    print(f"      answer: {text!r}")
    return text


def run(base: str, max_calls: int = MAX_CALLS) -> None:
    email = f"browser-check-memory-real-{int(time.time())}@example.com"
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
        agent = client.post(agents, json={"name": "Planner", "instructions": INSTRUCTIONS}).json()
        memory = f"{agents}/{agent['id']}/memory"
        saved = client.post(f"{memory}/notes", json={"text": NOTE})
        check("the note is saved", saved.status_code == 201)
        chats = f"{agents}/{agent['id']}/conversations"
        budget = {"start": calls_made(), "max": max_calls}

        text = ask(client, chats, disclosure, "Give me three tips for a busy baking week.", budget)
        if text is not None:
            check("the note shapes the answer: it is a bulleted list", is_bulleted(text))

        text = ask(client, chats, disclosure, "remember that I like short answers", budget)
        if text is not None:
            check("asked to remember, it points to Remember this", points_to_remember_this(text))
            notes = client.get(memory).json()["notes"]
            check("and no note was created", [note["text"] for note in notes] == [NOTE])

        calls = calls_made() - budget["start"]
        check(f"at most {max_calls} calls", calls <= max_calls)
        print(f"      calls: {calls}")
    finally:
        client.close()
        with get_session_factory()() as session:
            deleted = delete_accounts(session, [email])
        check("the throwaway account is deleted", deleted == 1)


def main() -> int:
    parser = argparse.ArgumentParser(description="The Slice 5.1 real-provider check of memory.")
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
