# Security policy

## Reporting a vulnerability

Please report security problems privately, not in a public issue: use GitHub's **private vulnerability reporting** on this repository ("Security" tab, then "Report a vulnerability").

Include what you found, how to reproduce it, and what an attacker could do with it. Test only against your own local copy or a test deployment you run yourself. Do not access other people's data, do not degrade the service for others, and do not use real users' accounts.

You can expect an acknowledgement within a few days, and a note when a fix ships. Please give us reasonable time to fix the problem before you disclose it.

## Scope

In scope: this repository's backend (`backend/`), frontend (`frontend/`) and their documented configuration. Especially:

- access to another workspace's or another person's data (agents, conversations, notes, documents, approvals, runs, usage);
- authentication, sessions and account deletion;
- prompt injection that makes the model use a tool it should not, or act outside the person's own data;
- private text (messages, notes, documents, tool arguments) reaching logs, errors or other people.

Out of scope: findings that need a compromised machine or a malicious workspace owner acting on their own workspace, missing hardening with no demonstrated impact, and denial of service by volume.

## How this project handles security

- Tenant isolation is tested for every route by a generated matrix (`backend/tests/test_tenant_isolation.py`).
- Secrets come only from the environment; logs carry ids and error classes, never private text.
- Dependencies are pinned; CI runs on every push and pull request.
- The operator's runbook, including key rotation and restore, is `docs/RUNBOOK.md`.
