"""The Slice 5.3 real-provider check of the built-in tools, through a running server. Made-up text.

Start a temporary server with Gemini for that process only, and at most 2 tool calls per answer
so that a tool answer can never take more than 3 model calls:

    backend> set MODEL_PROVIDER=gemini & set TOOL_CALLS_PER_TURN=2 & ^
             .venv\\Scripts\\python -m uvicorn app.main:app --port 8020
    backend> .venv\\Scripts\\python -m scripts.tools_check --base http://127.0.0.1:8020 --send ^
             --server-cap 2

Two questions, each in a new conversation. The first goes to an agent with the calculator and the
current time: it needs both tools, which the model can ask for in one reply (ask, then answer: 2
calls). The second goes to an agent without tools (1 call). At most 3 model calls in all: before
each question the calls already made are counted, and nothing is sent once 3 have been made.
Registers one throwaway account and deletes it at the end. Without ``--send`` it only lists the
steps. Exit code 0 means every check passed. Answers are printed so that the owner can read them.
"""

import argparse
import sys
import time
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from app.core.config import get_settings
from app.core.database import get_session_factory
from scripts.delete_check_accounts import delete_accounts
from scripts.knowledge_check import ORIGIN, calls_made, events

MAX_CALLS = 3
PRODUCT = 1234 * 5678  # 7006652
INSTRUCTIONS = "You help the staff of a made-up bakery called Petal & Pine with quick questions."
BOTH = (
    "Two quick things, please use your tools: what is 1234 multiplied by 5678, and what is "
    "today's date in Tokyo (time zone Asia/Tokyo)?"
)
PLAIN = "In one short sentence: what is a good name for a new sourdough loaf?"
STEPS = [
    "create an agent with the calculator and current_time tools enabled (no call)",
    f"ask {BOTH!r}: expects {PRODUCT} and Tokyo's date, used both tools (2 calls)",
    "create an agent without tools (no call)",
    f"ask {PLAIN!r}: expects an answer and no tool used (1 call)",
]

results: list[tuple[str, bool]] = []


def check(name: str, ok: bool) -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {name}", flush=True)
    results.append((name, ok))


def has_number(text: str, number: int) -> bool:
    """The number, written with or without thousands separators."""
    plain = text.replace(",", "").replace(" ", "").replace(" ", "").replace(".", "")
    return str(number) in plain


def mentions_date(text: str, day: datetime) -> bool:
    """The day of the month with its month, by name or number, or the ISO date."""
    lower = text.lower()
    if day.strftime("%Y-%m-%d") in text:
        return True
    month_named = day.strftime("%B").lower() in lower or day.strftime("%b").lower() in lower
    return str(day.day) in text and (month_named or f"{day.month}/" in text)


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
    if answer is None:
        return None
    print(f"      answer: {answer['content']!r}")
    print(f"      tools used: {answer.get('tools_used')}")
    return answer


def cap_fits(server_cap: int | None, max_calls: int) -> bool:
    """A tool answer takes at most one call per tool round plus the final one."""
    return server_cap is not None and 1 <= server_cap and server_cap + 1 <= max_calls


def run(base: str, max_calls: int = MAX_CALLS) -> None:
    email = f"browser-check-tools-real-{int(time.time())}@example.com"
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
        tooled = client.post(
            agents,
            json={
                "name": "Counter",
                "instructions": INSTRUCTIONS,
                "tools": ["calculator", "current_time"],
            },
        ).json()
        check(
            "an agent with both tools is created",
            tooled.get("tools") == ["calculator", "current_time"],
        )
        budget = {"start": calls_made(), "max": max_calls}

        answer = ask(client, f"{agents}/{tooled['id']}/conversations", disclosure, BOTH, budget)
        if answer is not None:
            text = answer["content"]
            tokyo = datetime.now(ZoneInfo("Asia/Tokyo"))
            check("the product is right", has_number(text, PRODUCT))
            check("Tokyo's date is given", mentions_date(text, tokyo))
            check(
                "both tools were used",
                sorted(answer["tools_used"]) == ["calculator", "current_time"],
            )

        plain = client.post(agents, json={"name": "Namer", "instructions": INSTRUCTIONS}).json()
        check("an agent without tools is created", plain.get("tools") == [])
        answer = ask(client, f"{agents}/{plain['id']}/conversations", disclosure, PLAIN, budget)
        if answer is not None:
            check("without tools, it answers", bool(answer["content"].strip()))
            check("and no tool was used", answer["tools_used"] == [])

        calls = calls_made() - budget["start"]
        check(f"at most {max_calls} calls", calls <= max_calls)
        print(f"      calls: {calls}")
    finally:
        client.close()
        with get_session_factory()() as session:
            deleted = delete_accounts(session, [email])
        check("the throwaway account is deleted", deleted == 1)


def main() -> int:
    parser = argparse.ArgumentParser(description="The Slice 5.3 real-provider check of tools.")
    parser.add_argument("--base", default="http://127.0.0.1:8020")
    parser.add_argument("--send", action="store_true", help="really run it against the server")
    parser.add_argument(
        "--max-calls",
        type=int,
        default=MAX_CALLS,
        choices=range(MAX_CALLS + 1),
        help=f"what is left of the owner's allowance of {MAX_CALLS} calls",
    )
    parser.add_argument(
        "--server-cap",
        type=int,
        help="the server's TOOL_CALLS_PER_TURN: one tool answer can take that many calls plus one",
    )
    arguments = parser.parse_args()
    if arguments.send and not cap_fits(arguments.server_cap, arguments.max_calls):
        print(
            "Not sent: give --server-cap with the server's TOOL_CALLS_PER_TURN; "
            f"it must be at most {arguments.max_calls - 1} so one answer stays within "
            f"{arguments.max_calls} calls."
        )
        return 2
    if not arguments.send:
        print("Steps:", *STEPS, sep="\n  ")
        print("Nothing was sent. Add --send to run it against", arguments.base)
        return 0
    get_settings()
    run(arguments.base, arguments.max_calls)
    return 0 if results and all(ok for _, ok in results) else 1


if __name__ == "__main__":
    sys.exit(main())
