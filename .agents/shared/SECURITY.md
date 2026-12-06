# Security and data rules for agents and contributors

Owner rule (2026-12-06): **we use the user's own tokens only for what the user asked, and we collect no information outside the user's machine.**

## Data

- Nothing leaves the machine because of this project: no telemetry, analytics, crash reports, usage uploads, or update pings. No code path may send prompts, code, file contents, usage numbers or settings anywhere.
- The shipped guard makes **no network calls at all** (a test enforces this for the Claude provider). It reads only local files the agent itself writes.
- Never read prompts, transcripts or code to build features.

## Tokens and keys

- Tokens belong to the user. Use one only for the exact task the user named, and only the token the user placed in `.agents/.secrets/.env` for that purpose.
- Ask for the credential at the start of a task, never at the end (see memory "ask logins upfront"). The user pastes it into `.env` themselves; never into chat.
- Read tokens from the environment via `.agents/scripts/with_secrets.py`. Never print, log, echo, commit, store elsewhere, put in URLs or test fixtures, or include in commit messages.
- Send a token only to the one service it was issued for (for example GitHub's API for a GitHub token). Never to a third party, never to any server we run.
- Prefer fine-grained, repo-limited, short-lived tokens. Tell the user to revoke it when the task is done.
- Never type a user's password, never use Git's stored login or a browser session the user did not offer for the task, never read provider login files or keychains.
- A token for a provider's own account (for example a Claude subscription token used to ask Anthropic for usage) is **not** allowed in the guard: removed 2026-12-06 for terms reasons (`LEGAL.md`). Re-adding needs the owner's written approval and a terms check.

## Local safety

- Installer edits only our own entries in the agent's settings, with a backup; refuses invalid JSON; honours admin policy (`SCOPES.md`).
- The dashboard (planned) binds to loopback only, uses a random per-run token, checks Host and Origin, and serves no external requests (`DASHBOARD.md`).
- Hooks fail open and always exit 0; they are guardrails, not a security boundary.
- `python .agents/scripts/check_secrets.py` must pass before every commit and in CI.

Report vulnerabilities as described in the root `SECURITY.md`.
