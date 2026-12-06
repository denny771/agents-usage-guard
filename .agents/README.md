# .agents: context for AI agents working in this repo

If you are a coding agent (Claude Code, Codex, Gemini, anything else) helping a human contribute, read this folder first. It holds the implementation context so you don't have to rediscover it.

## Read in this order

1. `shared/PROJECT.md`: what this project is, who it is for, decisions already made.
2. `shared/CONVENTIONS.md`: rules every change must follow (fail-open, exit codes, tests, env isolation).
   Then, as relevant: `shared/REQUIREMENTS.md` (owner requirements R1-R11), `shared/LEGAL.md` (what we must never do), `shared/SECURITY.md` (tokens and data rules), `shared/CREDENTIALS.md` (how to ask a human for a credential), `shared/RELEASES.md` (what each tag delivered; update it with every release), `shared/SCOPES.md` (local/user/global and admin rules), `shared/DASHBOARD.md` (dashboard spec).
3. The folder for the provider you are touching:
   - `claude/CONTEXT.md`
   - `codex/CONTEXT.md`
   - `gemini/CONTEXT.md`

One folder per provider. Put provider-specific facts only in that provider's folder.

## Rules for agents

- Mark every fact in these docs as **verified** (observed on a real install, with date) or **unverified** (from docs or READMEs only). Do not upgrade a fact without testing it.
- If you change behavior, update the matching context file in the same change.
- **Legal:** read `shared/LEGAL.md` before adding any usage source. Never add scraping, token reuse, bypassing, interception or telemetry.
- **Admin rules:** never bypass or weaken administrator or organization policy; never require elevated rights. See `shared/SCOPES.md`.
- Never print, `cat`, log, or paste anything from `.secrets/`. Run commands that need secrets through `python .agents/scripts/with_secrets.py -- <command>` instead. See `.secrets/README.md`.
- **Only the owner merges pull requests.** Agents and contributors never merge, never enable auto-merge, never approve their own work, and never change branch rules or repository permissions. See `shared/GOVERNANCE.md`. Every PR passes `shared/MERGE_GATE.md` first.
- Do not push, publish, or open pull requests unless the human asks.
- Commits and PRs in this repo carry no AI attribution lines (maintainer preference).

## Layout

```
.agents/
  README.md            this file
  shared/              project goal, decisions, conventions, requirements, legal, scopes, dashboard spec
  claude/ codex/ gemini/   per-provider context
  scripts/with_secrets.py  run a command with secrets loaded, without showing them
  scripts/check_secrets.py fails if a secret is about to be committed or pushed (git hooks and CI run it)
  .secrets/            local secrets (git-ignored); only README and .env.example are tracked
```
