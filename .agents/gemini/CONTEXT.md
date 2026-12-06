# Gemini context (research only; currently blocked)

Sources: geminicli.com hooks pages (last updated April 2026). The site banner says Gemini CLI was replaced by Antigravity CLI on 2026-06-18, so all of this may be outdated. Everything below is unverified.

## Hooks

- `settings.json` (project, user, system, extensions) with `hooks.<Event>[] = {matcher?, hooks:[{type:"command", command, timeout}]}`. **`timeout` is in milliseconds** (default 60000).
- Prompt event is `BeforeAgent`; tool event is `BeforeTool` (matcher is a regex on tool name; `*` or empty matches all).
- Block: `{"decision":"deny","reason":"..."}` (alias `block`) or exit 2 (stderr is the reason). `continue:false` + `stopReason` stops the whole agent loop. Warn: `systemMessage`, `hookSpecificOutput.additionalContext`. Plain text on stdout breaks JSON parsing.
- Whether hooks fire in headless (`-p`) mode is not documented.

## Why it is blocked

No documented source for remaining quota: only interactive `/stats` and per-run token stats. No quota in hook stdin. A guard needs a readable quota first. If one appears, add a provider. Otherwise, any request-count approach must be labeled "estimated" everywhere.

Revisit when: the CLI or Antigravity exposes quota through a file, API, or status line.
