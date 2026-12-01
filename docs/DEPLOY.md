# Deploying the beta — Neon, Railway, Vercel

How to put Agently online for the open beta (about 20 people): the database on **Neon**, the API and the document worker as two services on **Railway**, the website on **Vercel**. Follow the parts in order; each ends with a check. Day-to-day operation (logs, restores, raising the beta's size, rotating keys) is in `docs/RUNBOOK.md`.

```
visitor ──HTTPS──> Vercel (Next.js pages, /api/* rewrite + middleware)
                      │  adds X-Agently-Client-IP + X-Agently-Proxy-Secret
                      ▼
               Railway "api" (uvicorn, migrates on start) ──┐
               Railway "worker" (python -m app.worker) ─────┼──> Neon PostgreSQL
                                                            │     (uploaded files too)
               Google Gemini API, Cloudflare Turnstile <────┘
```

Railway's dashboard and docs change often. Where a setting's name below differs from what you see, look for the same setting nearby. Every setting is also listed in "All environment variables" at the end.

## Before you start

You need accounts at Neon, Railway, Vercel, Cloudflare (free) and Google AI Studio, and the repository on GitHub. Then:

1. **Fill in the legal placeholders.** Edit `frontend/src/config/legal.ts` (operator name, contact email, country, database region, backup and log days), read both documents (`/privacy`, `/terms`), commit and push. A Vercel production build stops while any placeholder is left. See "Must fix before any deployment" in `PROJECT_STATUS.md`.
2. **Generate three secrets** (each a different value; never commit them, never paste them in chat or tickets):

   ```
   python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```

   - `TOOL_FINGERPRINT_KEY` (API): keys the fingerprints of tool arguments. Keep it stable.
   - `PROXY_SHARED_SECRET` (API **and** Vercel, the same value): proves a request came through Vercel.
   - `METRICS_TOKEN` (API, optional): for `/api/internal/metrics`. Leave unset to switch it off.
3. **Gemini (beta: free tier).** In Google AI Studio, create an API key. The beta runs on the **free tier**: production allows it only with `ALLOW_FREE_GEMINI_IN_PRODUCTION=true`, logs a warning at every start, and every place people type says that Google may use and review what is sent. The Privacy Policy and Terms say the same. Free-tier rate limits apply; the app's own spend limits still count calls. Nobody under 18, and no users in the EEA, UK or Switzerland (ADR-0006). **Before real customers:** enable billing (the paid tier), set a monthly spending cap in AI Studio first, set `GEMINI_TIER=paid`, remove `ALLOW_FREE_GEMINI_IN_PRODUCTION`, and update the legal pages.
4. **Cloudflare Turnstile:** dashboard → Turnstile → Add widget. Name it, add the hostname you will use on Vercel (for example `agently-beta.vercel.app`; you can add it after part 3 too), mode **Managed**. Copy the **site key** (public) and the **secret key**.

## 1. Neon (database)

1. Create a project. PostgreSQL **17** (15 or newer is required). Pick the region closest to where you will run Railway (for example AWS US East with Railway US East). Write the region into `legal.ts` (`databaseRegion`).
2. **Connection string for the app.** Dashboard → Connect → turn **Connection pooling off** (the direct host, without `-pooler`). The API and worker keep their own small pools, migrations take a session lock, and the code relies on transaction-level settings, so use the direct connection for both services. Copy it, then change its start from `postgresql://` to `postgresql+psycopg://` (the driver the app uses). Keep `?sslmode=require` (and `&channel_binding=require` if present). This is `DATABASE_URL`.
3. **Enable pgvector** (needed later for the embedding retriever; harmless now). In the SQL Editor, on the database the app uses:

   ```sql
   CREATE EXTENSION IF NOT EXISTS vector;
   SELECT extname, extversion FROM pg_extension WHERE extname = 'vector';
   ```

   The second query must return one row. Retrieval keeps using PostgreSQL full-text search until the embedding retriever exists (ADR-0007); nothing in the app uses `vector` yet.
4. **Backups.** Neon keeps a restore window (point-in-time restore) whose length depends on the plan; check yours under the project's settings and write the number of days into `legal.ts` (`backupDays`). If it is shorter than a few days, also take a daily dump to storage you control (`docs/RUNBOOK.md`, "Backups and restore"). Uploaded files are in the database (`KNOWLEDGE_FILE_STORE=database`), so a dump holds everything.
5. **Things Neon does not let you set:** `log_error_verbosity = terse` (it needs a superuser). Neon's PostgreSQL logs are not exposed to you, so this is accepted for the beta; recorded in `PROJECT_STATUS.md`.
6. **Size and compute.** Uploaded files count toward the database's storage. On a small plan, set `KNOWLEDGE_STORAGE_LIMIT_PER_WORKSPACE_BYTES` lower (for example `20000000`, 20 MB). The worker checks the job queue every few seconds, so the database never scales to zero while the worker runs; check that your plan's compute hours cover a month of that.

**Check:** `psql "<the direct string, with postgresql:// at the start>" -c "select version();"` answers.

## 2. Railway (API and worker)

Both services build the same image from `backend/Dockerfile`; the variable `PROCESS` chooses what runs (`backend/start.sh`):

- `PROCESS=web`: runs `alembic upgrade head`, then the API with `uvicorn --no-proxy-headers` on Railway's `$PORT`. **Only this service migrates.** `backend/migrations/env.py` takes a PostgreSQL advisory lock, so a second copy (a restart, a second replica) waits instead of migrating at the same time.
- `PROCESS=worker`: waits until the database schema is current (`python -m scripts.wait_for_schema`, up to 10 minutes), then runs `python -m app.worker`. It never migrates.

Railway's "Config as Code" files (`railway.toml`) are deprecated and cannot be used by new services, so this repository has none: the settings below are made in the dashboard.

### 2.1 The API service

1. New Project → Deploy from GitHub repo → choose the repository. Rename the service **`api`**.
2. Settings:
   - **Source → Root Directory:** `/backend`. Railway then finds `backend/Dockerfile` and builds with it.
   - **Region:** the same as Neon.
   - **Deploy → Healthcheck Path:** `/api/health/ready` (answers 200 once the database is reachable; the worker is reported, not required).
   - **Deploy → Restart Policy:** On Failure.
   - **Watch Paths** (optional): `/backend/**`, so frontend-only changes do not redeploy it.
3. Variables (see the table at the end for what each is):

   ```
   PROCESS=web
   ENVIRONMENT=production
   DATABASE_URL=<from Neon, postgresql+psycopg://...>
   ALLOWED_ORIGINS=["https://<your-app>.vercel.app"]
   TRUSTED_PROXY_HOPS=0
   PROXY_SHARED_SECRET=<generated>
   TOOL_FINGERPRINT_KEY=<generated>
   TURNSTILE_SECRET_KEY=<from Cloudflare>
   MODEL_PROVIDER=gemini
   GEMINI_API_KEY=<from AI Studio>
   GEMINI_TIER=free
   ALLOW_FREE_GEMINI_IN_PRODUCTION=true
   KNOWLEDGE_FILE_STORE=database
   MAX_ACCOUNTS=25
   DATABASE_CONNECT_TIMEOUT_SECONDS=10
   ```

   You do not know the Vercel address yet: put a placeholder in `ALLOWED_ORIGINS` and correct it in part 3.
4. **Settings → Networking → Generate Domain.** Note the address (`https://<api>.up.railway.app`): it is Vercel's `BACKEND_URL`.
5. Deploy. In the deploy logs you should see the migrations (`Running upgrade ... -> 0020`), then `Uvicorn running`.

**Check:** `https://<api>.up.railway.app/api/health/ready` answers `{"status":"ready","checks":{"database":"ok","worker":...}}`. `/api/docs` answers 404 (production has no interactive docs).

### 2.2 The worker service

1. In the same project: + New → GitHub Repo → the same repository. Rename it **`worker`**.
2. Settings: **Root Directory** `/backend`, the same **Region**, **Restart Policy** On Failure. **No domain, no healthcheck** (it serves no HTTP). Watch Paths `/backend/**` (optional).
3. Variables:

   ```
   PROCESS=worker
   ENVIRONMENT=production
   DATABASE_URL=<the same as the API>
   KNOWLEDGE_FILE_STORE=database
   ```

   Railway can share these instead of copying: project Shared Variables, or references such as `${{api.DATABASE_URL}}`.
4. Deploy. The logs show `waiting for the API to migrate the database` at most briefly, then the worker's start.

**Check:** `/api/health/ready` on the API now reports `"worker": "ok"`.

### 2.3 Why `TRUSTED_PROXY_HOPS=0` (research, 2026-11-30)

The throttles count sign-in and signup attempts per client address, so the backend must learn each visitor's real address and must not believe one a client made up.

- Railway's edge sets `X-Real-IP` and `X-Forwarded-For`, but Railway publishes no proxy address ranges, its staff's answers disagree on whether `X-Forwarded-For` is replaced or appended to, the number of hops in front of the service is not fixed (a CDN layer sometimes appears), and staff advise against picking an `X-Forwarded-For` entry by position. Counting hops is therefore not reliable on Railway.
- In this deployment Railway's client is Vercel anyway: every visitor would appear as one of Vercel's addresses.
- So: `TRUSTED_PROXY_HOPS=0` (ignore `X-Forwarded-For`), and Vercel passes the visitor's address in `X-Agently-Client-IP` together with `PROXY_SHARED_SECRET` (`frontend/src/middleware.ts`). The backend believes that address only when the secret matches, compared in constant time (`backend/app/core/client_ip.py`). On Vercel, `x-forwarded-for` is set by Vercel and any copy the visitor sends is overwritten, so the visitor cannot choose it.
- Anyone who calls the Railway address directly, without the secret, is counted under Railway's edge address: such callers share one bucket and cannot pose as anyone else.

Sources: Railway Station threads "Which client-address headers does the Railway edge set", "X-Forwarded-For behavior — edge overwrite vs. client-append", "Does the edge strip client X-Forwarded-For?" (station.railway.com); Vercel docs "Request headers" (vercel.com/docs/headers/request-headers).

## 3. Vercel (website)

1. Add New → Project → import the repository. **Root Directory:** `frontend`. Framework: Next.js (detected). Leave the build command as it is.
2. Environment Variables, for the **Production** environment only:

   ```
   BACKEND_URL=https://<api>.up.railway.app
   NEXT_PUBLIC_TURNSTILE_SITE_KEY=<from Cloudflare>
   PROXY_SHARED_SECRET=<the same value as on the API>
   ```

   `BACKEND_URL` and `NEXT_PUBLIC_TURNSTILE_SITE_KEY` are read **when the site is built**: after changing them, redeploy.

   **Never give `PROXY_SHARED_SECRET` to Preview deployments.** A preview builds whatever code its branch holds; with the secret, anyone able to deploy a preview could read it and then name any address they like to the API, getting around every per-address limit. Keep Vercel's Git Fork Protection on (Project Settings → Git), so pull requests from forks of this public repository do not deploy with your variables. Previews then run without the secret: their visitors share one throttling bucket, which is fine for testing.
3. Deploy. If the build stops with "Fill in frontend/src/config/legal.ts", do "Before you start" step 1.
4. Note the address (`https://<your-app>.vercel.app`, or your own domain once added). Then:
   - On Railway's `api` service, set `ALLOWED_ORIGINS=["https://<your-app>.vercel.app"]` (a JSON list; add your own domain too if you add one). Railway redeploys.
   - In Cloudflare Turnstile, make sure the widget's hostnames include that address.

Preview deployments get other addresses: sign-in and signup only work on addresses listed in `ALLOWED_ORIGINS` and in the Turnstile widget.

If you put your own domain on Vercel, point its DNS straight at Vercel ("DNS only" if the domain is on Cloudflare). Behind Cloudflare's proxy, Vercel would see Cloudflare as the visitor and pass that address on.

**Rotating `PROXY_SHARED_SECRET`:** set the new value on Railway's `api` first, then on Vercel and redeploy the site. Between the two, visitors share one throttling bucket and the API logs `a request named a client address without the right proxy secret` (at most once a minute); do it at a quiet time.

## 4. First-deploy smoke test

Do these in a private browser window, in order. Stop at the first failure (`docs/RUNBOOK.md`, "Common failures").

1. `https://<api>.up.railway.app/api/health/ready`: `database: ok`, `worker: ok`.
2. The Vercel address opens the home page; its footer links the Privacy Policy and the Terms, with no `[` placeholders left.
3. `/register`: the Cloudflare check appears and passes (no "For testing only" text: that means a test key). Without ticking the box, signup is refused with a message. With the box ticked, signup opens your workspace.
4. Sign out, then sign in. Then enter a wrong password three times: the fourth try asks for the human check, and the right password with the check signs in.
5. **Gate: do not invite anyone until this passes.** In the API's logs on Railway, the `login_failed` events show **your own** public address (compare with a "what is my IP" site), not a Vercel or Railway one. If they show something else, or the log says `without the right proxy secret`, `PROXY_SHARED_SECRET` differs between Vercel and Railway (or is missing on Vercel), and every visitor would share one bucket: signup would stop for everyone after 5 an hour.
6. Create an agent with the builder, and chat with it: an answer arrives (Gemini works). The Usage page shows the call.
7. Upload a small `.txt` document to the agent: within a minute its status becomes Ready (the worker reads it from the database). Ask a question it answers from the document, with a citation.
8. Response headers on a page and on `/api/auth/me`: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`.
9. `https://<api>.up.railway.app/api/internal/metrics` without the token: 404.
10. Delete the test account on the Account page; signing in with it fails afterwards.
11. Set up monitoring: an uptime check on `/api/health/ready` every few minutes, alerting you by email (Railway, or any uptime service).
12. Do one restore test before inviting people (`docs/RUNBOOK.md`, "Backups and restore").

## All environment variables

Generate secrets with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. "Required" means the service does not start, or does not work, without it.

### Railway `api` (PROCESS=web)

| Variable | Required | Value / how to get it |
|---|---|---|
| `PROCESS` | yes | `web` |
| `ENVIRONMENT` | yes | `production` (also the default, as a safety net) |
| `DATABASE_URL` | yes | Neon direct connection string, starting `postgresql+psycopg://` |
| `ALLOWED_ORIGINS` | yes | JSON list of the site's addresses, e.g. `["https://agently-beta.vercel.app"]` |
| `TRUSTED_PROXY_HOPS` | yes | `0` (section 2.3). Production refuses to start without an explicit value |
| `PROXY_SHARED_SECRET` | yes on this setup | generated, 32+ characters; the same value on Vercel |
| `TOOL_FINGERPRINT_KEY` | yes | generated, 32+ characters; keep it stable |
| `TURNSTILE_SECRET_KEY` | yes while `MAX_ACCOUNTS` > 0 | Cloudflare Turnstile widget's secret key; test keys are refused |
| `MODEL_PROVIDER` | yes for AI | `gemini` |
| `GEMINI_API_KEY` | yes for AI | Google AI Studio key on a billed project |
| `GEMINI_TIER` | yes for AI | `free` for the beta; `paid` before real customers |
| `ALLOW_FREE_GEMINI_IN_PRODUCTION` | yes with `GEMINI_TIER=free` | `true` for the beta: production refuses the free tier without it, and logs a warning with it |
| `KNOWLEDGE_FILE_STORE` | yes on Railway | `database` (the worker is another machine) |
| `MAX_ACCOUNTS` | no (25) | the beta's size; `0` closes signup (runbook) |
| `DATABASE_CONNECT_TIMEOUT_SECONDS` | no (3) | `10` on Neon, whose compute may be waking up |
| `GEMINI_MODEL` | no (`gemini-3.5-flash-lite`) | one of the models the app knows |
| `PROVIDER_SPEND_LIMIT_DAILY` / `PROVIDER_SPEND_LIMIT_MONTHLY` | no (1 / 10 US$) | the app's own spend caps, below the cap set in AI Studio |
| `METRICS_TOKEN` | no | generated; without it `/api/internal/metrics` is 404 |
| `KNOWLEDGE_STORAGE_LIMIT_PER_WORKSPACE_BYTES` | no (200000000) | lower on a small database plan, e.g. `20000000` |
| `LOG_LEVEL` / `LOG_FORMAT` | no (`INFO` / `json`) | |
| `LOGIN_CAPTCHA_AFTER_FAILURES`, `CAPTCHA_CHECK_LIMIT_PER_IP` | no (3 / 30) | runbook, "The human check" |
| `RAILWAY_DEPLOYMENT_DRAINING_SECONDS` | no | `25`: lets requests in progress finish when a redeploy stops the old API (uvicorn waits up to 20 seconds) |
| `PORT` | set by Railway | do not set it yourself |

Every other setting in `backend/app/core/config.py` has a safe default.

### Railway `worker` (PROCESS=worker)

| Variable | Required | Value |
|---|---|---|
| `PROCESS` | yes | `worker` |
| `ENVIRONMENT` | yes | `production` |
| `DATABASE_URL` | yes | the same as the API |
| `KNOWLEDGE_FILE_STORE` | yes | `database` (the same as the API) |
| `SCHEMA_WAIT_SECONDS` | no (600) | how long it waits for the API's migrations |
| `DATABASE_CONNECT_TIMEOUT_SECONDS` | no (3) | `10` on Neon, as on the API |
| `RAILWAY_DEPLOYMENT_DRAINING_SECONDS` | no | `70`: lets a running document finish before a redeploy stops the old worker (a stopped job is retried anyway) |
| `LOG_LEVEL` / `LOG_FORMAT` | no | |

If you change a knowledge limit (`KNOWLEDGE_*`) on the API, set the same value on the worker.

### Vercel (Production)

| Variable | Required | Value |
|---|---|---|
| `BACKEND_URL` | yes | `https://<api>.up.railway.app` (read at build time) |
| `NEXT_PUBLIC_TURNSTILE_SITE_KEY` | yes | Turnstile widget's site key (public; read at build time) |
| `PROXY_SHARED_SECRET` | yes | the same value as on the API (server-side only, never sent to browsers) |

`VERCEL` and `VERCEL_ENV` are set by Vercel itself.
