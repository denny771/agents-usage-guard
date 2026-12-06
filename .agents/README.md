# .agents: context for AI agents working in this repo

If you are a coding agent (Claude Code, Codex, Gemini, anything else) helping a human contribute, read this folder first. It holds the implementation context so you don't have to rediscover it.

## Read in this order

1. `shared/PROJECT.md`: what this project is, who it is for, decisions already made.
2. `shared/CONVENTIONS.md`: rules every change must follow (fail-open, exit codes, tests, env isolation).
3. The folder for the provider you are touching:
   - `claude/CONTEXT.md`
   - `codex/CONTEXT.md`
   - `gemini/CONTEXT.md`

One folder per provider. Put provider-specific facts only in that provider's folder.

## Rules for agents

- Mark every fact in these docs as **verified** (observed on a real install, with date) or **unverified** (from docs or READMEs only). Do not upgrade a fact without testing it.
- If you change behavior, update the matching context file in the same change.
- Never print, `cat`, log, or paste anything from `.secrets/`. Run commands that need secrets through `python .agents/scripts/with_secrets.py -- <command>` instead. See `.secrets/README.md`.
- Do not push, publish, or open pull requests unless the human asks.
- Commits and PRs in this repo carry no AI attribution lines (maintainer preference).

## Layout

```
.agents/
  README.md            this file
  shared/              project goal, decisions, conventions
  claude/ codex/ gemini/   per-provider context
  scripts/with_secrets.py  run a command with secrets loaded, without showing them
  .secrets/            local secrets (git-ignored); only README and .env.example are tracked
```
