# Runbook — Agently

How to run, watch and repair the server. For setting up a development machine, see `README.md`. The commands are written for Windows PowerShell from `backend/`; on Linux use `.venv/bin/...`.

To deploy the beta (Neon, Railway, Vercel), follow `docs/DEPLOY.md`; it also lists every environment variable. On Railway, the API runs `alembic upgrade head` itself when it starts (`backend/start.sh`), and the worker waits for it; the commands below are for running the processes yourself.

## The three processes

| Process | Start | Stop | Needed for |
|---|---|---|---|
| API (FastAPI) | `.venv\Scripts\uvicorn app.main:app --port 8000 --no-proxy-headers` | Ctrl+C or SIGTERM | everything |
| Worker | `.venv\Scripts\python -m app.worker` | Ctrl+C or SIGTERM: the running job finishes first, then it removes its heartbeat and logs `worker stopped` | processing uploaded knowledge files |
| Frontend (Next.js) | `npm run build` then `npm run start` (from `frontend/`); `npm run dev` for development | Ctrl+C | the web interface |

- Run migrations before starting a new version: `.venv\Scripts\alembic upgrade head`. Migrations are additive unless their header says otherwise; read the header first.
- `--no-proxy-headers` is required on the API (see `README.md`). In production, put an edge proxy that appends to `X-Forwarded-For` in front and set `TRUSTED_PROXY_HOPS`.
- Several workers may run; each job is claimed by one. Stopping the worker never loses a job: a job left `running` by a crash is retried when its lease runs out.

## Health and metrics

- `GET /api/health`: the process is up. Touches nothing else.
- `GET /api/health/ready`: 200 when the database answers, 503 otherwise. It also reports the worker:
  - `ok`: a worker beat within the last 150 seconds. Workers beat every 15 seconds between jobs, and one job may take up to two minutes (its lease).
  - `stale`: the newest beat is older. A worker hung or died without a clean stop. Both sides use the database's clock.
  - `none`: no worker is running.
  - `unknown`: the heartbeat could not be read (the database is down).

  Readiness does not fail on the worker: chat works without it, only uploads wait.
- `GET /api/internal/metrics` with `Authorization: Bearer <METRICS_TOKEN>`: request counts by route template and status class, server errors, model call latency by purpose (count, failures, total and max milliseconds), jobs by status and the worker status. Without `METRICS_TOKEN` set, the route answers 404 to everyone. Counts are per API process and reset on restart: with several API processes, read each one (or scrape them all). Use a long random token, and keep it out of logs and chat.

## Logs

- One JSON object per line (`LOG_FORMAT=json`, the default): `time`, `level`, `logger`, `message`, `request_id`, and `exception` (the class name only).
- Every response carries `X-Request-ID`, and every error body has `request_id`. To follow one request, search the logs for that id. A caller may send its own safe id in `X-Request-ID`.
- Logs never hold message text, notes, tool arguments or results, passwords, keys or provider error messages. An exception is logged by its class only. Keep it that way: do not add `repr()` of requests or rows to log lines.
- `LOG_FORMAT=text` gives plain lines for reading locally. `LOG_LEVEL=DEBUG` is safe: the HTTP and database libraries stay quiet.
- On the database server, set `log_error_verbosity = terse`, or PostgreSQL may log refused rows, message text included.

## Common failures

| Symptom | Likely cause | What to do |
|---|---|---|
| `/api/health/ready` 503, `database: unavailable` | PostgreSQL down, wrong `DATABASE_URL`, network | Check the database is running and reachable; the log line names only the error class. Restart the API once it is back (connections recover on their own). |
| `database: not_configured` | `DATABASE_URL` missing | Set it in the environment (never commit it). |
| `worker: none` or `stale`, uploads stay `pending` | No worker, or it hung | Start the worker. If `stale` lasts more than a few minutes, stop the old process (SIGTERM, then kill) and start a new one. Stale rows are forgotten after a day. |
| Uploads end `failed` with `processing_failed` | A file the extractor could not read, or too large | Expected for bad files; the person sees the reason. Repeated failures for good files: check the worker's log lines for that job id (worker lines have no request id). |
| Chat says "The AI provider is not available" | Provider outage, wrong key, or the spending limit | Check the API log for `provider call refused (daily spending limit)` or `(monthly ...)`. Raise `PROVIDER_SPEND_LIMIT_DAILY`/`_MONTHLY` only on purpose. A key problem: see the next section. |
| Chat answers "Sample answer, made without AI" | `MODEL_PROVIDER=mock` | Production refuses to start with the mock; locally it is intended. |
| Many 429 responses | Login, signup, draft or message throttles | Normal under abuse. If everyone is throttled at once, the client IP is wrong: check the proxy and `TRUSTED_PROXY_HOPS`. |
| API refuses to start with a `RuntimeError` | A production safety check | The message names the setting (for example `TOOL_FINGERPRINT_KEY`, `TRUSTED_PROXY_HOPS`, the Gemini tier). Fix the setting; do not weaken the check. |
| An answer waits for approval forever | The person never decided | They can approve, deny or discard it; requests expire after `TOOL_APPROVAL_MINUTES`. |

## Rotating the Gemini key

The key is read from `GEMINI_API_KEY` at start, and only from the environment or `backend/.env` (never committed).

1. In Google AI Studio, create a new key for the same project. Keep the old one for now.
2. Put the new key in the server's environment (or its secret store). Never paste it into chat, tickets or logs.
3. Restart the API processes one at a time. Each reads the key once at start.
4. Send one test message with an agent and check that it is answered (and, with one API process, that `/api/internal/metrics` counts the chat call as not failed).
5. Delete the old key in AI Studio. If the old key may have leaked, delete it first and accept a short outage.
6. On the paid tier, check the spending cap in AI Studio is still set (ADR-0006). The beta runs on the free tier (`ALLOW_FREE_GEMINI_IN_PRODUCTION=true`), which has rate limits and no bill.

## Backups and restore

PostgreSQL holds everything except uploaded files, which live under `KNOWLEDGE_STORAGE_DIR` (default `backend/var/knowledge`); back up both together.

**Back up** (daily at least, and before every migration):

```
pg_dump --format=custom --no-owner --file agently-YYYYMMDD.dump "<database url without the +psycopg part>"
```

Copy the dump and the storage directory to storage the server cannot delete (with `KNOWLEDGE_FILE_STORE=database`, as on Railway, uploaded files are in the database and the dump holds them; there is no storage directory to copy). Dumps hold private conversations: encrypt them and limit who can read them.

**Restore** (into an empty database, with the API and worker stopped):

1. Create the database: `createdb agently_restore`.
2. `pg_restore --no-owner --dbname agently_restore agently-YYYYMMDD.dump`.
3. Restore the storage directory from the same time (only with `KNOWLEDGE_FILE_STORE=disk`).
4. Point `DATABASE_URL` at the restored database, then run `.venv\Scripts\alembic upgrade head` (a dump from an older version is upgraded; never downgrade production).
5. Start the API, check `/api/health/ready`, sign in and open a conversation. Then start the worker.

Test a restore before accepting real data, and again every few months: an untested backup is not a backup.

## Where uploaded files live (KNOWLEDGE_FILE_STORE)

- `disk` (default): in `KNOWLEDGE_STORAGE_DIR` on the API's machine. The worker must run on the same machine.
- `database`: in the `knowledge_files` table. Needed when the worker runs elsewhere, as on Railway, where each service has its own disk. Set it on **both** the API and the worker. Each file costs database space (up to `KNOWLEDGE_STORAGE_LIMIT_PER_WORKSPACE_BYTES` per workspace, 200 MB by default), so keep an eye on the database's size, and lower that limit on a small plan.
- Switching is safe for files already uploaded: a file is looked for in the other store when it is not in the current one. Files are not moved, and deleting a source still removes its file in either store (on disk, best effort, swept later).

## Resetting a password by hand (beta)

There is no email service yet: nobody can reset their own password, and there is no screen to change it. Until there is, the operator resets it on request. The danger is giving someone else's account away, so the new password only ever goes to the account's own email address.

1. **The request.** The person writes to the contact address in the Privacy Policy, **from the email address of the account**. A request from any other address is refused (reply that you can only act on mail from the account's address); never accept "I lost access to that mailbox".
2. **Check the owner.** Reply **to the account's address** (start a new email to it; do not just press reply) with a short random code, for example `python -c "import secrets; print(secrets.token_hex(3))"`, and ask them to send it back. Only an answer from that address with that code counts. This proves they can read that mailbox now, not just that someone forged its sender.
3. **Reset.** On your own computer, from `backend/`, with the production `DATABASE_URL` set for this shell only (PowerShell: `$env:DATABASE_URL = "<Neon direct string>"`; never in a file, never pasted into chat or a ticket):

   ```
   .venv\Scripts\python -m scripts.reset_password person@example.com --confirm
   ```

   It sets a random 24-character password, signs the account out on every device, forgets the account's failed sign-ins, and prints the new password **once**. Failures counted for the account together with their own network cannot be found by email (they are keyed on both, hashed), so after several failures from home they may have to wait up to 15 minutes (`LOGIN_WINDOW_MINUTES`): tell them. Without `--confirm` it changes nothing. Then close the shell (`Remove-Item Env:DATABASE_URL`).
4. **Send it** to the account's address only, in a new email. Ask them to keep it in a password manager (there is no change-password screen yet), and to tell you at once if they did not ask for it.
5. **Write down** the date, the account's id (not the password), and the email thread, in your own notes. The script logs nothing.

If the email address no longer works and the person cannot prove they own the account another way, the answer is a new account; their old one can be deleted on request from its own address, or stays until the beta ends.

## Raising the beta's size (MAX_ACCOUNTS)

`MAX_ACCOUNTS` (default 25) is how many accounts may exist at once. Once it is reached, signup answers 403 `signup_full` ("The beta is full right now…") and logs `signup_full` (no email). Existing accounts keep working, and a deleted account frees its place. `0` closes signup.

To raise it:

1. Check what you can afford first: every account can send messages, so the Gemini spend caps (`PROVIDER_SPEND_LIMIT_DAILY`, `PROVIDER_SPEND_LIMIT_MONTHLY`, and the cap in AI Studio) must cover the larger group.
2. Count the accounts now: `SELECT count(*) FROM users;`
3. Set `MAX_ACCOUNTS` to the new size on the API service (on Railway: the backend service's Variables). Only the API reads it; the worker does not.
4. Restart or redeploy the API service (settings are read at start). Railway redeploys on its own after a variable change.
5. Check: a new signup from a private window works, then delete that test account from the Account page.

Lowering it never removes anyone: it only stops new signups until the count drops below it.

## The human check (Cloudflare Turnstile)

Signup always needs it; login needs it after `LOGIN_CAPTCHA_AFTER_FAILURES` (3) failures for the account, or from the network, within `LOGIN_WINDOW_MINUTES` (15). Checks sent to Cloudflare are limited to `CAPTCHA_CHECK_LIMIT_PER_IP` (30) per network in that window.

- **"The human check is not available" (503 `captcha_unavailable`) for everyone:** Cloudflare did not answer, or refused our secret (the log says `turnstile secret refused by Cloudflare`). Check `TURNSTILE_SECRET_KEY` on the API service against the Turnstile widget in the Cloudflare dashboard, and the Cloudflare status page.
- **The widget says the domain is not allowed:** add the site's domain (the Vercel domain, and any custom domain) to the widget's hostnames in the Cloudflare dashboard. The server also refuses tokens solved on a host that is not in `ALLOWED_ORIGINS`.
- **People behind one network (an office, a phone carrier) see the check on login:** expected after three failures from that network. It costs them one click; it never locks anyone out.
- **Rotating the keys:** create the new secret in Cloudflare, set `TURNSTILE_SECRET_KEY` on the API service and `NEXT_PUBLIC_TURNSTILE_SITE_KEY` on Vercel, then redeploy both (the site key is built into the pages).
- **Closing signup** (`MAX_ACCOUNTS=0`): production may then run without a secret, and login skips the check.

## Deleting accounts left by browser checks

`.venv\Scripts\python -m scripts.delete_check_accounts --all` (development database only).
