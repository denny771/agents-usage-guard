# Codex context (session file provider written but not wired; everything unverified)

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
- Fallback, and the only source built so far (`providers/codex.py`, see below): the `rate_limits` of `token_count` events in the session files. Stale-capable.

## Session file provider (issue 8, written 2026-12-13)

`src/agents_usage_guard/providers/codex.py`, tested on synthetic files only. Not wired into `core.AGENTS`, hooks, CLI or installer. No file under a real `~/.codex` was opened and `codex` was never run, so **nothing below is verified**. Sources were read on 2026-12-13 through page summaries, from the `main` branch or third-party code, not from an installed version.

Format facts (all **unverified**):

| Fact | Source |
|---|---|
| Files are `<codex home>/sessions/YYYY/MM/DD/rollout-<time>-<id>.jsonl`, dated in local time, month and day zero-padded. A thread revert adds `_<rollout id>` | [recorder.rs](https://github.com/openai/codex/blob/main/codex-rs/rollout/src/recorder.rs); the value `sessions` was not in the part read |
| `CODEX_HOME` moves the Codex folder, default `~/.codex` | [environment variables page](https://learn.chatgpt.com/docs/config-file/environment-variables), search summary |
| Each line has `timestamp` (UTC, ms, `Z`), `type`, `payload`, sometimes `ordinal` | recorder.rs |
| Usage lines are `type: event_msg`, `payload.type: token_count`, with `payload.rate_limits` (may be null) | [protocol.rs](https://github.com/openai/codex/blob/main/codex-rs/protocol/src/protocol.rs), [abtop collector](https://docs.rs/crate/abtop/0.4.6/source/src/collector/codex.rs) |
| `rate_limits.primary` / `secondary` each hold `used_percent` (float, can exceed 100), `window_minutes`, `resets_at` (Unix seconds); the last two are optional. The comment calls it a rolling window | protocol.rs |
| 300 minutes is the 5-hour window, 10080 the weekly one. Free plans reportedly send the weekly one as `primary` | abtop sample and comment |
| `rate_limits.limit_id` is `codex` or absent for the account; other values are limits of one model | abtop only |
| Other fields: `limit_name`, `credits`, `individual_limit`, `spend_control_reached`, `plan_type`, `rate_limit_reached_type` | protocol.rs |
| Some rollouts may be stored compressed (`.jsonl.zst`), and archived ones move to a flat folder | search summary and recorder.rs |

Choices made (change them if real files disagree):

- Reads the last 512 KB of the 5 most recently modified `rollout-*.jsonl` files in the newest 31 day folders. Links, Windows junctions and other reparse-point date folders (which may include cloud-synced ones), `.zst` files and archived sessions are not read. File times come from `os.stat`, because NTFS directory listings can be old while a file is open. Lines over 64 KB are not parsed.
- Parses only lines containing both `rate_limits` and `token_count`; keeps percentages, reset times and the line time. Writes nothing (a later cache must not overwrite the Claude entry in `cache.json`).
- Windows are matched by exact length (300 or 10080), not by slot. Any other length means unknown. Lines with a `limit_id` other than `codex` are skipped.
- The **newest** account-wide line across the files read is the whole answer (not the highest value, as for Claude). A window it lacks is unknown and is not filled in from older lines, so an early reset or account change is not outlived by an old line. A line with only `individual_limit` therefore means unknown. A window past its reset is dropped; one without a reset time counts for `fresh_seconds`.\n- A `resets_at` later than the line time plus the window length (plus 5 minutes) drops that window. A line time that is not finite, or more than 5 minutes in the future, is replaced by the file time, capped at now.\n- Unverified: an idle session may log cached `rate_limits` again under a new timestamp, which would make old figures look newest.\n- There is no cache yet: every call reads the files. Measure against the R5 budget before wiring.
- Returns the same keys as the Claude provider, with `source: codex_sessions`.

Still to check with a Codex subscription (CLI, desktop app, IDE): the folder layout; the field names on a real `token_count` line; whether `window_minutes` is exactly 300 and 10080; whether `limit_id` appears; what Free, Business and Enterprise send; whether recent files are ever compressed; whether a resumed or forked session copies old `token_count` lines under new timestamps; and whether the percentages match `/status`.

### Cross-check with similar projects (public pages, 2026-12-13, page summaries; no code copied; all still **unverified**)

- [vickingur/usage-guard](https://github.com/vickingur/usage-guard) (`guardlib.py`) agrees on: `sessions` under `CODEX_HOME` or `~/.codex`, the 512 KB tail, `token_count` with `payload.rate_limits`, `primary` / `secondary`, `used_percent`, `resets_at` as an absolute time, and exactly 300 and 10080 minutes. It differs: it reads any `*.jsonl` (8 newest), ignores `limit_id`, and stamps readings with the file time.
- [Hiosdra/codex-usage-guard](https://github.com/Hiosdra/codex-usage-guard/blob/master/docs/codex-integration.md) falls back to `$CODEX_HOME/sessions`. It also accepts the camelCase `rateLimits` there, treats a `secondary` window of 3 to 10 days as weekly, and describes Plus/Pro as having an approximately seven-day window (so there may be no 5-hour one). Not adopted: camelCase and the range mean unknown here until a real file shows them. Its doc says it was checked against `codex-cli 0.145.0` (22 July 2026).
- [agent-layer-mcp/usage-guard](https://github.com/agent-layer-mcp/usage-guard) uses session logs only to backfill history; its page gives no file shape.
- claude-ration: no page found (it is described in PLAN.md as a Claude tool).

## Open questions

Do the Codex desktop app and IDE extension run command hooks (docs unclear for the IDE)? Is hook behavior on Windows as documented? Exact current field names.

## Credentials and terms (read 2026-12-06)

- `~/.codex/auth.json` holds access tokens (the docs say to treat it like a password). The guard never reads it, never uses a token and never copies one. `codex app-server` reads the limits with the user's own sign-in; our code only receives the percentages.
- No Codex doc read so far restricts third-party tools reading local session or rate-limit data, but silence is not permission. See the terms record in `.agents/shared/LEGAL.md`.
- The docs do not say where Codex stores rate-limit data locally. Confirm against real session files before shipping.
- **Unverified (docs only, 2026-12-06):** Windows hooks are documented (`%USERPROFILE%\.codex\hooks.json`, `commandWindows` override; the hooks page spells it `commandWindows`, an older note above says `command_windows`, check which the installed Codex accepts). This conflicts with the earlier note that the desktop app accepts hooks in Settings: the docs show a hooks review UI there but do not say hooks run, and say nothing about the IDE extension. Still an open question; test it.
- **Unverified:** the app-server methods `account/rateLimits/read`, `account/rateLimits/updated` and `account/usage/read` came only from a summary of the app-server page (last ~33k characters unread). Verify them against the real page or a real `codex app-server` before building on them. The hooks page says the transcript format is not a stable interface.
- **Unverified (summary of the app-server docs, 2026-12-12):** app-server authentication "has never been permitted for commercial or hosted services". Confirm before building the Codex provider on `codex app-server`; the session-file fallback avoids it. See `.agents/shared/LEGAL.md`.
