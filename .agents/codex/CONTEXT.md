# Codex context (research only, nothing implemented, everything unverified)

Sources: Codex hooks docs (read through a summary), the Hiosdra/codex-usage-guard README and docs, vickingur/usage-guard source. Re-verify against the current docs and a real install before writing code (PLAN.md v0.2).

## Hooks

- Config: `~/.codex/hooks.json` (user), `<repo>/.codex/hooks.json`, `/etc/codex/hooks.json`, or inline `[hooks]` in `config.toml`. Use one format per layer. Windows user path `%USERPROFILE%\.codex\hooks.json`. `command_windows` overrides the command on Windows.
- Events: `UserPromptSubmit` (no matcher), `PreToolUse` (matcher regex on tool name; `*`, empty or omitted matches all). `timeout` is in seconds.
- Hooks are on by default. A new or changed non-managed hook must be reviewed with `/hooks` (trust is tied to the hook's hash). The desktop app accepts hooks in Settings. Do not write trust hashes silently (vickingur/usage-guard does; we decided not to).
- Block a prompt: `{"decision":"block","reason":"..."}` or exit 2. Block a tool: `hookSpecificOutput.permissionDecision:"deny"` with `permissionDecisionReason`. **`continue:false` is not supported for PreToolUse**, so a Codex stop is per-call denial. Warn: `systemMessage`, `hookSpecificOutput.additionalContext`.
- OpenAI describes tool hooks as a guardrail, not a complete boundary: they do not intercept every shell path or non-shell tool.
- Hook stdin has no rate-limit data.

## Usage sources

- Preferred: spawn `codex app-server` over stdio and call JSON-RPC `account/rateLimits/read` (after `initialize`), about 5 s timeout. Plus/Pro shape: `secondary` with `usedPercent`, `windowDurationMins` (10080), `resetsAt` (Unix seconds). Business/Enterprise uses `individualLimit {limit, used, remainingPercent, resetsAt}`; treat as unknown until supported.
- Fallback: last `token_count` event's `rate_limits` (`primary` 300 min, `secondary` 10080 min; `used_percent`, `resets_at`) from the newest `~/.codex/sessions/**/*.jsonl` (read the last ~512 KB). Mark as stale-capable.

## Open questions

Do the Codex desktop app and IDE extension run command hooks (docs unclear for the IDE)? Is hook behavior on Windows as documented? Exact current field names.

## Credentials and terms (read 2026-12-06)

- `~/.codex/auth.json` holds access tokens (the docs say to treat it like a password). The guard never reads it, never uses a token and never copies one. `codex app-server` reads the limits with the user's own sign-in; our code only receives the percentages.
- No Codex doc read so far restricts third-party tools reading local session or rate-limit data, but silence is not permission. See the terms record in `.agents/shared/LEGAL.md`.
- The docs do not say where Codex stores rate-limit data locally. Confirm against real session files before shipping.
- **Unverified (docs only, 2026-12-06):** Windows hooks are documented (`%USERPROFILE%\.codex\hooks.json`, `commandWindows` override; the hooks page spells it `commandWindows`, an older note above says `command_windows`, check which the installed Codex accepts). This conflicts with the earlier note that the desktop app accepts hooks in Settings: the docs show a hooks review UI there but do not say hooks run, and say nothing about the IDE extension. Still an open question; test it.
- **Unverified:** the app-server methods `account/rateLimits/read`, `account/rateLimits/updated` and `account/usage/read` came only from a summary of the app-server page (last ~33k characters unread). Verify them against the real page or a real `codex app-server` before building on them. The hooks page says the transcript format is not a stable interface.
- **Unverified (summary of the app-server docs, 2026-12-12):** app-server authentication "has never been permitted for commercial or hosted services". Confirm before building the Codex provider on `codex app-server`; the session-file fallback avoids it. See `.agents/shared/LEGAL.md`.
