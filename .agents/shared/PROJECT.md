# Project context

**agents-usage-guard**: an open-source hard stop for coding agents. When subscription usage (5-hour or weekly) crosses a percentage the user chose, the agent's hooks block prompts and tool calls, so quota stays available for chat and cowork.

## Audience (README states this too)

Ordinary subscribers, not a professional developer kit. Chat, cowork and coding agents share one usage limit, and a long agent task can leave no chat quota. Not built for teams, API-key spend or CI.

## Non-goals

Usage dashboards of spend, API-key budgets, security boundaries (hooks are guardrails), quota bypass or credential scraping.

## Status (update this line when it changes)

v0.1 in progress on branch `feat/v0.1` (uncommitted until the maintainer asks). Claude Code only: core/provider/adapter split, CLI, installer with legacy migration, doctor, 33 tests, CI workflow (not yet run on GitHub). Not pushed, not published. Still unverified: real-session stop, macOS/Linux, hooks on other OSes. Roadmap: `PLAN.md`. Research and competitor notes: `DESIGN.md`.

## Decisions already made

- Name: `agents-usage-guard`; CLI alias `aug`; state dir `~/.agents-usage-guard/`.
- Python 3.9+ standard library only. No runtime dependencies.
- Unknown usage means allow. Never lock the user out.
- Token-based usage sources are opt-in (off by default); tokens are never printed, logged or stored.
- Windows, macOS and Linux are all first-class.
- Gemini is blocked until it exposes a readable quota (see `gemini/CONTEXT.md`).
- Similar tools exist (claude-ration, vickingur/usage-guard, agent-layer-mcp/usage-guard, codex-usage-guard). Be neutral about them in docs.
- License: MIT for the code, plus a name policy (`TRADEMARKS.md`): anyone may use, build on and sell it, but modified or rebranded versions must use a different name. Owner requirements: `REQUIREMENTS.md`. Legal guardrails: `LEGAL.md`.
- Admin rules are never crossed and normal use needs no admin rights (`SCOPES.md`). Only the user scope exists today.
- Only the owner merges pull requests (`GOVERNANCE.md`).
- No Claude/AI attribution lines in commits or PRs. Git identity is set per repo, never globally.
